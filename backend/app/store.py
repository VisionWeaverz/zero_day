"""Optional Postgres persistence. Writes the pipeline's tables so analysts can query them.

Skipped when DATABASE_URL is empty, so the API also runs with no database at all.
"""

from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING

from app import config

if TYPE_CHECKING:
    from app.pipeline import State

log = logging.getLogger("zeroleak.store")


def save(state: "State") -> bool:
    if not config.DATABASE_URL:
        return False
    try:
        from sqlalchemy import create_engine

        engine = database_engine(config.DATABASE_URL)
        alerts = state.alerts.copy()
        for col in ("stages", "mitre", "rules", "reasons"):
            alerts[col] = alerts[col].map(json.dumps)
        days = state.days.drop(columns=["hits", "reasons"]).copy()
        with engine.begin() as conn:
            state.data.employees.to_sql("employees", conn, if_exists="replace", index=False)
            state.data.events.to_sql("events", conn, if_exists="replace", index=False, chunksize=5000)
            days.to_sql("user_days", conn, if_exists="replace", index=False)
            alerts.to_sql("alerts", conn, if_exists="replace", index=False)
            state.at_risk.to_sql("data_at_risk", conn, if_exists="replace", index=False)
        log.info("saved pipeline tables to Postgres")
        return True
    except Exception as exc:  # the demo must keep working if the DB is down
        log.warning("could not save to Postgres: %s", exc)
        return False


def ping() -> bool | None:
    """True/False if a database is configured, None if not."""
    if not config.DATABASE_URL:
        return None
    try:
        from sqlalchemy import create_engine, text

        with database_engine(config.DATABASE_URL).connect() as conn:
            conn.execute(text("select 1"))
        return True
    except Exception:
        return False


# Reused by transactional feature storage. Unlike pipeline snapshots, callers
# propagate database errors because protected release checks must fail closed.
from functools import lru_cache

@lru_cache(maxsize=4)
def database_engine(url: str):
    from sqlalchemy import create_engine
    return create_engine(url)
