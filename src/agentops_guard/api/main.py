"""HTTP API: the original synchronous `/incident` endpoint plus the operations console API
(`/api/*`): incidents, human approvals, metrics, audit trail, live event stream, log replay."""
import asyncio
import csv
import io
import json
import logging
import os
import threading
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from agentops_guard.config import ROOT
from agentops_guard.console import auth, service
from agentops_guard.console.bus import bus
from agentops_guard.console.db import ActionRecord, AuditEvent, Incident, User, select, session
from agentops_guard.console.replay import replayer

log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app):
    auth.bootstrap_users()  # also runs the database migrations
    service.recover_interrupted()
    stop = threading.Event()

    def every_30s(job):
        while not stop.wait(30):
            try:
                job()
            except Exception:  # tried again at the next turn
                log.exception("%s failed", job.__name__)

    # One thread each: a target slow to answer must not delay the expiry of approvals
    for job in (service.expire_stale, service.recheck_unknown):
        threading.Thread(target=every_30s, args=(job,), daemon=True, name=job.__name__).start()
    yield
    stop.set()


app = FastAPI(title="AgentOps Guard", version="1.1.0", lifespan=lifespan,
              description="Supervised multi-agent incident handling on HDFS logs.")
app.add_middleware(CORSMiddleware,
                   allow_origins=os.getenv("CORS_ORIGINS", "http://localhost:3000").split(","),
                   allow_credentials=True, allow_methods=["*"], allow_headers=["*"])


class IncidentIn(BaseModel):
    log_lines: list[str] = Field(min_length=1, max_length=5000)


class Decision(BaseModel):
    comment: str = Field(default="", max_length=500)


class ReevaluateIn(BaseModel):
    log_lines: list[str] | None = Field(default=None, min_length=1, max_length=5000)


class LabelIn(BaseModel):
    label: str = Field(pattern=r"^(confirmed|false_alarm)$")


class Login(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=200)


class NewUser(BaseModel):
    username: str = Field(min_length=3, max_length=40, pattern=r"^[A-Za-z0-9_.-]+$")
    password: str = Field(min_length=8, max_length=200)
    role: str = Field(pattern=r"^(viewer|operator|admin)$")


class ReplayIn(BaseModel):
    speed: float = 1.0


# ---------------------------------------------------------------- original endpoints
@app.get("/health")
@app.get("/api/health")
def health() -> dict:
    from agentops_guard.agents.llm import llm_mode
    from agentops_guard.config import GEMINI_MODEL
    mode = llm_mode()
    return {"status": "ok", "llm_mode": mode, "model": GEMINI_MODEL if mode == "online" else None,
            "queue": service.worker.pending(), "replay": replayer.status()}


# ---------------------------------------------------------------- authentication
@app.post("/api/auth/login")
def login(body: Login, response: Response) -> dict:
    u = auth.authenticate(body.username, body.password)
    response.set_cookie(auth.COOKIE, auth.issue_token(u), max_age=auth.TOKEN_TTL_S, httponly=True,
                        samesite=os.getenv("COOKIE_SAMESITE", "lax"), secure=os.getenv("COOKIE_SECURE") == "1",
                        path="/")
    with session() as s:
        service._audit(s, None, f"user:{u.username}", "login")
        s.commit()
    return auth.public(u)


@app.post("/api/auth/logout")
def logout(response: Response) -> dict:
    response.delete_cookie(auth.COOKIE, path="/")
    return {"ok": True}


@app.get("/api/auth/me")
def me(u: User = Depends(auth.viewer)) -> dict:
    return auth.public(u)


@app.get("/api/users")
def users(_: User = Depends(auth.admin)) -> list[dict]:
    with session() as s:
        return [auth.public(u) for u in s.exec(select(User).order_by(User.created_at)).all()]


