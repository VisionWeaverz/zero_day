"""The defender's tunable limits, with hard bounds and a per-round step cap.

Every number the learner (LLM or heuristic) may change lives here. Code, not the model, decides
what a valid value is:

* ``BOUNDS``: a value can never leave [lo, hi], however many rounds pass.
* ``MAX_STEP``: in one round a limit can tighten by at most 40% of its current value.
* Loosening only happens when the false-positive check rejects a change (see learner.py), so
  an attacker cannot talk the defender into being more lenient.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, fields
from typing import Any


@dataclass
class Policy:
    # Daily records opened, as a multiple of the account's own busiest normal day (p95).
    vol_day_mult: float = 3.0
    vol_floor: float = 60.0  # ...but never below this many records
    # Rolling 7-day records opened, as a multiple of the account's own busiest normal week.
    vol_7d_mult: float = 2.0
    # Records opened with no loan, ticket or branch link.
    unlinked_day: float = 20.0  # in one day
    unlinked_30d: float = 150.0  # in 30 days: the data-at-risk meter
    # Reads stamped with a ticket id that does not exist in the ticket system, in one day.
    fake_ticket_day: float = 5.0
    # MB attached to mail sent outside the bank, in one day.
    ext_mb_day: float = 2.0
    # MB downloaded in one day, as a multiple of the account's own p95 day, and a floor in MB.
    dl_day_mult: float = 4.0
    dl_floor_mb: float = 20.0
    # MB that left (downloads + outside attachments) in 30 days, vs the account's normal 30 days.
    out_30d_mult: float = 1.6
    # Risk needed to raise an alert, and to send a borderline case to the AI investigator.
    alert_points: float = 60.0
    watch_points: float = 35.0

    def to_dict(self) -> dict[str, float]:
        return asdict(self)

    def copy(self, **kw: float) -> "Policy":
        return Policy(**{**self.to_dict(), **kw})


DEFAULT = Policy()

# Hard limits. lo is the strictest a value may ever get, hi the loosest.
BOUNDS: dict[str, tuple[float, float]] = {
    "vol_day_mult": (1.5, 5.0),
    "vol_floor": (20.0, 200.0),
    "vol_7d_mult": (1.2, 4.0),
    "unlinked_day": (5.0, 60.0),
    "unlinked_30d": (25.0, 400.0),
    "fake_ticket_day": (1.0, 20.0),
    "ext_mb_day": (0.5, 20.0),
    "dl_day_mult": (1.5, 8.0),
    "dl_floor_mb": (5.0, 100.0),
    "out_30d_mult": (1.1, 3.0),
    "alert_points": (50.0, 80.0),
    "watch_points": (25.0, 45.0),
}
MAX_STEP = 0.4  # a limit may tighten by at most 40% of its current value per round

DESCRIPTIONS: dict[str, str] = {
    "vol_day_mult": "records/day limit = this x the account's own busiest normal day",
    "vol_floor": "records/day limit is never below this",
    "vol_7d_mult": "7-day records limit = this x the account's own busiest normal week",
    "unlinked_day": "records/day with no loan, ticket or branch link",
    "unlinked_30d": "30-day unexplained records (data-at-risk meter)",
    "fake_ticket_day": "reads/day citing a ticket that does not exist",
    "ext_mb_day": "MB/day attached to outside mail",
    "dl_day_mult": "MB/day downloaded = this x the account's own p95 day",
    "dl_floor_mb": "download limit is never below this many MB/day",
    "out_30d_mult": "30-day MB out (downloads + outside mail) = this x the account's normal month",
    "alert_points": "risk points that raise an alert",
    "watch_points": "risk points that send the case to the AI investigator",
}


def clamp(name: str, value: float, current: float) -> tuple[float, str | None]:
    """Bound a proposed value. Returns (value, note) where note explains any clipping."""
    lo, hi = BOUNDS[name]
    note = None
    v = float(value)
    floor = current * (1 - MAX_STEP)
    if v < floor:
        v, note = floor, f"step capped at -{int(MAX_STEP * 100)}%"
    if v < lo:
        v, note = lo, "hit the hard floor"
    if v > hi:
        v, note = hi, "hit the hard ceiling"
    if v > current:  # the learner may only tighten; loosening is the FP check's job
        return current, "learner may only tighten"
    return round(v, 2), note


def validate_changes(policy: Policy, raw: Any) -> tuple[dict[str, float], list[dict[str, Any]]]:
    """Turn whatever the learner proposed into safe changes. Unknown keys and junk are dropped."""
    names = {f.name for f in fields(Policy)}
    accepted: dict[str, float] = {}
    log: list[dict[str, Any]] = []
    items = raw if isinstance(raw, list) else []
    for it in items[:12]:
        if not isinstance(it, dict):
            continue
        name = str(it.get("param", ""))
        if name not in names:
            log.append({"param": name[:30], "status": "rejected", "reason": "unknown setting"})
            continue
        try:
            value = float(it.get("value"))
        except (TypeError, ValueError):
            log.append({"param": name, "status": "rejected", "reason": "not a number"})
            continue
        cur = getattr(policy, name)
        v, note = clamp(name, value, cur)
        if v == cur:
            log.append({"param": name, "status": "rejected", "reason": note or "no change"})
            continue
        accepted[name] = v
        log.append({"param": name, "status": "proposed", "old": cur, "new": v, "asked": round(value, 2),
                    "note": note, "why": _clean(it.get("why", ""))})
    # Keep watch below alert.
    w = accepted.get("watch_points", policy.watch_points)
    a = accepted.get("alert_points", policy.alert_points)
    if w >= a - 10:
        accepted.pop("watch_points", None)
    return accepted, log


def _clean(v: Any, n: int = 90) -> str:
    return "".join(c for c in str(v) if c.isprintable())[:n]
