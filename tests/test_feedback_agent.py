"""The action agent drops actions that operators keep rejecting for the same runbook."""
from agentops_guard.agents.action_agent import action_node


def test_suppressed_action_is_not_proposed(monkeypatch):
    state = {"incident_id": "t", "degraded": True,  # degraded: deterministic runbook fallback, no LLM
             "sources": ["write_pipeline_failure"], "diagnosis": "x",
             "suppressed_actions": ["write_pipeline_failure:restart_service"]}
    out = action_node(state)
    assert [a["name"] for a in out["proposed_actions"]] == ["open_ticket"]
    assert out["feedback_suppressed"] == ["restart_service"]


def test_feedback_for_another_runbook_does_not_apply():
    state = {"incident_id": "t", "degraded": True, "sources": ["write_pipeline_failure"], "diagnosis": "x",
             "suppressed_actions": ["replication_and_deletion:restart_service"]}
    out = action_node(state)
    assert [a["name"] for a in out["proposed_actions"]] == ["open_ticket", "restart_service"]
    assert "feedback_suppressed" not in out
