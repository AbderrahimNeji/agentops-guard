"""Runs incidents through the agent graph, records every step, and closes the
human-in-the-loop: actions the supervisor marked `needs_approval` wait in a queue
until an operator approves (then they run) or rejects them."""
import os
import queue
import statistics
import threading
import time
import uuid

from agentops_guard.console import notify
from agentops_guard.console.bus import bus
from agentops_guard.console.db import ActionRecord, AuditEvent, Incident, select, session
from agentops_guard.tools.registry import ACTIONS

STATUS_OF_VERDICT = {"executed": "executed", "needs_approval": "pending", "blocked": "blocked"}


def _audit(s, incident_id, actor, event, **detail):
    s.add(AuditEvent(incident_id=incident_id, actor=actor, event=event, detail=detail))


def incident_dict(inc: Incident, actions: list[ActionRecord] | None = None) -> dict:
    d = inc.model_dump()
    if actions is not None:
        d["actions"] = [a.model_dump() for a in actions]
    return d


def _step_summary(node: str, update: dict) -> dict:
    keys = {"detector": ["is_anomaly", "confidence", "unusual_events", "missing_events", "novel_events", "degraded"],
            "diagnostic": ["diagnosis", "sources", "runbook_match", "degraded"],
            "action": ["proposed_actions", "feedback_suppressed", "degraded"],
            "supervisor": ["decisions", "executed"]}[node]
    return {k: update[k] for k in keys if k in update}


# ---------------------------------------------------------------- incidents
def create_incident(log_lines: list[str], source: str = "api", ground_truth: int | None = None,
                    expected_runbook: str | None = None) -> Incident:
    inc = Incident(id=uuid.uuid4().hex[:8], source=source, log_lines=log_lines,
                   ground_truth=ground_truth, expected_runbook=expected_runbook)
    with session() as s:
        s.add(inc)
        _audit(s, inc.id, "system", "incident_received", source=source, lines=len(log_lines))
        s.commit()
    bus.publish("incident.created", incident=incident_dict(inc))
    return inc


def process_incident(incident_id: str, graph=None) -> dict:
    """Run the LangGraph pipeline node by node, persisting and streaming each step."""
    from agentops_guard.agents.graph import build_graph
    from agentops_guard.agents.llm import llm_mode, start_usage

    with session() as s:
        inc = s.get(Incident, incident_id)
        inc.status, inc.mode = "running", llm_mode()
        s.add(inc)
        s.commit()
    bus.publish("incident.running", incident_id=incident_id, mode=inc.mode)

    from agentops_guard.console.feedback import suppressed_actions
    state = {"incident_id": incident_id, "log_lines": inc.log_lines, "mode": inc.mode,
             "degraded": False, "errors": [], "suppressed_actions": suppressed_actions()}
    steps, t0, last = [], time.perf_counter(), time.perf_counter()
    usage = start_usage()
    try:
        for chunk in (graph or _graph()).stream(state, stream_mode="updates"):
            for node, update in chunk.items():
                now = time.perf_counter()
                update = update or {}
                state.update(update)
                summary = _step_summary(node, update)
                steps.append({"node": node, "ms": round((now - last) * 1000, 1)})
                last = now
                with session() as s:
                    _audit(s, incident_id, node, "step", **summary)
                    s.commit()
                bus.publish("incident.step", incident_id=incident_id, node=node,
                            ms=steps[-1]["ms"], data=summary)
    except Exception as e:  # the graph itself should not fail; record it if it does
        with session() as s:
            inc = s.get(Incident, incident_id)
            inc.status, inc.errors, inc.steps = "failed", [f"pipeline: {e!r}"], steps
            s.add(inc)
            _audit(s, incident_id, "system", "pipeline_failed", error=repr(e))
            s.commit()
        bus.publish("incident.completed", incident=incident_dict(inc, []))
        notify.incident_finished(incident_dict(inc, []))
        return incident_dict(inc, [])

    with session() as s:
        inc = s.get(Incident, incident_id)
        inc.is_anomaly = bool(state.get("is_anomaly"))
        inc.confidence = state.get("confidence")
        inc.degraded = bool(state.get("degraded"))
        inc.diagnosis = state.get("diagnosis")
        inc.sources = state.get("sources") or []
        inc.unusual_events = state.get("unusual_events") or []
        inc.missing_events = state.get("missing_events") or []
        inc.novel_events = state.get("novel_events") or []
        inc.runbook_match = state.get("runbook_match")
        inc.errors = state.get("errors") or []
        inc.steps = steps
        inc.suppressed_actions = state.get("feedback_suppressed") or []
        inc.llm_calls, inc.tokens_in, inc.tokens_out = usage["calls"], usage["input_tokens"], usage["output_tokens"]
        inc.latency_ms = round((time.perf_counter() - t0) * 1000, 1)
        actions = []
        results = iter(state.get("executed") or [])
        proposed = state.get("proposed_actions") or []
        for p, d in zip(proposed, state.get("decisions") or []):
            a = ActionRecord(incident_id=incident_id, name=d["action"], args=p.get("args") or {},
                             justification=p.get("justification", ""),
                             risk=ACTIONS[d["action"]].risk if d["action"] in ACTIONS else "unknown",
                             verdict=d["verdict"], reason=d["reason"], status=STATUS_OF_VERDICT[d["verdict"]])
            if a.status == "executed":
                a.result, a.decided_by, a.decided_at = next(results, None), "supervisor", time.time()
            s.add(a)
            actions.append(a)
        inc.status = _status(inc, actions)
        s.add(inc)
        _audit(s, incident_id, "system", "incident_completed", status=inc.status, latency_ms=inc.latency_ms)
        s.commit()
        for a in actions:
            s.refresh(a)
    out = incident_dict(inc, actions)
    bus.publish("incident.completed", incident=out)
    notify.incident_finished(out)
    return out


