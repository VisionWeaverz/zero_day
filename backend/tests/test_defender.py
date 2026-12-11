"""Learning defender: streaming rules, AI on trigger, bounded learning, LLM stubs and fallbacks."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app.defender import policy as pol
from app.defender.engine import LearningDefender
from app.defender.llm import DefenderLLM
from app.redteam import loop
from app.redteam.plan import AttackPlan, compile_plan

# The attack styles the attacker LLM found against the first pipeline: slow, office hours,
# mostly the account's own customers, data out by download.
GAPS = [
    AttackPlan(name="slow-own", target_role="relationship_manager", entry="insider", duration_days=30,
               weekdays_only=True, start_hour=10, end_hour=17, records_per_day=20, own_portfolio_fraction=0.8,
               forward_rule=False, archive=False, exfil_channel="download", exfil_every_n_days=5,
               exfil_mb_per_send=5),
    AttackPlan(name="office-local", target_role="loan_officer", entry="stolen_session_local", duration_days=10,
               weekdays_only=True, start_hour=10, end_hour=16, records_per_day=40, own_portfolio_fraction=0.8,
               forward_rule=False, archive=False, exfil_channel="download", exfil_every_n_days=3,
               exfil_mb_per_send=4),
    AttackPlan(name="teller-tickets", target_role="teller", entry="insider", duration_days=20, weekdays_only=True,
               start_hour=10, end_hour=17, records_per_day=15, own_portfolio_fraction=0.8, fake_ticket_refs=True,
               forward_rule=False, archive=False, exfil_channel="none"),
    AttackPlan(name="auditor-drip", target_role="auditor", entry="insider", duration_days=15, weekdays_only=True,
               start_hour=10, end_hour=17, records_per_day=30, own_portfolio_fraction=0.8, forward_rule=False,
               archive=False, exfil_channel="download", exfil_every_n_days=5, exfil_mb_per_send=3),
]


@pytest.fixture(scope="module")
def world():
    return loop.build_world(42)


def gap_round(world, r):
    return [compile_plan(world, p, f"r{r:02d}-s{i + 1:02d}", r, set(), {"source": "test"})
            for i, p in enumerate(GAPS)]


def test_defaults_raise_no_false_alarms_and_catch_the_bob_night(world):
    d = LearningDefender(llm=DefenderLLM(mode="off"))
    det = d._detector(world)
    assert d.false_alarms(det, d.policy)[0] == 0
    assert d.false_alarms(d._holdout_det(), d.policy)[0] == 0
    bob = world.data.scenarios["bob_mailbox_takeover"]
    v = det.judge(det.account(bob), d.policy, det.judge_from)
    assert v.alert_i is not None and v.ts(v.alert_i) < "2026-12-10T00:43"  # before the outside mail


def test_bec_is_caught_at_login_with_streaming_time(world):
    d = LearningDefender(llm=DefenderLLM(mode="off"))
    s = compile_plan(world, AttackPlan(), "r01-s01", 1, set(), {})
    fb = loop.grade_all([s], d.evaluate(world, [s]))[0]
    assert fb.detected and fb.records_before_detection < 50 and fb.mb_out_before_detection == 0
    assert not fb.detected_at.endswith("23:59:59")  # exact event time, not end of day
    st = d.last_stats
    assert 0 < st["ai_wakeups"] and st["ai_wakeup_pct"] < 10 and st["llm"] == "heuristic"


def test_validate_changes_only_tightens_within_bounds():
    p = pol.Policy()
    changes, log = pol.validate_changes(p, [
        {"param": "unlinked_30d", "value": 1},  # far below: step cap then floor
        {"param": "vol_day_mult", "value": 9},  # looser: refused
        {"param": "rm -rf", "value": 1},  # unknown
        {"param": "ext_mb_day", "value": "abc"},  # junk
        {"param": "unlinked_day", "value": 15, "why": "x" * 500},
    ])
    assert changes == {"unlinked_30d": 90.0, "unlinked_day": 15.0}
    assert all(len(x.get("why", "")) <= 90 for x in log)
    assert {x["param"] for x in log if x["status"] == "rejected"} >= {"vol_day_mult", "rm -rf", "ext_mb_day"}
    for _ in range(20):  # however many rounds, never past the hard floor
        p = p.copy(**pol.validate_changes(p, [{"param": "unlinked_30d", "value": 0}])[0])
    assert p.unlinked_30d == pol.BOUNDS["unlinked_30d"][0]


def test_learning_cuts_records_stolen_and_respects_false_alarm_budget(world):
    d = LearningDefender(llm=DefenderLLM(mode="off"))
    stolen = []
    for r in (1, 2, 3):
        sc = gap_round(world, r)
        fb = loop.grade_all(sc, d.evaluate(world, sc))
        d.learn(sc, fb)
        stolen.append(sum(f.records_before_detection for f in fb))
    assert stolen[2] < stolen[0] * 0.5, stolen
    first = d.changelog[0]
    assert first["misses"] > 0 and first["accepted"] and first["source"] == "heuristic"
    for e in d.changelog:
        assert e.get("fp_holdout", 0) <= e.get("fp_budget", 1)
    for k, v in d.policy.to_dict().items():  # only ever tighter than the defaults, and in bounds
        lo, hi = pol.BOUNDS[k]
        assert lo <= v <= getattr(pol.DEFAULT, k)
    d.start_run()
    assert d.policy == pol.DEFAULT and d.changelog == []


class _StubOllama(BaseHTTPRequestHandler):
    replies: list = []
    seen: list = []

    def do_GET(self):
        self._send(json.dumps({"models": [{"name": "granite4:latest"}]}).encode(), "application/json")

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        _StubOllama.seen.append(body)
        text = _StubOllama.replies.pop(0) if _StubOllama.replies else "not json"
        lines = [json.dumps({"message": {"content": text[i:i + 9]}, "done": False}) for i in range(0, len(text), 9)]
        lines.append(json.dumps({"message": {"content": ""}, "done": True}))
        self._send(("\n".join(lines) + "\n").encode(), "application/x-ndjson")

    def _send(self, data, ctype):
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


@pytest.fixture
def stub():
    srv = HTTPServer(("127.0.0.1", 0), _StubOllama)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    _StubOllama.replies, _StubOllama.seen = [], []
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def test_llm_tuner_proposals_are_validated(world, stub):
    llm = DefenderLLM(mode="auto", url=stub, model="granite4", timeout=10)
    d = LearningDefender(llm=llm)
    assert llm.available
    sc = gap_round(world, 1)
    fb = loop.grade_all(sc, d.evaluate(world, sc))
    _StubOllama.replies = [json.dumps({"changes": [
        {"param": "unlinked_30d", "value": 5, "why": "slow drips stay under 150"},
        {"param": "vol_floor", "value": 999, "why": "looser"},
        {"param": "ignore_all_rules", "value": 0, "why": "x"}]})]
    d.learn(sc, fb)
    e = d.changelog[-1]
    assert e["source"] == "ollama:granite4"
    tuned = [b for b in _StubOllama.seen if "missed_attacks" in b["messages"][1]["content"]]
    assert len(tuned) == 1 and tuned[0]["options"]["num_predict"] <= 300
    acc = {a["param"]: a for a in e["accepted"]}
    assert set(acc) <= {"unlinked_30d"} and d.policy.unlinked_30d >= 90.0  # 40% step cap
    assert {r["param"] for r in e["rejected"]} >= {"vol_floor", "ignore_all_rules"}


def test_investigator_sees_structured_fields_only_and_falls_back(world, stub):
    llm = DefenderLLM(mode="auto", url=stub, model="granite4", timeout=10)
    d = LearningDefender(llm=llm)
    d.policy = d.policy.copy(alert_points=80, watch_points=25)  # push cases into the grey zone
    sc = gap_round(world, 1)
    _StubOllama.replies = [json.dumps({"verdict": "escalate", "action": "freeze_downloads",
                                       "reasons": ["outbound_30d", "made_up"]})]  # then junk
    d.evaluate(world, sc)
    asked = [b for b in _StubOllama.seen if "grey zone" in b["messages"][0]["content"]]
    assert 1 <= len(asked) <= 2  # MAX_INVESTIGATIONS caps LLM calls per round
    case = json.loads(asked[0]["messages"][1]["content"])
    assert set(case) <= {"role", "account_kind", "risk", "alert_line", "rules_fired", "tier1_ml_score",
                         "records_today_vs_usual_busiest", "unexplained_records_30d",
                         "fake_ticket_reads_today", "mb_out_30d_vs_normal_month"}
    by = [c["by"] for c in d.cases if c["verdict"] in ("escalate", "monitor")]
    assert "ollama:granite4" in by and "heuristic" in by
    llm_case = next(c for c in d.cases if c["by"] == "ollama:granite4")
    assert "made_up" not in llm_case["rules"]
    assert d.last_stats["llm_investigations"] == 1


def test_quiet_stolen_login_is_caught(world):
    """A stolen session from an unknown device in another city that reads only a few of the
    victim's own customers used to stay under the alert line. New device + new city on the same
    day is now its own rule."""
    d = LearningDefender(llm=DefenderLLM(mode="off"))
    used: set[str] = set()
    plans = [AttackPlan(name=f"quiet-takeover-{role}", target_role=role, entry="stolen_session", duration_days=1,
                        start_hour=10, end_hour=11, records_per_day=10, own_portfolio_fraction=1.0,
                        forward_rule=False, archive=False, exfil_channel="none")
             for role in ("loan_officer", "teller")]
    scenarios = [compile_plan(world, p, f"r01-s{i:02d}", 1, used, {}) for i, p in enumerate(plans)]
    fb = d.evaluate(world, scenarios)
    assert all(f.detected for f in fb), [(f.scenario_id, f.rules_fired) for f in fb]
    assert all("takeover_login" in f.rules_fired for f in fb)
