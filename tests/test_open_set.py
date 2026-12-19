"""Open-set guard: unknown event types are flagged, explained honestly and escalated."""
import pytest

from agentops_guard.agents.supervisor import decide, load_policy
from agentops_guard.ml.novelty import novel_lines

KNOWN = "081109 203518 143 INFO dfs.DataNode$DataXceiver: Receiving block blk_1 src: /10.0.0.1:1 dest: /10.0.0.1:2"
SAFE_MODE = ("081109 203519 31 WARN dfs.FSNamesystem: org.apache.hadoop.dfs.SafeModeException: "
             "Cannot add block to /x. Name node is in safe mode.")
DISK = "081109 203519 31 WARN dfs.DataNode: 10.0.0.1:50010:DataXceiver: java.io.IOException: No space left on device"
# an event type the 100k-line sample never contains, but the full HDFS log does (LogHub E4)
FULL_VOCAB = "081109 203519 31 WARN dfs.DataNode: 10.0.0.1:50010:Got exception while serving blk_1 to /10.0.0.2:"


def test_only_unknown_event_types_are_novel():
    assert novel_lines([KNOWN, FULL_VOCAB]) == []
    assert novel_lines([KNOWN, SAFE_MODE, SAFE_MODE]) == [SAFE_MODE.split(": ", 1)[1]]


def test_supervisor_sends_everything_but_a_ticket_to_a_human():
    policy, state = load_policy(), {"novel_events": ["x"], "confidence": 0.99, "log_lines": [KNOWN]}
    assert decide({"name": "open_ticket"}, state, policy)["verdict"] == "executed"
    for low_risk_but_unverified in ("clear_tmp", "restart_service"):
        assert decide({"name": low_risk_but_unverified}, state, policy)["verdict"] == "needs_approval"
    assert decide({"name": "open_ticket"}, {**state, "degraded": True}, policy)["verdict"] == "needs_approval"


@pytest.mark.parametrize("line,match,source", [(SAFE_MODE, False, None), (DISK, True, "disk_full")])
def test_offline_diagnosis_admits_when_no_runbook_fits(monkeypatch, line, match, source):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    from agentops_guard.agents.action_agent import action_node
    from agentops_guard.agents.diagnostic_agent import diagnostic_node
    state = {"incident_id": "t", "log_lines": [KNOWN, line], "novel_events": novel_lines([line]),
             "unusual_events": [], "missing_events": [], "confidence": 0.3, "degraded": False, "errors": []}
    state.update(diagnostic_node(state))
    assert state["runbook_match"] is match
    if source:
        assert state["sources"][0] == source
    else:
        assert "NO MATCHING RUNBOOK" in state["diagnosis"]
        assert [a["name"] for a in action_node(state)["proposed_actions"]] == ["open_ticket"]
