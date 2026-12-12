"""Sentra API. Run: uvicorn app.main:app --reload (from backend/)."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any

import pandas as pd
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from pydantic import BaseModel

from app import auth, config, locks, pipeline, replay, store
from app.detect import RULES, explainer_name
from app.response import attack_graph, contain, incident_report
from app.redteam.server import router as redteam_router
from app.risk import STAGE_LABEL, STAGES
from app.workgate.router import router as workgate_router

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")



@asynccontextmanager
async def lifespan(_: FastAPI):
    s = pipeline.run()
    logging.getLogger("sentra.auth").info("demo accounts: %s", auth.seed_demo_accounts(s.data.employees))
    yield


app = FastAPI(title="Sentra API", version="0.1.0", lifespan=lifespan)
# The UI normally reaches us same-origin through nginx (/api). CORS is for `npm run dev`.
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.include_router(redteam_router)
app.include_router(workgate_router)


def _gate_alerts():
    from app.workgate.state import transaction
    try:
        with transaction() as state:
            return list(state['alerts'])
    except Exception:
        return []


def _records(df: pd.DataFrame) -> list[dict[str, Any]]:
    return df.astype(object).where(df.notna(), None).to_dict(orient="records")


def _employee_view(e: dict, max_sev: str | None) -> dict:
    """Every staff member is shown by their standard name (all names are made up for the demo)."""
    out = {k: e[k] for k in ("user_id", "pseudonym", "role", "branch")}
    out["unmasked"] = True
    out["name"] = e.get("name") or e["pseudonym"]
    return out


def _max_severity(alerts: pd.DataFrame, user_id: str) -> str | None:
    order = ["low", "medium", "high", "critical"]
    sev = alerts.loc[alerts.user_id == user_id, "severity"]
    return max(sev, key=order.index) if len(sev) else None


def _alert_status(s: pipeline.State, a: dict) -> dict:
    if a["user_id"] in s.containment:
        a = {**a, "status": "contained"}
    return a


class LoginIn(BaseModel):
    email: str
    password: str


@app.post("/auth/login")
def auth_login(body: LoginIn):
    found = auth.login(body.email, body.password)
    if not found:
        raise HTTPException(401, "Email or password is wrong")
    user, token = found
    return {"token": token, "expires_in": auth.TOKEN_HOURS * 3600, "user": user.__dict__}


@app.get("/auth/me")
def auth_me(user: auth.User = Depends(auth.current_user)):
    return user.__dict__


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/ready")
def ready():
    s = pipeline.get()
    return {"ok": True, "events": len(s.tagged), "database": store.ping()}


@app.post("/pipeline/run", dependencies=[Depends(auth.staff_only)])
def run_pipeline(seed: int = config.SEED):
    s = pipeline.run(seed=seed)
    return {"source": s.source, "events": len(s.tagged), "alerts": len(s.alerts), "took_s": s.took_s}


@app.get("/overview", dependencies=[Depends(auth.staff_only)])
def overview():
    s = pipeline.get()
    days, alerts = s.days, s.alerts
    alerts = pd.concat([alerts, pd.DataFrame(_gate_alerts())], ignore_index=True)
    trend = (days.groupby("day")
             .agg(avg_score=("daily_score", "mean"), max_score=("daily_score", "max"),
                  unlinked=("unlinked_records", "sum"))
             .reset_index())
    alert_counts = alerts.groupby("day").size().rename("alerts")
    trend = trend.merge(alert_counts, left_on=trend.day.astype(str), right_index=True, how="left")
    trend["alerts"] = trend.alerts.fillna(0).astype(int)
    latest = days[days.day == days.day.max()].set_index("user_id")
    peak = days.groupby("user_id").daily_score.max()
    top = (s.at_risk.set_index("user_id")
           .join(latest[["cumulative_risk"]]).join(peak.rename("peak_daily"))
           .fillna(0).sort_values(["peak_daily", "cumulative_risk"], ascending=False).head(8))
    emp = s.data.employees.set_index("user_id")
    stage_counts = {st: int(sum(st in a for a in alerts.stages)) for st in STAGES}
    return {
        "source": s.source, "explainer": explainer_name(), "took_s": s.took_s,
        "data_sources": _data_sources(s),
        "period": {"start": s.data.start.isoformat(), "end": s.data.end.isoformat()},
        "kpis": {
            "employees": len(s.data.employees),
            "events": len(s.tagged),
            "alerts": len(alerts),
            "critical": int((alerts.severity == "critical").sum()),
            "contained": len(s.containment),
            "records_at_risk": int(s.at_risk.records_at_risk.sum()),
            "mb_sent_out": round(float(s.at_risk.mb_sent_out.sum()), 1),
            "canary_hits": int(s.at_risk.canary_hits.sum()),
        },
        "by_severity": alerts.severity.value_counts().to_dict(),
        "by_stage": [{"stage": k, "label": STAGE_LABEL[k], "count": v} for k, v in stage_counts.items()],
        "trend": [{"day": str(r.day), "avg_score": round(r.avg_score, 1), "max_score": r.max_score,
                   "alerts": r.alerts, "unlinked": int(r.unlinked)} for r in trend.itertuples()],
        "top_risky": [{**_employee_view({**emp.loc[uid].to_dict(), "user_id": uid}, _max_severity(alerts, uid)),
                       "peak_daily": r.peak_daily, "cumulative_risk": r.cumulative_risk,
                       "records_at_risk": int(r.records_at_risk), "mb_sent_out": r.mb_sent_out,
                       "contained": uid in s.containment}
                      for uid, r in top.iterrows()],
    }


@app.get("/alerts", dependencies=[Depends(auth.staff_only)])
def list_alerts(severity: str | None = None, kind: str | None = None, status: str | None = None,
                q: str | None = None, limit: int = Query(50, le=500), offset: int = 0):
    s = pipeline.get()
    items = [_alert_status(s, a) for a in _records(s.alerts)] + _gate_alerts()
    if severity:
        items = [a for a in items if a["severity"] == severity]
    if kind:
        items = [a for a in items if a["kind"] == kind]
    if status:
        items = [a for a in items if a["status"] == status]
    if q:
        ql = q.lower()
        items = [a for a in items if ql in f"{a['user_id']} {a['pseudonym']} {a['title']} {a['branch']}".lower()]
    combined = pd.concat([s.alerts, pd.DataFrame(_gate_alerts())], ignore_index=True)
    facets = {"severity": combined.severity.value_counts().to_dict(), "kind": combined.kind.value_counts().to_dict()}
    return {"items": items[offset:offset + limit], "total": len(items), "facets": facets}


def _alert(s: pipeline.State, alert_id: str) -> dict:
    hit = s.alerts[s.alerts.alert_id == alert_id]
    if hit.empty:
        for event in _gate_alerts():
            if event["alert_id"] == alert_id:
                return event
        raise HTTPException(404, "alert not found")
    return _alert_status(s, _records(hit)[0])


@app.get("/alerts/{alert_id}", dependencies=[Depends(auth.staff_only)])
def get_alert(alert_id: str):
    s = pipeline.get()
    a = _alert(s, alert_id)
    if a['kind'] == 'workgate_hold':
        return dict(alert=a, employee=dict(user_id=a['user_id'], pseudonym=a['pseudonym'], role=a['role'], branch=a['branch'], unmasked=False, name=None), data_at_risk={}, graph={'nodes': [], 'edges': []}, report={'alert_id': alert_id, 'summary': a['title'], 'mitre': a['mitre'], 'deadlines': [], 'generated_by': 'deterministic gate'}, containment=None)
    e = s.data.employees.set_index("user_id").loc[a["user_id"]].to_dict()
    e["user_id"] = a["user_id"]
    risk = s.at_risk.set_index("user_id").loc[a["user_id"]].to_dict() if a["user_id"] in set(s.at_risk.user_id) else {}
    return {
        "alert": a,
        "employee": _employee_view(e, a["severity"]),
        "data_at_risk": risk,
        "graph": attack_graph(s.tagged, a["user_id"], a["day"]),
        "report": incident_report(a, e, risk),
        "containment": s.containment.get(a["user_id"]),
    }


@app.get("/employees", dependencies=[Depends(auth.staff_only)])
def list_employees(q: str | None = None, role: str | None = None, sort: str = "risk"):
    s = pipeline.get()
    latest = s.days[s.days.day == s.days.day.max()].set_index("user_id").cumulative_risk
    peak = s.days.groupby("user_id").daily_score.max()
    risk = s.at_risk.set_index("user_id")
    rows = []
    for e in _records(s.data.employees):
        uid = e["user_id"]
        sev = _max_severity(s.alerts, uid)
        rows.append({
            **_employee_view(e, sev),
            "cumulative_risk": float(latest.get(uid, 0)), "peak_daily": float(peak.get(uid, 0)),
            "records_at_risk": int(risk.records_at_risk.get(uid, 0)),
            "mb_sent_out": float(risk.mb_sent_out.get(uid, 0)),
            "alerts": int((s.alerts.user_id == uid).sum()), "max_severity": sev,
            "contained": uid in s.containment,
        })
    if role:
        rows = [r for r in rows if r["role"] == role]
    if q:
        ql = q.lower()
        rows = [r for r in rows if ql in f"{r['user_id']} {r['pseudonym']} {r['branch']} {r['role']}".lower()]
    key = {"risk": lambda r: -max(r["peak_daily"], r["cumulative_risk"]),
           "data": lambda r: -r["records_at_risk"], "id": lambda r: r["user_id"]}.get(sort)
    if key:
        rows.sort(key=key)
    return {"items": rows, "total": len(rows)}


@app.get("/employees/{user_id}", dependencies=[Depends(auth.staff_only)])
def get_employee(user_id: str):
    s = pipeline.get()
    emp = s.data.employees.set_index("user_id")
    if user_id not in emp.index:
        raise HTTPException(404, "employee not found")
    e = {**emp.loc[user_id].to_dict(), "user_id": user_id}
    sev = _max_severity(s.alerts, user_id)
    d = s.days[s.days.user_id == user_id]
    timeline = [{"day": str(r.day), "daily_score": r.daily_score, "cumulative_risk": r.cumulative_risk,
                 "ml_score": r.ml_score, "records": int(r.records), "unlinked_records": int(r.unlinked_records),
                 "ext_attach_mb": r.ext_attach_mb} for r in d.itertuples()]
    flagged = s.tagged[(s.tagged.user_id == user_id) &
                       (s.tagged.off_hours | s.tagged.new_device | s.tagged.canary
                        | ~s.tagged.linked.astype(bool) | s.tagged.external.astype(bool))]
    recent = flagged.sort_values("ts", ascending=False).head(50)
    alerts = [_alert_status(s, a) for a in _records(s.alerts[s.alerts.user_id == user_id])]
    risk = s.at_risk.set_index("user_id")
    return {
        "employee": {**_employee_view(e, sev), "usual_device": e["usual_device"], "home_city": e["home_city"]},
        "max_severity": sev,
        "data_at_risk": risk.loc[user_id].to_dict() if user_id in risk.index else {},
        "timeline": timeline,
        "alerts": alerts,
        "recent_events": _records(recent[["ts", "event_type", "device", "city", "customer_id", "recipient",
                                          "attachment", "bytes", "linked", "canary", "off_hours", "new_device"]]
                                  .assign(ts=recent.ts.astype(str))),
        "containment": s.containment.get(user_id),
    }


def _lock_reasons(s, user_id: str) -> dict:
    """Reasons from the person's worst open alert (or worst alert if none is open)."""
    alerts = pd.concat([s.alerts, pd.DataFrame(_gate_alerts())], ignore_index=True)
    mine = alerts[alerts.user_id == user_id]
    order = ["critical", "high", "medium", "low"]
    top = None
    if len(mine):
        mine = mine.assign(_r=mine.severity.map(order.index)).sort_values(["_r", "score"], ascending=[True, False])
        top = mine.iloc[0]
    risk = s.at_risk.set_index("user_id")
    at_risk = risk.loc[user_id].to_dict() if user_id in risk.index else {}
    return locks.reasons(top.severity if top is not None else None, top.kind if top is not None else None, at_risk)