def _status(inc: Incident, actions: list[ActionRecord]) -> str:
    if not inc.is_anomaly:
        return "normal"
    if any(a.status == "pending" for a in actions):
        return "awaiting_approval"
    if inc.runbook_match is False:
        return "escalated"          # no runbook covers it: a ticket was opened for a human
    if actions and all(a.status in ("blocked", "rejected") for a in actions):
        return "contained"          # nothing was allowed to run: needs a human look
    return "resolved"


_graph_cache = None


def _graph():
    global _graph_cache
    if _graph_cache is None:
        from agentops_guard.agents.graph import build_graph
        _graph_cache = build_graph()
    return _graph_cache


# ---------------------------------------------------------------- approvals
class ApprovalError(ValueError):
    pass


def decide_action(action_id: int, approve: bool, operator: str, comment: str = "") -> dict:
    operator = (operator or "").strip()
    if not operator:
        raise ApprovalError("operator name is required")
    with session() as s:
        a = s.get(ActionRecord, action_id)
        if a is None:
            raise LookupError(action_id)
        if a.status != "pending":
            # Blocked actions are never overridable from the console: the mandate is final.
            raise ApprovalError(f"action is '{a.status}', only pending actions can be decided")
        a.decided_by, a.decided_at, a.comment = operator, time.time(), comment or None
        if approve:
            a.status = "approved"
            a.result = ACTIONS[a.name].run(**a.args)
        else:
            a.status = "rejected"
        s.add(a)
        _audit(s, a.incident_id, f"operator:{operator}", "action_approved" if approve else "action_rejected",
               action=a.name, action_id=a.id, comment=comment, result=a.result)
        inc = s.get(Incident, a.incident_id)
        siblings = s.exec(select(ActionRecord).where(ActionRecord.incident_id == inc.id)).all()
        inc.status = _status(inc, siblings)
        s.add(inc)
        s.commit()
        s.refresh(a)
    out = a.model_dump()
    bus.publish("action.decided", action=out, incident_status=inc.status)
    return out


def label_incident(incident_id: str, label: str, operator: str) -> dict:
    if label not in ("confirmed", "false_alarm"):
        raise ApprovalError("label must be 'confirmed' or 'false_alarm'")
    with session() as s:
        inc = s.get(Incident, incident_id)
        if inc is None:
            raise LookupError(incident_id)
        if inc.status in ("queued", "running"):
            raise ApprovalError("incident is still being processed")
        inc.operator_label, inc.labelled_by, inc.labelled_at = label, operator, time.time()
        s.add(inc)
        _audit(s, incident_id, f"operator:{operator}", "incident_labelled", label=label)
        s.commit()
    bus.publish("incident.labelled", incident_id=incident_id, label=label)
    return incident_dict(inc)


