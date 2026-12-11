"""Serializable demo state. PostgreSQL row lock covers every check and mutation.

A single aggregate deliberately favors correctness over throughput for this demo.
Configured database failures propagate; they never select the memory fallback.
"""
import copy
import json
import threading
from contextlib import contextmanager
from app import config, store
from app.workgate.cases import seed

_lock = threading.RLock()

def fresh():
    return dict(registry_version=2, work_cases=seed(), ledgers={}, account_history=[], alerts=[])

_memory = fresh()

@contextmanager
def transaction():
    global _memory
    with _lock:
        if not config.DATABASE_URL:
            working = copy.deepcopy(_memory)
            yield working
            _memory = working
            return
        from sqlalchemy import text
        with store.database_engine(config.DATABASE_URL).begin() as conn:
            conn.execute(text('CREATE TABLE IF NOT EXISTS workgate_state (id INTEGER PRIMARY KEY, payload JSONB NOT NULL)'))
            conn.execute(text('INSERT INTO workgate_state VALUES (1, CAST(:p AS JSONB)) ON CONFLICT DO NOTHING'), {'p': json.dumps(fresh())})
            data = conn.execute(text('SELECT payload FROM workgate_state WHERE id=1 FOR UPDATE')).scalar_one()
            if data.get('registry_version') != 2:
                raise RuntimeError('Incompatible trusted work registry; explicit migration required')
            yield data
            conn.execute(text('UPDATE workgate_state SET payload=CAST(:p AS JSONB) WHERE id=1'), {'p': json.dumps(data)})

def reset():
    global _memory
    with _lock:
        _memory = fresh()
