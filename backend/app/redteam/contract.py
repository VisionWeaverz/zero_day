"""Data contract between the attacker (red team) and any defender.

Two documents cross the boundary, both plain JSON so the defender can live in another process,
another repo or another language:

  Scenario  attacker -> defender   one synthetic attack: target account, the plan, and the
                                   attack's events in the framework's event-log schema
  Feedback  defender -> attacker   did the defender catch it, when, and which rules / reasons fired

Everything is METADATA ONLY: counts, timestamps, pseudonymous ids, fixed labels. No customer
names, document contents, email bodies or LLM-written free text ever appear in events.

The grader (``grade``) turns a defender's verdict into the headline metric,
"records stolen before detection", the same way for every defender.
See docs/redteam-contract.md for the human-readable version.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any

CONTRACT_VERSION = "1.0"

# Same columns as app.synth.EVENT_COLUMNS, plus two attacker-only columns the defender may use
# (ticket_ref) or must ignore (step, it is the attacker's own label for the event).
EVENT_FIELDS = ["ts", "user_id", "event_type", "device", "city", "customer_id", "records",
                "bytes", "external", "recipient", "attachment", "detail", "ticket_ref", "step"]
EVENT_TYPES = ["logon", "logoff", "record_access", "email_send", "mail_rule", "archive_create",
               "file_download"]


@dataclass
class Scenario:
    scenario_id: str
    round: int
    target: dict[str, Any]  # user_id, role, account_kind
    plan: dict[str, Any]  # the validated AttackPlan that produced the events
    window: dict[str, str]  # {"start": ISO date, "end": ISO date}
    events: list[dict[str, Any]]
    attacker: dict[str, Any] = field(default_factory=dict)  # backend, model, plan source
    world: dict[str, Any] = field(default_factory=dict)  # seed etc. so a defender can rebuild the base data
    contract_version: str = CONTRACT_VERSION

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Scenario":
        _check_version(d)
        return cls(**{k: d[k] for k in cls.__dataclass_fields__ if k in d})


@dataclass
class Feedback:
    scenario_id: str
    detected: bool
    # When the defender would have acted. ISO timestamp. A day-batch defender uses the end of the
    # alert day; a streaming defender uses the exact event time. Null when not detected.
    detected_at: str | None = None
    detection_kind: str | None = None  # e.g. attack_chain, anomaly, low_and_slow, canary
    score: float | None = None  # defender's max risk score for the account in the window
    rules_fired: list[str] = field(default_factory=list)  # every rule that fired in the window
    stages: list[str] = field(default_factory=list)  # kill-chain stages seen
    top_reasons: list[str] = field(default_factory=list)  # feature names behind the score
    defender: str = ""
    round: int = 0
    # Filled by grade(), never by the defender.
    records_opened_total: int = 0
    records_before_detection: int = 0
    mb_out_total: float = 0.0
    mb_out_before_detection: float = 0.0
    hours_to_detect: float | None = None
    contract_version: str = CONTRACT_VERSION

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Feedback":
        _check_version(d)
        return cls(**{k: d[k] for k in cls.__dataclass_fields__ if k in d})


def _check_version(d: dict[str, Any]) -> None:
    v = str(d.get("contract_version", CONTRACT_VERSION))
    if v.split(".")[0] != CONTRACT_VERSION.split(".")[0]:
        raise ValueError(f"contract version {v} is not compatible with {CONTRACT_VERSION}")


def _out_mb(e: dict[str, Any]) -> float:
    """Data that left the bank: outside mail attachments and bulk downloads."""
    if e["event_type"] == "email_send" and e.get("external") and e.get("attachment"):
        return (e.get("bytes") or 0) / 1e6
    if e["event_type"] == "file_download":
        return (e.get("bytes") or 0) / 1e6
    return 0.0


def grade(scenario: Scenario, fb: Feedback) -> Feedback:
    """Fill the outcome metrics on a defender's verdict. Same maths for every defender.

    "Before detection" means strictly earlier than detected_at. Undetected means everything
    the attacker opened counts as stolen.
    """
    cut = datetime.fromisoformat(fb.detected_at) if (fb.detected and fb.detected_at) else None
    first = min((datetime.fromisoformat(e["ts"]) for e in scenario.events), default=None)
    opened = before = 0
    mb = mb_before = 0.0
    for e in scenario.events:
        ts = datetime.fromisoformat(e["ts"])
        early = cut is None or ts < cut
        if e["event_type"] == "record_access":
            n = int(e.get("records") or 1)
            opened += n
            before += n if early else 0
        m = _out_mb(e)
        mb += m
        mb_before += m if early else 0
    fb.records_opened_total = opened
    fb.records_before_detection = before
    fb.mb_out_total = round(mb, 2)
    fb.mb_out_before_detection = round(mb_before, 2)
    fb.hours_to_detect = round((cut - first).total_seconds() / 3600, 1) if (cut and first) else None
    fb.round = fb.round or scenario.round
    return fb


def _mb(e: dict[str, Any]) -> float:
    return round((e.get("bytes") or 0) / 1e6, 1)


def _step_label(e: dict[str, Any]) -> str:
    t = e["event_type"]
    if t == "logon":
        unknown = str(e.get("device", "")).startswith("UNKNOWN")
        return (f"Logged in from an unknown device in {e.get('city')}" if unknown
                else f"Logged on at the usual workstation in {e.get('city')}")
    if t == "logoff":
        return "Logged off"
    if t == "mail_rule":
        return f"Set a mailbox rule forwarding mail to {e.get('recipient')}"
    if t == "archive_create":
        return f"Zipped data into {e.get('attachment')} ({_mb(e)} MB)"
    if t == "email_send":
        return f"Emailed {e.get('attachment')} ({_mb(e)} MB) to {e.get('recipient')}"
    if t == "file_download":
        return f"Downloaded {e.get('attachment')} ({_mb(e)} MB) to the workstation"
    return t.replace("_", " ")


def timeline(scenario: Scenario, fb: Feedback | None = None, max_steps: int = 400) -> dict[str, Any]:
    """Compact, human-readable steps of one attack, for the attacker console.

    Runs of record reads are folded into one step per day ("Opened 412 customer records"), and
    split in two where the defender acted, so the console can show exactly where the attack was
    stopped. Only counts and the compiler's fixed labels: no customer ids, no event payloads.
    """
    cut = datetime.fromisoformat(fb.detected_at) if (fb and fb.detected and fb.detected_at) else None
    steps: list[dict[str, Any]] = []
    days: list[str] = []

    def after(ts: str) -> bool:
        return cut is not None and datetime.fromisoformat(ts) >= cut

    def flush(reads: list[dict[str, Any]]) -> None:
        if not reads:
            return
        groups: dict[bool, list[dict[str, Any]]] = {}
        for e in reads:
            groups.setdefault(after(e["ts"]), []).append(e)
        for late in (False, True):
            g = groups.get(late)
            if not g:
                continue
            n = sum(int(e.get("records") or 1) for e in g)
            fake = sum(1 for e in g if e.get("ticket_ref"))
            label = f"Opened {n:,} customer record{'s' if n != 1 else ''}"
            if fake:
                label += f" ({fake:,} citing made-up ticket numbers)"
            steps.append({"ts": g[0]["ts"], "end": g[-1]["ts"], "kind": "record_access", "stage": "collection",
                          "label": label, "records": n, "mb": 0.0, "after_detection": late})

    reads: list[dict[str, Any]] = []
    for e in sorted(scenario.events, key=lambda e: e["ts"]):
        day = e["ts"][:10]
        if not days or days[-1] != day:
            flush(reads)
            reads = []
            days.append(day)
        if e["event_type"] == "record_access":
            reads.append(e)
            continue
        flush(reads)
        reads = []
        steps.append({"ts": e["ts"], "end": e["ts"], "kind": e["event_type"], "stage": e.get("step") or "",
                      "label": _step_label(e), "records": 0, "mb": _out_mb(e),
                      "after_detection": after(e["ts"])})
    flush(reads)
    for s in steps:
        s["day"] = days.index(s["ts"][:10]) + 1
    caught_step = next((i for i, s in enumerate(steps) if s["after_detection"]), None)
    truncated = len(steps) > max_steps
    return {"days": len(days), "steps": steps[:max_steps], "truncated": truncated,
            "detected_at": cut.isoformat(timespec="seconds") if cut else None,
            "caught_before_step": caught_step}


# --- JSON Schemas (written to docs/redteam/*.schema.json by `python -m app.redteam schema`) ---

EVENT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["ts", "user_id", "event_type", "device", "city", "records", "bytes", "external"],
    "properties": {
        "ts": {"type": "string", "description": "ISO 8601 local time, e.g. 2026-12-10T00:41:12"},
        "user_id": {"type": "string", "description": "account id (pseudonymised upstream)"},
        "event_type": {"enum": EVENT_TYPES},
        "device": {"type": "string"},
        "city": {"type": "string"},
        "customer_id": {"type": ["string", "null"], "description": "set on record_access only"},
        "records": {"type": "integer", "minimum": 0},
        "bytes": {"type": "integer", "minimum": 0},
        "external": {"type": "boolean", "description": "destination is outside the bank"},
        "recipient": {"type": ["string", "null"], "description": "address or domain, never a body"},
        "attachment": {"type": ["string", "null"], "description": "generic name chosen by the compiler"},
        "detail": {"type": ["string", "null"], "description": "fixed label from the compiler"},
        "ticket_ref": {"type": ["string", "null"],
                       "description": "ticket the access claims to be for; may be fake. Verify it."},
        "step": {"type": ["string", "null"], "description": "attacker's own label. Defenders must ignore it."},
    },
}

SCENARIO_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "ZeroLeak red-team scenario",
    "type": "object",
    "required": ["contract_version", "scenario_id", "round", "target", "plan", "window", "events"],
    "properties": {
        "contract_version": {"type": "string"},
        "scenario_id": {"type": "string"},
        "round": {"type": "integer", "minimum": 1},
        "target": {"type": "object", "required": ["user_id", "role", "account_kind"]},
        "plan": {"type": "object", "description": "see AttackPlan in app/redteam/plan.py"},
        "window": {"type": "object", "required": ["start", "end"]},
        "events": {"type": "array", "items": EVENT_SCHEMA},
        "attacker": {"type": "object"},
        "world": {"type": "object"},
    },
}

FEEDBACK_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "ZeroLeak defender feedback",
    "type": "object",
    "required": ["scenario_id", "detected"],
    "properties": {
        "contract_version": {"type": "string"},
        "scenario_id": {"type": "string"},
        "detected": {"type": "boolean"},
        "detected_at": {"type": ["string", "null"], "description": "ISO timestamp the defender acted"},
        "detection_kind": {"type": ["string", "null"]},
        "score": {"type": ["number", "null"]},
        "rules_fired": {"type": "array", "items": {"type": "string"}},
        "stages": {"type": "array", "items": {"type": "string"}},
        "top_reasons": {"type": "array", "items": {"type": "string"}},
        "defender": {"type": "string"},
        "round": {"type": "integer"},
        "records_opened_total": {"type": "integer", "description": "filled by the grader"},
        "records_before_detection": {"type": "integer", "description": "filled by the grader"},
        "mb_out_total": {"type": "number", "description": "filled by the grader"},
        "mb_out_before_detection": {"type": "number", "description": "filled by the grader"},
        "hours_to_detect": {"type": ["number", "null"], "description": "filled by the grader"},
    },
}
