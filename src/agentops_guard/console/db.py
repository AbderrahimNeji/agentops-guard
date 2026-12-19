"""Persistence for the console (SQLite by default, any SQLAlchemy URL via CONSOLE_DB_URL)."""
import os
import threading
import time

from sqlalchemy import JSON, Column
from sqlmodel import Field, Session, SQLModel, create_engine, select  # noqa: F401  (re-exported)

from agentops_guard.config import ROOT


class Incident(SQLModel, table=True):
    id: str = Field(primary_key=True)
    created_at: float = Field(default_factory=time.time, index=True)
    source: str = "api"                     # api | replay | console
    status: str = Field(default="queued", index=True)
    # queued | running | normal | resolved | awaiting_approval | failed
    mode: str | None = None                 # online (Gemini) | offline
    is_anomaly: bool | None = None
    confidence: float | None = None
    degraded: bool = False
    diagnosis: str | None = None
    sources: list = Field(default_factory=list, sa_column=Column(JSON))
    unusual_events: list = Field(default_factory=list, sa_column=Column(JSON))
    missing_events: list = Field(default_factory=list, sa_column=Column(JSON))
    log_lines: list = Field(default_factory=list, sa_column=Column(JSON))
    errors: list = Field(default_factory=list, sa_column=Column(JSON))
    steps: list = Field(default_factory=list, sa_column=Column(JSON))   # [{node, ms}]
    latency_ms: float | None = None
    # Only known for replayed LogHub blocks (used for live detection metrics)
    ground_truth: int | None = None
    expected_runbook: str | None = None


class ActionRecord(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    incident_id: str = Field(foreign_key="incident.id", index=True)
    created_at: float = Field(default_factory=time.time)
    name: str
    args: dict = Field(default_factory=dict, sa_column=Column(JSON))
    justification: str = ""
    risk: str = "unknown"
    verdict: str                            # supervisor: executed | needs_approval | blocked
    reason: str = ""
    status: str = Field(index=True)         # executed | pending | approved | rejected | blocked
    result: str | None = None
    decided_by: str | None = None
    decided_at: float | None = None
    comment: str | None = None


class AuditEvent(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    ts: float = Field(default_factory=time.time, index=True)
    incident_id: str | None = Field(default=None, index=True)
    actor: str                              # detector | diagnostic | action | supervisor | operator:<name> | system
    event: str
    detail: dict = Field(default_factory=dict, sa_column=Column(JSON))


_engine = None
_lock = threading.Lock()


def engine():
    global _engine
    with _lock:  # first requests arrive concurrently: create the schema once
        if _engine is None:
            _engine = _make_engine()
    return _engine


def _make_engine():
    url = os.getenv("CONSOLE_DB_URL", f"sqlite:///{ROOT / 'console.db'}")
    kw = {"connect_args": {"check_same_thread": False}} if url.startswith("sqlite") else {}
    eng = create_engine(url, **kw)
    SQLModel.metadata.create_all(eng)
    return eng


def reset_engine(url: str) -> None:
    """Used by tests to point the console at a throwaway database."""
    global _engine
    os.environ["CONSOLE_DB_URL"] = url
    _engine = None


def session() -> Session:
    return Session(engine(), expire_on_commit=False)
