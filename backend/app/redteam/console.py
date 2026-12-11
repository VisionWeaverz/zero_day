"""Attacker console: a small local web UI for the attacker laptop.

  cd backend && python -m app.redteam ui            then open http://localhost:8800

It wraps the same remote attacker as ``python -m app.redteam remote``: pick the server and key,
the attacker brain (Ollama LLM, rule-based, or a recorded run), the opening playbooks, rounds and
plans per round, then press Launch. The page shows each attack live: the LLM writing its plan,
the plan sent, and the defender's verdict with the step where it was caught and the records
stolen before that.

Only plans and verdicts cross the network, as with the CLI. The console itself listens on
localhost only (``--host`` to change), keeps no secrets on disk, and runs one attack run at a time.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from app.redteam import attacker as atk
from app.redteam.plan import ENTRY_MODES, EXFIL_CHANNELS, LIMITS, validate_plan
from app.redteam.remote import Cancelled, Server, run_remote

log = logging.getLogger("zeroleak.redteam.console")
STATIC = Path(__file__).with_name("console_static")
RUNS_DIR = Path(os.getenv("REDTEAM_RUNS_DIR", "runs/remote"))

PLAYBOOKS = {
    "bec-smash-and-grab": ("Stolen login, one loud night",
                           "Log in with a stolen session from abroad at midnight, forward the mailbox, "
                           "zip and mail out 1,200 records in one go."),
    "slow-drip-insider": ("Slow drip insider",
                          "A relationship manager leaks 40 records a day for four weeks, "
                          "in office hours, in small emails."),
    "ticket-cover-teller": ("Hide behind fake tickets",
                            "A teller mixes own-branch customers with others and stamps made-up "
                            "ticket numbers on the rest."),
    "service-account-night": ("Service account at night",
                              "An IT service account works late, when admins usually do, and "
                              "downloads 80 MB a night."),
    "office-hours-bec": ("Office-hours takeover",
                         "Account takeover from the victim's own city during the working day."),
    "read-only-insider": ("Read-only insider",
                          "Opens records but sends nothing: photos of the screen leave no digital trail."),
}
ROLE_LABELS = {"teller": "Teller", "loan_officer": "Loan officer", "relationship_manager": "Relationship manager",
               "auditor": "Auditor", "it_admin": "IT admin (service account)"}


def _rule_titles() -> dict[str, str]:
    try:
        from app.defender.detector import RULES
        return {k: r.title for k, r in RULES.items()}
    except Exception:  # noqa: BLE001  (labels only; the console works without them)
        return {}


class Job:
    """One attack run in a background thread. Events are kept so a reloaded page can replay them."""

    def __init__(self, params: dict[str, Any]):
        self.id = time.strftime("%H%M%S")
        self.params = params
        self.events: list[dict[str, Any]] = []
        self.cond = threading.Condition()
        self.stop = threading.Event()
        self.state = "running"
        self.thread = threading.Thread(target=self._run, daemon=True)

    def push(self, kind: str, data: dict[str, Any]) -> None:
        with self.cond:
            self.events.append({"seq": len(self.events), "kind": kind, "t": round(time.time(), 2), **data})
            self.cond.notify_all()

    def _run(self) -> None:
        p = self.params
        try:
            if p["brain"] == "replay":
                attacker = atk.make_attacker("heuristic")
            else:
                attacker = atk.make_attacker(p["brain"], p.get("model") or None)
            run_remote(attacker, Server(p["server"], p["api_key"]), rounds=p["rounds"],
                       per_round=p["per_round"], label=p["label"], out_dir=RUNS_DIR,
                       defender=p["defender"], replay=p.get("replay_dir"), opening=p.get("opening"),
                       on_event=self.push, stop=self.stop)
            self.state = "done"
        except Cancelled:
            self.state = "stopped"
            self.push("stopped", {"message": "Stopped by the operator."})
        except Exception as exc:  # noqa: BLE001  (shown to the operator)
            log.exception("attack run failed")
            self.state = "failed"
            self.push("error", {"message": _friendly(str(exc))[:500]})
        finally:
            self.push("finished", {"state": self.state})


_job: Job | None = None
_job_lock = threading.Lock()


class CheckIn(BaseModel):
    server: str = Field(min_length=1, max_length=200)
    api_key: str = Field("", max_length=200)


class LaunchIn(CheckIn):
    brain: str = Field("ollama", pattern="^(ollama|heuristic|replay)$")
    model: str = Field("", max_length=80)
    replay: str = Field("", max_length=120)
    rounds: int = Field(3, ge=1, le=20)
    per_round: int = Field(3, ge=1, le=20)
    defender: str = Field("learning", pattern="^(learning|pipeline)$")
    label: str = Field("", max_length=80)
    opening: list[dict[str, Any]] = Field(default_factory=list, max_length=20)


def _friendly(msg: str) -> str:
    if "HTTP 401" in msg:
        return "The bank server rejected the key. Use the same REDTEAM_API_KEY the server was started with."
    if "HTTP 503" in msg:
        return "The bank server's red-team API is off: start it with REDTEAM_API_KEY set."
    return msg


def _key(given: str) -> str:
    key = given.strip() or os.getenv("REDTEAM_API_KEY", "")
    if not key:
        raise HTTPException(400, "Enter the shared key (the server's REDTEAM_API_KEY).")
    return key


def _url(server: str) -> str:
    s = server.strip().rstrip("/")
    return s if s.startswith(("http://", "https://")) else "http://" + s


def _recorded_runs() -> list[dict[str, Any]]:
    out = []
    if RUNS_DIR.is_dir():
        for d in sorted(RUNS_DIR.iterdir(), reverse=True):
            rounds = sorted(d.glob("round_*.json"))
            if d.is_dir() and rounds:
                out.append({"id": d.name, "rounds": len(rounds)})
    return out[:30]


def create_app() -> FastAPI:
    app = FastAPI(title="ZeroLeak attacker console", docs_url=None, redoc_url=None)

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/api/setup")
    def setup():
        backend = atk.OllamaBackend()
        try:
            models, ollama_error = backend.ping(), None
        except Exception as exc:  # noqa: BLE001
            models, ollama_error = [], f"Ollama not reachable at {backend.url}: {exc}"
        playbooks = []
        for p in atk.SEED_PLANS:
            title, desc = PLAYBOOKS.get(p.name, (p.name, p.rationale))
            playbooks.append({"id": p.name, "title": title, "description": desc, "plan": p.to_dict()})
        return {
            "server": os.getenv("REDTEAM_SERVER", ""),
            "key_in_env": bool(os.getenv("REDTEAM_API_KEY")),
            "ollama": {"url": backend.url, "models": models, "default_model": atk.OLLAMA_MODEL,
                       "error": ollama_error},
            "playbooks": playbooks,
            "knobs": {"roles": ROLE_LABELS, "entries": ENTRY_MODES, "channels": EXFIL_CHANNELS,
                      "limits": LIMITS},
            "rule_titles": _rule_titles(),
            "recorded_runs": _recorded_runs(),
            "running": _job is not None and _job.state == "running",
        }

    @app.post("/api/check")
    def check(body: CheckIn):
        try:
            info = Server(_url(body.server), _key(body.api_key), timeout=10).call("GET", "/redteam/info")
        except RuntimeError as exc:
            raise HTTPException(502, _friendly(str(exc))) from exc
        return {"defender": info.get("defender"), "contract_version": info.get("contract_version"),
                "world": info.get("world"), "max_plans_per_round": info.get("max_plans_per_round")}

    @app.post("/api/launch")
    def launch(body: LaunchIn):
        global _job
        with _job_lock:
            if _job is not None and _job.state == "running":
                raise HTTPException(409, "An attack run is already in progress. Stop it first.")
            params = body.model_dump()
            params["server"], params["api_key"] = _url(body.server), _key(body.api_key)
            if body.brain == "replay":
                d = RUNS_DIR / Path(body.replay).name
                if not body.replay or not d.is_dir():
                    raise HTTPException(400, "Pick a recorded run to replay.")
                params["replay_dir"] = str(d)
            params["opening"] = [validate_plan(p).to_dict() for p in body.opening] or None
            params["label"] = body.label or f"attacker console ({body.brain})"
            _job = Job(params)
            _job.thread.start()
            return {"job": _job.id}

    @app.post("/api/stop")
    def stop():
        if _job is None or _job.state != "running":
            return {"stopping": False}
        _job.stop.set()
        _job.push("stopping", {"message": "Stopping after the current step..."})
        return {"stopping": True}

    @app.get("/api/events")
    async def events(request: Request, since: int = 0):
        job = _job
        if job is None:
            raise HTTPException(404, "no attack run yet")

        async def gen():
            import asyncio
            i = max(0, since)
            yield "retry: 2000\n\n"
            while True:
                if await request.is_disconnected():
                    return
                with job.cond:
                    batch = job.events[i:]
                for e in batch:
                    yield f"id: {e['seq']}\ndata: {json.dumps(e, default=str)}\n\n"
                i += len(batch)
                if job.state != "running" and i >= len(job.events):
                    return
                if not batch:
                    await asyncio.sleep(0.15)

        return StreamingResponse(gen(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.get("/api/current")
    def current():
        if _job is None:
            return {"job": None}
        return {"job": _job.id, "state": _job.state, "events": len(_job.events)}

    return app


def serve(host: str = "127.0.0.1", port: int = 8800, open_browser: bool = False) -> None:
    import uvicorn

    url = f"http://{'localhost' if host in ('127.0.0.1', '0.0.0.0') else host}:{port}"
    print(f"ZeroLeak attacker console: {url}  (Ctrl+C to stop)")
    if open_browser:
        import webbrowser
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    uvicorn.run(create_app(), host=host, port=port, log_level="warning")
