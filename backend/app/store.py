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

log = logging.getLogger("sentra.store")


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

        c = state.data.customers
        gender = c["gender"] if "gender" in c else [None] * len(c)
        customers = c.assign(name=[customer_name(i, g if isinstance(g, str) else None) for i, g in zip(c.customer_id, gender)])
        emp = state.data.employees.drop(columns=["pseudonym"])
        with engine.begin() as conn:
            for view in ("employee_logs", "employee_customer_list"):
                conn.execute(text(f"DROP VIEW IF EXISTS {view}"))
            emp.to_sql("employees", conn, if_exists="replace", index=False)
            customers.to_sql("customers", conn, if_exists="replace", index=False)
            _save_kaggle(conn, state)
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
                "ec.reason AS relationship, ec.customer_id, c.name AS customer, c.canary AS trap_record, ec.user_id"
                + (", c.city, c.gender, c.age_2016, c.balance_inr, c.transactions, c.source "
                   if "source" in state.data.customers else " ") +
                "FROM employee_customers ec JOIN employees e USING (user_id) JOIN customers c USING (customer_id) "
                "ORDER BY e.name, ec.customer_id"))
        log.info("saved pipeline tables to Postgres")
        return True
    except Exception as exc:  # the demo must keep working if the DB is down
        log.warning("could not save to Postgres: %s", exc)
        return False


_CM = ["Aarav", "Chetan", "Farhan", "Harish", "Jayant", "Lokesh", "Nitin", "Rajesh", "Tarun", "Vinay",
       "Abhishek", "Darshan", "Girish", "Imran", "Karthik", "Mohan", "Pradeep", "Sanjay", "Uday", "Yogesh"]
_CW = ["Bhavna", "Deepa", "Geetha", "Indira", "Kamala", "Madhuri", "Padma", "Savitha", "Usha", "Yamini",
       "Bindu", "Esha", "Hema", "Jyothi", "Latha", "Nandini", "Rashmi", "Shobha", "Vani", "Zoya"]
_CF = _CM + _CW
_CL = ["Acharya", "Desai", "Hosamani", "Kamath", "Menon", "Pai", "Reddy", "Shenoy", "Srinivas", "Urs",
       "Bhandari", "Chandra", "Dsouza", "Gupta", "Hiremath", "Jain", "Karanth", "Mallya", "Naik", "Poojary",
       "Rai", "Salian", "Tantri", "Upadhya", "Vaidya", "Alva", "Banerjee", "Fernandes", "Kini", "Mishra",
       "Murthy", "Prabhu", "Quadros", "Sharma", "Thomas", "Verma", "Walia", "Yadav", "Zaveri", "Bhat"]


def customer_name(customer_id: str, gender: str | None = None) -> str:
    """Stable made-up customer name for a customer ID (C00042 -> the same name every time).
    The first name follows the customer's gender when the data has one."""
    n = int("".join(ch for ch in customer_id if ch.isdigit()) or 0)
    first = _CM if gender == "M" else _CW if gender == "F" else _CF
    return f"{first[n % len(first)]} {_CL[(n // len(first) + n * 7) % len(_CL)]}"


def _save_kaggle(conn, state) -> None:
    """Real Kaggle data: the full raw file once, and the transactions of the customers Sentra uses."""
    from sqlalchemy import inspect, text

    from app import bank_data

    if not bank_data.enabled():
        return
    raw = bank_data.transactions()
    if not inspect(conn).has_table("kaggle_bank_transactions"):
        raw.to_sql("kaggle_bank_transactions", conn, index=False, chunksize=5000, method="multi")
        conn.execute(text("CREATE INDEX ON kaggle_bank_transactions (\"CustomerID\")"))
        log.info("loaded %s Kaggle transactions", len(raw))
    used = set(state.data.customers.customer_id)
    raw[raw.CustomerID.isin(used)].to_sql("customer_transactions", conn, if_exists="replace", index=False)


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
