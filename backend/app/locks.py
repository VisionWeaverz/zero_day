"""Account locks that survive a page reload and a server restart, plus the reason each side sees.

The manager gets the evidence behind the lock. The employee gets a plain reason with no
evidence, so a person under investigation does not learn which checks caught them.
Saved to a JSON file (ZEROLEAK_LOCKS_FILE). Empty path means memory only (used by tests).
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

_lock = threading.Lock()
_DEFAULT = Path(__file__).resolve().parent.parent / "runs" / "account_locks.json"


def _path() -> Path | None:
    p = os.getenv("ZEROLEAK_LOCKS_FILE", str(_DEFAULT))
    return Path(p) if p else None


def _db():
    from app import config

    return config.DATABASE_URL


def _ensure(conn) -> None:
    from sqlalchemy import text

    conn.execute(text("CREATE TABLE IF NOT EXISTS account_locks (user_id TEXT PRIMARY KEY, locked_at TIMESTAMPTZ NOT NULL, "
                      "severity TEXT, automatic BOOLEAN NOT NULL DEFAULT false, manager_reason TEXT, "
                      "employee_reason TEXT, payload JSONB NOT NULL)"))


def load() -> dict[str, dict]:
    if _db():  # Postgres when configured: locks are a real table there
        from sqlalchemy import text

        from app.store import database_engine

        with database_engine(_db()).begin() as conn:
            _ensure(conn)
            return {r.user_id: r.payload for r in conn.execute(text("SELECT user_id, payload FROM account_locks"))}
    p = _path()
    with _lock:
        try:
            return json.loads(p.read_text()) if p and p.exists() else {}
        except (OSError, ValueError):
            return {}


def save(containment: dict[str, dict]) -> None:
    if _db():
        from sqlalchemy import text

        from app.store import database_engine

        with database_engine(_db()).begin() as conn:
            _ensure(conn)
            conn.execute(text("DELETE FROM account_locks"))
            if containment:
                conn.execute(text(
                    "INSERT INTO account_locks VALUES (:u, :at, :sev, :auto, :mr, :er, CAST(:p AS JSONB))"),
                    [dict(u=u, at=c["at"], sev=c.get("severity"), auto=bool(c.get("auto")), mr=c.get("manager_reason"),
                          er=c.get("employee_reason"), p=json.dumps(c)) for u, c in containment.items()])
        return
    p = _path()
    if not p:
        return
    with _lock:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(containment, indent=1))
        tmp.replace(p)


def is_locked(user_id: str) -> bool:
    from app import pipeline  # late import: pipeline imports this module

    state = pipeline._state
    return user_id in (state.containment if state is not None else load())


# The same per-level wording the dashboard uses for alert levels.
SEVERITY_HELP = {
    "critical": "Act now: likely data theft.",
    "high": "Check today: strong signs of misuse.",
    "medium": "Review this week.",
    "low": "For information.",
}

_EMPLOYEE = {
    "critical": "Your account has been locked by your manager because it was used to open many customer files "
                "without an approved work reason and to send data outside the bank. Please contact your manager "
                "or the security team. Do not try to sign in from another device.",
    "high": "Your account has been locked by your manager while the security team reviews customer files "
            "opened without an approved work reason. Please contact your manager.",
    "medium": "Your account has been paused by your manager for a security check of recent customer file access. "
              "Please contact your manager if you need access urgently.",
    "low": "Your account has been paused by your manager for a routine security check. "
           "Please contact your manager if you need access urgently.",
}


def reasons(severity: str | None, kind: str | None, at_risk: dict) -> dict:
    """Manager and employee reasons for locking one account."""
    sev = severity or "low"
    facts = []
    if at_risk.get("records_at_risk"):
        facts.append(f"{int(at_risk['records_at_risk']):,} customer files opened with no work reason in 30 days")
    if at_risk.get("mb_sent_out"):
        facts.append(f"{float(at_risk['mb_sent_out']):g} MB sent outside the bank")
    if at_risk.get("canary_hits"):
        facts.append(f"{int(at_risk['canary_hits'])} trap file{'s' if int(at_risk['canary_hits']) != 1 else ''} opened")
    what = {"attack_chain": "Step-by-step theft", "low_and_slow": "Slow leak over weeks",
            "anomaly": "Unusual behaviour", "workgate_hold": "Files asked for without approved work"}.get(kind or "", "")
    manager = f"{sev.capitalize()} level. {SEVERITY_HELP[sev]}"
    if what:
        manager += f" {what}."
    if facts:
        text = "; ".join(facts)
        manager += " " + text[0].upper() + text[1:] + "."
    if not what and not facts:
        manager += " No open alert: lock only if you have another reason."
    return {"severity": sev, "manager_reason": manager, "employee_reason": _EMPLOYEE[sev]}


# What the work check said, in plain words for the manager and the employee.
_PLAIN = [
    ("outside trusted work scope", "asked for customer files that are not part of their approved work",
     "you asked for customer files that are not part of your approved work"),
    ("allowance exhausted", "asked for more customer files than their approved work allows",
     "you asked for more customer files than your approved work allows"),
]


def auto_lock(user_id: str, gate_reason: str) -> dict | None:
    """Lock an account the moment the work check holds a suspicious request. Returns the lock, or None."""
    from app import pipeline
    from app.response import contain

    s = pipeline.get()
    if user_id in s.containment or user_id not in set(s.data.employees.user_id):
        return None
    them, you = next(((m, y) for key, m, y in _PLAIN if key in gate_reason.lower()),
                     ("made a file request the work check could not approve",
                      "you made a file request the work check could not approve"))
    s.containment[user_id] = {
        **contain(user_id, "auto: work check"),
        "severity": "high",
        "auto": True,
        "manager_reason": f"This person {them}. Nothing was returned.",
        "employee_reason": f"Your account was locked automatically because {you}. No files were shown. "
                           "Your manager has been told. Please contact your manager if this was a mistake.",
    }
    save(s.containment)
    return s.containment[user_id]
