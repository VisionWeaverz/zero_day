"""Remote attacker: runs the attacker LLM on this device, the defender on the ZeroLeak server.

  python -m app.redteam remote --server http://192.168.1.20:8000 --api-key $REDTEAM_API_KEY

Each round: the local LLM (Ollama) writes plans -> POST /redteam/runs/{id}/rounds -> the server
compiles them against its bank, runs the defender and returns graded feedback -> next round.
Only plans and verdicts cross the network; the bank's logs stay on the server.
"""

from __future__ import annotations

import json
import logging
import socket
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable

from app.redteam.attacker import Attacker, History
from app.redteam.contract import Feedback, Scenario
from app.redteam.plan import validate_plan

log = logging.getLogger("zeroleak.redteam")


class RemoteWorld:
    """Stand-in for World on the attacker device: only the summary the server chooses to share."""

    def __init__(self, info: dict[str, Any]):
        self.info = info
        self.seed = info.get("seed")

    def summary(self) -> dict[str, Any]:
        return self.info["world"]


class Server:
    def __init__(self, url: str, api_key: str, timeout: float = 300):
        self.url, self.key, self.timeout = url.rstrip("/"), api_key, timeout

    def call(self, method: str, path: str, body: dict | None = None) -> dict:
        req = urllib.request.Request(
            self.url + path, method=method, data=json.dumps(body).encode() if body is not None else None,
            headers={"Content-Type": "application/json", "X-API-Key": self.key})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.load(r)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode(errors="replace")[:300]
            raise RuntimeError(f"{method} {path} -> HTTP {exc.code}: {detail}") from exc
        except (urllib.error.URLError, socket.timeout) as exc:
            raise RuntimeError(f"cannot reach {self.url}: {exc}. Same Wi-Fi? Server started with "
                               f"--host 0.0.0.0? Firewall open on the port?") from exc


def load_replay(folder: Path | str) -> dict[int, list[tuple[dict, str]]]:
    """Plans from an earlier run's local copy (runs/remote/<run_id>/round_NN.json), by round.

    Lets the demo re-send a recorded LLM run without Ollama: same plans, same bank, so the
    attacks are identical; only the defender's answers are computed live.
    """
    out: dict[int, list[tuple[dict, str]]] = {}
    for f in sorted(Path(folder).glob("round_*.json")):
        res = json.loads(f.read_text())
        r = int(res["round"]["round"])
        out[r] = [(s["plan"], f"replay:{s.get('attacker', {}).get('source', 'unknown')}")
                  for s in res["scenarios"]]
    if not out:
        raise RuntimeError(f"no round_NN.json files in {folder}")
    return out


def _lessons(history: History, round_no: int) -> dict | None:
    """What the attacker takes from the previous round, for the console's "thinking" view."""
    prev = [h for h in history.items if h.scenario.round == round_no - 1]
    if not prev:
        return None
    rules: dict[str, int] = {}
    for h in prev:
        for rule in h.feedback.rules_fired:
            rules[rule] = rules.get(rule, 0) + 1
    best = history.best(1)[0]
    return {"round": round_no - 1, "attacks": len(prev), "caught": sum(h.feedback.detected for h in prev),
            "stolen": sum(h.feedback.records_before_detection for h in prev),
            "rules": sorted(rules.items(), key=lambda kv: -kv[1])[:5],
            "best": {"name": best.scenario.plan.get("name"), "caught": best.feedback.detected,
                     "stolen": best.feedback.records_before_detection}}


class Cancelled(Exception):
    """Raised inside a run when the attacker console's Stop button is pressed."""