def _data_sources(s) -> list[dict]:
    from app import bank_data

    real = "source" in s.data.customers and (s.data.customers.source == "kaggle").any()
    out = [{"what": "Customers and their transactions",
            "kind": "real" if real else "simulated",
            "detail": (f"{int((s.data.customers.source == 'kaggle').sum()):,} real customers of an Indian bank, "
                       f"from {bank_data.SOURCE}") if real else "Made-up customers"},
           {"what": "Staff, logins and file activity", "kind": "simulated",
            "detail": "No public dataset has real bank staff logs, so staff activity and the planted attacks are simulated"}]
    return out


@app.get("/employees/{user_id}/customers", dependencies=[Depends(auth.staff_only)])
def employee_customers(user_id: str):
    """The customers this person serves, with real details when the Kaggle data is loaded."""
    s = pipeline.get()
    if user_id not in set(s.data.employees.user_id):
        raise HTTPException(404, "employee not found")
    rel = s.data.relationships[s.data.relationships.user_id == user_id].drop_duplicates("customer_id")
    cust = s.data.customers.set_index("customer_id")
    ev = s.data.events
    opened = ev[(ev.user_id == user_id) & ev.customer_id.notna()].groupby("customer_id").size()
    rows = []
    for r in rel.itertuples():
        c = cust.loc[r.customer_id].to_dict() if r.customer_id in cust.index else {}
        rows.append({"customer_id": r.customer_id, "relationship": r.reason, "name": store.customer_name(r.customer_id, c.get("gender") if isinstance(c.get("gender"), str) else None),
                     "city": c.get("city") or c.get("branch"), "gender": c.get("gender"), "age": c.get("age_2016"),
                     "balance_inr": c.get("balance_inr"), "transactions": c.get("transactions"),
                     "total_inr": c.get("total_inr"), "last_txn": c.get("last_txn"),
                     "source": c.get("source", "simulated"), "times_opened": int(opened.get(r.customer_id, 0))})
    rows.sort(key=lambda x: (-x["times_opened"], x["customer_id"]))
    # Files opened that are NOT this person's customers: the need-to-know breaches, shown separately.
    outside = opened[~opened.index.isin(set(rel.customer_id))]
    return {"total": len(rows), "items": _records(pd.DataFrame(rows)) if rows else [],
            "opened_outside_portfolio": int(outside.sum()), "customers_outside_portfolio": int(len(outside))}


