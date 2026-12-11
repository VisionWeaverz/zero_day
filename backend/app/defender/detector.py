"""Tier 0 (streaming rules, every event) and Tier 1 (Isolation Forest, only on trigger).

Per account we keep running counters over its event stream: today's reads, today's unexplained
reads, 7-day reads, 30-day unexplained reads, MB out today and over 30 days, and so on. Counters
do not depend on the policy, so they are computed once per account and every policy (the learner
tries several) is just a different set of limits on the same counters.

A rule fires at the exact event that crosses its limit. That event's timestamp is when the
defender acts, so ``detected_at`` is a real streaming time, not the end of a batch day.

Tier 1 wakes only for account-days where a Tier 0 rule fired: it scores that day so far with a
per-role Isolation Forest trained on normal history. Its score adds at most ``ML_MAX_BONUS``
points of risk. The number of such wake-ups is the "AI wake-ups" counter on the dashboard.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

from app.defender.policy import Policy
from app.features import FEATURES, tag_events, user_day_features
from app.synth import Dataset

OFF_HOURS = (7, 21)
ML_FLOOR, ML_WEIGHT, ML_MAX_BONUS = 40.0, 0.5, 25.0
BASELINE_DAYS = 15  # history used for personal baselines; later days are judged out of sample


@dataclass(frozen=True)
class Rule:
    rule_id: str
    title: str
    stage: str
    points: int


# rule ids shared with the framework's pipeline keep the same meaning, so the attacker's
# feedback is comparable across defenders.
RULES: dict[str, Rule] = {r.rule_id: r for r in [
    Rule("canary", "Canary customer record opened", "collection", 100),
    Rule("forward_rule", "Mailbox rule forwards mail outside the bank", "persistence", 40),
    Rule("suspicious_login", "Login from a device this account never used", "initial_access", 25),
    Rule("new_location", "Login from a city this account never used", "initial_access", 15),
    # Both on the same day is the classic stolen-session pattern (BEC), not just a trip or a new laptop.
    Rule("takeover_login", "New device and new city on the same day (likely stolen login)", "initial_access", 30),
    Rule("offhours_login", "Login outside 07:00-21:00 (unusual for this account)", "initial_access", 10),
    Rule("need_to_know", "Records opened today with no work link", "collection", 25),
    Rule("data_at_risk_30d", "30-day unexplained records over the limit", "collection", 35),
    Rule("volume_day", "Records today far above this account's normal", "collection", 25),
    Rule("volume_7d", "Records this week far above this account's normal", "collection", 25),
    Rule("fake_ticket", "Reads cite tickets that do not exist", "collection", 30),
    Rule("archive", "Data zipped for transfer", "staging", 15),
    Rule("external_send", "Attachments mailed outside the bank", "exfiltration", 20),
    Rule("download_volume", "Downloads far above this account's normal", "exfiltration", 20),
    Rule("outbound_30d", "30-day data out far above this account's normal", "exfiltration", 20),
]}


@dataclass
class Baseline:
    """What normal looks like for one account, from its clean history."""

    devices: set[str]
    cities: set[str]
    p95_day_reads: float
    max_7d_reads: float
    p95_day_dl_mb: float
    out_30d_mb: float
    offhours_normal: bool  # e.g. admins with maintenance windows


@dataclass
class Account:
    """One account's event stream with every counter precomputed (policy independent)."""

    user_id: str
    role: str
    ts: np.ndarray  # datetime64
    day: np.ndarray  # datetime64[D]
    c: dict[str, np.ndarray]  # counter name -> value after each event
    feats: np.ndarray  # Tier 1 feature vector after each event (day so far)
    base: Baseline
    ml_cache: dict[int, float] = field(default_factory=dict)


def _norm_events(ev: pd.DataFrame) -> pd.DataFrame:
    ev = ev.copy()
    ev["ts"] = pd.to_datetime(ev.ts)
    if "ticket_ref" not in ev:
        ev["ticket_ref"] = None
    for col in ("records", "bytes"):
        ev[col] = pd.to_numeric(ev[col], errors="coerce").fillna(0)
    ev["external"] = ev.external.fillna(False).astype(bool)
    return ev.sort_values("ts", kind="stable").reset_index(drop=True)


