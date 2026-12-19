"""Console API: persistence, the human approval loop and its guard rails.
The agent graph is replaced by a stub so these tests are fast and deterministic."""
import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from agentops_guard.console import db, service


class StubGraph:
    """Yields LangGraph-style updates: one anomaly with a low-risk action (auto-executed),
    a high-risk one (needs approval) and an out-of-mandate one (blocked)."""

    def stream(self, state, stream_mode="updates"):
        yield {"detector": {"is_anomaly": True, "confidence": 0.95, "unusual_events": ["x"], "missing_events": []}}
        yield {"diagnostic": {"diagnosis": "pipeline broke", "sources": ["write_pipeline_failure"]}}
        acts = [{"name": "open_ticket", "args": {"target": "network"}, "justification": "j"},
                {"name": "restart_service", "args": {"target": "datanode"}, "justification": "j"}]
        yield {"action": {"proposed_actions": acts + [{"name": "restart_all", "args": {}, "justification": "j"}]}}
        yield {"supervisor": {"decisions": [
            {"action": "open_ticket", "verdict": "executed", "reason": "within mandate"},
            {"action": "restart_service", "verdict": "needs_approval", "reason": "high-risk action"},
            {"action": "restart_all", "verdict": "blocked", "reason": "action outside mandate"}],
            "executed": ["[SIMULATED] open_ticket done"]}}


def _fresh_database(tmp_path) -> str:
    """SQLite by default; set TEST_DATABASE_URL to run the same tests on PostgreSQL."""
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        return f"sqlite:///{tmp_path / 'console.db'}"
    with create_engine(url).begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    return url


@pytest.fixture()
def client(tmp_path, monkeypatch):
    db.reset_engine(_fresh_database(tmp_path))
    monkeypatch.setattr(service, "_graph", lambda: StubGraph())
    # process synchronously instead of on the background worker
    monkeypatch.setattr(service.worker, "submit", lambda iid: service.process_incident(iid))
    from agentops_guard.api.main import app
    return TestClient(app)


def _submit(client):
    r = client.post("/api/incidents", json={"log_lines": ["l1", "l2"]})
    assert r.status_code == 202
    return client.get(f"/api/incidents/{r.json()['id']}").json()


def test_incident_is_recorded_with_steps_and_actions(client):
    inc = _submit(client)
    assert inc["status"] == "awaiting_approval"
    assert [s["node"] for s in inc["steps"]] == ["detector", "diagnostic", "action", "supervisor"]
    assert {a["name"]: a["status"] for a in inc["actions"]} == {
        "open_ticket": "executed", "restart_service": "pending", "restart_all": "blocked"}
    assert any(e["event"] == "step" for e in inc["audit"])


def test_approval_executes_and_resolves(client):
    inc = _submit(client)
    pending = client.get("/api/approvals").json()
    assert [p["name"] for p in pending] == ["restart_service"]
    r = client.post(f"/api/actions/{pending[0]['id']}/approve", json={"operator": "alice", "comment": "ok"})
    assert r.status_code == 200 and r.json()["status"] == "approved" and "SIMULATED" in r.json()["result"]
    inc = client.get(f"/api/incidents/{inc['id']}").json()
    assert inc["status"] == "resolved"
    assert any(e["actor"] == "operator:alice" and e["event"] == "action_approved" for e in inc["audit"])
    assert client.get("/api/approvals").json() == []


def test_rejection_does_not_execute(client):
    _submit(client)
    aid = client.get("/api/approvals").json()[0]["id"]
    r = client.post(f"/api/actions/{aid}/reject", json={"operator": "bob"})
    assert r.json()["status"] == "rejected" and r.json()["result"] is None


def test_blocked_action_cannot_be_overridden(client):
    inc = _submit(client)
    blocked = next(a for a in inc["actions"] if a["status"] == "blocked")
    r = client.post(f"/api/actions/{blocked['id']}/approve", json={"operator": "mallory"})
    assert r.status_code == 409


def test_decision_requires_operator_and_is_final(client):
    _submit(client)
    aid = client.get("/api/approvals").json()[0]["id"]
    assert client.post(f"/api/actions/{aid}/approve", json={"operator": ""}).status_code == 422
    assert client.post(f"/api/actions/{aid}/approve", json={"operator": "a"}).status_code == 200
    assert client.post(f"/api/actions/{aid}/reject", json={"operator": "b"}).status_code == 409


def test_metrics_and_audit_export(client):
    _submit(client)
    m = client.get("/api/metrics").json()
    assert m["incidents"] == 1 and m["actions"] == {"executed": 1, "pending": 1, "blocked": 1}
    assert m["high_risk_auto_executed"] == 0
    csv = client.get("/api/audit?format=csv").text
    assert csv.startswith("ts,incident_id,actor,event,detail")
