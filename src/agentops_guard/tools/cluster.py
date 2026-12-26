"""Simulated target system: remembers which operations took effect.

The actions stay simulated, but their effect is recorded outside the console and the graph, as
a real cluster would do. After a crash the console can then ask the target what happened instead
of trusting its own memory. Each operation carries an id chosen before it runs (an idempotency
key): the same id never takes effect twice.

A real integration would replace `lookup` with a query on the target, such as a change id or
the start time of the service.
"""
import json
import os
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from agentops_guard.config import TRACES


def _path() -> Path:
    return Path(os.getenv("SIM_CLUSTER_DB", TRACES / "cluster.sim.db"))


def apply(op_id: str, action: str, args: dict) -> None:
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS operations (op_id TEXT PRIMARY KEY, action TEXT, args TEXT, ts REAL)")
        db.execute("INSERT OR IGNORE INTO operations VALUES (?, ?, ?, ?)",
                   (op_id, action, json.dumps(args, default=str), time.time()))


def lookup(op_id: str) -> bool:
    """True if the operation took effect, False if the target has no trace of it.
    Raises if the target cannot answer: a missing ledger is not proof that nothing happened."""
    path = _path()
    if not path.exists():
        raise ConnectionError("simulated cluster state not found")
    with closing(sqlite3.connect(path, timeout=5)) as db:
        return db.execute("SELECT 1 FROM operations WHERE op_id = ?", (op_id,)).fetchone() is not None
