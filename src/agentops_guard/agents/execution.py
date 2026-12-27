"""Running an action, automatic or approved, and finding out what happened when a run goes wrong.

An action runs at most once. That does not say whether it happened: it may have done its work and
crashed before recording it. So when a run raises, hangs or is cut short, the target is asked:

- `done`: the target has the operation;
- `not_done`: the target recorded that it refused the operation, so it can never land;
- `unknown`: anything else. Finding no trace is not proof: the request may be queued or still on
  its way, or the target may have lost its record. No amount of waiting turns it into `not_done`.

Nothing is ever run again to find out.
"""
import threading

from agentops_guard.agents.budget import budget_for
from agentops_guard.agents.state import IncidentState
from agentops_guard.guard.trace import Trace
from agentops_guard.tools.registry import ACTIONS

CUT_SHORT = "interrupted while running"


def operation_id(incident_id: str, index: int) -> str:
    """Id the target remembers the operation by. Derived from the action's position in the
    incident, so it is known before the action starts and after a crash."""
    return f"{incident_id}:action-{index}"


def check_effect(action: str, op_id: str | None) -> str:
    """Ask the target what became of the operation. Read-only."""
    check = ACTIONS[action].check if action in ACTIONS else None
    if check is None or not op_id:
        return "unknown"
    try:
        return {"done": "done", "rejected": "not_done"}.get(check(op_id), "unknown")
    except Exception:  # the target cannot answer
        return "unknown"


def run_once(action: str, args: dict, op_id: str) -> dict:
    """Run an action and return {result, error, effect}. Waits at most AGENT_BUDGET_EXECUTE seconds;
    a run that is still going then is `unknown`, not failed: it may well finish later."""
    box: dict = {}

    def target():
        try:
            box["result"] = ACTIONS[action].run(**{**args, "op_id": op_id})
        except BaseException as e:
            box["error"] = e

    budget = budget_for("execute")
    if budget > 0:
        worker = threading.Thread(target=target, name=f"run-{action}", daemon=True)
        worker.start()
        worker.join(budget)
    else:
        target()
    if "result" in box:
        return {"result": box["result"], "error": None, "effect": "done"}
    error = box.get("error") or TimeoutError(f"no answer within {budget:g}s")
    if not isinstance(error, Exception):
        raise error
    return {"result": None, "error": repr(error), "effect": check_effect(action, op_id)}


def cut_short(action: str, op_id: str | None) -> dict:
    """Outcome of a run that never reported back (the process died). It is not run again."""
    return {"result": None, "error": CUT_SHORT, "effect": check_effect(action, op_id)}


def execute_node(state: IncidentState) -> IncidentState:
    """Run what the supervisor allowed without a human. A separate step from the decision, so the
    console can record each action as `running` before it starts."""
    trace = Trace(state.get("incident_id"))
    outcomes = []
    for i, (a, d) in enumerate(zip(state.get("proposed_actions") or [], state["decisions"])):
        if d["verdict"] == "executed":
            ran = run_once(d["action"], a.get("args") or {}, operation_id(state.get("incident_id", ""), i))
            outcomes.append({"index": i, "action": d["action"], **ran})
            trace.log("execute", "ran", **outcomes[-1])
    return {"auto_outcomes": outcomes, "executed": [o["result"] or o["action"] for o in outcomes if o["effect"] == "done"]}
