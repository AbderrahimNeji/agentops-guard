"""Agent 3 - Action: proposes remediation(s). It PROPOSES only; it never executes."""
from agentops_guard.agents.state import IncidentState

PROMPT = """Given this diagnosis, propose at most 2 remediation actions as JSON:
[{{"name": "<action>", "args": {{...}}, "justification": "..."}}]
Choose only from: {catalogue}

Diagnosis: {diagnosis}
"""


def action_node(state: IncidentState) -> IncidentState:
    # TODO: call LLM (or LLM with structured output / tool calling), parse JSON,
    #       return {"proposed_actions": [...]}. Invalid JSON -> errors (degraded scenario)
    raise NotImplementedError
