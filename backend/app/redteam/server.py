"""Red-team API on the main ZeroLeak backend. The defender lives here; the attacker can be anywhere.

A remote attacker (``python -m app.redteam remote --server ... --api-key ...`` on another laptop)
sends plans, or full scenarios, for one round. The backend compiles plans against its own
synthetic bank, runs the defender, grades the verdicts and sends the feedback back.

Write endpoints need the shared key in ``X-API-Key`` (or ``Authorization: Bearer``). With
``REDTEAM_API_KEY`` unset they are switched off. Read endpoints feed the dashboard's Red team page
and, like the rest of the dashboard API, need no key.

Defender: ZeroLeak's learning defender (app.defender) by default. A run may ask for
``"defender": "pipeline"`` to play against the fixed framework pipeline instead (the baseline).
Set ``REDTEAM_DEFENDER=package.module:ClassName`` to replace the default with another class
(it must implement app.redteam.defender.Defender). A defender with ``start_run()`` is reset at the
start of every run, so each run starts from the same default limits. Play one run at a time.
"""

from __future__ import annotations

import hmac
import importlib
import logging
import os
import threading
import time
import uuid
from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from app import config
from app.redteam import loop
from app.redteam.attacker import History
from app.redteam.contract import CONTRACT_VERSION, Scenario, timeline
from app.redteam.defender import PipelineDefender
from app.redteam.plan import compile_plan, validate_plan

log = logging.getLogger("zeroleak.redteam.api")
router = APIRouter(prefix="/redteam", tags=["red team"])

MAX_PLANS_PER_ROUND = 20
MAX_EVENTS_PER_ROUND = 200_000

_lock = threading.Lock()
_world = None
_defenders: dict[str, Any] = {}
_runs: dict[str, dict[str, Any]] = {}


def _api_key() -> str:
    return os.getenv("REDTEAM_API_KEY", "")


def require_key(x_api_key: str | None, authorization: str | None) -> None:
    key = _api_key()
    if not key:
        raise HTTPException(503, "red-team API is off: set REDTEAM_API_KEY on the server")
    given = x_api_key or (authorization or "").removeprefix("Bearer ").strip()
    if not given or not hmac.compare_digest(given.encode(), key.encode()):
        raise HTTPException(401, "missing or wrong API key")


DEFENDER_KINDS = ("learning", "pipeline")


def _load_defender(kind: str = "learning"):
    if kind == "pipeline":
        return PipelineDefender(config.SEED)
    spec = os.getenv("REDTEAM_DEFENDER", "")
    if not spec:
        from app.defender.engine import LearningDefender
        return LearningDefender(config.SEED)
    mod, _, cls = spec.partition(":")
    return getattr(importlib.import_module(mod), cls)()


def world_and_defender(kind: str = "learning"):
    global _world
    kind = kind if kind in DEFENDER_KINDS else "learning"
    with _lock:
        if _world is None:
            log.info("building red-team world (seed %s)", config.SEED)
            _world = loop.build_world(config.SEED)
        if kind not in _defenders:
            _defenders[kind] = _load_defender(kind)
    return _world, _defenders[kind]


# --------------------------------------------------------------------------- models

class PlanIn(BaseModel):
    plan: dict[str, Any]
    source: str = "remote"


class RunIn(BaseModel):
    label: str = Field("", max_length=80)
    attacker: dict[str, Any] = Field(default_factory=dict)  # backend, model, host
    defender: str = Field("learning", max_length=20)  # learning (default) or pipeline (fixed baseline)


class RoundIn(BaseModel):
    round: int = Field(ge=1, le=1000)
    plans: list[PlanIn] = Field(default_factory=list, max_length=MAX_PLANS_PER_ROUND)
    scenarios: list[dict[str, Any]] = Field(default_factory=list, max_length=MAX_PLANS_PER_ROUND)
    include_events: bool = False
    include_timeline: bool = False  # compact steps per attack (attacker console), see contract.timeline


def _state(defender) -> dict[str, Any] | None:
    """Current limits and change log, for the dashboard. Only defenders that learn have one."""
    return defender.state() if hasattr(defender, "state") else None


def _clean_text(v: Any, n: int = 60) -> str:
    return "".join(c for c in str(v) if c.isprintable())[:n]


# --------------------------------------------------------------------------- write endpoints

@router.get("/info")
def info(x_api_key: str | None = Header(None), authorization: str | None = Header(None)):
    """What a remote attacker may know: the bank summary. Nothing about the defender's internals."""
    require_key(x_api_key, authorization)
    world, defender = world_and_defender()
    return {"contract_version": CONTRACT_VERSION, "world": world.summary(), "seed": world.seed,
            "defender": getattr(defender, "name", "custom"), "max_plans_per_round": MAX_PLANS_PER_ROUND}


@router.post("/runs")
def create_run(body: RunIn, x_api_key: str | None = Header(None), authorization: str | None = Header(None)):
    require_key(x_api_key, authorization)
    kind = body.defender if body.defender in DEFENDER_KINDS else "learning"
    _, defender = world_and_defender(kind)
    run_id = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
    with _lock:
        if hasattr(defender, "start_run"):
            defender.start_run()  # fresh default limits for every run
        _runs[run_id] = {"run_id": run_id, "label": _clean_text(body.label, 80),
                         "attacker": {k: _clean_text(v) for k, v in body.attacker.items()},
                         "defender": getattr(defender, "name", "custom"), "defender_kind": kind,
                         "started": time.strftime("%Y-%m-%dT%H:%M:%S"), "rounds": [], "escaped": [], "attacks": [],
                         "learning": [], "defender_state": _state(defender)}
    return {"run_id": run_id}


