"""Human approval inside the graph.

Each action the supervisor marked `needs_approval` gets its own `approval` task (Send), which
pauses on `interrupt()`. An operator's answer resumes that task only, so actions of one
incident can be decided separately and in any order.

LangGraph restarts a paused node from its first line: nothing may run before `interrupt()`.
It also keeps an answer until the node completes and replays it on the next resume. An action
runs at most once, so an approval counts only during the call that delivered it (`decision_id`):
if the process died midway, the replayed approval is recorded as failed instead of running again.
There is no time budget here (see budget.py): a human may take hours.
"""
from typing import TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END
from langgraph.types import Send, interrupt

from agentops_guard.agents.state import ApprovalOutcome, IncidentState
from agentops_guard.guard.trace import Trace
from agentops_guard.tools.registry import ACTIONS


class ApprovalTask(TypedDict):
    incident_id: str
    index: int      # position in proposed_actions / decisions
    action: str
    args: dict
    reason: str


def route_after_supervisor(state: IncidentState):
    pairs = zip(state.get("proposed_actions") or [], state.get("decisions") or [])
    return [Send("approval", ApprovalTask(incident_id=state["incident_id"], index=i, action=d["action"],
                                          args=a.get("args") or {}, reason=d["reason"]))
            for i, (a, d) in enumerate(pairs) if d["verdict"] == "needs_approval"] or END


def approval_node(task: ApprovalTask, config: RunnableConfig) -> IncidentState:
    answer = interrupt({k: task[k] for k in ("index", "action", "args", "reason")})
    # Only a literal True approves: a malformed answer must never run an action.
    approved = answer.get("approved") is True
    result = error = None
    if approved and answer.get("decision_id") != config["configurable"].get("decision_id"):
        error = "interrupted while running: outcome unknown, check the target"
    elif approved:
        try:
            result = ACTIONS[task["action"]].run(**task["args"])
        except Exception as e:  # may have acted partially: report it, never retry on its own
            error = repr(e)
    outcome: ApprovalOutcome = {
        "action_id": answer.get("action_id"), "action": task["action"], "approved": approved,
        "operator": answer.get("operator", ""), "comment": answer.get("comment", ""),
        "result": result, "error": error}
    Trace(task["incident_id"]).log("approval", "decision", **outcome)
    return {"approvals": [outcome]}
