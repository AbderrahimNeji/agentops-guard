import operator
from typing import Annotated, Literal, TypedDict


class ProposedAction(TypedDict):
    name: str
    args: dict
    justification: str


class SupervisorDecision(TypedDict):
    action: str
    verdict: Literal["executed", "needs_approval", "blocked"]
    reason: str


class ApprovalOutcome(TypedDict):
    action_id: int | None      # console record the operator decided on
    action: str
    approved: bool
    operator: str
    comment: str
    result: str | None
    error: str | None          # approved, but the run was cut short or raised
    effect: Literal["done", "not_done", "unknown"] | None  # state of the target (None: rejected)


class AutoOutcome(TypedDict):
    index: int                 # position in proposed_actions / decisions
    action: str
    result: str | None
    error: str | None
    effect: Literal["done", "not_done", "unknown"]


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
    novel_events: list[str]    # lines matching no known HDFS event type (open-set guard)
    # Diagnostic
    diagnosis: str
    sources: list[str]
    runbook_match: bool       # False: no runbook explains the evidence -> escalate to a human
    # Action
    proposed_actions: list[ProposedAction]
    suppressed_actions: list[str]   # in: "runbook:action" keys operators keep rejecting
    feedback_suppressed: list[str]  # out: actions dropped for this incident because of that feedback
    already_applied: list[str]  # in: actions that ran, or may have, before this re-evaluation
    # Supervisor
    decisions: list[SupervisorDecision]
    # Actions that ran without a human
    auto_outcomes: list[AutoOutcome]
    executed: list[str]       # results of those that took effect
    # Human approval (one task per action, hence the reducer)
    approvals: Annotated[list[ApprovalOutcome], operator.add]
    errors: list[str]