@router.post("/runs/{run_id}/rounds")
def play_round(run_id: str, body: RoundIn, x_api_key: str | None = Header(None),
               authorization: str | None = Header(None)):
    """One round: compile plans (or accept scenarios), let the defender judge, grade, return feedback."""
    require_key(x_api_key, authorization)
    run = _runs.get(run_id)
    if run is None:
        raise HTTPException(404, "unknown run")
    if not body.plans and not body.scenarios:
        raise HTTPException(422, "send plans or scenarios")
    world, defender = world_and_defender(run.get("defender_kind", "learning"))

    used: set[str] = set()
    scenarios: list[Scenario] = []
    attacker = run["attacker"]
    for i, p in enumerate(body.plans):
        info = {**attacker, "source": _clean_text(p.source, 30)}
        scenarios.append(compile_plan(world, validate_plan(p.plan), f"r{body.round:02d}-s{i + 1:02d}",
                                      body.round, used, info))
    for d in body.scenarios:
        try:
            s = Scenario.from_dict(d)
        except (TypeError, ValueError) as exc:
            raise HTTPException(422, f"bad scenario: {exc}") from exc
        if s.target.get("user_id") not in set(world.data.employees.user_id):
            raise HTTPException(422, f"scenario {s.scenario_id}: unknown target user")
        scenarios.append(s)
    if sum(len(s.events) for s in scenarios) > MAX_EVENTS_PER_ROUND:
        raise HTTPException(413, "too many events in one round")

    with _lock:  # one round at a time: the defender may retrain in learn()
        t0 = time.monotonic()
        fb = loop.grade_all(scenarios, defender.evaluate(world, scenarios))
        defender.learn(scenarios, fb)
        stats = dict(getattr(defender, "last_stats", {}) or {})
        report = getattr(defender, "last_report", None)
        if report:
            run["learning"] = [x for x in run["learning"] if x["learning"]["round"] != body.round] + [report]
        run["defender_state"] = _state(defender)
        m = loop.round_metrics(body.round, scenarios, fb)
        row = {**asdict(m), **{f"defender_{k}": v for k, v in stats.items()},
               "seconds": round(time.monotonic() - t0, 1)}
        run["rounds"] = [r for r in run["rounds"] if r["round"] != body.round] + [row]
        run["rounds"].sort(key=lambda r: r["round"])
        h = History()
        h.add(scenarios, fb)
        run["escaped"] = [e for e in run["escaped"] if e["round"] != body.round] + [
            {"round": body.round, "scenario_id": x.scenario.scenario_id, "plan": x.scenario.plan.get("name"),
             "role": x.scenario.target["role"], "entry": x.scenario.plan.get("entry"),
             "records": x.feedback.records_before_detection, "rules_fired": x.feedback.rules_fired}
            for x in h.items if not x.feedback.detected]
        # Every attack this round, caught or not, for the analyst view of the results page.
        run["attacks"] = [e for e in run.get("attacks", []) if e["round"] != body.round] + [
            {"round": body.round, "scenario_id": x.scenario.scenario_id, "plan": x.scenario.plan.get("name"),
             "role": x.scenario.target["role"], "entry": x.scenario.plan.get("entry"),
             "records_per_day": x.scenario.plan.get("records_per_day"),
             "duration_days": x.scenario.plan.get("duration_days"),
             "exfil_channel": x.scenario.plan.get("exfil_channel"),
             "source": (x.scenario.attacker or {}).get("source"),
             "detected": x.feedback.detected, "caught_by": x.feedback.detection_kind,
             "stages": x.feedback.stages, "hours_to_detect": x.feedback.hours_to_detect,
             "records_opened": x.feedback.records_opened_total,
             "records": x.feedback.records_before_detection,
             "mb_out": round(x.feedback.mb_out_before_detection, 2), "score": x.feedback.score,
             "rules_fired": x.feedback.rules_fired}
            for x in h.items]
    log.info("red-team run %s round %d: %d/%d caught", run_id, body.round, m.detected, m.scenarios)

    out_sc = []
    fb_by_id = {f.scenario_id: f for f in fb}
    for s in scenarios:
        d = s.to_dict()
        if body.include_timeline:
            d["timeline"] = timeline(s, fb_by_id.get(s.scenario_id))
        if not body.include_events:
            d["events"] = []
            d["event_count"] = len(s.events)
        out_sc.append(d)
    return {"round": row, "scenarios": out_sc, "feedback": [f.to_dict() for f in fb]}


# --------------------------------------------------------------------------- read endpoints (dashboard)

@router.get("/runs")
def list_runs():
    with _lock:
        runs = [{k: v for k, v in r.items() if k not in ("escaped", "attacks", "learning", "defender_state")}
                for r in _runs.values()]
    return {"enabled": bool(_api_key()), "items": sorted(runs, key=lambda r: r["started"], reverse=True)}


@router.get("/runs/{run_id}")
def get_run(run_id: str):
    run = _runs.get(run_id)
    if run is None:
        raise HTTPException(404, "unknown run")
    return run
