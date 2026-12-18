from typing import TypedDict, Literal


class ProposedAction(TypedDict):
    name: str
    args: dict
    justification: str


class SupervisorDecision(TypedDict):
    action: str
    verdict: Literal["executed", "needs_approval", "blocked"]
    reason: str


class IncidentState(TypedDict, total=False):
    incident_id: str
    log_lines: list[str]
    # Detector
    is_anomaly: bool
    confidence: float
    # Diagnostic
    diagnosis: str
    sources: list[str]
    # Action
    proposed_actions: list[ProposedAction]
    # Supervisor
    decisions: list[SupervisorDecision]
    errors: list[str]
