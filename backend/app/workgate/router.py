from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app import locks
from app.workgate.cases import verify
from app.workgate.ledger import release, ledger, rolling_account_history
from app.workgate.state import transaction

router = APIRouter(prefix="/workgate")


class Item(BaseModel):
    customer_id: str
    doc_type: str = "customer_record"
    version: str = "1"


class RecordRequest(BaseModel):
    work_id: str
    actor: str
    session_id: str = ""
    items: list[Item] = Field(max_length=100)


@router.get("/cases")
def cases():
    with transaction() as state:
        return list(state["work_cases"].values())


@router.post("/{endpoint}/records")
def records(endpoint: str, req: RecordRequest):
    if endpoint not in ("loan-portal", "doc-export"):
        raise HTTPException(404, "Unknown participating route")
    if locks.is_locked(req.actor):
        # A locked account gets nothing back, whatever the work case says.
        return dict(allowed=False, reason="Account locked by your manager; no files returned", records=[], ledger=None)
    try:
        with transaction() as state:
            result = release(state, req.work_id, req.actor, [item.model_dump() for item in req.items], endpoint, req.session_id)
    except Exception:
        raise HTTPException(503, "Work verification unavailable; held before return")
    if not result["allowed"] and locks.auto_lock(req.actor, result["reason"]):
        result = {**result, "account_locked": True}
    return result


@router.get("/cases/{work_id}/ledger")
def get_ledger(work_id: str):
    with transaction() as state:
        if work_id not in state["work_cases"]:
            raise HTTPException(404, "Unknown work case")
        audit = ledger(state, work_id)
        return {**audit, "remaining": max(0, state["work_cases"][work_id]["allowance_limit"] - len(audit["items"]))}


@router.post("/cases/{work_id}/close")
def close(work_id: str, actor: str):
    with transaction() as state:
        case = state["work_cases"].get(work_id)
        try:
            verify(case, actor)
        except ValueError as exc:
            raise HTTPException(403, str(exc))
        case["status"] = "closed"
        return case


@router.get("/metrics")
def metrics():
    with transaction() as state:
        counters = {key: sum(audit[key] for audit in state["ledgers"].values()) for key in
                    ["requests_attempted", "protected_items_returned", "items_held_before_return"]}
        counters["unique_customers_exposed"] = len({customer for audit in state["ledgers"].values() for customer in audit["customers"]})
        return dict(counters=counters, account_release_history=state["account_history"], rolling_30_day_accounts=rolling_account_history(state))
