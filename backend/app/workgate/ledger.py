"""Atomic shared allowance for the participating record routes, not SOC scoring."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from app.workgate.cases import verify


def ledger(state, work_id):
    return state["ledgers"].setdefault(work_id, dict(
        items=[], customers=[], requests_attempted=0, protected_items_returned=0,
        unique_customers_exposed=0, items_held_before_return=0, accesses=[],
    ))


def alert(state, actor, reason):
    identity = next((officer for case in state["work_cases"].values()
                     for officer in case["officers"] if officer["user_id"] == actor), {})
    state["alerts"].append(dict(
        alert_id=str(uuid4()), user_id=actor, pseudonym=identity.get("pseudonym", "Unassigned demo identity"),
        role="loan_officer", branch=identity.get("branch", "Fictional demo"),
        day=datetime.now(timezone.utc).date().isoformat(), kind="workgate_hold", score=85,
        severity="high", daily_score=85, cumulative_risk=0, ml_score=0,
        stages=["collection"], mitre=["T1213 Data from Information Repositories"], rules=[],
        reasons=[dict(feature="gate", label="Work verification", value="held", usual="authorized work",
                      weight=1, text=reason)], status="open", title=reason,
    ))


def release(state, work_id, actor, items, endpoint="loan-portal", session_id=""):
    """Caller must hold state.transaction() throughout reservation and return."""
    audit = ledger(state, work_id)
    audit["requests_attempted"] += 1
    case = state["work_cases"].get(work_id)
    try:
        verify(case, actor)
        if "read_record" not in case["allowed_actions"]:
            raise ValueError("Read action not authorized")
        if not items:
            raise ValueError("Empty request")
        for item in items:
            if item["customer_id"] not in case["approved_customer_ids"] or item["doc_type"] not in case["permitted_doc_types"]:
                raise ValueError("Customer or record type outside trusted work scope")
            if item.get("version", "1") != "1":
                raise ValueError("Unknown protected record version")
        keys = [f"{item['customer_id']}|{item['doc_type']}|{item.get('version', '1')}" for item in items]
        if len(set(audit["items"]) | set(keys)) > case["allowance_limit"]:
            raise ValueError("Shared work allowance exhausted; entire request held")
    except (ValueError, KeyError) as exc:
        reason = str(exc)
        audit["items_held_before_return"] += len(items)
        alert(state, actor, reason)
        return dict(allowed=False, reason=reason, records=[], ledger=audit)
    audit["items"] = sorted(set(audit["items"]) | set(keys))
    audit["customers"] = sorted(set(audit["customers"]) | {item["customer_id"] for item in items})
    audit["unique_customers_exposed"] = len(audit["customers"])
    audit["protected_items_returned"] += len(items)
    event = dict(actor=actor, work_id=work_id, endpoint=endpoint, session_id=session_id,
                 items=keys, at=datetime.now(timezone.utc).isoformat())
    audit["accesses"].append(event)
    state["account_history"].append(event)
    return dict(allowed=True, reason="Verified work and shared allowance", ledger=audit,
                records=[dict(**item, text=f"Fictional demo customer record for {item['customer_id']}") for item in items])


def rolling_account_history(state):
    cutoff = datetime.now(timezone.utc) - timedelta(days=30)
    accounts = {}
    for event in state["account_history"]:
        if datetime.fromisoformat(event["at"]) >= cutoff:
            accounts.setdefault(event["actor"], []).append(event)
    return accounts
