"""Attacker console: timeline of an attack, live events from run_remote, and the console's own API."""

import time

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.redteam import console
from app.redteam.attacker import SEED_PLANS, Attacker, HeuristicBackend
from app.redteam.contract import Feedback, grade, timeline
from app.redteam.loop import build_world
from app.redteam.plan import compile_plan
from app.redteam.remote import Cancelled, Server, run_remote


@pytest.fixture(scope="module")
def bank():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def via_testclient(bank, monkeypatch):
    monkeypatch.setenv("REDTEAM_API_KEY", "k-123")

    def call(self, method, path, body=None):
        r = bank.request(method, path, json=body, headers={"X-API-Key": self.key})
        if r.status_code != 200:
            raise RuntimeError(f"{method} {path} -> HTTP {r.status_code}: {r.text}")
        return r.json()

    monkeypatch.setattr(Server, "call", call)


def test_timeline_folds_reads_and_marks_the_cut():
    world = build_world()
    sc = compile_plan(world, SEED_PLANS[0], "r01-s01", 1, set(), {})
    reads = [e for e in sc.events if e["event_type"] == "record_access"]
    cut_ts = reads[len(reads) // 2]["ts"]
    fb = grade(sc, Feedback(sc.scenario_id, True, detected_at=cut_ts))
    tl = timeline(sc, fb)
    kinds = [s["kind"] for s in tl["steps"]]
    assert kinds.count("record_access") == 2  # one day of reads, split at the cut
    assert sum(s["records"] for s in tl["steps"]) == fb.records_opened_total
    before = sum(s["records"] for s in tl["steps"] if not s["after_detection"])
    assert before == fb.records_before_detection
    i = tl["caught_before_step"]
    assert tl["steps"][i]["after_detection"] and not any(s["after_detection"] for s in tl["steps"][:i])
    assert "customer_id" not in str(tl)  # counts only
    # Undetected: nothing after detection.
    tl2 = timeline(sc, grade(sc, Feedback(sc.scenario_id, False)))
    assert tl2["caught_before_step"] is None and tl2["detected_at"] is None


def test_run_remote_streams_events_and_uses_the_opening(via_testclient, tmp_path):
    events = []
    opening = [SEED_PLANS[1].to_dict(), {**SEED_PLANS[0].to_dict(), "name": "my-attack"}]
    rows = run_remote(Attacker(HeuristicBackend(), HeuristicBackend()), Server("http://test", "k-123"),
                      rounds=2, per_round=3, out_dir=tmp_path, opening=opening,
                      on_event=lambda k, d: events.append((k, d)))
    kinds = [k for k, _ in events]
    assert kinds[:2] == ["connected", "run_started"] and kinds[-1] == "done"
    results = [d for k, d in events if k == "round_result"]
    assert len(results) == 2 and len(rows) == 2
    r1 = results[0]
    assert [s["plan"]["name"] for s in r1["scenarios"]] == ["slow-drip-insider", "my-attack"]
    assert all(s["attacker"]["source"] == "playbook" for s in r1["scenarios"])
    assert all("timeline" in s and s["events"] == [] for s in r1["scenarios"])  # no raw events
    assert len(results[1]["scenarios"]) == 3
    assert sum(1 for k, d in events if k == "plan_ready" and d["round"] == 2) == 3


def test_stop_cancels_a_run(via_testclient):
    import threading
    stop = threading.Event()

    def on_event(kind, data):
        if kind == "round_started":
            stop.set()

    with pytest.raises(Cancelled):
        run_remote(Attacker(HeuristicBackend(), HeuristicBackend()), Server("http://test", "k-123"),
                   rounds=3, per_round=2, on_event=on_event, stop=stop)


def test_console_api_launches_and_streams(via_testclient, monkeypatch, tmp_path):
    monkeypatch.setattr(console, "RUNS_DIR", tmp_path)
    ui = TestClient(console.create_app())
    assert "Attacker console" in ui.get("/").text
    setup = ui.get("/api/setup").json()
    assert len(setup["playbooks"]) == 6 and "roles" in setup["knobs"]
    assert ui.post("/api/check", json={"server": "test", "api_key": "k-123"}).json()["defender"]
    monkeypatch.delenv("REDTEAM_API_KEY")  # no key typed and none in this laptop's environment
    assert ui.post("/api/launch", json={"server": "test", "api_key": ""}).status_code == 400
    monkeypatch.setenv("REDTEAM_API_KEY", "k-123")
    r = ui.post("/api/launch", json={"server": "test", "api_key": "k-123", "brain": "heuristic",
                                      "rounds": 1, "per_round": 2,
                                      "opening": [setup["playbooks"][0]["plan"]]})
    assert r.status_code == 200
    for _ in range(300):
        if ui.get("/api/current").json()["state"] != "running":
            break
        time.sleep(0.1)
    assert ui.get("/api/current").json()["state"] == "done"
    body = ui.get("/api/events?since=0").text
    assert '"kind": "round_result"' in body and '"kind": "finished"' in body
    assert ui.get("/api/setup").json()["recorded_runs"][0]["rounds"] == 1
