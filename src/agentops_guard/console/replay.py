"""Replays held-out LogHub HDFS blocks (demo/replay.jsonl) as a live log feed:
lines are streamed to the console, then each block is handed to the agents."""
import json
import threading
import time

from agentops_guard.config import ROOT
from agentops_guard.console import service
from agentops_guard.console.bus import bus

REPLAY_FILE = ROOT / "demo" / "replay.jsonl"


class Replayer:
    def __init__(self):
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.position = 0
        self.speed = 1.0

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def status(self) -> dict:
        total = sum(1 for _ in REPLAY_FILE.open()) if REPLAY_FILE.exists() else 0
        return {"running": self.running, "position": self.position, "total": total, "speed": self.speed}

    def start(self, speed: float = 1.0) -> dict:
        self.speed = max(0.25, min(float(speed), 20.0))
        if not self.running:
            self._stop.clear()
            self._thread = threading.Thread(target=self._loop, daemon=True, name="replayer")
            self._thread.start()
        bus.publish("replay.status", **self.status())
        return self.status()

    def stop(self) -> dict:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)
        bus.publish("replay.status", **self.status())
        return self.status()

    def _loop(self):
        blocks = [json.loads(l) for l in REPLAY_FILE.open()]
        while not self._stop.is_set():
            if self.position >= len(blocks):
                self.position = 0
            b = blocks[self.position]
            self.position += 1
            for line in b["lines"]:
                if self._stop.is_set():
                    return
                bus.publish("log", line=line, block=b["block"])
                time.sleep(0.12 / self.speed)
            inc = service.create_incident(b["lines"], source="replay", ground_truth=b["label"],
                                          expected_runbook=b.get("expected_runbook"))
            service.worker.submit(inc.id)
            # back-pressure: don't let the feed outrun the agents (the LLM is rate-limited)
            while service.worker.pending() > 1 and not self._stop.is_set():
                time.sleep(0.2)
            bus.publish("replay.status", **self.status())


replayer = Replayer()
