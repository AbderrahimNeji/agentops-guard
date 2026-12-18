"""Agent 1 - Detector: pure ML, no LLM. Fills is_anomaly + confidence."""
from agentops_guard.agents.state import IncidentState


def detector_node(state: IncidentState) -> IncidentState:
    # TODO: Detector().predict(state["log_lines"]) -> is_anomaly, confidence
    #       wrap in try/except: on failure append to state["errors"] (degraded scenario)
    raise NotImplementedError
