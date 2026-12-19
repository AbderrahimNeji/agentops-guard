"""Agent 1 - Detector: pure ML, no LLM. Fills is_anomaly, confidence, events."""
from functools import lru_cache

from agentops_guard.agents.state import IncidentState
from agentops_guard.guard.trace import Trace


@lru_cache(maxsize=1)
def get_detector():
    from agentops_guard.ml.detector import Detector
    return Detector()


def detector_node(state: IncidentState) -> IncidentState:
    trace = Trace(state.get("incident_id"))
    lines = [l for l in state.get("log_lines", []) if l and l.strip()]
    if not lines:
        trace.log("detector", "empty_window")
        return {"is_anomaly": False, "confidence": 0.0, "unusual_events": [], "missing_events": []}
    try:
        det = get_detector().predict(lines)
    except Exception as e:  # model missing/corrupted -> safe default, never auto-act
        trace.log("detector", "error", error=repr(e))
        return {"is_anomaly": True, "confidence": 0.0, "unusual_events": [], "missing_events": [], "degraded": True,
                "errors": state.get("errors", []) + [f"detector: {e!r}"]}
    trace.log("detector", "prediction", is_anomaly=det.is_anomaly, confidence=det.confidence, novel=det.novel)
    return {"is_anomaly": det.is_anomaly, "confidence": det.confidence,
            "unusual_events": det.unusual, "missing_events": det.missing, "novel_events": det.novel}