@app.post("/api/users", status_code=201)
def add_user(body: NewUser, current: User = Depends(auth.admin)) -> dict:
    try:
        u = auth.create_user(body.username, body.password, body.role)
    except ValueError as e:
        raise HTTPException(409, str(e))
    with session() as s:
        service._audit(s, None, f"user:{current.username}", "user_created", username=u.username, role=u.role)
        s.commit()
    return auth.public(u)


@app.post("/incident", dependencies=[Depends(auth.operator)])
def handle_incident(body: IncidentIn) -> dict:
    """Synchronous run without persistence (kept for scripts and the evaluation)."""
    from agentops_guard.agents.graph import run_incident  # lazy: heavy imports
    return run_incident(body.log_lines)


# ---------------------------------------------------------------- incidents
@app.post("/api/incidents", status_code=202, dependencies=[Depends(auth.operator)])
def submit_incident(body: IncidentIn) -> dict:
    inc = service.create_incident(body.log_lines, source="console")
    service.worker.submit(inc.id)
    return service.incident_dict(inc)


@app.get("/api/incidents", dependencies=[Depends(auth.viewer)])
def list_incidents(status: str | None = None, anomalies_only: bool = True,
                   limit: int = Query(100, le=1000)) -> list[dict]:
    with session() as s:
        q = select(Incident).order_by(Incident.created_at.desc()).limit(limit)
        if status:
            q = q.where(Incident.status == status)
        elif anomalies_only:
            q = q.where(Incident.status.not_in(["normal"]))
        incs = s.exec(q).all()
        acts = s.exec(select(ActionRecord).where(ActionRecord.incident_id.in_([i.id for i in incs]))).all()
    by_inc: dict[str, list] = {}
    for a in acts:
        by_inc.setdefault(a.incident_id, []).append(a)
    out = []
    for i in incs:
        d = service.incident_dict(i, by_inc.get(i.id, []))
        d.pop("log_lines")
        d["line_count"] = len(i.log_lines)
        out.append(d)
    return out


@app.get("/api/incidents/{incident_id}", dependencies=[Depends(auth.viewer)])
def get_incident(incident_id: str) -> dict:
    with session() as s:
        inc = s.get(Incident, incident_id)
        if inc is None:
            raise HTTPException(404, "incident not found")
        acts = s.exec(select(ActionRecord).where(ActionRecord.incident_id == incident_id)).all()
        audit = s.exec(select(AuditEvent).where(AuditEvent.incident_id == incident_id)
                       .order_by(AuditEvent.ts)).all()
    d = service.incident_dict(inc, acts)
    d["audit"] = [e.model_dump() for e in audit]
    return d


@app.post("/api/incidents/{incident_id}/label")
def label_incident(incident_id: str, body: LabelIn, u: User = Depends(auth.operator)) -> dict:
    try:
        return service.label_incident(incident_id, body.label, u.username)
    except LookupError:
        raise HTTPException(404, "incident not found")
    except service.ApprovalError as e:
        raise HTTPException(409, str(e))


@app.post("/api/incidents/{incident_id}/reevaluate", status_code=202)
def reevaluate(incident_id: str, body: ReevaluateIn, u: User = Depends(auth.operator)) -> dict:
    """Analyse an expired incident again. Send a fresh log window to judge the current state."""
    try:
        inc = service.reevaluate(incident_id, u.username, body.log_lines)
    except LookupError:
        raise HTTPException(404, "incident not found")
    except service.ApprovalError as e:
        raise HTTPException(409, str(e))
    service.worker.submit(inc.id)
    return service.incident_dict(inc)


@app.get("/api/feedback", dependencies=[Depends(auth.viewer)])
def feedback() -> dict:
    from agentops_guard.console import feedback as fb
    min_n, max_rate = fb._thresholds()
    return {"actions": fb.action_stats(), "labels": fb.label_counts(),
            "rule": {"min_decisions": min_n, "max_approval_rate": max_rate}}


