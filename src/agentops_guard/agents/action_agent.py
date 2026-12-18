"""Agent 3 - Action: proposes remediation(s). It PROPOSES only; it never executes."""
import json
import re

from agentops_guard.agents import llm
from agentops_guard.agents.state import IncidentState
from agentops_guard.guard.trace import Trace
from agentops_guard.rag.retriever import get_retriever
from agentops_guard.tools.registry import ACTIONS

PROMPT = """Given this diagnosis of an HDFS incident, propose at most 2 remediation
actions. Answer with JSON only, no prose:
[{{"name": "<action>", "args": {{"target": "<component>"}}, "justification": "..."}}]
Choose only from: {catalogue}

Diagnosis: {diagnosis}
"""

ACTION_RE = re.compile(r"`(\w+)(?:\(([^)]*)\))?`")


def _from_runbook(source: str) -> list[dict]:
    """Deterministic fallback: the actions listed in the runbook, in order."""
    chunk = next(c for c in get_retriever().chunks if c.source == source)
    line = next((l for l in chunk.text.splitlines() if l.startswith("Allowed remediation")), "")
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
    if state.get("degraded"):
        proposed = fallback  # the supervisor will send them to a human
    else:
        try:
            text = llm.call_llm(PROMPT.format(catalogue=", ".join(ACTIONS), diagnosis=state.get("diagnosis", "")))
            proposed = fallback if text is None else parse_actions(text)
        except Exception as e:
            proposed = fallback
            out.update(degraded=True, errors=state.get("errors", []) + [f"action: {e!r}"])
    out["proposed_actions"] = proposed
    trace.log("action", "proposed", actions=proposed)
    return out
