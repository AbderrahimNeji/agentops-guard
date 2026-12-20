r"""LangGraph wiring:

    detector --(anomaly?)--> diagnostic --> action --> supervisor --> END
         \--(normal)--------------------------------------------> END

Every node runs under a wall-clock budget (agents/budget.py): a node that hangs makes the
incident degraded and sends it to a human instead of stalling the graph.
"""
from langgraph.graph import StateGraph, END

from agentops_guard.agents.state import IncidentState
from agentops_guard.agents.detector_agent import detector_node
from agentops_guard.agents.diagnostic_agent import diagnostic_node
from agentops_guard.agents.action_agent import action_node
from agentops_guard.agents.supervisor import supervisor_node
from agentops_guard.agents.budget import with_budget


def route_after_detector(state: IncidentState) -> str:
    return "diagnostic" if state.get("is_anomaly") else END


def build_graph():
    g = StateGraph(IncidentState)
    g.add_node("detector", with_budget("detector", detector_node))
    g.add_node("diagnostic", with_budget("diagnostic", diagnostic_node))
    g.add_node("action", with_budget("action", action_node))
    g.add_node("supervisor", with_budget("supervisor", supervisor_node))
    g.set_entry_point("detector")
    g.add_conditional_edges("detector", route_after_detector, {"diagnostic": "diagnostic", END: END})
    g.add_edge("diagnostic", "action")
    g.add_edge("action", "supervisor")
    g.add_edge("supervisor", END)
    return g.compile()


def run_incident(log_lines: list[str], incident_id: str | None = None, graph=None) -> IncidentState:
    """Convenience entry point used by the API and the evaluation."""
    import uuid
    from agentops_guard.agents.llm import llm_mode
    state: IncidentState = {"incident_id": incident_id or uuid.uuid4().hex[:8], "log_lines": log_lines,
                            "mode": llm_mode(), "degraded": False, "errors": []}
    return (graph or build_graph()).invoke(state)
