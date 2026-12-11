"""Trusted work fixtures derived from the existing synthetic bank's loan links.

A portfolio link alone is broader than an assigned task. Each demo work case is
explicitly narrowed to five linked customers and three unique customer records.
Neither an attacker plan nor a caller's ticket can create or expand these grants.
"""
from datetime import datetime, timedelta, timezone
from functools import lru_cache

from app import config
from app.synth import generate


@lru_cache(maxsize=4)
def _bank(seed):
    return generate(seed=seed)


def seed():
    data = _bank(config.SEED)
    officers = data.employees[data.employees.role == "loan_officer"]
    identities = officers[["user_id", "pseudonym", "role", "branch"]].to_dict("records")
    cases = {}
    for index, officer in enumerate(identities):
        uid = officer["user_id"]
        customers = sorted(set(data.relationships.loc[
            (data.relationships.user_id == uid) & (data.relationships.reason == "loan"),
            "customer_id",
        ]))[:5]
        if not customers:
            continue
        reviewer = identities[(index + 1) % len(identities)]
        work_id = f"WORK-{uid}"
        cases[work_id] = dict(
            work_id=work_id, fictional=True, owner=uid,
            officers=[officer, reviewer], assigned_officers=list(dict.fromkeys([uid, reviewer["user_id"]])),
            approved_customer_ids=customers, status="active",
            permitted_doc_types=["customer_record"], allowance_limit=3,
            allowed_actions=["read_record"],
            expires_at=(datetime.now(timezone.utc) + timedelta(days=30)).isoformat(),
            scope_source="Five loan-linked customers from the existing synthetic bank",
        )
    return cases


def verify(case, actor):
    if not case or actor not in case["assigned_officers"]:
        raise ValueError("Trusted work assignment required; ticket text alone grants no access")
    if case["status"] != "active" or datetime.fromisoformat(case["expires_at"]) <= datetime.now(timezone.utc):
        raise ValueError("Work is closed or expired")
