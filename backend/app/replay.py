"""Live attack replay for the demo, streamed as NDJSON (one JSON object per line).

Phases match the deck's demo plan: normal day -> attack starts -> risk climbs -> contained.
The score here is the live rule + attack-chain score, recomputed after every step.
"""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from datetime import timedelta

import pandas as pd

from app import locks
from app import config, pipeline
from app.detect import rule_hits
from app.features import FEATURES
from app.response import contain
from app.risk import STAGES, daily_score

AUTO_CONTAIN_AT = 90

STEP_TITLES = {
    "logon": "Mailbox login",
    "mail_rule": "Mailbox rule created",
    "record_access": "Customer records opened",
    "archive_create": "Archive created",
    "email_send": "Email sent",
}


def _steps(tagged: pd.DataFrame, user_id: str, day) -> list[pd.DataFrame]:
    """Group the night's events into readable steps (consecutive events of one type)."""
    ev = tagged[(tagged.user_id == user_id) & (tagged.day == day)]
    ev = ev[pd.to_datetime(ev.ts).dt.hour < 6].sort_values("ts")
    groups, current, last_key = [], [], None
    for _, r in ev.iterrows():
        key = (r.event_type, bool(r.canary))
        if current and key != last_key:
            groups.append(pd.DataFrame(current))
            current = []
        current.append(r)
        last_key = key
    if current:
        groups.append(pd.DataFrame(current))
    return groups


def _describe(g: pd.DataFrame) -> tuple[str, str]:
    r = g.iloc[0]
    if r.event_type == "record_access":
        if g.canary.any():
            return "Canary customer record opened", f"{r.customer_id}: no one should ever open this record"
        unlinked = int((~g.linked.astype(bool)).sum())
        return f"{len(g):,} customer records opened", f"{unlinked:,} have no loan, ticket or branch link"
    if r.event_type == "logon":
        return "Mailbox login from new device and city", f"{r.device} in {r.city}"
    if r.event_type == "mail_rule":
        return "Rule forwards mail outside", f"to {r.recipient}"
    if r.event_type == "archive_create":
        return "Data zipped", f"{r.attachment}, {r.bytes / 1e6:,.0f} MB"
    if r.event_type == "email_send":
        return "Attachment emailed outside", f"{r.attachment} to {r.recipient}"
    return STEP_TITLES.get(r.event_type, r.event_type), str(r.detail or "")


def stream(user_id: str | None = None, step_seconds: float | None = None) -> Iterator[str]:
    state = pipeline.get()
    pause = config.REPLAY_STEP_SECONDS if step_seconds is None else step_seconds
    user_id = user_id or state.data.scenarios.get("bob_mailbox_takeover")
    if not user_id:
        yield json.dumps({"type": "error", "message": "no replay scenario in this dataset"}) + "\n"
        return
    day = state.data.end
    emp = state.data.employees.set_index("user_id").loc[user_id]

    def line(obj: dict) -> str:
        return json.dumps(obj, default=str) + "\n"

    yield line({"type": "start", "user_id": user_id, "pseudonym": emp.pseudonym, "role": emp.role,
                "branch": emp.branch, "day": day.isoformat()})

    # 1. Normal day: a few routine events from the day before. Risk stays low.
    prev = state.tagged[(state.tagged.user_id == user_id) & (state.tagged.day == day - timedelta(days=1))]
    for _, r in prev.head(4).iterrows():
        yield line({"type": "step", "phase": "normal", "ts": r.ts, "title": STEP_TITLES.get(r.event_type, r.event_type),
                    "detail": "routine work, linked to the employee's own customers", "score": 2.0,
                    "stages": [], "signals": []})
        time.sleep(pause / 2)

    # 2-3. Attack starts, risk climbs as signals pile up on the same account.
    counts = dict.fromkeys(FEATURES, 0.0)
    score = 0.0
    for g in _steps(state.tagged, user_id, day):
        _accumulate(counts, g)
        hits = rule_hits(pd.Series(counts))
        score = daily_score(0, hits)
        title, detail = _describe(g)
        yield line({"type": "step", "phase": "attack", "ts": g.iloc[-1].ts, "title": title, "detail": detail,
                    "score": score, "stages": sorted({h["stage"] for h in hits}, key=STAGES.index),
                    "signals": [h["evidence"] for h in hits]})
        time.sleep(pause)
        if score >= AUTO_CONTAIN_AT:
            break

    # 4. Contained.
    if score >= AUTO_CONTAIN_AT:
        result = contain(user_id, reason=f"auto: replay score {score}")
        state.containment[user_id] = result
        locks.save(state.containment)
        for a in result["actions"]:
            yield line({"type": "action", "phase": "contained", **a})
            time.sleep(pause / 3)
    yield line({"type": "done", "final_score": score, "contained": score >= AUTO_CONTAIN_AT})


def _accumulate(c: dict, g: pd.DataFrame) -> None:
    for _, r in g.iterrows():
        t = r.event_type
        if t == "logon":
            c["logins"] += 1
            c["offhours_logins"] += int(r.off_hours)
            c["new_device_logins"] += int(r.new_device)
            c["new_city_logins"] += int(r.new_city)
        elif t == "mail_rule" and r.external:
            c["forward_rules"] += 1
        elif t == "record_access":
            c["records"] += 1
            c["canary_hits"] += int(r.canary)
            c["unlinked_records"] += int(not r.linked and not r.canary)
        elif t == "archive_create":
            c["archives"] += 1
        elif t == "email_send" and r.external:
            c["ext_emails"] += 1
            if r.attachment:
                c["ext_attach_mb"] += r.bytes / 1e6
