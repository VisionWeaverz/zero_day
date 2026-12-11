"""Detection engine: unsupervised Isolation Forest + need-to-know/canary rules + reasons.

No labels needed. SHAP explains which features pushed a day towards "anomalous";
if SHAP is not installed we fall back to how far each feature is from the person's own median.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

from app.features import FEATURES

try:  # SHAP is optional: heavy install, and the fallback is good enough for a demo.
    import shap  # type: ignore
except Exception:  # pragma: no cover
    shap = None


@dataclass(frozen=True)
class Rule:
    rule_id: str
    title: str
    stage: str  # attack-chain stage, see risk.STAGES
    mitre: str
    points: int


RULES = {
    "suspicious_login": Rule("suspicious_login", "Login from new device and city outside hours",
                             "initial_access", "T1078 Valid Accounts", 25),
    "forward_rule": Rule("forward_rule", "Mailbox rule forwards mail outside the bank",
                         "persistence", "T1114.003 Email Forwarding Rule", 25),
    "need_to_know": Rule("need_to_know", "Customer records opened with no work link",
                         "collection", "T1213 Data from Information Repositories", 20),
    "canary": Rule("canary", "Canary customer record opened",
                   "collection", "T1213 Data from Information Repositories (canary)", 60),
    "archive": Rule("archive", "Data zipped for transfer",
                    "staging", "T1560 Archive Collected Data", 15),
    "external_send": Rule("external_send", "Attachments emailed outside the bank",
                          "exfiltration", "T1048 Exfiltration Over Alternative Protocol", 15),
}


def rule_hits(row: pd.Series) -> list[dict]:
    """Return the rules a single user-day trips, with points scaled by volume."""
    hits = []

    def hit(rule_id: str, points: float, evidence: str):
        r = RULES[rule_id]
        hits.append({"rule_id": r.rule_id, "title": r.title, "stage": r.stage, "mitre": r.mitre,
                     "points": int(min(points, 60)), "evidence": evidence})

    if row.new_device_logins and row.new_city_logins and row.offhours_logins:
        hit("suspicious_login", 25, f"{int(row.new_device_logins)} login(s) from a new device and city off-hours")
    if row.forward_rules:
        hit("forward_rule", 25, f"{int(row.forward_rules)} forwarding rule(s) to an outside address")
    if row.unlinked_records >= 20:
        hit("need_to_know", 10 + min(row.unlinked_records / 25, 30),
            f"{int(row.unlinked_records)} records opened with no loan, ticket or branch link")
    if row.canary_hits:
        hit("canary", 60, f"{int(row.canary_hits)} canary record(s) opened")
    if row.archives:
        hit("archive", 15, f"{int(row.archives)} zip archive(s) created or sent")
    if row.ext_attach_mb >= 1:
        hit("external_send", 5 + row.ext_attach_mb, f"{row.ext_attach_mb:.1f} MB attached to outside emails")
    return hits


def train_and_score(feats: pd.DataFrame, seed: int = 42) -> pd.DataFrame:
    """Fit one Isolation Forest per peer group (role) and add ml_score (0-100) and reasons.

    Per-role models are the peer-group baseline: an IT admin's late logins are normal for
    admins, but not for tellers. Small groups fall back to one model for everyone.
    """
    cols = list(FEATURES)
    out = feats.copy()
    out["ml_score"] = 0.0
    out["reasons"] = [[] for _ in range(len(out))]
    groups = [g for _, g in feats.groupby("role")] if feats.role.value_counts().min() >= 50 else [feats]
    for g in groups:
        X = g[cols].to_numpy(dtype=float)
        model = IsolationForest(n_estimators=200, contamination="auto", random_state=seed)
        model.fit(X)
        raw = -model.score_samples(X)  # higher = more anomalous
        p50, top = np.percentile(raw, 50), np.percentile(raw, 99.9)
        out.loc[g.index, "ml_score"] = np.clip((raw - p50) / max(top - p50, 1e-9) * 100, 0, 100).round(1)
        out.loc[g.index, "reasons"] = pd.Series(_reasons(g, model, X, cols), index=g.index)
    return out


def _reasons(feats: pd.DataFrame, model, X: np.ndarray, cols: list[str]) -> list[list[dict]]:
    # The person's own usual value, for sentences like "1,200 records vs usual 24".
    usual = feats.groupby("user_id")[cols].median()
    contrib = None
    if shap is not None:
        try:
            contrib = -shap.TreeExplainer(model).shap_values(X)  # flip: positive = more anomalous
        except Exception:  # pragma: no cover
            contrib = None
    if contrib is None:
        std = feats[cols].std().replace(0, 1).to_numpy()
        base = usual.loc[feats.user_id].to_numpy()
        contrib = (X - base) / std

    out = []
    for i, uid in enumerate(feats.user_id):
        order = np.argsort(-contrib[i])[:3]
        items = []
        for j in order:
            if contrib[i, j] <= 0:
                continue
            col = cols[j]
            value, typical = X[i, j], usual.at[uid, col]
            if value <= typical:
                continue
            items.append({"feature": col, "label": FEATURES[col], "value": _fmt(value),
                          "usual": _fmt(typical), "weight": round(float(contrib[i, j]), 3),
                          "text": f"{_fmt(value)} {FEATURES[col]} vs usual {_fmt(typical)}"})
        out.append(items)
    return out


def _fmt(v: float) -> str:
    return f"{int(v):,}" if float(v).is_integer() else f"{v:,.1f}"


def explainer_name() -> str:
    return "shap" if shap is not None else "baseline-deviation"
