"""Human approval inside the graph.

Each action the supervisor marked `needs_approval` gets its own `approval` task (Send), which
pauses on `interrupt()`. An operator's answer resumes that task only, so actions of one
incident can be decided separately and in any order.

LangGraph restarts a paused node from its first line: nothing may run before `interrupt()`.
It also keeps an answer until the node completes and replays it on the next resume. An action
runs at most once, so an approval counts only during the call that delivered it (`decision_id`).

At most once does not say whether the action happened: it may have done its work and crashed
before recording it. So when a run raises or is cut short, the target is asked, and the outcome is
`done`, `not_done` or `unknown`. Nothing is ever run again to find out.
There is no time budget here (see budget.py): a human may take hours.
"""
import time
from typing import TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END
from langgraph.types import Send, interrupt

from agentops_guard.agents.state import ApprovalOutcome, IncidentState
from agentops_guard.guard.trace import Trace
from agentops_guard.tools.registry import ACTIONS

# A request sent just before a crash or a timeout can still reach the target. Until this many
# seconds have passed, finding no trace of it means "unknown", not "not done".
SETTLE_S = 60.0
CUT_SHORT = "interrupted while running"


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


def operation_id(incident_id: str, action_id: int | None) -> str:
    """Id the target remembers the operation by. Derived, so it is still known after a crash."""
    return f"{incident_id}:{action_id}"


def check_effect(action: str, op_id: str, may_still_land: bool) -> str:
    """Ask the target whether the operation took effect. Read-only."""
    check = ACTIONS[action].check if action in ACTIONS else None
    if check is None:
        return "unknown"
    try:
        found = check(op_id)
    except Exception:  # the target cannot answer
        return "unknown"
    if found:
        return "done"
    return "unknown" if may_still_land else "not_done"


def run_once(action: str, args: dict, op_id: str) -> dict:
    """Run an approved action and return {result, error, effect}."""
    try:
        return {"result": ACTIONS[action].run(**{**args, "op_id": op_id}), "error": None, "effect": "done"}
    except Exception as e:  # may have acted before raising
        # OSError covers timeouts and lost connections: the request may still be on its way
        return {"result": None, "error": repr(e), "effect": check_effect(action, op_id, isinstance(e, OSError))}


def cut_short(action: str, op_id: str, decided_at: float | None) -> dict:
    """Outcome of a run that never reported back (the process died). It is not run again."""
    recent = time.time() - (decided_at or 0) < SETTLE_S
    return {"result": None, "error": CUT_SHORT, "effect": check_effect(action, op_id, recent)}


def approval_node(task: ApprovalTask, config: RunnableConfig) -> IncidentState:
    answer = interrupt({k: task[k] for k in ("index", "action", "args", "reason")})
    # Only a literal True approves: a malformed answer must never run an action.
    approved = answer.get("approved") is True
    op_id = operation_id(task["incident_id"], answer.get("action_id"))
    if not approved:
        ran = {"result": None, "error": None, "effect": None}
    elif answer.get("decision_id") != config["configurable"].get("decision_id"):
        ran = cut_short(task["action"], op_id, answer.get("decided_at"))
    else:
        ran = run_once(task["action"], task["args"], op_id)
    outcome: ApprovalOutcome = {
        "action_id": answer.get("action_id"), "action": task["action"], "approved": approved,
        "operator": answer.get("operator", ""), "comment": answer.get("comment", ""), **ran}
    Trace(task["incident_id"]).log("approval", "decision", **outcome)
    return {"approvals": [outcome]}