@app.get("/employees/{user_id}/lock-reasons", dependencies=[Depends(auth.staff_only)])
def lock_reasons(user_id: str):
    """What a manager is told before locking, and what the employee will see."""
    s = pipeline.get()
    if user_id not in set(s.data.employees.user_id):
        raise HTTPException(404, "employee not found")
    return _lock_reasons(s, user_id)


@app.post("/employees/{user_id}/contain", dependencies=[Depends(auth.staff_only)])
def contain_employee(user_id: str, reason: str = "analyst", user: auth.User = Depends(auth.current_user)):
    s = pipeline.get()
    if user_id not in set(s.data.employees.user_id):
        raise HTTPException(404, "employee not found")
    s.containment[user_id] = {**contain(user_id, reason), **_lock_reasons(s, user_id)}
    locks.save(s.containment)
    return s.containment[user_id]


@app.post("/employees/{user_id}/release", dependencies=[Depends(auth.staff_only)])
def release_employee(user_id: str):
    s = pipeline.get()
    s.containment.pop(user_id, None)
    locks.save(s.containment)
    return {"user_id": user_id, "status": "released"}


@app.get("/locks", dependencies=[Depends(auth.staff_only)])
def list_locks():
    """Every locked account, newest first, with the person's name: what the manager must see."""
    s = pipeline.get()
    emps = s.data.employees.set_index("user_id")
    rows = []
    for uid, c in s.containment.items():
        e = emps.loc[uid] if uid in emps.index else None
        rows.append({"user_id": uid, "name": e["name"] if e is not None and "name" in e else uid,
                     "role": e["role"] if e is not None else "", "branch": e["branch"] if e is not None else "",
                     "at": c["at"], "severity": c.get("severity", "low"), "auto": bool(c.get("auto")),
                     "manager_reason": c.get("manager_reason") or f"Locked by {c.get('reason', 'staff')}."})
    return sorted(rows, key=lambda r: r["at"], reverse=True)


