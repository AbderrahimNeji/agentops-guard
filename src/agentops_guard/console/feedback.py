"""Learning from operators.

1. Action suppression: when operators keep rejecting the same action for the same
   runbook (at least FEEDBACK_MIN_DECISIONS decisions, approval rate at most
   FEEDBACK_MAX_APPROVAL), the action agent stops proposing it for that runbook.
   Deterministic and visible: the incident records what was suppressed and why.
2. Incident labels: operators mark an incident as confirmed or as a false alarm;
   scripts/retrain_with_feedback.py turns those labels into training data.
"""
import os

from agentops_guard.console.db import ActionRecord, Incident, select, session


def _thresholds() -> tuple[int, float]:
    return int(os.getenv("FEEDBACK_MIN_DECISIONS", "3")), float(os.getenv("FEEDBACK_MAX_APPROVAL", "0.25"))


def action_stats() -> list[dict]:
    """Human decisions per (runbook, action)."""
    with session() as s:
        rows = s.exec(select(ActionRecord, Incident).join(Incident)
                      .where(ActionRecord.verdict != "executed",  # nobody decided on those
                             ActionRecord.status.in_(["approved", "failed", "unknown", "rejected"]))).all()
    stats: dict[tuple[str, str], dict] = {}
    for a, i in rows:
        key = (i.sources[0] if i.sources else "unknown", a.name)
        st = stats.setdefault(key, {"runbook": key[0], "action": key[1], "approved": 0, "rejected": 0})
        st["rejected" if a.status == "rejected" else "approved"] += 1  # failed or unknown: approved, then broke
    min_n, max_rate = _thresholds()
    out = []
    for st in stats.values():
        n = st["approved"] + st["rejected"]
        st["approval_rate"] = st["approved"] / n
        st["suppressed"] = n >= min_n and st["approval_rate"] <= max_rate
        out.append(st)
    return sorted(out, key=lambda x: (x["runbook"], x["action"]))


def suppressed_actions() -> list[str]:
    """Keys "runbook:action" the action agent must not propose."""
    return [f"{s['runbook']}:{s['action']}" for s in action_stats() if s["suppressed"]]


def label_counts() -> dict:
    with session() as s:
        labels = s.exec(select(Incident.operator_label).where(Incident.operator_label.is_not(None))).all()
    return {"confirmed": labels.count("confirmed"), "false_alarm": labels.count("false_alarm")}
