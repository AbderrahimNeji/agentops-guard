"""Thin wrapper used by the Detector agent."""
from dataclasses import dataclass, field

import joblib

from agentops_guard.config import MODELS
from agentops_guard.ml.features import TemplateMatcher, readable, window_to_features
from agentops_guard.ml.novelty import novel_lines


@dataclass
class Detection:
    is_anomaly: bool
    confidence: float  # probability of anomaly (0..1)
    unusual: list[str] = field(default_factory=list)  # non-routine events seen
    missing: list[str] = field(default_factory=list)  # routine events absent
    novel: list[str] = field(default_factory=list)  # lines matching no known HDFS event type


class Detector:
    def __init__(self, path=MODELS / "detector.joblib"):
        bundle = joblib.load(path)  # {"model", "columns", "templates", "routine", "name"}
        self.model = bundle["model"]
        self.columns = bundle["columns"]
        self.templates = bundle["templates"]
        self.routine = bundle["routine"]
        self.matcher = TemplateMatcher(self.templates)

    def predict(self, lines: list[str]) -> Detection:
        X, seen = window_to_features(lines, self.columns, self.matcher)
        proba = float(self.model.predict_proba(X)[0, 1])
        unusual = [readable(self.templates[e]) for e in sorted(seen) if e not in self.routine]
        missing = [readable(self.templates[e]) for e in self.routine if e not in seen] if seen else []
        novel = novel_lines(lines, self.templates)
        # an unknown event type is never "normal": the model cannot see it, so a human must
        return Detection(is_anomaly=proba >= 0.5 or bool(novel), confidence=proba, unusual=unusual,
                         missing=missing, novel=novel)