@app.get("/employees/{user_id}/account-status")
def account_status(user_id: str, user: auth.User = Depends(auth.current_user)):
    """The employee's own view of their account: locked or not, and the plain reason. No evidence."""
    auth.self_or_staff(user, user_id)
    s = pipeline.get()
    if user_id not in set(s.data.employees.user_id):
        raise HTTPException(404, "employee not found")
    c = s.containment.get(user_id)
    if not c:
        return {"user_id": user_id, "locked": False}
    return {"user_id": user_id, "locked": True, "at": c["at"], "severity": c.get("severity", "low"),
            "reason": c.get("employee_reason") or locks.reasons(c.get("severity"), None, {})["employee_reason"]}


@app.get("/replay/stream", dependencies=[Depends(auth.staff_only)])
def replay_stream(user_id: str | None = None, step_seconds: float | None = Query(None, ge=0, le=10)):
    return StreamingResponse(replay.stream(user_id, step_seconds), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@app.get("/meta/rules", dependencies=[Depends(auth.staff_only)])
def rules():
    return [{**r.__dict__, "stage_label": STAGE_LABEL[r.stage]} for r in RULES.values()]


@app.post('/alerts/{alert_id}/dismiss', dependencies=[Depends(auth.staff_only)])
def dismiss_gate_alert(alert_id: str):
    from app.workgate.state import transaction
    with transaction() as state:
        for event in state['alerts']:
            if event['alert_id'] == alert_id:
                event['status'] = 'dismissed'
                return event
    raise HTTPException(404, 'Gate alert not found')
