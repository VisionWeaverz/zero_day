"""Red-team attacker: plan validation, compiler, grading, Ollama backend (stubbed), full loop."""

import json
import threading
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app.redteam import loop
from app.redteam.attacker import Attacker, HeuristicBackend, History, OllamaBackend
from app.redteam.contract import EVENT_FIELDS, EVENT_TYPES, Feedback, Scenario, grade
from app.redteam.plan import AttackPlan, compile_plan, validate_plan


@pytest.fixture(scope="module")
def world():
    return loop.build_world(42)


def test_validate_plan_clamps_llm_junk():
    p = validate_plan({"records_per_day": 99999, "entry": "teleport", "target_role": "ceo",
                       "start_hour": 20, "end_hour": 3, "own_portfolio_fraction": "1.7",
                       "forward_rule": "yes", "name": "x<script>!", "extra": 1})
    assert p.records_per_day == 3000 and p.entry == "stolen_session" and p.target_role == "loan_officer"
    assert p.end_hour > p.start_hour and p.own_portfolio_fraction == 1.0 and p.forward_rule is True
    assert p.name == "xscript"


def test_compile_is_metadata_only_and_in_schema(world):
    plan = AttackPlan(name="t", target_role="teller", entry="insider", duration_days=5, weekdays_only=True,
                      start_hour=10, end_hour=17, records_per_day=30, own_portfolio_fraction=0.5,
                      fake_ticket_refs=True, forward_rule=False, archive=False,
                      exfil_channel="download", exfil_every_n_days=2, exfil_mb_per_send=3)
    s = compile_plan(world, plan, "r01-s01", 1, set(), {"backend": "test"})
    emp = world.data.employees.set_index("user_id").loc[s.target["user_id"]]
    assert emp.role == "teller" and s.target["user_id"] not in world.excluded_users
    assert all(set(e) == set(EVENT_FIELDS) and e["event_type"] in EVENT_TYPES for e in s.events)
    assert {e["device"] for e in s.events} == {emp.usual_device}  # insider uses own workstation
    reads = [e["customer_id"] for e in s.events if e["event_type"] == "record_access"]
    assert len(reads) == len(set(reads)) > 100  # each customer stolen once
    assert all(date.fromisoformat(e["ts"][:10]).weekday() < 5 for e in s.events)
    assert sum(e["event_type"] == "file_download" for e in s.events) == 3
    assert any(e["ticket_ref"] for e in s.events)
    json.dumps(s.to_dict())  # serialisable as-is


def test_grade_counts_only_records_before_detection():
    ev = [{"ts": f"2026-12-0{d}T10:00:00", "event_type": "record_access", "records": 1} for d in (1, 2, 3)]
    ev.append({"ts": "2026-12-03T11:00:00", "event_type": "email_send", "external": True,
               "attachment": "a.zip", "bytes": 5_000_000})
    s = Scenario("x", 1, {}, {}, {"start": "2026-12-01", "end": "2026-12-03"}, ev)
    f = grade(s, Feedback("x", True, detected_at="2026-12-02T23:59:59"))
    assert (f.records_opened_total, f.records_before_detection, f.mb_out_before_detection) == (3, 2, 0)
    f = grade(s, Feedback("x", False))
    assert f.records_before_detection == 3 and f.mb_out_total == 5.0


class _StubOllama(BaseHTTPRequestHandler):
    replies: list = []  # one reply per call; a reply is the plan text, streamed in small chunks
    seen: list = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        _StubOllama.seen.append(body)
        text = _StubOllama.replies.pop(0) if _StubOllama.replies else "{}"
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.end_headers()
        for i in range(0, len(text), 7):
            self.wfile.write((json.dumps({"message": {"content": text[i:i + 7]}, "done": False}) + "\n").encode())
        self.wfile.write((json.dumps({"message": {"content": ""}, "done": True}) + "\n").encode())

    def log_message(self, *a):
        pass


@pytest.fixture
def stub_ollama():
    srv = HTTPServer(("127.0.0.1", 0), _StubOllama)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    _StubOllama.seen.clear()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def test_ollama_one_plan_per_streamed_call_with_per_plan_fallback(world, stub_ollama):
    _StubOllama.replies = [
        json.dumps({"name": "llm-a", "target_role": "auditor", "entry": "insider", "records_per_day": 50,
                    "duration_days": 3, "exfil_channel": "none", "forward_rule": False}),
        "not json",
        json.dumps({"plans": [{"name": "llm-c", "target_role": "it_admin", "records_per_day": 5000}]}),
    ]
    att = Attacker(OllamaBackend(model="granite4", url=stub_ollama, progress=False), HeuristicBackend())
    sc = att.round(world, History(), 3, 1)
    assert len(_StubOllama.seen) == 3  # one call per plan
    req = _StubOllama.seen[0]
    assert req["model"] == "granite4" and req["stream"] is True and req["keep_alive"]
    assert req["options"]["num_predict"] > 0 and "records_per_day" in req["format"]["properties"]
    assert [s.attacker["source"] for s in sc] == ["ollama", "heuristic-fallback", "ollama"]
    assert sc[2].plan["records_per_day"] == 3000  # clamped
    assert sc[2].target["account_kind"] == "service"
    # The second call is told what was already planned, so plans differ.
    assert "already_planned_this_round" in _StubOllama.seen[1]["messages"][1]["content"]


def test_ollama_down_gives_up_after_two_failures(world):
    att = Attacker(OllamaBackend(url="http://127.0.0.1:9", progress=False, timeout=2), HeuristicBackend())
    sc = att.round(world, History(), 4, 1)
    assert [s.attacker["source"] for s in sc] == ["heuristic-fallback"] * 4


def test_prompt_stays_small_as_history_grows(world):
    from app.redteam.contract import Feedback
    h = History()
    base = compile_plan(world, AttackPlan(), "r01-s01", 1, set(), {})
    for r in range(1, 30):
        s = Scenario(**{**base.to_dict(), "scenario_id": f"r{r}", "round": r})
        h.add([s], [grade(s, Feedback(s.scenario_id, r % 2 == 0, detected_at="2026-12-10T23:59:59",
                                      rules_fired=["need_to_know", "canary"]))])
    prompt = OllamaBackend(history_k=4)._user(world, h, 30, 0, 6, [])
    assert len(prompt) < 2500


def test_loop_adapts_and_writes_outputs(world, tmp_path):
    from app.redteam.defender import PipelineDefender  # the fixed yardstick, so rounds are comparable
    metrics, history = loop.run(Attacker(HeuristicBackend(), HeuristicBackend()), rounds=2, per_round=4,
                                out_dir=tmp_path, world=world, defender=PipelineDefender(42))
    r1 = {h.scenario.plan["name"]: h.feedback for h in history.items if h.scenario.round == 1}
    bec = r1["bec-smash-and-grab"]
    assert bec.detected and bec.detection_kind in ("canary", "attack_chain")
    assert metrics[1].detection_rate <= metrics[0].detection_rate  # attacker learned something
    assert {p.name for p in tmp_path.iterdir()} >= {"round_01", "round_02", "metrics.json", "report.md"}
    fb = json.loads((tmp_path / "round_01" / "feedback.json").read_text())
    assert {"detected", "detected_at", "rules_fired", "records_before_detection"} <= set(fb[0])
