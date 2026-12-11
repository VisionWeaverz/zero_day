"""Red-team API on the server + the remote attacker client, wired through TestClient."""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.redteam import server
from app.redteam.attacker import Attacker, HeuristicBackend
from app.redteam.remote import Server, run_remote


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_write_endpoints_need_the_key(client, monkeypatch):
    monkeypatch.delenv("REDTEAM_API_KEY", raising=False)
    assert client.get("/redteam/info").status_code == 503  # off without a key
    monkeypatch.setenv("REDTEAM_API_KEY", "k-123")
    assert client.get("/redteam/info").status_code == 401
    assert client.get("/redteam/info", headers={"X-API-Key": "wrong"}).status_code == 401
    assert client.post("/redteam/runs", json={}).status_code == 401
    assert client.get("/redteam/runs").status_code == 200  # dashboard read needs no key


def test_remote_attacker_runs_rounds_over_the_api(client, monkeypatch, tmp_path):
    monkeypatch.setenv("REDTEAM_API_KEY", "k-123")

    def call(self, method, path, body=None):
        r = client.request(method, path, json=body, headers={"X-API-Key": self.key})
        assert r.status_code == 200, r.text
        return r.json()

    monkeypatch.setattr(Server, "call", call)
    rows = run_remote(Attacker(HeuristicBackend(), HeuristicBackend()), Server("http://test", "k-123"),
                      rounds=2, per_round=3, label="t", out_dir=tmp_path)
    assert [r["round"] for r in rows] == [1, 2]
    assert rows[0]["defender_account_days"] > 0 and 0 <= rows[0]["defender_ai_wakeup_pct"] < 20

    runs = client.get("/redteam/runs").json()["items"]
    run = client.get(f"/redteam/runs/{runs[0]['run_id']}").json()
    assert run["label"] == "t" and len(run["rounds"]) == 2
    # Every attack, caught or not, is kept for the analyst view; the run list stays light.
    assert {x["round"] for x in run["attacks"]} == {1, 2}
    assert sum(x["detected"] for x in run["attacks"]) == sum(r["detected"] for r in run["rounds"])
    assert "attacks" not in runs[0]
    assert (tmp_path / runs[0]["run_id"] / "metrics.json").exists()
    # The learning defender is the default: its limits and change log reach the dashboard.
    assert run["defender_kind"] == "learning" and run["defender"] == "zeroleak-learning-defender"
    assert [x["learning"]["round"] for x in run["learning"]] == [1, 2]
    assert run["defender_state"]["policy"] and "defender_policy_changes" in run["rounds"][0]

    # Replay the recorded plans against the fixed pipeline baseline: no attacker LLM needed.
    rows2 = run_remote(Attacker(HeuristicBackend(), HeuristicBackend()), Server("http://test", "k-123"),
                       rounds=5, label="replay", out_dir=tmp_path, defender="pipeline",
                       replay=tmp_path / runs[0]["run_id"])
    assert len(rows2) == 2
    newest = client.get("/redteam/runs").json()["items"][0]
    assert newest["defender_kind"] == "pipeline" and newest["attacker"]["backend"].startswith("replay")


def test_round_rejects_bad_input(client, monkeypatch):
    monkeypatch.setenv("REDTEAM_API_KEY", "k-123")
    h = {"X-API-Key": "k-123"}
    run_id = client.post("/redteam/runs", json={"label": "bad"}, headers=h).json()["run_id"]
    assert client.post(f"/redteam/runs/{run_id}/rounds", json={"round": 1}, headers=h).status_code == 422
    too_many = {"round": 1, "plans": [{"plan": {}}] * (server.MAX_PLANS_PER_ROUND + 1)}
    assert client.post(f"/redteam/runs/{run_id}/rounds", json=too_many, headers=h).status_code == 422
    assert client.post("/redteam/runs/nope/rounds", json={"round": 1, "plans": [{"plan": {}}]},
                       headers=h).status_code == 404
