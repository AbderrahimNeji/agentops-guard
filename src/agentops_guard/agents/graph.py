r"""LangGraph wiring:

    detector --(anomaly?)--> diagnostic --> action --> supervisor --> END
         \--(normal)--------------------------------------------> END
"""
from langgraph.graph import StateGraph, END

from agentops_guard.agents.state import IncidentState
from agentops_guard.agents.detector_agent import detector_node
from agentops_guard.agents.diagnostic_agent import diagnostic_node
from agentops_guard.agents.action_agent import action_node
from agentops_guard.agents.supervisor import supervisor_node


def route_after_detector(state: IncidentState) -> str:
    return "diagnostic" if state.get("is_anomaly") else END


def build_graph():
    g = StateGraph(IncidentState)
    g.add_node("detector", detector_node)
    g.add_node("diagnostic", diagnostic_node)
    g.add_node("action", action_node)
    g.add_node("supervisor", supervisor_node)
    g.set_entry_point("detector")
    g.add_conditional_edges("detector", route_after_detector, {"diagnostic": "diagnostic", END: END})
    g.add_edge("diagnostic", "action")
    g.add_edge("action", "supervisor")
    g.add_edge("supervisor", END)
    return g.compile()