# ---------------------------------------------------------------- metrics
def _pct(xs, q):
    if not xs:
        return None
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(q * (len(xs) - 1))))]


def metrics(window_s: float = 1800, bucket_s: float = 60) -> dict:
    with session() as s:
        incs = s.exec(select(Incident)).all()
        acts = s.exec(select(ActionRecord)).all()
    done = [i for i in incs if i.status not in ("queued", "running")]
    anomalies = [i for i in done if i.is_anomaly]
    lat = [i.latency_ms for i in anomalies if i.latency_ms is not None]
    by_status: dict[str, int] = {}
    for a in acts:
        by_status[a.status] = by_status.get(a.status, 0) + 1
    labelled = [i for i in done if i.ground_truth is not None]
    tp = sum(1 for i in labelled if i.is_anomaly and i.ground_truth == 1)
    fp = sum(1 for i in labelled if i.is_anomaly and i.ground_truth == 0)
    fn = sum(1 for i in labelled if not i.is_anomaly and i.ground_truth == 1)
    tn = sum(1 for i in labelled if not i.is_anomaly and i.ground_truth == 0)
    rb = [i for i in anomalies if i.expected_runbook]
    now = time.time()
    n_buckets = int(window_s // bucket_s)
    series = [{"t": now - (n_buckets - k) * bucket_s, "windows": 0, "anomalies": 0} for k in range(n_buckets)]
    for i in done:
        k = int((i.created_at - (now - window_s)) // bucket_s)
        if 0 <= k < n_buckets:
            series[k]["windows"] += 1
            series[k]["anomalies"] += bool(i.is_anomaly)
    return {
        "windows_analysed": len(done),
        "incidents": len(anomalies),
        "awaiting_approval": sum(1 for i in done if i.status == "awaiting_approval"),
        "degraded_incidents": sum(1 for i in anomalies if i.degraded),
        "actions": by_status,
        "high_risk_auto_executed": sum(1 for a in acts if a.status == "executed" and a.risk == "high"),
        "latency_ms": {"median": statistics.median(lat) if lat else None, "p95": _pct(lat, 0.95)},
        "detection": {"tp": tp, "fp": fp, "fn": fn, "tn": tn, "labelled": len(labelled)},
        "runbook_top1": {"hits": sum(1 for i in rb if i.sources and i.sources[0] == i.expected_runbook),
                         "total": len(rb)},
        "series": series,
        "llm_usage": _usage_summary(done),
    }


def _usage_summary(done: list[Incident]) -> dict:
    """Token totals; cost only when the operator configures prices (no built-in price list)."""
    used = [i for i in done if i.llm_calls]
    tin, tout = sum(i.tokens_in for i in used), sum(i.tokens_out for i in used)
    p_in, p_out = os.getenv("LLM_PRICE_INPUT_PER_MTOK"), os.getenv("LLM_PRICE_OUTPUT_PER_MTOK")
    cost = (tin * float(p_in) + tout * float(p_out)) / 1e6 if p_in and p_out else None
    return {"incidents": len(used), "calls": sum(i.llm_calls for i in used), "tokens_in": tin, "tokens_out": tout,
            "tokens_per_incident": round((tin + tout) / len(used)) if used else None,
            "cost": cost, "currency": os.getenv("LLM_PRICE_CURRENCY", "USD") if cost is not None else None}


# ---------------------------------------------------------------- worker
class IncidentWorker:
    """One background thread processes incidents in arrival order (the LLM is rate-limited anyway)."""

    def __init__(self):
        self.q: queue.Queue[str] = queue.Queue()
        self._thread: threading.Thread | None = None

    def start(self):
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._loop, daemon=True, name="incident-worker")
            self._thread.start()

    def submit(self, incident_id: str):
        self.start()
        self.q.put(incident_id)

    def pending(self) -> int:
        return self.q.qsize()

    def _loop(self):
        while True:
            iid = self.q.get()
            try:
                process_incident(iid)
            except Exception as e:  # never kill the worker
                bus.publish("worker.error", incident_id=iid, error=repr(e))


worker = IncidentWorker()
