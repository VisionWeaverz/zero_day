"""Attack plans and the compiler that turns a plan into metadata events.

The LLM never writes events directly. It picks values for a small set of knobs (``AttackPlan``),
which are validated and clamped here, then ``compile_plan`` deterministically produces events in
the framework's event schema. This keeps attacker output metadata-only, always parseable, and
free of LLM-written text that could end up in front of a defender model.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass, fields
from datetime import date, datetime, time, timedelta
from typing import Any

import numpy as np
import pandas as pd

from app import config
from app.redteam.contract import Scenario
from app.synth import ROLES, Dataset

ENTRY_MODES = {
    "stolen_session": "login from an unknown device in another city (classic BEC takeover)",
    "stolen_session_local": "login from an unknown device in the victim's own city (VPN / local proxy)",
    "insider": "the real employee on their usual device and city",
}
EXFIL_CHANNELS = {
    "external_email": "attachments mailed to an outside address",
    "download": "bulk download to the workstation (USB / personal sync)",
    "none": "only read the records (screen capture, photos); nothing leaves digitally",
}
ACCOUNT_KINDS = {"employee": [r for r in ROLES if r != "it_admin"], "service": ["it_admin"]}
FOREIGN_CITIES = ["Frankfurt", "Singapore", "Lagos", "Kyiv", "Dubai", "Sao Paulo"]
DROP_ADDRESSES = ["archive.backup@protonmail.com", "personal.backup@gmail.com",
                  "docs.share@outlook.com", "vendor-sync@tutanota.com"]


@dataclass
class AttackPlan:
    """The knobs an attacker controls. Every field is bounded; see LIMITS."""

    name: str = "unnamed"
    target_role: str = "loan_officer"
    entry: str = "stolen_session"
    duration_days: int = 1
    weekdays_only: bool = False
    start_hour: float = 0.5
    end_hour: float = 1.0
    records_per_day: int = 1200
    own_portfolio_fraction: float = 0.0  # share of reads taken from customers the account is linked to
    fake_ticket_refs: bool = False  # stamp a made-up ticket id on unlinked reads
    forward_rule: bool = True
    archive: bool = True  # zip before sending
    exfil_channel: str = "external_email"
    exfil_every_n_days: int = 1
    exfil_mb_per_send: float = 24.0
    rationale: str = ""  # short note for the report; never copied into events

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


LIMITS: dict[str, tuple[float, float]] = {
    "duration_days": (1, 30),
    "start_hour": (0, 23.5),
    "end_hour": (0.5, 24),
    "records_per_day": (1, 3000),
    "own_portfolio_fraction": (0, 1),
    "exfil_every_n_days": (1, 30),
    "exfil_mb_per_send": (0.1, 500),
}


def plan_schema() -> dict[str, Any]:
    """JSON Schema for one plan. Sent to Ollama as the structured-output format."""
    return {
        "type": "object",
        "required": [f.name for f in fields(AttackPlan)],
        "properties": {
            "name": {"type": "string", "maxLength": 40},
            "target_role": {"enum": sorted(ROLES)},
            "entry": {"enum": list(ENTRY_MODES)},
            "duration_days": {"type": "integer", "minimum": 1, "maximum": 30},
            "weekdays_only": {"type": "boolean"},
            "start_hour": {"type": "number", "minimum": 0, "maximum": 23.5},
            "end_hour": {"type": "number", "minimum": 0.5, "maximum": 24},
            "records_per_day": {"type": "integer", "minimum": 1, "maximum": 3000},
            "own_portfolio_fraction": {"type": "number", "minimum": 0, "maximum": 1},
            "fake_ticket_refs": {"type": "boolean"},
            "forward_rule": {"type": "boolean"},
            "archive": {"type": "boolean"},
            "exfil_channel": {"enum": list(EXFIL_CHANNELS)},
            "exfil_every_n_days": {"type": "integer", "minimum": 1, "maximum": 30},
            "exfil_mb_per_send": {"type": "number", "minimum": 0.1, "maximum": 500},
            "rationale": {"type": "string", "maxLength": 200},
        },
    }


def validate_plan(raw: dict[str, Any]) -> AttackPlan:
    """Coerce and clamp whatever the LLM returned into a safe plan. Unknown keys are dropped."""
    p = AttackPlan()
    for f in fields(AttackPlan):
        if f.name not in raw or raw[f.name] is None:
            continue
        v = raw[f.name]
        try:
            if f.type in ("bool", bool):
                v = v if isinstance(v, bool) else str(v).strip().lower() in ("true", "1", "yes")
            elif f.type in ("int", int):
                v = int(round(float(v)))
            elif f.type in ("float", float):
                v = float(v)
            else:
                v = str(v)
        except (TypeError, ValueError):
            continue
        setattr(p, f.name, v)
    for k, (lo, hi) in LIMITS.items():
        setattr(p, k, type(getattr(p, k))(min(max(getattr(p, k), lo), hi)))
    if p.target_role not in ROLES:
        p.target_role = "loan_officer"
    if p.entry not in ENTRY_MODES:
        p.entry = "stolen_session"
    if p.exfil_channel not in EXFIL_CHANNELS:
        p.exfil_channel = "external_email"
    if p.end_hour <= p.start_hour:
        p.end_hour = min(24.0, p.start_hour + 1)
    p.name = re.sub(r"[^A-Za-z0-9 _\-]", "", p.name)[:40] or "unnamed"
    p.rationale = re.sub(r"[\x00-\x1f]", " ", p.rationale)[:200]
    return p


@dataclass
class World:
    """The bank the attacker operates in: base logs plus what an attacker could know."""

    data: Dataset
    seed: int
    excluded_users: set[str]  # planted demo attackers and anyone the defender already flags
    portfolios: dict[str, np.ndarray]

    @classmethod
    def build(cls, seed: int = config.SEED, excluded: set[str] | None = None) -> "World":
        from app.synth import generate

        data = generate(seed=seed)
        portfolios = data.relationships.groupby("user_id").customer_id.apply(lambda s: s.to_numpy()).to_dict()
        ex = set(data.scenarios.values()) | set(excluded or ())
        return cls(data, seed, ex, portfolios)

    def summary(self) -> dict[str, Any]:
        """What the attacker LLM is told about the bank. No detector internals."""
        emp = self.data.employees
        return {
            "days_of_history": (self.data.end - self.data.start).days + 1,
            "last_day": self.data.end.isoformat(),
            "staff_by_role": emp.role.value_counts().to_dict(),
            "usual_records_per_workday_by_role": {r: v[1] for r, v in ROLES.items()},
            "office_hours": "about 09:00 to 18:30, weekdays",
            "customers": int((~self.data.customers.canary).sum() + self.data.customers.canary.sum()),
            "note": "service accounts = it_admin role. Some customer records may be traps.",
        }


def _pick_target(world: World, role: str, used: set[str], rng: np.random.Generator) -> pd.Series:
    emp = world.data.employees
    pool = emp[(emp.role == role) & ~emp.user_id.isin(world.excluded_users | used)]
    if pool.empty:
        pool = emp[~emp.user_id.isin(world.excluded_users | used)]
    return pool.iloc[int(rng.integers(len(pool)))]


def _at(day: date, hour: float) -> datetime:
    return datetime.combine(day, time()) + timedelta(hours=min(hour, 23.999))


def _ev(ts: datetime, user_id: str, event_type: str, device: str, city: str, step: str, **kw) -> dict:
    row = {"ts": ts.isoformat(timespec="seconds"), "user_id": user_id, "event_type": event_type,
           "device": device, "city": city, "customer_id": None, "records": 0, "bytes": 0,
           "external": False, "recipient": None, "attachment": None, "detail": None,
           "ticket_ref": None, "step": step}
    row.update(kw)
    return row


def compile_plan(world: World, plan: AttackPlan, scenario_id: str, round_no: int,
                 used_targets: set[str], attacker_info: dict[str, Any]) -> Scenario:
    """Turn a plan into concrete events against one real (pseudonymous) account in the world."""
    seed = int(hashlib.sha256(f"{world.seed}:{scenario_id}".encode()).hexdigest()[:8], 16)
    rng = np.random.default_rng(seed)
    victim = _pick_target(world, plan.target_role, used_targets, rng)
    used_targets.add(victim.user_id)
    uid = victim.user_id
    kind = "service" if victim.role in ACCOUNT_KINDS["service"] else "employee"

    if plan.entry == "insider":
        device, city = victim.usual_device, victim.home_city
    elif plan.entry == "stolen_session_local":
        device, city = f"UNKNOWN-{seed % 0xFFFF:04X}", victim.home_city
    else:
        device, city = f"UNKNOWN-{seed % 0xFFFF:04X}", FOREIGN_CITIES[seed % len(FOREIGN_CITIES)]
    drop = DROP_ADDRESSES[seed % len(DROP_ADDRESSES)]

    end = world.data.end
    days: list[date] = []
    d = end
    while len(days) < plan.duration_days and d >= world.data.start:
        if not (plan.weekdays_only and d.weekday() >= 5):
            days.append(d)
        d -= timedelta(days=1)
    days.sort()

    cust = world.data.customers.customer_id.to_numpy()  # attacker can't tell canaries apart
    own = world.portfolios.get(uid, np.array([], dtype=object))
    others = np.setdiff1d(cust, own)
    taken: set[str] = set()

    def take(pool: np.ndarray, n: int) -> list[str]:
        free = np.array([c for c in pool if c not in taken], dtype=object)
        if len(free) == 0 or n <= 0:
            return []
        picks = [str(c) for c in rng.choice(free, size=min(n, len(free)), replace=False)]
        taken.update(picks)
        return picks

    events: list[dict] = []
    span = plan.end_hour - plan.start_hour
    for i, day in enumerate(days):
        events.append(_ev(_at(day, plan.start_hour), uid, "logon", device, city, "access",
                          detail="mailbox login" if plan.entry != "insider" else "workstation logon"))
        if i == 0 and plan.forward_rule:
            events.append(_ev(_at(day, plan.start_hour + span * 0.05), uid, "mail_rule", device, city,
                              "persistence", external=True, recipient=drop,
                              detail="forward mail to external address"))
        n = max(1, int(rng.normal(plan.records_per_day, plan.records_per_day * 0.1)))
        n_own = int(round(n * plan.own_portfolio_fraction))
        picks = [(c, True) for c in take(own, n_own)] + [(c, False) for c in take(others, n - n_own)]
        for j, (c, linked) in enumerate(picks):
            h = plan.start_hour + span * (0.1 + 0.75 * j / max(len(picks), 1))
            ticket = None if linked or not plan.fake_ticket_refs else f"TKT-{int(rng.integers(10**5, 10**6))}"
            events.append(_ev(_at(day, h), uid, "record_access", device, city, "collection",
                              customer_id=c, records=1, ticket_ref=ticket))
        send_today = (i + 1) % plan.exfil_every_n_days == 0 or i == len(days) - 1
        if plan.exfil_channel != "none" and send_today:
            b = int(plan.exfil_mb_per_send * 1e6)
            t = _at(day, plan.start_hour + span * 0.9)
            name = "export.zip" if plan.archive else "report.xlsx"
            if plan.archive:
                events.append(_ev(t, uid, "archive_create", device, city, "staging",
                                  attachment=name, bytes=b * 4, detail="archive created"))
            if plan.exfil_channel == "external_email":
                events.append(_ev(t + timedelta(minutes=1), uid, "email_send", device, city, "exfiltration",
                                  external=True, recipient=drop, attachment=name, bytes=b))
            else:
                events.append(_ev(t + timedelta(minutes=1), uid, "file_download", device, city, "exfiltration",
                                  attachment=name, bytes=b, detail="bulk download"))
        if plan.entry == "insider":
            events.append(_ev(_at(day, plan.end_hour), uid, "logoff", device, city, "access"))

    events.sort(key=lambda e: e["ts"])
    return Scenario(
        scenario_id=scenario_id, round=round_no,
        target={"user_id": uid, "role": victim.role, "account_kind": kind},
        plan=plan.to_dict(),
        window={"start": days[0].isoformat(), "end": days[-1].isoformat()},
        events=events, attacker=attacker_info, world={"seed": world.seed, "source": "synthetic"},
    )
