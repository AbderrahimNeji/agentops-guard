"""Append-only JSONL trace: every agent step + every supervisor decision.
This is your observability / audit log (a key point for the Thales offers)."""
import json
import time
import uuid

from agentops_guard.config import TRACES


class Trace:
    def __init__(self, incident_id: str | None = None):
        self.incident_id = incident_id or uuid.uuid4().hex[:8]
        TRACES.mkdir(exist_ok=True)
        self.path = TRACES / f"{self.incident_id}.jsonl"

    def log(self, agent: str, event: str, **data) -> None:
        rec = {"ts": time.time(), "incident": self.incident_id, "agent": agent, "event": event, **data}
        with self.path.open("a") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
