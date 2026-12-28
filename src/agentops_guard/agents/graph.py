r"""LangGraph wiring:

    detector --(anomaly?)--> diagnostic --> action --> supervisor --> execute --> approval --> END
         \--(normal)--> END

`supervisor` only decides. `execute` runs the actions it allowed and is skipped when there are
none; `approval` is skipped when nothing needs a human.

`approval` exists only when the graph has a checkpointer: it pauses on `interrupt()` until an
operator answers (agents/approval.py). Without one the run ends after the supervisor and the
actions stay marked `needs_approval`; they are never executed.

Every agent node runs under a wall-clock budget (agents/budget.py): a node that hangs makes the
incident degraded and sends it to a human instead of stalling the graph.
"""
from langgraph.graph import StateGraph, END

from agentops_guard.agents.approval import approval_node, approval_tasks
from agentops_guard.agents.execution import execute_node
from agentops_guard.agents.state import IncidentState
from agentops_guard.agents.detector_agent import detector_node
from agentops_guard.agents.diagnostic_agent import diagnostic_node
from agentops_guard.agents.action_agent import action_node
from agentops_guard.agents.supervisor import supervisor_node
from agentops_guard.agents.budget import with_budget


def route_after_detector(state: IncidentState) -> str:
    return "diagnostic" if state.get("is_anomaly") else END


def _runs_automatically(state: IncidentState) -> bool:
    return any(d["verdict"] == "executed" for d in state.get("decisions") or [])


def build_graph(checkpointer=None):
    g = StateGraph(IncidentState)
    g.add_node("detector", with_budget("detector", detector_node))
    g.add_node("diagnostic", with_budget("diagnostic", diagnostic_node))
    g.add_node("action", with_budget("action", action_node))
    g.add_node("supervisor", with_budget("supervisor", supervisor_node))
    g.add_node("execute", execute_node)  # has its own budget, per action
    g.set_entry_point("detector")
    g.add_conditional_edges("detector", route_after_detector, {"diagnostic": "diagnostic", END: END})
    g.add_edge("diagnostic", "action")
    g.add_edge("action", "supervisor")
    if checkpointer is None:  # nothing could resume a paused run
        g.add_conditional_edges("supervisor", lambda s: "execute" if _runs_automatically(s) else END, ["execute", END])
        g.add_edge("execute", END)
    else:
        g.add_node("approval", approval_node)
        g.add_conditional_edges("supervisor", lambda s: "execute" if _runs_automatically(s) else approval_tasks(s),
                                ["execute", "approval", END])
        g.add_conditional_edges("execute", approval_tasks, ["approval", END])
        g.add_edge("approval", END)
    return g.compile(checkpointer=checkpointer)


def run_incident(log_lines: list[str], incident_id: str | None = None, graph=None) -> IncidentState:
    """Convenience entry point used by the API and the evaluation (no checkpointer: never pauses)."""
    import uuid
    from agentops_guard.agents.llm import llm_mode
    state: IncidentState = {"incident_id": incident_id or uuid.uuid4().hex[:8], "log_lines": log_lines,
                            "mode": llm_mode(), "degraded": False, "errors": []}
    return (graph or build_graph()).invoke(state)
