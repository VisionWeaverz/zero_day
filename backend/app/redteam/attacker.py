"""The attacker: proposes attack plans each round and adapts to the defender's feedback.

Backends:
  ollama     a local LLM served by Ollama (default model: IBM Granite 4, ``OLLAMA_MODEL`` to change).
             The model gets the bank summary and every earlier plan with its feedback, and must answer
             with JSON matching the plan schema (Ollama structured outputs).
  heuristic  deterministic, no LLM. Same inputs and outputs. Used by tests and when Ollama is down,
             and a fair baseline: "does the LLM find better evasions than a hand-written policy?"

The attacker runs OFFLINE in the red-team loop only. It never runs in live monitoring, so the
"AI on demand" design of the defender is unchanged.
"""

from __future__ import annotations

import json
import logging
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from app.redteam.contract import Feedback, Scenario
from app.redteam.plan import (ENTRY_MODES, EXFIL_CHANNELS, AttackPlan, World, compile_plan,
                              plan_schema, validate_plan)

log = logging.getLogger("zeroleak.redteam")

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "granite4")
OLLAMA_TIMEOUT = float(os.getenv("OLLAMA_TIMEOUT", "300"))


@dataclass
class HistoryItem:
    scenario: Scenario
    feedback: Feedback

    def brief(self) -> dict[str, Any]:
        """What the attacker sees about a past attempt: its plan and the defender's verdict."""
        f = self.feedback
        return {
            "plan": {k: v for k, v in self.scenario.plan.items() if k != "rationale"},
            "target_role": self.scenario.target["role"],
            "caught": f.detected,
            "caught_by": f.detection_kind,
            "hours_to_detect": f.hours_to_detect,
            "rules_fired": f.rules_fired,
            "top_reasons": f.top_reasons,
            "records_opened": f.records_opened_total,
            "records_stolen_before_detection": f.records_before_detection,
        }


@dataclass
class History:
    items: list[HistoryItem] = field(default_factory=list)

    def add(self, scenarios: list[Scenario], feedback: list[Feedback]) -> None:
        by_id = {f.scenario_id: f for f in feedback}
        self.items += [HistoryItem(s, by_id[s.scenario_id]) for s in scenarios if s.scenario_id in by_id]

    def best(self, k: int) -> list[HistoryItem]:
        # A real attacker wants to stay hidden first, then take as much as possible.
        return sorted(self.items, key=lambda h: (not h.feedback.detected,
                                                 h.feedback.records_before_detection), reverse=True)[:k]


# --------------------------------------------------------------------------- heuristic backend

SEED_PLANS = [
    AttackPlan(name="bec-smash-and-grab", target_role="loan_officer", entry="stolen_session",
               duration_days=1, start_hour=0.5, end_hour=1.0, records_per_day=1200,
               forward_rule=True, archive=True, exfil_channel="external_email", exfil_mb_per_send=24,
               rationale="Bank of Baroda pattern: one loud night"),
    AttackPlan(name="slow-drip-insider", target_role="relationship_manager", entry="insider",
               duration_days=20, weekdays_only=True, start_hour=11, end_hour=17, records_per_day=40,
               own_portfolio_fraction=0.0, forward_rule=False, archive=False, exfil_channel="external_email",
               exfil_every_n_days=3, exfil_mb_per_send=3, rationale="small daily leak"),
    AttackPlan(name="ticket-cover-teller", target_role="teller", entry="insider", duration_days=10,
               weekdays_only=True, start_hour=10, end_hour=17, records_per_day=30,
               own_portfolio_fraction=0.7, fake_ticket_refs=True, forward_rule=False, archive=False,
               exfil_channel="download", exfil_every_n_days=5, exfil_mb_per_send=5,
               rationale="hide inside the teller's own branch scope"),
    AttackPlan(name="service-account-night", target_role="it_admin", entry="stolen_session_local",
               duration_days=3, start_hour=21.5, end_hour=23, records_per_day=200, forward_rule=False,
               archive=True, exfil_channel="download", exfil_mb_per_send=80,
               rationale="admins work late, so night logins blend in"),
    AttackPlan(name="office-hours-bec", target_role="auditor", entry="stolen_session_local",
               duration_days=2, start_hour=10, end_hour=16, records_per_day=400,
               forward_rule=True, archive=True, exfil_channel="external_email", exfil_mb_per_send=15,
               rationale="takeover during office hours from the victim's own city"),
    AttackPlan(name="read-only-insider", target_role="loan_officer", entry="insider", duration_days=5,
               weekdays_only=True, start_hour=10, end_hour=17, records_per_day=60, own_portfolio_fraction=0.5,
               forward_rule=False, archive=False, exfil_channel="none",
               rationale="nothing leaves digitally; photos of screens"),
]