# ---------------------------------------------------------------- approvals
@app.get("/api/approvals", dependencies=[Depends(auth.viewer)])
def approvals() -> list[dict]:
    service.expire_stale()
    with session() as s:
        rows = s.exec(select(ActionRecord, Incident).join(Incident)
                      .where(ActionRecord.status == "pending", Incident.status != "running").order_by(ActionRecord.created_at)).all()
    return [{**a.model_dump(), "incident": {"id": i.id, "diagnosis": i.diagnosis, "sources": i.sources,
                                            "confidence": i.confidence, "degraded": i.degraded,
                                            "created_at": i.created_at}} for a, i in rows]


def _decide(action_id: int, body: Decision, approve: bool, u: User) -> dict:
    try:
        return service.decide_action(action_id, approve, u.username, body.comment)
    except LookupError:
        raise HTTPException(404, "action not found")
    except service.ApprovalError as e:
        raise HTTPException(409, str(e))


@app.post("/api/actions/{action_id}/approve")
def approve(action_id: int, body: Decision, u: User = Depends(auth.operator)) -> dict:
    return _decide(action_id, body, True, u)


@app.post("/api/actions/{action_id}/check")
def check(action_id: int, u: User = Depends(auth.operator)) -> dict:
    """Ask the target whether an action with an unknown outcome took effect. Runs nothing."""
    try:
        return service.check_action(action_id, u.username)
    except LookupError:
        raise HTTPException(404, "action not found")
    except service.ApprovalError as e:
        raise HTTPException(409, str(e))


@app.post("/api/actions/{action_id}/reject")
def reject(action_id: int, body: Decision, u: User = Depends(auth.operator)) -> dict:
    return _decide(action_id, body, False, u)


# ---------------------------------------------------------------- metrics & audit
@app.get("/api/metrics", dependencies=[Depends(auth.viewer)])
def get_metrics() -> dict:
    return service.metrics()


@app.get("/api/audit", dependencies=[Depends(auth.viewer)])
def audit(actor: str | None = None, event: str | None = None, incident_id: str | None = None,
          limit: int = Query(200, le=5000), format: str = "json"):
    with session() as s:
        q = select(AuditEvent).order_by(AuditEvent.ts.desc()).limit(limit)
        if actor:
            q = q.where(AuditEvent.actor.startswith(actor))
        if event:
            q = q.where(AuditEvent.event == event)
        if incident_id:
            q = q.where(AuditEvent.incident_id == incident_id)
        rows = [e.model_dump() for e in s.exec(q).all()]
    if format == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["ts", "incident_id", "actor", "event", "detail"])
        for r in rows:
            w.writerow([r["ts"], r["incident_id"], r["actor"], r["event"], json.dumps(r["detail"])])
        return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                                 headers={"Content-Disposition": "attachment; filename=audit.csv"})
    return rows


# ---------------------------------------------------------------- demo data & replay
@app.get("/api/scenarios", dependencies=[Depends(auth.viewer)])
def scenarios() -> list[dict]:
    return json.loads((ROOT / "demo" / "scenarios.json").read_text())


@app.get("/api/policy", dependencies=[Depends(auth.viewer)])
def policy() -> dict:
    from agentops_guard.agents.supervisor import load_policy
    from agentops_guard.tools.registry import ACTIONS
    return {"policy": load_policy(), "catalogue": {k: v.risk for k, v in ACTIONS.items()}}


@app.post("/api/replay/start", dependencies=[Depends(auth.operator)])
def replay_start(body: ReplayIn) -> dict:
    return replayer.start(body.speed)


@app.post("/api/replay/stop", dependencies=[Depends(auth.operator)])
def replay_stop() -> dict:
    return replayer.stop()


# ---------------------------------------------------------------- live stream (SSE)
@app.get("/api/stream", dependencies=[Depends(auth.viewer)])
async def stream():
    q = bus.subscribe()

    async def gen():
        try:
            yield "retry: 3000\n\n"
            while True:
                try:
                    payload = await asyncio.wait_for(q.get(), timeout=15)
                    yield f"data: {payload}\n\n"
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"
        finally:
            bus.unsubscribe(q)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
