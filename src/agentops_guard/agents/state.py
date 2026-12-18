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
    mode: str                 # "online" (Gemini) | "offline" (deterministic fallback)
    degraded: bool            # an agent failed -> no automatic action allowed
    # Detector
    is_anomaly: bool
    confidence: float
    unusual_events: list[str]  # non-routine log templates seen in the window
    missing_events: list[str]  # routine templates that never appeared
    # Diagnostic
    diagnosis: str
    sources: list[str]
    # Action
    proposed_actions: list[ProposedAction]
    # Supervisor
    decisions: list[SupervisorDecision]
    executed: list[str]
    errors: list[str]
