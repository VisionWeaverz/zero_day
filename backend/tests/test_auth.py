"""Server-side sign-in and role checks."""
import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setenv("ZEROLEAK_AUTH", "on")
    from app.main import app

    with TestClient(app) as c:
        yield c


def _login(c, email, password="test-demo-pass"):
    r = c.post("/auth/login", json={"email": email, "password": password})
    return r


def _h(token):
    return {"Authorization": f"Bearer {token}"}


def test_passwords_are_hashed_and_checked():
    from app import auth

    stored = auth.hash_password("s3cret")
    assert "s3cret" not in stored and auth.check_password("s3cret", stored)
    assert not auth.check_password("wrong", stored)


def test_wrong_password_and_no_token_are_refused(client):
    assert _login(client, "manager@bankofdemo.in", "nope").status_code == 401
    assert client.get("/overview").status_code == 401
    assert client.get("/overview", headers=_h("forged.token")).status_code == 401


def test_roles_come_from_the_server(client):
    m = _login(client, "Manager@BankOfDemo.in").json()
    assert m["user"]["role"] == "manager"
    assert client.get("/overview", headers=_h(m["token"])).status_code == 200
    e = _login(client, "asha.rao@bankofdemo.in").json()
    assert e["user"] == {"email": "asha.rao@bankofdemo.in", "name": "Asha Rao", "role": "employee", "employee_id": "E001"}
    # An employee cannot reach the manager's data, another person's account, or open files as someone else.
    assert client.get("/overview", headers=_h(e["token"])).status_code == 403
    assert client.post("/employees/E007/release", headers=_h(e["token"])).status_code == 403
    assert client.get("/employees/E007/account-status", headers=_h(e["token"])).status_code == 403
    assert client.get("/employees/E001/account-status", headers=_h(e["token"])).status_code == 200
    mine = client.get("/workgate/cases", headers=_h(e["token"])).json()
    assert mine and all("E001" in c["assigned_officers"] for c in mine)
    other = {"work_id": mine[0]["work_id"], "actor": "E046", "items": [{"customer_id": "C00001"}]}
    assert client.post("/workgate/loan-portal/records", json=other, headers=_h(e["token"])).status_code == 403
    # A manager cannot open customer files through the work check either.
    own = {**other, "actor": "E001"}
    assert client.post("/workgate/loan-portal/records", json=own, headers=_h(m["token"])).status_code == 403