class Detector:
    """Built once per synthetic bank. Holds baselines, link tables and the Tier 1 models."""

    def __init__(self, data: Dataset, exclude: set[str], seed: int = 42,
                 tickets: set[str] | None = None, baseline_days: int = BASELINE_DAYS):
        self.data = data
        # Baselines come from the first part of the history only; the rest is judged out of sample.
        self.judge_from = datetime.combine(data.start + timedelta(days=baseline_days), datetime.min.time())
        self.seed = seed
        self.tickets = tickets or set()  # the synthetic bank has no ticket system yet: none exist
        self.emp = data.employees.set_index("user_id")
        self.canaries = set(data.customers.loc[data.customers.canary, "customer_id"])
        self.links = data.relationships.groupby("user_id").customer_id.apply(set).to_dict()
        self.base_events = _norm_events(data.events)
        self.by_user = {u: g for u, g in self.base_events.groupby("user_id")}
        self.normal_users = sorted(set(self.emp.index) - exclude)
        self.baselines = {u: self._baseline(u) for u in self.emp.index}
        self._train_tier1(exclude)
        self._base_accounts: dict[str, Account] = {}

    # ----------------------------------------------------------------- baselines and Tier 1
    def _baseline(self, uid: str) -> Baseline:
        e = self.by_user.get(uid, self.base_events.iloc[:0])
        e = e[e.ts < self.judge_from]
        emp = self.emp.loc[uid]
        logon = e[e.event_type == "logon"]
        reads = e[e.event_type == "record_access"].groupby(e.ts.dt.date).records.sum()
        days = pd.date_range(self.data.start, self.judge_from - timedelta(days=1), freq="D").date
        daily = reads.reindex(days, fill_value=0)
        dl = e[e.event_type == "file_download"].groupby(e.ts.dt.date).bytes.sum() / 1e6
        ext = e[(e.event_type == "email_send") & e.external & e.attachment.notna()].bytes.sum() / 1e6
        hours = logon.ts.dt.hour
        offh = int(((hours < OFF_HOURS[0]) | (hours >= OFF_HOURS[1])).sum())
        return Baseline(
            devices=set(logon.device) | {emp.usual_device},
            cities=set(logon.city) | {emp.home_city},
            p95_day_reads=float(np.percentile(daily[daily > 0], 95)) if (daily > 0).any() else 1.0,
            max_7d_reads=float(daily.rolling(7, min_periods=1).sum().max() or 1.0),
            p95_day_dl_mb=float(np.percentile(dl, 95)) if len(dl) else 1.0,
            out_30d_mb=float(dl.sum() + ext) * 30 / max(len(days), 1) or 1.0,  # scaled to 30 days
            offhours_normal=offh >= 3,
        )

    def _train_tier1(self, exclude: set[str]) -> None:
        d = self.data
        tagged = tag_events(d.events, d.employees, d.customers, d.relationships)
        feats = user_day_features(tagged, d.employees)
        feats = feats[~feats.user_id.isin(exclude)]
        self.cols = list(FEATURES)
        self.peer_median = feats[feats.records > 0].groupby("role").records.median().to_dict()
        self.models: dict[str, tuple[IsolationForest, float, float]] = {}
        for role, g in feats.groupby("role"):
            X = g[self.cols].to_numpy(dtype=float)
            m = IsolationForest(n_estimators=150, contamination="auto", random_state=self.seed).fit(X)
            raw = -m.score_samples(X)
            self.models[role] = (m, float(np.percentile(raw, 50)), float(np.percentile(raw, 99.9)))

    def ml_score(self, acc: Account, i: int) -> float:
        """Tier 1: called only when a Tier 0 rule fired at event i. Cached per event."""
        if i not in acc.ml_cache:
            m, p50, top = self.models[acc.role]
            raw = -m.score_samples(acc.feats[i:i + 1])[0]
            acc.ml_cache[i] = float(np.clip((raw - p50) / max(top - p50, 1e-9) * 100, 0, 100))
        return acc.ml_cache[i]

    # ----------------------------------------------------------------- counters
    def account(self, uid: str, extra: list[dict] | None = None) -> Account:
        """The account's stream (normal history + any injected attack events) with counters."""
        if not extra and uid in self._base_accounts:
            return self._base_accounts[uid]
        ev = self.by_user.get(uid, self.base_events.iloc[:0])
        if extra:
            add = _norm_events(pd.DataFrame(extra))
            ev = pd.concat([ev, add[[c for c in ev.columns if c in add.columns]]], ignore_index=True)
            ev = ev.sort_values("ts", kind="stable").reset_index(drop=True)
        acc = self._build(uid, ev)
        if not extra:
            self._base_accounts[uid] = acc
        return acc

    def _build(self, uid: str, ev: pd.DataFrame) -> Account:
        b = self.baselines[uid]
        role = str(self.emp.at[uid, "role"])
        links = self.links.get(uid, set())
        et = ev.event_type.to_numpy()
        read = et == "record_access"
        n_rec = np.where(read, ev.records.to_numpy().clip(min=1), 0).astype(float)
        cust = ev.customer_id.to_numpy()
        canary = read & np.array([c in self.canaries for c in cust])
        linked = np.array([c in links for c in cust])
        unl = read & ~linked & ~canary
        tref = ev.ticket_ref.to_numpy()
        fake_t = read & np.array([bool(t) and t == t and t not in self.tickets for t in tref])
        logon = et == "logon"
        hour = ev.ts.dt.hour.to_numpy()
        offh = logon & ((hour < OFF_HOURS[0]) | (hour >= OFF_HOURS[1]))
        newdev = logon & ~np.isin(ev.device.to_numpy(), list(b.devices))
        newcity = logon & ~np.isin(ev.city.to_numpy(), list(b.cities))
        ext = (et == "email_send") & ev.external.to_numpy()
        att = ev.attachment.fillna("").astype(str).to_numpy()
        mb = ev.bytes.to_numpy(dtype=float) / 1e6
        ext_mb = np.where(ext & (att != ""), mb, 0.0)
        dl_mb = np.where(et == "file_download", mb, 0.0)
        arch = (et == "archive_create") | (ext & np.char.endswith(att.astype(str), ".zip"))
        fwd = (et == "mail_rule") & ev.external.to_numpy()

        day = ev.ts.dt.floor("D")
        per_event = pd.DataFrame({
            "reads": n_rec, "unl": unl * n_rec, "fake": fake_t.astype(float), "canary": canary.astype(float),
            "logon": logon.astype(float), "offh": offh.astype(float), "newdev": newdev.astype(float),
            "newcity": newcity.astype(float), "ext": ext.astype(float), "ext_mb": ext_mb, "dl_mb": dl_mb,
            "arch": arch.astype(float), "fwd": fwd.astype(float), "out_mb": ext_mb + dl_mb,
        })
        daily = per_event.groupby(day.to_numpy()).cumsum()
        c = {f"day_{k}": daily[k].to_numpy() for k in per_event.columns}
        roll = per_event[["reads", "unl", "out_mb"]].set_index(ev.ts)
        c["r7_reads"] = roll.reads.rolling("7D").sum().to_numpy()
        c["r30_unl"] = roll.unl.rolling("30D").sum().to_numpy()
        c["r30_out_mb"] = roll.out_mb.rolling("30D").sum().to_numpy()

        peer = max(self.peer_median.get(role, 1.0), 1.0)
        feats = np.column_stack([
            c["day_logon"], c["day_offh"], c["day_newdev"], c["day_newcity"], c["day_reads"], c["day_unl"],
            c["day_reads"] / peer, c["day_canary"], c["day_ext"], c["day_ext_mb"], c["day_arch"],
            c["day_fwd"], c["day_dl_mb"],
        ])
        assert feats.shape[1] == len(self.cols)
        return Account(uid, role, ev.ts.to_numpy(), day.to_numpy().astype("datetime64[D]"), c, feats, b)

    # ----------------------------------------------------------------- rules under a policy
    def conditions(self, acc: Account, p: Policy) -> dict[str, np.ndarray]:
        c, b = acc.c, acc.base
        return {
            "canary": c["day_canary"] >= 1,
            "forward_rule": c["day_fwd"] >= 1,
            "suspicious_login": c["day_newdev"] >= 1,
            "new_location": c["day_newcity"] >= 1,
            "takeover_login": (c["day_newdev"] >= 1) & (c["day_newcity"] >= 1),
            "offhours_login": (c["day_offh"] >= 1) & (not b.offhours_normal),
            "need_to_know": c["day_unl"] >= p.unlinked_day,
            "data_at_risk_30d": c["r30_unl"] >= p.unlinked_30d,
            "volume_day": c["day_reads"] >= max(p.vol_day_mult * b.p95_day_reads, p.vol_floor),
            "volume_7d": c["r7_reads"] >= p.vol_7d_mult * b.max_7d_reads,
            "fake_ticket": c["day_fake"] >= p.fake_ticket_day,
            "archive": c["day_arch"] >= 1,
            "external_send": c["day_ext_mb"] >= p.ext_mb_day,
            "download_volume": c["day_dl_mb"] >= max(p.dl_day_mult * b.p95_day_dl_mb, p.dl_floor_mb),
            "outbound_30d": c["r30_out_mb"] >= p.out_30d_mult * b.out_30d_mb,
        }

    def judge(self, acc: Account, p: Policy, since: datetime | None = None) -> "Verdict":
        """Walk the stream: first fire of each rule, Tier 1 on trigger days, risk over time."""
        start = 0 if since is None else int(np.searchsorted(acc.ts, np.datetime64(since), side="left"))
        conds = self.conditions(acc, p)
        first: dict[str, int] = {}
        any_fire = np.zeros(len(acc.ts), dtype=bool)
        for rid, m in conds.items():
            m = np.asarray(m, dtype=bool)
            if m.shape == ():  # scalar False from offhours_normal
                continue
            m = m.copy()
            m[:start] = False
            if m.any():
                first[rid] = int(np.argmax(m))
                any_fire |= m
        # Tier 1 wake-ups: the first trigger event of each account-day.
        trig_days = acc.day[any_fire]
        wake_idx = []
        if len(trig_days):
            _, pos = np.unique(trig_days, return_index=True)
            wake_idx = sorted(int(np.flatnonzero(any_fire)[k]) for k in pos)
        ml = {i: self.ml_score(acc, i) for i in wake_idx}

        steps = sorted(set(first.values()) | set(ml))
        risk_at: list[tuple[int, float]] = []
        best_ml = 0.0
        for i in steps:
            if i in ml:
                best_ml = max(best_ml, ml[i])
            pts = sum(RULES[r].points for r, j in first.items() if j <= i)
            bonus = min(ML_WEIGHT * max(best_ml - ML_FLOOR, 0), ML_MAX_BONUS)
            risk_at.append((i, min(pts + bonus, 100.0)))
        alert_i = next((i for i, r in risk_at if r >= p.alert_points), None)
        watch_i = next((i for i, r in risk_at if r >= p.watch_points), None)
        return Verdict(acc, first, wake_idx, ml, risk_at, alert_i, watch_i)


@dataclass
class Verdict:
    acc: Account
    first: dict[str, int]  # rule -> event index of first fire
    wake_idx: list[int]  # Tier 1 wake-ups (one per triggered account-day)
    ml: dict[int, float]
    risk_at: list[tuple[int, float]]
    alert_i: int | None
    watch_i: int | None

    @property
    def max_risk(self) -> float:
        return max((r for _, r in self.risk_at), default=0.0)

    def ts(self, i: int) -> str:
        return pd.Timestamp(self.acc.ts[i]).isoformat()

    def rules_before(self, i: int | None) -> list[str]:
        return sorted(r for r, j in self.first.items() if i is None or j <= i)
