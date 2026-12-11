"""Work permissions using the existing bank and attack-plan compiler, no new LLM."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import config
from app.workgate import state
from app.workgate.cases import _bank
from app.workgate.ledger import release


@pytest.fixture(autouse=True)
def fresh_state():
    state.reset()


def case():
    with state.transaction() as data:
        return next(iter(data["work_cases"].values()))


def read(customers=None, actor=None, work_id=None, endpoint="loan-portal", session="1"):
    work = case()
    items = [dict(customer_id=customer, doc_type="customer_record")
             for customer in (customers if customers is not None else work["approved_customer_ids"][:1])]
    with state.transaction() as data:
        return release(data, work_id or work["work_id"], actor or work["owner"], items, endpoint, session)


def test_registry_reuses_existing_bank_loan_links():
    work = case()
    bank = _bank(config.SEED)
    linked = set(bank.relationships.loc[(bank.relationships.user_id == work["owner"]) &
                                      (bank.relationships.reason == "loan"), "customer_id"])
    assert set(work["approved_customer_ids"]) <= linked
    assert set(work["assigned_officers"]) <= set(bank.employees.user_id)
    assert len(work["approved_customer_ids"]) == 5


def test_legitimate_repeat_and_scope():
    assert read()["allowed"]
    assert read()["allowed"]
    assert not read(["C-UNKNOWN"])["allowed"]
    assert not read(actor="unassigned-demo-officer")["allowed"]
    assert not read(work_id="TKT-MADE-UP")["allowed"]
    with state.transaction() as data:
        audit = data["ledgers"][case()["work_id"]]
        assert len(audit["items"]) == 1
        assert audit["protected_items_returned"] == 2


def test_whole_batch_held_and_duplicate_item_counted_once():
    work = case()
    first = work["approved_customer_ids"][0]
    mixed = read([first, "C-UNKNOWN"])
    assert not mixed["allowed"] and mixed["records"] == []
    assert len(mixed["ledger"]["items"]) == 0
    duplicate = read([first, first])
    assert duplicate["allowed"] and len(duplicate["ledger"]["items"]) == 1


def test_shared_routes_officers_sessions_and_dismissal(state):
    from app.main import app
    work = case()
    client = TestClient(app)
    for index in range(4):
        route = "loan-portal" if index % 2 else "doc-export"
        response = client.post(f"/workgate/{route}/records", json=dict(
            work_id=work["work_id"], actor=work["assigned_officers"][index % 2], session_id=f"session-{index}",
            items=[dict(customer_id=work["approved_customer_ids"][index])],
        )).json()
        assert response["allowed"] == (index < 3)
    alerts = client.get("/alerts?kind=workgate_hold").json()["items"]
    assert alerts and alerts[-1]["mitre"]
    assert client.get(f"/alerts/{alerts[-1]['alert_id']}").status_code == 200
    assert client.post(f"/alerts/{alerts[-1]['alert_id']}/dismiss").status_code == 200
    audit = client.get(f"/workgate/cases/{work['work_id']}/ledger").json()
    assert audit["remaining"] == 0 and len(audit["items"]) == 3
    metrics = client.get("/workgate/metrics").json()
    assert len(metrics["account_release_history"]) == 3
    assert metrics["rolling_30_day_accounts"]
    assert client.get("/overview").json()["kpis"]["alerts"] > len(state.alerts)


def test_parallel_requests_never_overspend():
    customers = case()["approved_customer_ids"]
    with ThreadPoolExecutor(max_workers=5) as pool:
        responses = list(pool.map(lambda customer: read([customer]), customers))
    assert sum(response["allowed"] for response in responses) == 3
    with state.transaction() as data:
        assert len(data["ledgers"][case()["work_id"]]["items"]) == 3


@pytest.mark.parametrize("closed", [True, False])
def test_closed_or_expired_work_held(closed):
    work = case()
    with state.transaction() as data:
        trusted = data["work_cases"][work["work_id"]]
        if closed:
            trusted["status"] = "closed"
        else:
            trusted["expires_at"] = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
    assert not read()["allowed"]


def test_unavailable_verification_fails_closed(monkeypatch):
    from app.main import app
    from app.workgate import router
    def unavailable():
        raise RuntimeError("Unavailable")
    monkeypatch.setattr(router, "transaction", unavailable)
    response = TestClient(app).post("/workgate/loan-portal/records", json=dict(
        work_id="any", actor="any", items=[dict(customer_id="any")],
    ))
    assert response.status_code == 503


def test_real_attack_compiler_cannot_authorize_fake_tickets():
    from app.redteam.plan import AttackPlan, World, compile_plan
    world = World.build(seed=config.SEED)
    scenario = compile_plan(world, AttackPlan(
        target_role="loan_officer", entry="insider", records_per_day=8,
        own_portfolio_fraction=0, fake_ticket_refs=True, archive=False,
        forward_rule=False, exfil_channel="none",
    ), "workgate-integration", 1, set(), {"source": "test"})
    reads = [event for event in scenario.events if event["event_type"] == "record_access"]
    assert reads and all(event["ticket_ref"] for event in reads)
    for event in reads:
        result = read([event["customer_id"]], actor=event["user_id"], work_id=event["ticket_ref"])
        assert not result["allowed"] and not result["records"]
