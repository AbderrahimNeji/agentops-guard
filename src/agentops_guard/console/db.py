"""Persistence for the console (SQLite by default, any SQLAlchemy URL via CONSOLE_DB_URL)."""
import os
import threading
import time
from pathlib import Path

from sqlalchemy import JSON, Column
from sqlmodel import Field, Session, SQLModel, create_engine, select  # noqa: F401  (re-exported)

from agentops_guard.config import ROOT


class Incident(SQLModel, table=True):
    id: str = Field(primary_key=True)
    created_at: float = Field(default_factory=time.time, index=True)
    source: str = "api"                     # api | replay | console
    status: str = Field(default="queued", index=True)
    # queued | running | normal | resolved | awaiting_approval | contained | escalated | needs_check | expired | failed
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
    # Operator feedback: "confirmed" | "false_alarm" (used by scripts/retrain_with_feedback.py)
    operator_label: str | None = Field(default=None, index=True)
    labelled_by: str | None = None
    labelled_at: float | None = None
    # Open-set guard: lines of unknown event types, and whether a runbook explains the incident
    novel_events: list = Field(default_factory=list, sa_column=Column(JSON))
    runbook_match: bool | None = None
    # LLM usage for this incident (online mode)
    llm_calls: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    # Actions the agents did not propose because operators kept rejecting them
    suppressed_actions: list = Field(default_factory=list, sa_column=Column(JSON))
    # An incident whose approvals expired is analysed again as a new incident
    reevaluation_of: str | None = None
    reevaluated_as: str | None = None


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
    status: str = Field(index=True)         # executed | blocked | pending | expired | rejected
    # While it runs: running. Then executed or approved (done) | failed (not done) | unknown
    result: str | None = None
    decided_by: str | None = None
    decided_at: float | None = None
    comment: str | None = None
    # Id the target knows this operation by (agents/execution.py)
    op_id: str | None = None
    # LangGraph interrupt this action waits on (None: decided without resuming a graph)
    interrupt_id: str | None = None
    # After this time a pending request can no longer be approved (None: no limit)
    expires_at: float | None = None


class AuditEvent(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    ts: float = Field(default_factory=time.time, index=True)
    incident_id: str | None = Field(default=None, index=True)
    actor: str                              # detector | diagnostic | action | supervisor | operator:<name> | system
    event: str
    detail: dict = Field(default_factory=dict, sa_column=Column(JSON))


class User(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    username: str = Field(index=True, unique=True)
    password_hash: str
    role: str = "viewer"                    # viewer | operator | admin
    created_at: float = Field(default_factory=time.time)
    disabled: bool = False


_engine = None
_lock = threading.Lock()


def engine():
    global _engine
    with _lock:  # first requests arrive concurrently: create the schema once
        if _engine is None:
            _engine = _make_engine()
    return _engine


def database_url() -> str:
    return os.getenv("CONSOLE_DB_URL", f"sqlite:///{ROOT / 'console.db'}")


def _make_engine():
    url = database_url()
    kw = {"connect_args": {"check_same_thread": False}} if url.startswith("sqlite") else {"pool_pre_ping": True}
    eng = create_engine(url, **kw)
    migrate(eng)
    return eng


def alembic_config():
    from alembic.config import Config
    cfg = Config()
    cfg.set_main_option("script_location", str(Path(__file__).parent / "migrations"))
    cfg.set_main_option("sqlalchemy.url", database_url().replace("%", "%%"))
    return cfg


def migrate(eng) -> None:
    """Bring the schema to the latest Alembic revision (SQLite and PostgreSQL alike)."""
    from alembic import command
    cfg = alembic_config()
    with eng.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "head")


def reset_engine(url: str) -> None:
    """Used by tests to point the console at a throwaway database."""
    global _engine
    os.environ["CONSOLE_DB_URL"] = url
    _engine = None


def session() -> Session:
    return Session(engine(), expire_on_commit=False)

