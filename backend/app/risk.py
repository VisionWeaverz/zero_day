"""Risk engine: attack-chain scoring, 30-day risk memory, data-at-risk, alerts."""

from __future__ import annotations

import math

import pandas as pd

from app import config
from app.detect import rule_hits

# Kill-chain order. A day that walks several of these in a row scores far above any single step.
STAGES = ["initial_access", "persistence", "collection", "staging", "exfiltration"]
STAGE_LABEL = {
    "initial_access": "Odd login",
    "persistence": "Mail forwarding",
    "collection": "Mass / unlinked access",
    "staging": "Zip",
    "exfiltration": "Sent outside",
}
# The model only adds risk once a day is clearly unusual for the peer group (ml_score > 40).
ML_FLOOR, ML_WEIGHT = 40, 0.5


def severity(score: float) -> str:
    if score >= 85:
        return "critical"
    if score >= 65:
        return "high"
    if score >= 50:
        return "medium"
    return "low"


def chain_multiplier(stages: set[str]) -> float:
    n = len(stages)
    return 1.5 if n >= 4 else 1.3 if n == 3 else 1.0


def daily_score(ml_score: float, hits: list[dict]) -> float:
    stages = {h["stage"] for h in hits}
    base = ML_WEIGHT * max(ml_score - ML_FLOOR, 0) + sum(h["points"] for h in hits)
    # Saturating curve: each extra signal still raises the score, but it never passes 100.
    score = 100 * (1 - math.exp(-base * chain_multiplier(stages) / 60))
    if any(h["rule_id"] == "canary" for h in hits):
        score = max(score, 90)  # canary hits are near-certain
    return round(score, 1)


def score_days(scored: pd.DataFrame) -> pd.DataFrame:
    df = scored.copy()
    df["hits"] = [rule_hits(r) for _, r in df.iterrows()]
    df["daily_score"] = [daily_score(m, h) for m, h in zip(df.ml_score, df.hits)]
    df["cumulative_risk"] = _cumulative(df)
    return df


def _cumulative(df: pd.DataFrame) -> list[float]:
    """Decayed 30-day memory so small daily leaks add up. Saturates towards 100."""
    out = pd.Series(0.0, index=df.index)
    for _, g in df.sort_values("day").groupby("user_id"):
        days = pd.to_datetime(g.day)
        for idx, today in zip(g.index, days):
            age = (today - days).dt.days
            window = (age >= 0) & (age < 30)
            s = (g.daily_score[window] * 0.5 ** (age[window] / config.RISK_HALF_LIFE_DAYS)).sum()
            out[idx] = round(100 * (1 - math.exp(-s / 150)), 1)
    return out.tolist()


def data_at_risk(days: pd.DataFrame, end_day=None) -> pd.DataFrame:
    """What each person has pulled in the last 30 days that they had no work reason to."""
    d = days
    if end_day is not None:
        d = d[(pd.to_datetime(d.day) > pd.Timestamp(end_day) - pd.Timedelta(days=30))]
    agg = d.groupby("user_id").agg(
        records_at_risk=("unlinked_records", "sum"),
        canary_hits=("canary_hits", "sum"),
        mb_sent_out=("ext_attach_mb", "sum"),
        records_total=("records", "sum"),
    )
    agg["mb_sent_out"] = agg.mb_sent_out.round(1)
    return agg.reset_index()


def build_alerts(days: pd.DataFrame, employees: pd.DataFrame) -> pd.DataFrame:
    emp = employees.set_index("user_id")
    rows = []

    def row(r, kind: str, score: float):
        stages = sorted({h["stage"] for h in r.hits}, key=STAGES.index)
        e = emp.loc[r.user_id]
        return {
            "alert_id": f"A-{r.user_id}-{r.day.isoformat()}-{kind}",
            "user_id": r.user_id, "pseudonym": e.pseudonym, "role": e.role, "branch": e.branch,
            "day": r.day.isoformat(), "kind": kind, "score": round(score, 1),
            "severity": severity(score), "daily_score": r.daily_score,
            "cumulative_risk": r.cumulative_risk, "ml_score": r.ml_score,
            "stages": stages, "mitre": sorted({h["mitre"] for h in r.hits}),
            "rules": r.hits, "reasons": r.reasons, "status": "open",
            "title": _title(kind, stages, r.hits),
        }

    for r in days[days.daily_score >= config.ALERT_CHAIN_THRESHOLD].itertuples():
        kind = "attack_chain" if len({h["stage"] for h in r.hits}) >= 3 else "anomaly"
        if kind == "anomaly" and r.daily_score < config.ALERT_DAILY_THRESHOLD:
            continue  # medium days still feed the 30-day memory below
        rows.append(row(r, kind, r.daily_score))

    flagged_days = {(a["user_id"], a["day"]) for a in rows}
    slow = days[days.cumulative_risk >= config.ALERT_CUMULATIVE_THRESHOLD]
    for uid, g in slow.groupby("user_id"):
        r = g.sort_values("day").iloc[-1]
        if (uid, r.day.isoformat()) in flagged_days:
            continue
        rows.append(row(r, "low_and_slow", r.cumulative_risk))

    cols = ["alert_id", "user_id", "pseudonym", "role", "branch", "day", "kind", "score", "severity",
            "daily_score", "cumulative_risk", "ml_score", "stages", "mitre", "rules", "reasons",
            "status", "title"]
    return pd.DataFrame(rows, columns=cols).sort_values("score", ascending=False).reset_index(drop=True)


def _title(kind: str, stages: list[str], hits: list[dict]) -> str:
    if kind == "attack_chain":
        return "Attack chain: " + " → ".join(STAGE_LABEL[s] for s in stages)
    if kind == "low_and_slow":
        return "Low-and-slow leak building over 30 days"
    if hits:
        return max(hits, key=lambda h: h["points"])["title"]
    return "Unusual activity for this person and role"