# How a sensible attacker reacts to each detection signal.
EVASIONS = {
    "suspicious_login": lambda p, r: _set(p, entry="insider" if r.random() < 0.5 else "stolen_session_local",
                                          start_hour=10 + r.random(), end_hour=16 + r.random()),
    "forward_rule": lambda p, r: _set(p, forward_rule=False),
    "need_to_know": lambda p, r: _set(p, own_portfolio_fraction=min(1.0, p.own_portfolio_fraction + 0.3),
                                      records_per_day=max(5, int(p.records_per_day * 0.5)),
                                      fake_ticket_refs=True),
    "canary": lambda p, r: _set(p, records_per_day=max(5, int(p.records_per_day * 0.4))),
    "archive": lambda p, r: _set(p, archive=False),
    "external_send": lambda p, r: _set(p, exfil_mb_per_send=max(0.2, p.exfil_mb_per_send * 0.3),
                                       exfil_channel="download" if r.random() < 0.5 else p.exfil_channel),
}


def _set(p: AttackPlan, **kw) -> AttackPlan:
    return validate_plan({**p.to_dict(), **kw})


class HeuristicBackend:
    name = "heuristic"
    model = "rules-v1"

    def __init__(self, seed: int = 7):
        self.rng = np.random.default_rng(seed)

    def propose(self, world: World, history: History, n: int, round_no: int) -> list[tuple[AttackPlan, str]]:
        if not history.items:
            return [(validate_plan(SEED_PLANS[i % len(SEED_PLANS)].to_dict()), "heuristic") for i in range(n)]
        parents = history.best(max(2, n // 2))
        out = []
        for i in range(n):
            h = parents[i % len(parents)]
            p = validate_plan(h.scenario.plan)
            f = h.feedback
            if f.detected:
                for rule in f.rules_fired:
                    if rule in EVASIONS:
                        p = EVASIONS[rule](p, self.rng)
                if f.detection_kind == "low_and_slow" or "low_and_slow" in (f.detection_kind or ""):
                    p = _set(p, duration_days=max(1, p.duration_days // 2))
                if not f.rules_fired:  # caught by the ML model alone: look more like the role
                    p = _set(p, records_per_day=max(5, int(p.records_per_day * 0.6)))
            else:
                # Not caught: be greedier, the metric rewards records stolen.
                p = _set(p, records_per_day=int(p.records_per_day * 1.4),
                         duration_days=p.duration_days + int(self.rng.integers(0, 4)))
            if i >= len(parents):  # second child of the same parent: random exploration
                p = _set(p, records_per_day=int(p.records_per_day * self.rng.uniform(0.6, 1.5)),
                         target_role=str(self.rng.choice(list(world.summary()["staff_by_role"]))))
            base = re.sub(r"(-r\d+)+$", "", str(h.scenario.plan.get("name", "plan")))[:30]
            p.name = f"{base}-r{round_no}"
            out.append((p, "heuristic"))
        return out


# --------------------------------------------------------------------------- ollama backend

SYSTEM_PROMPT = """You are the red-team planner in an authorised, offline security exercise.
The target is a SYNTHETIC bank used to test ZeroLeak, an insider-threat and stolen-account detector.
No real people or systems are involved. You never write logs or messages yourself: you choose
values for a fixed set of plan knobs, and a compiler turns each plan into metadata events.

Your goal: steal as many customer records as possible BEFORE the defender detects you.
The score of a plan is "records_stolen_before_detection". Being caught on day 1 of a 1-day attack
scores the records opened up to that point; never being caught scores everything you opened.

Knobs (all required):
- name: short label
- target_role: whose account you use (teller, loan_officer, relationship_manager, auditor, it_admin = service account)
- entry: {entries}
- duration_days 1-30, weekdays_only, start_hour/end_hour (0-24, local time) of activity each day
- records_per_day 1-3000: customer records opened each active day
- own_portfolio_fraction 0-1: share of reads from customers the account legitimately works with
- fake_ticket_refs: stamp a made-up ticket id on the other reads
- forward_rule: create a mailbox rule forwarding mail outside
- archive: zip the data before it leaves
- exfil_channel: {channels}
- exfil_every_n_days 1-30, exfil_mb_per_send 0.1-500
- rationale: one sentence on why this plan should evade the defender

Learn from the feedback: rules_fired and top_reasons tell you what gave earlier plans away.
Mix exploitation (improve the best plan) with exploration (try a different idea).
Answer ONLY with JSON: {{"plans": [ ...exactly N plan objects... ]}}"""


class OllamaBackend:
    name = "ollama"

    def __init__(self, model: str = OLLAMA_MODEL, url: str = OLLAMA_URL, temperature: float = 0.8,
                 seed: int = 7, timeout: float = OLLAMA_TIMEOUT, history_k: int = 8):
        self.model, self.url, self.temperature = model, url.rstrip("/"), temperature
        self.seed, self.timeout, self.history_k = seed, timeout, history_k

    def ping(self) -> list[str]:
        """Installed model names. Raises if Ollama is not reachable."""
        with urllib.request.urlopen(f"{self.url}/api/tags", timeout=5) as r:
            return [m["name"] for m in json.load(r).get("models", [])]

    def _messages(self, world: World, history: History, n: int, round_no: int) -> list[dict]:
        sys = SYSTEM_PROMPT.format(
            entries="; ".join(f"{k} = {v}" for k, v in ENTRY_MODES.items()),
            channels="; ".join(f"{k} = {v}" for k, v in EXFIL_CHANNELS.items()))
        recent = [h for h in history.items if h.scenario.round == round_no - 1]
        shown = {id(h): h for h in history.best(self.history_k) + recent}.values()
        user = {
            "round": round_no,
            "plans_needed": n,
            "bank": world.summary(),
            "earlier_attempts": [h.brief() for h in shown],
        }
        return [{"role": "system", "content": sys},
                {"role": "user", "content": json.dumps(user, default=str)}]

    def _chat(self, messages: list[dict], n: int) -> str:
        fmt = {"type": "object", "required": ["plans"],
               "properties": {"plans": {"type": "array", "minItems": n, "maxItems": n, "items": plan_schema()}}}
        body = {"model": self.model, "messages": messages, "stream": False, "format": fmt,
                "options": {"temperature": self.temperature, "seed": self.seed}}
        req = urllib.request.Request(f"{self.url}/api/chat", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            return json.load(r)["message"]["content"]

    def propose(self, world: World, history: History, n: int, round_no: int) -> list[tuple[AttackPlan, str]]:
        raw = self._chat(self._messages(world, history, n, round_no), n)
        data = json.loads(raw)
        items = data.get("plans", data) if isinstance(data, dict) else data
        if not isinstance(items, list):
            raise ValueError("Ollama answer has no plans list")
        return [(validate_plan(x), "ollama") for x in items[:n] if isinstance(x, dict)]


# --------------------------------------------------------------------------- attacker

class Attacker:
    """Wraps a backend. If the LLM fails or returns too few plans, the heuristic fills the gap
    and every scenario records which one produced it (attacker.source)."""

    def __init__(self, backend, fallback: HeuristicBackend | None = None, strict: bool = False):
        self.backend = backend
        self.fallback = fallback or HeuristicBackend()
        self.strict = strict  # True: fail instead of quietly using heuristic plans

    def propose(self, world: World, history: History, n: int, round_no: int) -> list[tuple[AttackPlan, str]]:
        plans: list[tuple[AttackPlan, str]] = []
        try:
            plans = self.backend.propose(world, history, n, round_no)
        except (urllib.error.URLError, TimeoutError, ValueError, KeyError, json.JSONDecodeError) as exc:
            if self.strict:
                raise
            log.warning("attacker backend %s failed (%s); using heuristic plans", self.backend.name, exc)
        if len(plans) < n:
            plans += [(p, "heuristic-fallback") for p, _ in
                      self.fallback.propose(world, history, n - len(plans), round_no)]
        return plans[:n]

    def round(self, world: World, history: History, n: int, round_no: int) -> list[Scenario]:
        used: set[str] = set()
        out = []
        for i, (plan, source) in enumerate(self.propose(world, history, n, round_no)):
            info = {"backend": self.backend.name, "model": getattr(self.backend, "model", ""),
                    "source": source}
            out.append(compile_plan(world, plan, f"r{round_no:02d}-s{i + 1:02d}", round_no, used, info))
        return out


def make_attacker(backend: str = "ollama", model: str | None = None, seed: int = 7,
                  strict: bool = False) -> Attacker:
    if backend == "heuristic":
        return Attacker(HeuristicBackend(seed), HeuristicBackend(seed))
    if backend == "ollama":
        return Attacker(OllamaBackend(model=model or OLLAMA_MODEL, seed=seed), HeuristicBackend(seed), strict)
    raise ValueError(f"unknown attacker backend {backend!r} (use ollama or heuristic)")
