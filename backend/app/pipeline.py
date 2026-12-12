"""Collect -> features -> detect -> score -> alerts. Results live in memory (and optionally Postgres)."""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field

import pandas as pd

from app import locks
from app import config, store
from app.detect import explainer_name, train_and_score
from app.features import tag_events, user_day_features
from app.risk import build_alerts, data_at_risk, score_days
from app.synth import Dataset, generate

log = logging.getLogger("sentra.pipeline")


@dataclass
class State:
    data: Dataset
    tagged: pd.DataFrame
    days: pd.DataFrame
    alerts: pd.DataFrame
    at_risk: pd.DataFrame
    source: str
    took_s: float
    containment: dict[str, dict] = field(default_factory=dict)


_state: State | None = None
_lock = threading.Lock()


def load_dataset(seed: int = config.SEED) -> tuple[Dataset, str]:
    if config.CERT_DIR:
        from app.cert_loader import load
        return load(config.CERT_DIR), "cert-r4.2"
    from app import bank_data

    return generate(seed=seed), ("synthetic staff + real Kaggle customers" if bank_data.enabled() else "synthetic")


def run(seed: int = config.SEED, data: Dataset | None = None) -> State:
    global _state
    t0 = time.perf_counter()
    source = "custom"
    if data is None:
        data, source = load_dataset(seed)
    tagged = tag_events(data.events, data.employees, data.customers, data.relationships)
    feats = user_day_features(tagged, data.employees)
    days = score_days(train_and_score(feats, seed=seed))
    alerts = build_alerts(days, data.employees)
    at_risk = data_at_risk(days, data.end)
    state = State(data, tagged, days, alerts, at_risk, source, round(time.perf_counter() - t0, 2))
    state.containment = locks.load()  # locks survive a re-run and a restart
    with _lock:
        _state = state
    log.info("pipeline: %s events, %s user-days, %s alerts in %ss (%s, explainer=%s)",
             len(tagged), len(days), len(alerts), state.took_s, source, explainer_name())
    store.save(state)
    return state


def get() -> State:
    if _state is None:
        return run()
    return _state
