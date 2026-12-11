"""Defender side of the contract, plus a built-in defender that wraps the current ZeroLeak pipeline.

Anyone can plug in a defender by implementing ``Defender`` (in-process), or by reading
``round_NN/scenarios.json`` and writing ``round_NN/feedback.json`` (any process / language).
The built-in ``PipelineDefender`` is the yardstick: Tier 0 rules + Isolation Forest + risk engine,
exactly as the dashboard runs them, so the red-team numbers match what the demo shows.
"""

from __future__ import annotations

from datetime import date, datetime, time
from typing import Protocol

import pandas as pd

from app import config
from app.detect import train_and_score
from app.features import tag_events, user_day_features
from app.redteam.contract import Feedback, Scenario
from app.redteam.plan import World
from app.risk import score_days
from app.synth import EVENT_COLUMNS, Dataset


class Defender(Protocol):
    name: str

    def evaluate(self, world: World, scenarios: list[Scenario]) -> list[Feedback]:
        """Return one Feedback per scenario (scenario_id, detected, detected_at, rules...)."""
        ...

    def learn(self, scenarios: list[Scenario], feedback: list[Feedback]) -> None:
        """Optional: use this round's attacks to improve (retrain, retune). Called after grading."""
        ...


def inject(world: World, scenarios: list[Scenario]) -> Dataset:
    """Base logs + every scenario's events, in the framework's event-log schema."""
    extra = pd.DataFrame([e for s in scenarios for e in s.events])
    if extra.empty:
        return world.data
    extra["ts"] = pd.to_datetime(extra.ts)
    base = world.data.events[EVENT_COLUMNS]
    ev = pd.concat([base, extra[EVENT_COLUMNS]], ignore_index=True).sort_values("ts").reset_index(drop=True)
    ev["event_id"] = range(len(ev))
    d = world.data
    return Dataset(d.employees, d.customers, d.relationships, ev, d.start, d.end, d.scenarios)


def score(data: Dataset, seed: int) -> pd.DataFrame:
    """Run the detection pipeline without touching the API's global state or the database."""
    tagged = tag_events(data.events, data.employees, data.customers, data.relationships)
    feats = user_day_features(tagged, data.employees)
    return score_days(train_and_score(feats, seed=seed))


def alert_kind(row) -> str | None:
    """Same thresholds as risk.build_alerts, applied per day so we get the FIRST alert day."""
    stages = {h["stage"] for h in row.hits}
    if row.daily_score >= config.ALERT_CHAIN_THRESHOLD and len(stages) >= 3:
        return "attack_chain"
    if row.daily_score >= config.ALERT_DAILY_THRESHOLD:
        return "anomaly"
    if row.cumulative_risk >= config.ALERT_CUMULATIVE_THRESHOLD:
        return "low_and_slow"
    return None


def alerting_users(days: pd.DataFrame) -> set[str]:
    return {r.user_id for r in days.itertuples() if alert_kind(r)}


class PipelineDefender:
    """Built-in defender: the ZeroLeak detection pipeline, scored once per day (batch)."""

    name = "zeroleak-pipeline"

    def __init__(self, seed: int = config.SEED):
        self.seed = seed
        self.last_stats: dict = {}

    def evaluate(self, world: World, scenarios: list[Scenario]) -> list[Feedback]:
        data = inject(world, scenarios)
        days = score(data, self.seed)
        # AI on demand: Tier 1 only needs to wake for account-days where a Tier 0 rule tripped.
        woke = int(sum(bool(h) for h in days.hits))
        self.last_stats = {"events": int(len(data.events)), "account_days": int(len(days)),
                           "ai_wakeups": woke, "ai_wakeup_pct": round(100 * woke / max(len(days), 1), 2)}
        out = []
        for s in scenarios:
            start, end = date.fromisoformat(s.window["start"]), date.fromisoformat(s.window["end"])
            g = days[(days.user_id == s.target["user_id"]) & (days.day >= start) & (days.day <= end)]
            g = g.sort_values("day")
            hits = [h for r in g.itertuples() for h in r.hits]
            fb = Feedback(scenario_id=s.scenario_id, detected=False, defender=self.name, round=s.round,
                          score=float(max(g.daily_score.max(), g.cumulative_risk.max())) if len(g) else 0.0,
                          rules_fired=sorted({h["rule_id"] for h in hits}),
                          stages=sorted({h["stage"] for h in hits}))
            reasons: list[str] = []
            for r in g.itertuples():
                kind = alert_kind(r)
                if kind:
                    fb.detected = True
                    fb.detection_kind = "canary" if any(h["rule_id"] == "canary" for h in r.hits) else kind
                    # Day batch: the defender acts at the end of the alert day.
                    fb.detected_at = datetime.combine(r.day, time(23, 59, 59)).isoformat()
                    reasons = [x["feature"] for x in r.reasons]
                    break
            if not reasons and len(g):
                worst = g.loc[g.daily_score.idxmax()]
                reasons = [x["feature"] for x in worst.reasons]
            fb.top_reasons = reasons[:3]
            out.append(fb)
        return out

    def learn(self, scenarios: list[Scenario], feedback: list[Feedback]) -> None:
        # The built-in yardstick stays fixed so rounds are comparable. Srushti's defender
        # overrides this to retrain on missed scenarios (see docs/redteam-contract.md).
        return None
