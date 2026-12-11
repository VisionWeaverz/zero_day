import json

from fastapi.testclient import TestClient

from app.main import app


def test_api_smoke():
    with TestClient(app) as c:
        assert c.get("/health").json() == {"ok": True}
        ov = c.get("/overview").json()
        assert ov["kpis"]["alerts"] >= 2 and ov["trend"]
        alerts = c.get("/alerts").json()
        top = alerts["items"][0]
        detail = c.get(f"/alerts/{top['alert_id']}").json()
        assert detail["graph"]["nodes"] and detail["report"]["deadlines"]
        assert detail["employee"]["name"]  # everyone is shown by their standard name
        emps = c.get("/employees").json()["items"]
        assert emps[0]["user_id"] == top["user_id"]
        quiet = emps[-1]
        assert quiet["name"] and quiet["name"] == quiet["pseudonym"]
        e = c.get(f"/employees/{top['user_id']}").json()
        assert e["timeline"] and e["alerts"]
        assert c.post(f"/employees/{top['user_id']}/contain").json()["status"] == "contained"
        assert c.get(f"/alerts/{top['alert_id']}").json()["alert"]["status"] == "contained"
        c.post(f"/employees/{top['user_id']}/release")


def test_replay_stream_contains_before_mail_out():
    with TestClient(app) as c:
        with c.stream("GET", "/replay/stream?step_seconds=0") as r:
            lines = [json.loads(x) for x in r.iter_lines() if x]
        assert lines[0]["type"] == "start" and lines[-1]["type"] == "done"
        scores = [x["score"] for x in lines if x["type"] == "step" and x["phase"] == "attack"]
        assert scores == sorted(scores) and scores[-1] >= 90
        assert lines[-1]["contained"] is True
        assert any(x["type"] == "action" for x in lines)


def test_lock_reasons_and_employee_view():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        top = c.get("/alerts", params={"severity": "critical"}).json()["items"][0]
        uid = top["user_id"]
        r = c.get(f"/employees/{uid}/lock-reasons").json()
        assert r["severity"] == "critical" and r["manager_reason"].startswith("Critical level")
        assert c.get(f"/employees/{uid}/account-status").json()["locked"] is False
        c.post(f"/employees/{uid}/contain", params={"reason": "manager"})
        mine = c.get(f"/employees/{uid}/account-status").json()
        assert mine["locked"] and mine["severity"] == "critical"
        # The employee gets a plain reason, never the manager's evidence.
        assert mine["reason"] != r["manager_reason"] and "manager_reason" not in mine
        c.post(f"/employees/{uid}/release")
        assert c.get(f"/employees/{uid}/account-status").json()["locked"] is False


def test_locked_account_gets_no_files_from_the_work_check():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        case = c.get("/workgate/cases").json()[0]
        officer = case["assigned_officers"][0]
        c.post(f"/employees/{officer}/contain")
        try:
            body = {"work_id": case["work_id"], "actor": officer, "session_id": "t",
                    "items": [{"customer_id": case["approved_customer_ids"][0]}]}
            d = c.post("/workgate/loan-portal/records", json=body).json()
            assert d["allowed"] is False and "locked" in d["reason"].lower() and d["records"] == []
        finally:
            c.post(f"/employees/{officer}/release")


def test_suspicious_request_locks_the_account_and_tells_the_manager():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        case = c.get("/workgate/cases").json()[0]
        officer = case["assigned_officers"][0]
        try:
            body = {"work_id": case["work_id"], "actor": officer, "session_id": "t",
                    "items": [{"customer_id": "C99999"}]}  # not part of the approved work
            d = c.post("/workgate/loan-portal/records", json=body).json()
            assert d["allowed"] is False and d["account_locked"] is True
            mine = c.get(f"/employees/{officer}/account-status").json()
            assert mine["locked"] and "automatically" in mine["reason"]
            lock = next(x for x in c.get("/locks").json() if x["user_id"] == officer)
            assert lock["auto"] and lock["name"] and "approved work" in lock["manager_reason"]
        finally:
            c.post(f"/employees/{officer}/release")
        assert c.get(f"/employees/{officer}/account-status").json()["locked"] is False
