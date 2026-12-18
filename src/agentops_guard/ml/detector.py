"""Thin wrapper used by the Detector agent."""
from dataclasses import dataclass
import joblib

from agentops_guard.config import MODELS
from agentops_guard.ml.features import window_to_features


@dataclass
class Detection:
    is_anomaly: bool
    confidence: float  # probability of anomaly (0..1)


class Detector:
    def __init__(self, path=MODELS / "detector.joblib"):
        bundle = joblib.load(path)  # {"model": ..., "columns": [...]}
        self.model = bundle["model"]
        self.columns = bundle["columns"]

    def predict(self, lines: list[str]) -> Detection:
        X = window_to_features(lines, self.columns)
        # TODO: use predict_proba for RandomForest; for IsolationForest map
        #       decision_function to 0..1 (document the choice)
        proba = float(self.model.predict_proba(X)[0, 1])
        return Detection(is_anomaly=proba >= 0.5, confidence=proba)
