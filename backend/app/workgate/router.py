from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import auth, locks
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
def cases(user: auth.User = Depends(auth.current_user)):
    with transaction() as state:
        rows = list(state["work_cases"].values())
    if user.role == "employee":  # an employee only sees their own work
        rows = [c for c in rows if user.employee_id in c.get("assigned_officers", [])]
    return rows


@router.post("/{endpoint}/records")
def records(endpoint: str, req: RecordRequest, user: auth.User = Depends(auth.current_user)):
    if auth.enabled() and (user.role != "employee" or user.employee_id != req.actor):
        # Files are released only to the signed-in officer, for their own staff ID.
        raise HTTPException(403, "Only the signed-in officer can open their own files")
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
def get_ledger(work_id: str, user: auth.User = Depends(auth.current_user)):
    with transaction() as state:
        if work_id not in state["work_cases"]:
            raise HTTPException(404, "Unknown work case")
        if user.role == "employee" and user.employee_id not in state["work_cases"][work_id].get("assigned_officers", []):
            raise HTTPException(403, "Not your work")
        audit = ledger(state, work_id)
        return {**audit, "remaining": max(0, state["work_cases"][work_id]["allowance_limit"] - len(audit["items"]))}


@router.post("/cases/{work_id}/close")
def close(work_id: str, actor: str, user: auth.User = Depends(auth.current_user)):
    auth.self_or_staff(user, actor)
    with transaction() as state:
        case = state["work_cases"].get(work_id)
        try:
            verify(case, actor)
        except ValueError as exc:
            raise HTTPException(403, str(exc))
        case["status"] = "closed"
        return case


@router.get("/metrics", dependencies=[Depends(auth.staff_only)])
def metrics():
    with transaction() as state:
        counters = {key: sum(audit[key] for audit in state["ledgers"].values()) for key in
                    ["requests_attempted", "protected_items_returned", "items_held_before_return"]}
        counters["unique_customers_exposed"] = len({customer for audit in state["ledgers"].values() for customer in audit["customers"]})
        return dict(counters=counters, account_release_history=state["account_history"], rolling_30_day_accounts=rolling_account_history(state))
