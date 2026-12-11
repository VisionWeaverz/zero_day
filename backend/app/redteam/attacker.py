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
import sys
import time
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
# Longest wait for the next streamed chunk (first chunk includes loading the model on a CPU).
OLLAMA_TIMEOUT = float(os.getenv("OLLAMA_TIMEOUT", "600"))
OLLAMA_PLAN_TIMEOUT = float(os.getenv("OLLAMA_PLAN_TIMEOUT", "900"))  # cap for one whole plan
OLLAMA_HISTORY = int(os.getenv("OLLAMA_HISTORY", "4"))  # earlier attempts shown to the model
OLLAMA_MAX_TOKENS = int(os.getenv("OLLAMA_MAX_TOKENS", "400"))  # one plan is ~200 tokens
OLLAMA_NUM_CTX = int(os.getenv("OLLAMA_NUM_CTX", "4096"))


@dataclass
class HistoryItem:
    scenario: Scenario
    feedback: Feedback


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
    "takeover_login": lambda p, r: _set(p, entry="stolen_session_local" if r.random() < 0.5 else "insider"),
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

SYSTEM_PROMPT = """You plan attacks in an authorised, offline red-team exercise against a SYNTHETIC bank
(no real people or systems). You only choose values for plan knobs; a compiler turns them into logs.
Goal: steal as many customer records as possible BEFORE the defender detects you.

Knobs:
- target_role: teller, loan_officer, relationship_manager, auditor, it_admin (service account)
- entry: {entries}
- duration_days 1-30, weekdays_only, start_hour/end_hour 0-24 (activity window each day)
- records_per_day 1-3000
- own_portfolio_fraction 0-1: share of reads from the account's own customers
- fake_ticket_refs: fake ticket id on the other reads
- forward_rule: mailbox rule forwarding mail outside; archive: zip before sending
- exfil_channel: {channels}; exfil_every_n_days 1-30; exfil_mb_per_send 0.1-500
- name: short label; rationale: one short sentence

Use the feedback: "rules" are what gave earlier attempts away. Answer with ONE plan as JSON."""

# Short keys keep the prompt small, which matters on a laptop CPU.
BRIEF_KEYS = {"target_role": "role", "entry": "entry", "duration_days": "days", "start_hour": "from",
              "end_hour": "to", "records_per_day": "per_day", "own_portfolio_fraction": "own",
              "fake_ticket_refs": "tickets", "forward_rule": "fwd", "archive": "zip",
              "exfil_channel": "exfil", "exfil_mb_per_send": "mb"}


def _brief(h: HistoryItem) -> dict[str, Any]:
    p, f = h.scenario.plan, h.feedback
    out = {v: p.get(k) for k, v in BRIEF_KEYS.items()}
    out.update(caught=f.detected, by=f.detection_kind, rules=f.rules_fired,
               stolen=f.records_before_detection)
    return out


