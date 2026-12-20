"""Per-agent time budgets: a hanging agent must not stall the graph or act on its own."""
import threading
import time
from types import SimpleNamespace

import pytest

from agentops_guard.agents import budget, graph as graph_mod, llm

LOGS = [
    "081109 203615 148 INFO dfs.DataNode$PacketResponder: PacketResponder 1 for block blk_1 terminating",
    "081109 203807 222 WARN dfs.DataNode$DataXceiver: writeBlock blk_1 received exception java.io.IOException",
]


@pytest.fixture
def release():
    """Event that hanging test nodes wait on; set at teardown so no thread outlives the test."""
    ev = threading.Event()
    yield ev
    ev.set()


def test_fast_node_passes_through(monkeypatch):
    monkeypatch.setenv("AGENT_BUDGET_SUPERVISOR", "5")
    run = budget.with_budget("supervisor", lambda s: {"executed": ["ok"]})
    assert run({"incident_id": "t"}) == {"executed": ["ok"]}


def test_node_errors_still_raise(monkeypatch):
    monkeypatch.setenv("AGENT_BUDGET_ACTION", "5")

    def boom(state):
        raise ValueError("bug")

    with pytest.raises(ValueError):
        budget.with_budget("action", boom)({"incident_id": "t"})


def test_zero_disables_the_budget(monkeypatch):
    monkeypatch.setenv("AGENT_BUDGET_DETECTOR", "0")
    seen = []
    budget.with_budget("detector", lambda s: seen.append(threading.current_thread().name) or {})({})
    assert seen == [threading.current_thread().name]  # ran inline, no worker thread


@pytest.mark.parametrize("node", ["detector", "diagnostic", "action", "supervisor"])
def test_timed_out_node_degrades_and_never_acts(monkeypatch, release, node):
    monkeypatch.setenv(f"AGENT_BUDGET_{node.upper()}", "0.2")
    state = {"incident_id": "t", "errors": ["earlier"], "proposed_actions": [{"name": "restart_service", "args": {}}]}
    start = time.monotonic()
    out = budget.with_budget(node, lambda s: release.wait(10) or {"executed": ["late"]})(state)
    assert time.monotonic() - start < 2
    assert out["degraded"] is True
    assert out["errors"] == ["earlier", f"{node}: exceeded its time budget of 0.2s"]
    assert out.get("executed", []) == []
    if node == "detector":
        assert out["is_anomaly"] is True  # surfaced to a human, not silently dropped
    if node == "supervisor":
        assert [d["verdict"] for d in out["decisions"]] == ["needs_approval"]


def test_hanging_retrieval_goes_to_a_human(monkeypatch, release):
    """End to end: the diagnostic agent hangs outside the LLM call (retrieval)."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("AGENT_BUDGET_DIAGNOSTIC", "0.5")
    import agentops_guard.agents.diagnostic_agent as diag
    monkeypatch.setattr(diag, "get_retriever", lambda: SimpleNamespace(search=lambda *a, **k: release.wait(10)))
    start = time.monotonic()
    state = graph_mod.run_incident(LOGS, incident_id="budget-e2e")
    assert time.monotonic() - start < 10
    assert state["degraded"] is True
    assert any("diagnostic: exceeded its time budget" in e for e in state["errors"])
    assert state["executed"] == []
    assert state["decisions"] and all(d["verdict"] == "needs_approval" for d in state["decisions"])


def test_llm_tokens_are_still_counted_on_the_incident(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-not-a-key")
    monkeypatch.setenv("GEMINI_MIN_INTERVAL", "0")
    monkeypatch.setenv("AGENT_BUDGET_ACTION", "5")
    fake = SimpleNamespace(invoke=lambda p: SimpleNamespace(content="ok", usage_metadata={"input_tokens": 10, "output_tokens": 4}))
    monkeypatch.setattr(llm, "_client", lambda: fake)
    with llm.track_usage() as u:
        budget.with_budget("action", lambda s: llm.call_llm("x") and {})({})
    assert u == {"calls": 1, "input_tokens": 10, "output_tokens": 4}
