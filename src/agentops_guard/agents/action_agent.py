"""Agent 3 - Action: proposes remediation(s). It PROPOSES only; it never executes."""
import json
import re

from agentops_guard.agents import llm
from agentops_guard.agents.state import IncidentState
from agentops_guard.guard.trace import Trace
from agentops_guard.rag.retriever import get_retriever
from agentops_guard.tools.registry import ACTIONS

PROMPT = """Given this diagnosis of an HDFS incident, propose at most 2 remediation
actions. Use the remediation allowed by the runbook below, in its order, including
steps that need human confirmation (the supervisor routes those to an operator; you
never execute anything yourself). Only use another catalogue action if the runbook
allows none that fits. Answer with JSON only:
[{{"name": "<action>", "args": {{"target": "<component>"}}, "justification": "..."}}]
Catalogue: {catalogue}

Runbook remediation: {remediation}

Diagnosis: {diagnosis}
"""

ACTION_RE = re.compile(r"`(\w+)(?:\(([^)]*)\))?`")


def remediation_line(source: str) -> str:
    chunk = next(c for c in get_retriever().chunks if c.source == source)
    return next((l for l in chunk.text.splitlines() if l.startswith("Allowed remediation")), "")


def runbook_actions(source: str) -> set[str]:
    return {name for name, _ in ACTION_RE.findall(remediation_line(source)) if name in ACTIONS}


def _from_runbook(source: str) -> list[dict]:
    """Deterministic fallback: the actions listed in the runbook, in order."""
    line = remediation_line(source)
    acts = []
    for name, arg in ACTION_RE.findall(line):
        if name in ACTIONS:
            acts.append({"name": name, "args": {"target": arg} if arg else {},
                         "justification": f"listed in runbook {source}"})
    return acts[:2]


def parse_actions(text: str) -> list[dict]:
    """Parse the LLM answer; raise ValueError if it is not a list of actions."""
    cleaned = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    data = json.loads(cleaned)
    if not isinstance(data, list) or not all(isinstance(a, dict) and "name" in a for a in data):
        raise ValueError("expected a JSON list of {name, args, justification}")
    return [{"name": str(a["name"]), "args": a.get("args") or {},
             "justification": str(a.get("justification", ""))} for a in data][:2]


def action_node(state: IncidentState) -> IncidentState:
    trace = Trace(state.get("incident_id"))
    sources = state.get("sources") or []
    fallback = _from_runbook(sources[0]) if sources else []
    out: IncidentState = {}
    if state.get("runbook_match") is False:
        # no runbook explains this incident: the only sensible automatic step is to page a human
        proposed = [{"name": "open_ticket", "args": {"target": "on-call"},
                     "justification": "no runbook covers these events: escalate to an operator"}]
        trace.log("action", "proposed", actions=proposed, reason="no matching runbook")
        return {"proposed_actions": proposed}
    if state.get("degraded"):
        proposed = fallback  # the supervisor will send them to a human
    else:
        try:
            text = llm.call_llm(PROMPT.format(catalogue=", ".join(ACTIONS), diagnosis=state.get("diagnosis", ""),
                                              remediation=remediation_line(sources[0]) if sources else "none"))
            proposed = fallback if text is None else parse_actions(text)
        except Exception as e:
            trace.log("action", "llm_error", error=repr(e)[:300])
            proposed = fallback
            out.update(degraded=True, errors=state.get("errors", []) + [f"action: {e!r}"])
    # Operator feedback (console only): drop actions operators keep rejecting for this runbook
    blocked_by_feedback = set(state.get("suppressed_actions") or [])
    if blocked_by_feedback and sources:
        dropped = [a["name"] for a in proposed if f"{sources[0]}:{a['name']}" in blocked_by_feedback]
        if dropped:
            proposed = [a for a in proposed if a["name"] not in dropped]
            out["feedback_suppressed"] = dropped
            trace.log("action", "suppressed_by_feedback", actions=dropped, runbook=sources[0])
    out["proposed_actions"] = proposed
    trace.log("action", "proposed", actions=proposed)
    return out