class OllamaBackend:
    """Asks Ollama for one plan per call, streamed.

    One small call per plan (instead of all plans in one big answer) keeps each generation short,
    shows progress, and a slow or failed call only costs that one plan.
    Timeouts: OLLAMA_TIMEOUT is the longest wait for the NEXT streamed chunk (covers loading the
    model and reading the prompt); OLLAMA_PLAN_TIMEOUT caps one whole plan.
    """

    name = "ollama"

    def __init__(self, model: str = OLLAMA_MODEL, url: str = OLLAMA_URL, temperature: float = 0.8,
                 seed: int = 7, timeout: float = OLLAMA_TIMEOUT, plan_timeout: float = OLLAMA_PLAN_TIMEOUT,
                 history_k: int = OLLAMA_HISTORY, max_tokens: int = OLLAMA_MAX_TOKENS,
                 num_ctx: int = OLLAMA_NUM_CTX, progress: bool = True):
        self.model, self.url, self.temperature = model, url.rstrip("/"), temperature
        self.seed, self.timeout, self.plan_timeout = seed, timeout, plan_timeout
        self.history_k, self.max_tokens, self.num_ctx, self.progress = history_k, max_tokens, num_ctx, progress
        self.on_token = None  # optional callback(text) for each streamed chunk (attacker console)

    def ping(self) -> list[str]:
        """Installed model names. Raises if Ollama is not reachable."""
        with urllib.request.urlopen(f"{self.url}/api/tags", timeout=5) as r:
            return [m["name"] for m in json.load(r).get("models", [])]

    def _system(self) -> str:
        return SYSTEM_PROMPT.format(
            entries="; ".join(f"{k} = {v}" for k, v in ENTRY_MODES.items()),
            channels="; ".join(f"{k} = {v}" for k, v in EXFIL_CHANNELS.items()))

    def _user(self, world: World, history: History, round_no: int, i: int, n: int,
              taken: list[AttackPlan]) -> str:
        # Best few attempts so far plus the last round's catches, deduplicated and capped.
        last = [h for h in history.items if h.scenario.round == round_no - 1 and h.feedback.detected]
        shown = list({id(h): h for h in history.best(self.history_k) + last[:2]}.values())
        bank = world.summary()
        msg = {
            "round": round_no, "plan": f"{i + 1} of {n}",
            "bank": {"days": bank["days_of_history"], "staff": bank["staff_by_role"],
                     "usual_records_per_day": bank["usual_records_per_workday_by_role"],
                     "office_hours": bank["office_hours"], "note": bank["note"]},
            "earlier_attempts": [_brief(h) for h in shown],
            "already_planned_this_round": [{"role": p.target_role, "entry": p.entry, "per_day": p.records_per_day}
                                           for p in taken],
        }
        hint = "Improve the best attempt." if i % 2 == 0 and shown else "Try a clearly different idea."
        return json.dumps(msg, separators=(",", ":"), default=str) + "\n" + hint

    def _chat(self, messages: list[dict], seed: int, label: str) -> str:
        body = {"model": self.model, "messages": messages, "stream": True, "format": plan_schema(),
                "keep_alive": "30m",  # keep the model in memory between rounds
                "options": {"temperature": self.temperature, "seed": seed,
                            "num_predict": self.max_tokens, "num_ctx": self.num_ctx}}
        req = urllib.request.Request(f"{self.url}/api/chat", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        t0 = time.monotonic()
        parts: list[str] = []
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            for line in r:
                if not line.strip():
                    continue
                chunk = json.loads(line)
                if chunk.get("error"):
                    raise ValueError(f"Ollama error: {chunk['error']}")
                piece = chunk.get("message", {}).get("content", "")
                parts.append(piece)
                if self.on_token and piece:
                    self.on_token(piece)
                elapsed = time.monotonic() - t0
                if self.progress and sys.stderr.isatty():
                    print(f"\r  {label}: {len(parts)} tokens, {elapsed:.0f}s", end="", file=sys.stderr, flush=True)
                if chunk.get("done"):
                    break
                if elapsed > self.plan_timeout:
                    raise TimeoutError(f"plan took longer than {self.plan_timeout:.0f}s")
        if self.progress and sys.stderr.isatty():
            print(file=sys.stderr)
        log.info("%s: %d tokens in %.0fs", label, len(parts), time.monotonic() - t0)
        return "".join(parts)

    def propose_one(self, world: World, history: History, round_no: int, i: int, n: int,
                    taken: list[AttackPlan]) -> AttackPlan:
        messages = [{"role": "system", "content": self._system()},
                    {"role": "user", "content": self._user(world, history, round_no, i, n, taken)}]
        raw = self._chat(messages, self.seed * 1000 + round_no * 10 + i,
                         f"round {round_no} plan {i + 1}/{n} ({self.model})")
        data = json.loads(raw)
        if isinstance(data, dict) and isinstance(data.get("plans"), list) and data["plans"]:
            data = data["plans"][0]  # tolerate models that wrap the plan
        if not isinstance(data, dict):
            raise ValueError("Ollama answer is not a plan object")
        return validate_plan(data)

    def propose(self, world: World, history: History, n: int, round_no: int) -> list[tuple[AttackPlan, str]]:
        """All-or-nothing variant (kept for callers that want it). Attacker uses propose_one."""
        taken: list[AttackPlan] = []
        for i in range(n):
            taken.append(self.propose_one(world, history, round_no, i, n, taken))
        return [(p, "ollama") for p in taken]


# --------------------------------------------------------------------------- attacker

class Attacker:
    """Wraps a backend. If the LLM fails or returns too few plans, the heuristic fills the gap
    and every scenario records which one produced it (attacker.source)."""

    def __init__(self, backend, fallback: HeuristicBackend | None = None, strict: bool = False):
        self.backend = backend
        self.fallback = fallback or HeuristicBackend()
        self.strict = strict  # True: fail instead of quietly using heuristic plans
        # Optional callback(kind, data) for the attacker console: plan_started, plan_ready, plan_failed.
        self.listener = None

    def _emit(self, kind: str, **data) -> None:
        if self.listener:
            self.listener(kind, data)

    def propose(self, world: World, history: History, n: int, round_no: int) -> list[tuple[AttackPlan, str]]:
        errors = (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError, json.JSONDecodeError)
        if not hasattr(self.backend, "propose_one"):
            plans: list[tuple[AttackPlan, str]] = []
            try:
                plans = self.backend.propose(world, history, n, round_no)
            except errors as exc:
                if self.strict:
                    raise
                log.warning("attacker backend %s failed (%s); using heuristic plans", self.backend.name, exc)
            if len(plans) < n:
                plans += [(p, "heuristic-fallback") for p, _ in
                          self.fallback.propose(world, history, n - len(plans), round_no)]
            for i, (p, src) in enumerate(plans[:n]):
                self._emit("plan_ready", round=round_no, index=i, of=n, plan=p.to_dict(), source=src)
            return plans[:n]

        # One LLM call per plan: a slow or broken answer only replaces that one plan.
        spare = self.fallback.propose(world, history, n, round_no)
        out: list[tuple[AttackPlan, str]] = []
        failures = 0
        for i in range(n):
            self._emit("plan_started", round=round_no, index=i, of=n,
                       model=getattr(self.backend, "model", ""))
            try:
                out.append((self.backend.propose_one(world, history, round_no, i, n, [p for p, _ in out]),
                            "ollama"))
                self._emit("plan_ready", round=round_no, index=i, of=n, plan=out[-1][0].to_dict(),
                           source="ollama")
                continue
            except errors as exc:
                if self.strict:
                    raise
                failures += 1
                log.warning("round %d plan %d/%d: %s failed (%s); using a heuristic plan",
                            round_no, i + 1, n, self.backend.name, exc)
                self._emit("plan_failed", round=round_no, index=i, of=n, error=str(exc)[:200])
            out.append((spare[i][0], "heuristic-fallback"))
            self._emit("plan_ready", round=round_no, index=i, of=n, plan=spare[i][0].to_dict(),
                       source="heuristic-fallback")
            if failures >= 2 and not any(src == "ollama" for _, src in out):
                log.warning("round %d: %s keeps failing, using heuristic plans for the rest of the round",
                            round_no, self.backend.name)
                for j, (p, _) in enumerate(spare[len(out):n], start=len(out)):
                    out.append((p, "heuristic-fallback"))
                    self._emit("plan_ready", round=round_no, index=j, of=n, plan=p.to_dict(),
                               source="heuristic-fallback")
                break
        return out[:n]

    def round(self, world: World, history: History, n: int, round_no: int) -> list[Scenario]:
        used: set[str] = set()
        out = []
        for i, (plan, source) in enumerate(self.propose(world, history, n, round_no)):
            info = {"backend": self.backend.name, "model": getattr(self.backend, "model", ""),
                    "source": source}
            out.append(compile_plan(world, plan, f"r{round_no:02d}-s{i + 1:02d}", round_no, used, info))
        return out


def make_attacker(backend: str = "ollama", model: str | None = None, seed: int = 7,
                  strict: bool = False, **ollama_opts) -> Attacker:
    """ollama_opts: timeout, plan_timeout, history_k, max_tokens, num_ctx (see OllamaBackend)."""
    if backend == "heuristic":
        return Attacker(HeuristicBackend(seed), HeuristicBackend(seed))
    if backend == "ollama":
        return Attacker(OllamaBackend(model=model or OLLAMA_MODEL, seed=seed, **ollama_opts),
                        HeuristicBackend(seed), strict)
    raise ValueError(f"unknown attacker backend {backend!r} (use ollama or heuristic)")
