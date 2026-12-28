"""Simulated target system: remembers what became of each operation.

The actions stay simulated, but their effect is recorded outside the console and the graph, as
a real cluster would do. After a crash the console can then ask the target what happened instead
of trusting its own memory. Each operation carries an id chosen before it runs (an idempotency
key): the first outcome recorded for an id is final, so it never takes effect twice, and a
refused operation can never land later.

A real integration would replace `lookup` with a query on the target, such as a change id.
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


def _record(op_id: str, action: str, args: dict, outcome: str) -> str:
    """Record the outcome unless the operation already has one. Returns the outcome that counts."""
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS operation_log "
                   "(op_id TEXT PRIMARY KEY, action TEXT, args TEXT, outcome TEXT, ts REAL)")
        db.execute("INSERT OR IGNORE INTO operation_log VALUES (?, ?, ?, ?, ?)",
                   (op_id, action, json.dumps(args, default=str), outcome, time.time()))
        return db.execute("SELECT outcome FROM operation_log WHERE op_id = ?", (op_id,)).fetchone()[0]


def apply(op_id: str, action: str, args: dict) -> None:
    if _record(op_id, action, args, "done") == "rejected":
        raise RuntimeError("the target refused this operation")


def reject(op_id: str, action: str, args: dict) -> None:
    """The target refuses the operation. Nothing in the simulation refuses by itself: used by tests."""
    _record(op_id, action, args, "rejected")


def lookup(op_id: str) -> str | None:
    """"done", "rejected", or None when there is no trace, which proves nothing.
    Raises if the target cannot answer."""
    path = _path()
    if not path.exists():
        raise ConnectionError("simulated cluster state not found")
    with closing(sqlite3.connect(path, timeout=5)) as db:
        row = db.execute("SELECT outcome FROM operation_log WHERE op_id = ?", (op_id,)).fetchone()
    return row[0] if row else None
