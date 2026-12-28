"""Per-agent time budgets.

The LLM client already has a timeout and retries, but an agent can hang outside the LLM
call (loading a model, retrieval, a stuck tool). Without a wall-clock limit the whole graph
would wait with it. Each node therefore runs under a budget:

- the node runs in a worker thread and the graph waits at most `budget` seconds;
- if the budget runs out, the graph moves on with a safe fallback for that node, marks the
  incident degraded and records the error, so the supervisor sends every action to a human;
- nothing is executed automatically on the timed-out path.

Python cannot stop a running thread: a timed-out node keeps running in the background
(daemon thread) and its late result is discarded.

Budgets come from AGENT_BUDGET_<NODE> (seconds, 0 disables), e.g. AGENT_BUDGET_DIAGNOSTIC=60.
The defaults leave room for an online LLM call that uses all its retries plus the
free-tier pacing (30 s timeout x 3 attempts + 4.5 s).
"""
import os
import threading
from typing import Callable

from agentops_guard.agents import llm
from agentops_guard.agents.state import IncidentState
from agentops_guard.guard.trace import Trace

DEFAULT_BUDGETS = {"detector": 30.0, "diagnostic": 120.0, "action": 120.0, "supervisor": 10.0,
                   "execute": 30.0}  # per action, see execution.py


def budget_for(node: str) -> float:
    return float(os.getenv(f"AGENT_BUDGET_{node.upper()}", DEFAULT_BUDGETS[node]))


def _timed_out(node: str, state: IncidentState, budget: float) -> IncidentState:
    """Safe update for a node that went over its budget: never act, always reach a human."""
    error = f"{node}: exceeded its time budget of {budget:g}s"
    base: IncidentState = {"degraded": True, "errors": (state.get("errors") or []) + [error]}
    if node == "detector":
        # unknown verdict: treat as an anomaly so a human sees it rather than dropping it
        return {**base, "is_anomaly": True, "confidence": 0.0, "unusual_events": [], "missing_events": []}
    if node == "diagnostic":
        return {**base, "diagnosis": f"unavailable (diagnostic agent exceeded its {budget:g}s budget)",
                "sources": [], "runbook_match": False}
    if node == "action":
        return {**base, "proposed_actions": [{"name": "open_ticket", "args": {"target": "on-call"},
                                              "justification": "the action agent timed out: escalate to an operator"}]}
    # supervisor: no decision could be made in time, so every action waits for a human
    return {**base, "executed": [],
            "decisions": [{"action": a.get("name", ""), "verdict": "needs_approval",
                           "reason": "supervisor exceeded its time budget"}
                          for a in state.get("proposed_actions") or []]}


def with_budget(node: str, fn: Callable[[IncidentState], IncidentState]) -> Callable[[IncidentState], IncidentState]:
    def run(state: IncidentState) -> IncidentState:
        budget = budget_for(node)
        if budget <= 0:
            return fn(state)
        usage = getattr(llm._usage, "current", None)  # token counter of the calling thread
        box: dict = {}

        def target():
            llm._usage.current = usage  # count this node's LLM tokens on the incident
            try:
                box["out"] = fn(state)
            except BaseException as e:  # re-raised in the graph's thread
                box["err"] = e

        worker = threading.Thread(target=target, name=f"agent-{node}", daemon=True)
        worker.start()
        worker.join(budget)
        if worker.is_alive():
            Trace(state.get("incident_id")).log(node, "time_budget_exceeded", budget_s=budget)
            return _timed_out(node, state, budget)
        if "err" in box:
            raise box["err"]
        return box["out"]

    run.__name__ = f"{node}_with_budget"
    return run
