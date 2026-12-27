"""Human approval inside the graph.

Each action the supervisor marked `needs_approval` gets its own `approval` task (Send), which
pauses on `interrupt()`. An operator's answer resumes that task only, so actions of one
incident can be decided separately and in any order.

LangGraph restarts a paused node from its first line: nothing may run before `interrupt()`.
It also keeps an answer until the node completes and replays it on the next resume. An action
runs at most once, so an approval counts only during the call that delivered it (`decision_id`).

What happens when a run raises, hangs or is cut short: see execution.py.
The wait has no time budget (see budget.py): a human may take hours.
"""
from typing import TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END
from langgraph.types import Send, interrupt

from agentops_guard.agents.execution import cut_short, run_once
from agentops_guard.agents.state import ApprovalOutcome, IncidentState
from agentops_guard.guard.trace import Trace


class ApprovalTask(TypedDict):
    incident_id: str
    index: int      # position in proposed_actions / decisions
    action: str
    args: dict
    reason: str


def approval_tasks(state: IncidentState):
    pairs = zip(state.get("proposed_actions") or [], state.get("decisions") or [])
    return [Send("approval", ApprovalTask(incident_id=state["incident_id"], index=i, action=d["action"],
                                          args=a.get("args") or {}, reason=d["reason"]))
            for i, (a, d) in enumerate(pairs) if d["verdict"] == "needs_approval"] or END


def approval_node(task: ApprovalTask, config: RunnableConfig) -> IncidentState:
    answer = interrupt({k: task[k] for k in ("index", "action", "args", "reason")})
    # Only a literal True approves: a malformed answer must never run an action.
    approved = answer.get("approved") is True
    if not approved:
        ran = {"result": None, "error": None, "effect": None}
    elif answer.get("decision_id") != config["configurable"].get("decision_id"):
        ran = cut_short(task["action"], answer.get("op_id"))
    else:
        ran = run_once(task["action"], task["args"], answer["op_id"])
    outcome: ApprovalOutcome = {
        "action_id": answer.get("action_id"), "action": task["action"], "approved": approved,
        "operator": answer.get("operator", ""), "comment": answer.get("comment", ""), **ran}
    Trace(task["incident_id"]).log("approval", "decision", **outcome)
    return {"approvals": [outcome]}
