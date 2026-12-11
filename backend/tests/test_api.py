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
        assert detail["employee"]["unmasked"] is True  # critical alert unmasks the person
        emps = c.get("/employees").json()["items"]
        assert emps[0]["user_id"] == top["user_id"]
        quiet = emps[-1]
        assert quiet["name"] is None  # pseudonymised until a high-risk alert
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
