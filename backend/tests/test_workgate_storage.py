"""Opt-in process-level PostgreSQL check against a disposable test database."""
import json
import multiprocessing
import os
from concurrent.futures import ProcessPoolExecutor

import pytest


def _reserve(url, work_id, actor, customer):
    from app import config, store
    from app.workgate.state import transaction
    from app.workgate.ledger import release
    config.DATABASE_URL = url
    store.database_engine.cache_clear()
    with transaction() as data:
        return release(data, work_id, actor, [dict(customer_id=customer, doc_type="customer_record")])["allowed"]


@pytest.mark.skipif(not os.getenv("ZEROLEAK_TEST_DATABASE_URL"), reason="Dedicated PostgreSQL test URL not configured")
def test_cross_process_shared_allowance_and_persistence(monkeypatch):
    from app import config, store
    from app.workgate.state import transaction, fresh
    url = os.environ["ZEROLEAK_TEST_DATABASE_URL"]
    monkeypatch.setattr(config, "DATABASE_URL", url)
    from sqlalchemy import text
    initial = fresh()
    # Explicit reset is confined to the dedicated opt-in integration database.
    with store.database_engine(url).begin() as connection:
        connection.execute(text("CREATE TABLE IF NOT EXISTS workgate_state (id INTEGER PRIMARY KEY, payload JSONB NOT NULL)"))
        connection.execute(text("INSERT INTO workgate_state VALUES (1, CAST(:p AS JSONB)) ON CONFLICT (id) DO UPDATE SET payload=EXCLUDED.payload"), {"p": json.dumps(initial)})
    work = next(iter(initial["work_cases"].values()))
    customers = work["approved_customer_ids"]
    with ProcessPoolExecutor(max_workers=4, mp_context=multiprocessing.get_context("spawn")) as pool:
        results = list(pool.map(_reserve, [url]*5, [work["work_id"]]*5, [work["owner"]]*5, customers))
    assert sum(results) == 3
    store.database_engine.cache_clear()
    with transaction() as data:
        assert len(data["ledgers"][work["work_id"]]["items"]) == 3
        assert len(data["account_history"]) == 3
