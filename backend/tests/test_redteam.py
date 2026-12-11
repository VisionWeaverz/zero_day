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
    reply = ""
    seen: list = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        _StubOllama.seen.append(body)
        out = json.dumps({"message": {"role": "assistant", "content": _StubOllama.reply}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *a):
        pass


@pytest.fixture
def stub_ollama():
    srv = HTTPServer(("127.0.0.1", 0), _StubOllama)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def test_ollama_backend_plans_and_fallback(world, stub_ollama):
    _StubOllama.reply = json.dumps({"plans": [
        {"name": "llm-a", "target_role": "auditor", "entry": "insider", "records_per_day": 50,
         "duration_days": 3, "exfil_channel": "none", "forward_rule": False},
        {"name": "llm-b", "target_role": "it_admin", "records_per_day": 5000}]})
    att = Attacker(OllamaBackend(model="granite4", url=stub_ollama), HeuristicBackend())
    sc = att.round(world, History(), 3, 1)
    req = _StubOllama.seen[-1]
    assert req["model"] == "granite4" and req["stream"] is False and "plans" in req["format"]["properties"]
    assert [s.attacker["source"] for s in sc] == ["ollama", "ollama", "heuristic-fallback"]
    assert sc[1].plan["records_per_day"] == 3000  # clamped
    assert sc[1].target["account_kind"] == "service"

    _StubOllama.reply = "not json"
    sc = att.round(world, History(), 2, 1)
    assert all(s.attacker["source"] == "heuristic-fallback" for s in sc)


def test_loop_adapts_and_writes_outputs(world, tmp_path):
    metrics, history = loop.run(Attacker(HeuristicBackend(), HeuristicBackend()), rounds=2, per_round=4,
                                out_dir=tmp_path, world=world)
    r1 = {h.scenario.plan["name"]: h.feedback for h in history.items if h.scenario.round == 1}
    bec = r1["bec-smash-and-grab"]
    assert bec.detected and bec.detection_kind in ("canary", "attack_chain")
    assert metrics[1].detection_rate <= metrics[0].detection_rate  # attacker learned something
    assert {p.name for p in tmp_path.iterdir()} >= {"round_01", "round_02", "metrics.json", "report.md"}
    fb = json.loads((tmp_path / "round_01" / "feedback.json").read_text())
    assert {"detected", "detected_at", "rules_fired", "records_before_detection"} <= set(fb[0])
