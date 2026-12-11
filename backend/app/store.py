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
        from sqlalchemy import text

        customers = state.data.customers.assign(name=state.data.customers.customer_id.map(customer_name))
        emp = state.data.employees.drop(columns=["pseudonym"])
        with engine.begin() as conn:
            for view in ("employee_logs", "employee_customer_list"):
                conn.execute(text(f"DROP VIEW IF EXISTS {view}"))
            emp.to_sql("employees", conn, if_exists="replace", index=False)
            customers.to_sql("customers", conn, if_exists="replace", index=False)
            state.data.relationships.to_sql("employee_customers", conn, if_exists="replace", index=False)
            state.data.events.to_sql("events", conn, if_exists="replace", index=False, chunksize=5000)
            days.to_sql("user_days", conn, if_exists="replace", index=False)
            alerts.to_sql("alerts", conn, if_exists="replace", index=False)
            state.at_risk.to_sql("data_at_risk", conn, if_exists="replace", index=False)
            # Easy-to-read views for a database viewer: who did what, and whose customers are whose.
            conn.execute(text(
                "CREATE VIEW employee_logs AS SELECT e.name AS employee, e.role, e.branch, v.ts, v.event_type, "
                "v.customer_id, c.name AS customer, v.records, v.bytes, v.external, v.recipient, v.attachment, "
                "v.device, v.city, v.user_id FROM events v JOIN employees e USING (user_id) "
                "LEFT JOIN customers c USING (customer_id) ORDER BY v.ts"))
            conn.execute(text(
                "CREATE VIEW employee_customer_list AS SELECT DISTINCT e.name AS employee, e.role, e.branch, "
                "ec.reason AS relationship, ec.customer_id, c.name AS customer, c.canary AS trap_record, ec.user_id "
                "FROM employee_customers ec JOIN employees e USING (user_id) JOIN customers c USING (customer_id) "
                "ORDER BY e.name, ec.customer_id"))
        log.info("saved pipeline tables to Postgres")
        return True
    except Exception as exc:  # the demo must keep working if the DB is down
        log.warning("could not save to Postgres: %s", exc)
        return False


_CF = ["Aarav", "Bhavna", "Chetan", "Deepa", "Farhan", "Geetha", "Harish", "Indira", "Jayant", "Kamala",
       "Lokesh", "Madhuri", "Nitin", "Padma", "Rajesh", "Savitha", "Tarun", "Usha", "Vinay", "Yamini",
       "Abhishek", "Bindu", "Darshan", "Esha", "Girish", "Hema", "Imran", "Jyothi", "Karthik", "Latha",
       "Mohan", "Nandini", "Pradeep", "Rashmi", "Sanjay", "Shobha", "Uday", "Vani", "Yogesh", "Zoya"]
_CL = ["Acharya", "Desai", "Hosamani", "Kamath", "Menon", "Pai", "Reddy", "Shenoy", "Srinivas", "Urs",
       "Bhandari", "Chandra", "Dsouza", "Gupta", "Hiremath", "Jain", "Karanth", "Mallya", "Naik", "Poojary",
       "Rai", "Salian", "Tantri", "Upadhya", "Vaidya", "Alva", "Banerjee", "Fernandes", "Kini", "Mishra",
       "Murthy", "Prabhu", "Quadros", "Sharma", "Thomas", "Verma", "Walia", "Yadav", "Zaveri", "Bhat"]


def customer_name(customer_id: str) -> str:
    """Stable made-up customer name for a customer ID (C00042 -> the same name every time)."""
    n = int("".join(ch for ch in customer_id if ch.isdigit()) or 0)
    return f"{_CF[n % len(_CF)]} {_CL[(n // len(_CF) + n * 7) % len(_CL)]}"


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
