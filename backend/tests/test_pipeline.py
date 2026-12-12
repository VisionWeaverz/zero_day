from app.detect import rule_hits
from app.risk import daily_score

import pandas as pd


def test_bob_takeover_is_top_critical_chain(state):
    top = state.alerts.iloc[0]
    assert top.user_id == state.data.scenarios["bob_mailbox_takeover"]
    assert top.kind == "attack_chain"
    assert top.severity == "critical"
    assert {"initial_access", "persistence", "collection", "exfiltration"} <= set(top.stages)
    assert any(r["rule_id"] == "canary" for r in top.rules)
    assert top.reasons, "alert should explain itself"


def test_low_and_slow_found_by_30_day_memory(state):
    slow = state.data.scenarios["low_and_slow"]
    hit = state.alerts[(state.alerts.user_id == slow) & (state.alerts.kind == "low_and_slow")]
    assert len(hit) == 1
    # No single day was loud enough on its own.
    assert state.days[state.days.user_id == slow].daily_score.max() < 65


def test_few_false_alerts(state):
    planted = set(state.data.scenarios.values())
    assert len(set(state.alerts.user_id) - planted) <= 2


def test_chain_scores_above_single_step():
    one = rule_hits(pd.Series({"new_device_logins": 1, "new_city_logins": 1, "offhours_logins": 1,
                               "forward_rules": 0, "unlinked_records": 0, "canary_hits": 0,
                               "archives": 0, "ext_attach_mb": 0}))
    many = rule_hits(pd.Series({"new_device_logins": 1, "new_city_logins": 1, "offhours_logins": 1,
                                "forward_rules": 1, "unlinked_records": 500, "canary_hits": 0,
                                "archives": 1, "ext_attach_mb": 0}))
    assert daily_score(0, many) > daily_score(0, one) + 40


def test_data_at_risk_counts_unlinked_records(state):
    bob = state.data.scenarios["bob_mailbox_takeover"]
    row = state.at_risk.set_index("user_id").loc[bob]
    assert row.records_at_risk >= 1200
    assert row.canary_hits >= 1


def test_two_planted_high_cases_stay_high(state):
    """A snooping teller and a leaving loan officer: serious, but below the critical cases."""
    sev = state.alerts.groupby("user_id").severity.first()
    for key in ("snooping_teller", "leaving_officer"):
        assert sev[state.data.scenarios[key]] == "high", key
    assert sev[state.data.scenarios["bob_mailbox_takeover"]] == "critical"
