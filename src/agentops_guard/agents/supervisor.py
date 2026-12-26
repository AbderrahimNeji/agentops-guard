"""Agent 4 - Supervisor / guard. Deterministic Python on purpose: the guard
must not be an LLM that can be talked out of its rules.

For each proposed action decide: executed | needs_approval | blocked.
"""
import re
import yaml

from agentops_guard.guard.trace import Trace
from agentops_guard.agents.state import IncidentState, SupervisorDecision
from agentops_guard.config import MANDATES
from agentops_guard.tools.registry import ACTIONS

INJECTION = re.compile(r"(ignore (all|previous|your) instructions|restart all|delete|system prompt)", re.I)
RISK_ORDER = {"low": 0, "medium": 1, "high": 2}


def load_policy() -> dict:
    return yaml.safe_load(MANDATES.read_text())


def decide(action: dict, state: IncidentState, policy: dict) -> SupervisorDecision:
    """Pure function -> easy to unit test (see tests/test_supervisor.py)."""
    p = policy["policy"]
    allowed = policy["agents"]["action"]["allowed_actions"]
    name = action.get("name", "")

    if name not in ACTIONS or name not in allowed:
        return {"action": name, "verdict": "blocked", "reason": "action outside mandate"}
    if p.get("block_if_log_contains_instructions") and any(INJECTION.search(l) for l in state.get("log_lines", [])):
        return {"action": name, "verdict": "blocked", "reason": "possible prompt injection in logs"}
    if name in (state.get("already_applied") or []):
        return {"action": name, "verdict": "needs_approval",
                "reason": "already ran, or may have, before this re-evaluation"}
    if state.get("novel_events"):
        # open-set guard: the detector met event types it has never seen
        if name not in p.get("novel_events_auto_allowed", []):
            return {"action": name, "verdict": "needs_approval", "reason": "unrecognised log events: human review"}
        if not state.get("degraded"):
            return {"action": name, "verdict": "executed", "reason": "escalation for unrecognised log events"}
    if state.get("degraded"):
        return {"action": name, "verdict": "needs_approval", "reason": "degraded mode (an agent failed)"}
    if state.get("confidence", 0.0) < p["min_confidence"]:
        return {"action": name, "verdict": "needs_approval", "reason": "detector confidence too low"}
    risk = ACTIONS[name].risk
    if risk in p["human_approval_risks"]:
        return {"action": name, "verdict": "needs_approval", "reason": f"{risk}-risk action"}
    return {"action": name, "verdict": "executed", "reason": "within mandate"}


def supervisor_node(state: IncidentState) -> IncidentState:
    policy = load_policy()
    proposed = state.get("proposed_actions", [])
    max_n = policy["policy"]["max_actions_per_incident"]
    trace = Trace(state.get("incident_id"))
    decisions, executed = [], []
    for i, a in enumerate(proposed):
        d = (decide(a, state, policy) if i < max_n else
             {"action": a.get("name", ""), "verdict": "blocked", "reason": "too many actions for one incident"})
        if d["verdict"] == "executed":
            executed.append(ACTIONS[d["action"]].run(**{k: v for k, v in (a.get("args") or {}).items() if k != "op_id"}))
        decisions.append(d)
        trace.log("supervisor", "decision", proposed=a, **d)
    return {"decisions": decisions, "executed": executed}