def run_remote(attacker: Attacker, server: Server, rounds: int = 5, per_round: int = 6,
               label: str = "", out_dir: Path | str | None = None, defender: str = "learning",
               replay: Path | str | None = None, opening: list[dict] | None = None,
               on_event: Callable[[str, dict], None] | None = None,
               stop: threading.Event | None = None) -> list[dict]:
    """Play ``rounds`` rounds against the server's defender.

    opening   plans to send as round 1 instead of asking the attacker (the console's playbooks);
              later rounds adapt to round 1's feedback as usual.
    on_event  callback(kind, data) for the attacker console: connected, run_started, round_started,
              plan_started / llm_token / plan_ready / plan_failed, sending, round_result, done.
    stop      when set, the run ends at the next plan, token or round (raises Cancelled).
    """
    def emit(kind: str, **data) -> None:
        if stop is not None and stop.is_set():
            raise Cancelled()
        if on_event:
            on_event(kind, data)

    info = server.call("GET", "/redteam/info")
    log.info("connected to %s (defender %s, contract %s)", server.url, info["defender"], info["contract_version"])
    world = RemoteWorld(info)
    per_round = min(per_round, int(info.get("max_plans_per_round", per_round)))
    attacker_info = {"backend": attacker.backend.name, "model": getattr(attacker.backend, "model", ""),
                     "host": socket.gethostname()}
    recorded = load_replay(replay) if replay else None
    if recorded:
        rounds = min(rounds, max(recorded))
        attacker_info["backend"] = f"replay of {Path(replay).name}"
    emit("connected", server=server.url, defender=info["defender"], world=info["world"],
         contract_version=info["contract_version"])
    run_id = server.call("POST", "/redteam/runs", {"label": label, "attacker": attacker_info,
                                                   "defender": defender})["run_id"]
    log.info("run %s started; watch it on the dashboard's Red team page", run_id)
    emit("run_started", run_id=run_id, rounds=rounds, per_round=per_round, defender=defender,
         attacker=attacker_info, label=label)

    attacker.listener = lambda kind, data: emit(kind, **data)
    if hasattr(attacker.backend, "on_token"):
        attacker.backend.on_token = lambda text: emit("llm_token", text=text)
    history = History()
    rows = []
    out = Path(out_dir) / run_id if out_dir else None
    try:
        for r in range(1, rounds + 1):
            t0 = time.monotonic()
            log.info("round %d/%d: attacker (%s) planning %d scenarios", r, rounds, attacker_info["model"], per_round)
            if recorded:
                body = [{"plan": p, "source": src} for p, src in recorded.get(r, [])]
            elif r == 1 and opening:
                body = [{"plan": validate_plan(p).to_dict(), "source": "playbook"} for p in opening[:int(info.get("max_plans_per_round", 20))]]
            else:
                body = None
            emit("round_started", round=r, rounds=rounds, lessons=_lessons(history, r),
                 plans=len(body) if body is not None else per_round,
                 mode="replay" if recorded else "playbook" if body is not None else attacker_info["backend"])
            if body is None:
                body = [{"plan": p.to_dict(), "source": src}
                        for p, src in attacker.propose(world, history, per_round, r)]
            else:
                for i, b in enumerate(body):
                    emit("plan_ready", round=r, index=i, of=len(body), plan=b["plan"], source=b["source"])
            log.info("round %d/%d: sending to the defender at %s", r, rounds, server.url)
            emit("sending", round=r, plans=len(body))
            res = server.call("POST", f"/redteam/runs/{run_id}/rounds",
                              {"round": r, "plans": body, "include_timeline": True})
            scenarios = [Scenario.from_dict(d) for d in res["scenarios"]]
            fb = [Feedback.from_dict(d) for d in res["feedback"]]
            history.add(scenarios, fb)
            row = res["round"]
            rows.append(row)
            log.info("round %d: %d/%d caught, %d records stolen before detection, %d by attacks never caught, "
                     "%d/%d plans from the LLM, %.0fs", r, row["detected"], row["scenarios"],
                     row["records_stolen_before_detection"], row["records_stolen_undetected"],
                     row["llm_plans"], row["scenarios"], time.monotonic() - t0)
            if row.get("defender_policy_changes") is not None:
                log.info("round %d: defender tightened %d limit(s) for the next round", r, row["defender_policy_changes"])
            if out:
                out.mkdir(parents=True, exist_ok=True)
                (out / f"round_{r:02d}.json").write_text(json.dumps(res, indent=1))
            emit("round_result", round=r, row=row, scenarios=res["scenarios"], feedback=res["feedback"],
                 seconds=round(time.monotonic() - t0, 1))
    finally:
        attacker.listener = None
        if hasattr(attacker.backend, "on_token"):
            attacker.backend.on_token = None
        if out and rows:
            (out / "metrics.json").write_text(json.dumps(rows, indent=1))
    if on_event:
        on_event("done", {"run_id": run_id, "rows": rows})
    return rows
