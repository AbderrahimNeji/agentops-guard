"""Runs incidents through the agent graph, records every step, and closes the
human-in-the-loop: for each action the supervisor marked `needs_approval` the graph pauses
on an interrupt, and the operator's decision resumes it (the action runs only if approved)."""
import logging
import os
import queue
import statistics
import threading
import time
import uuid

from agentops_guard.console import notify
from agentops_guard.console.bus import bus
from agentops_guard.console.db import ActionRecord, AuditEvent, Incident, database_url, select, session
from agentops_guard.tools.registry import ACTIONS

log = logging.getLogger(__name__)

# An automatic action is written as "running" before it starts, then gets its outcome
STATUS_OF_VERDICT = {"executed": "running", "needs_approval": "pending", "blocked": "blocked"}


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
            "supervisor": ["decisions"],
            "execute": ["executed", "auto_outcomes"]}[node]
    return {k: update[k] for k in keys if k in update}


# ---------------------------------------------------------------- incidents
def create_incident(log_lines: list[str], source: str = "api", ground_truth: int | None = None,
                    expected_runbook: str | None = None, reevaluation_of: str | None = None) -> Incident:
    inc = Incident(id=uuid.uuid4().hex[:8], source=source, log_lines=log_lines,
                   ground_truth=ground_truth, expected_runbook=expected_runbook, reevaluation_of=reevaluation_of)
    with session() as s:
        s.add(inc)
        _audit(s, inc.id, "system", "incident_received", source=source, lines=len(log_lines))
        s.commit()
    bus.publish("incident.created", incident=incident_dict(inc))
    return inc


def process_incident(incident_id: str, graph=None) -> dict:
    """Run the LangGraph pipeline node by node, persisting and streaming each step."""
    from agentops_guard.agents.llm import llm_mode, start_usage

    with session() as s:
        inc = s.get(Incident, incident_id)
        inc.status, inc.mode = "running", llm_mode()
        s.add(inc)
        s.commit()
        already_applied = _already_applied(s, inc)
    bus.publish("incident.running", incident_id=incident_id, mode=inc.mode)

    from agentops_guard.console.feedback import suppressed_actions
    state = {"incident_id": incident_id, "log_lines": inc.log_lines, "mode": inc.mode,
             "degraded": False, "errors": [], "suppressed_actions": suppressed_actions(),
             "already_applied": already_applied}
    graph = graph or _graph()
    interrupts: dict[int, str] = {}  # index of the action -> interrupt it waits on
    steps, t0, last = [], time.perf_counter(), time.perf_counter()
    usage = start_usage()
    try:
        for chunk in graph.stream(state, _thread(incident_id), stream_mode="updates"):
            for node, update in chunk.items():
                if node == "__interrupt__":
                    interrupts.update({i.value["index"]: i.id for i in update})
                    continue
                now = time.perf_counter()
                update = update or {}
                state.update(update)
                summary = _step_summary(node, update)
                steps.append({"node": node, "ms": round((now - last) * 1000, 1)})
                last = now
                with session() as s:
                    _audit(s, incident_id, node, "step", **summary)
                    if node == "supervisor":  # committed before the graph moves on to `execute`
                        _plan(s, incident_id, state)
                    s.commit()
                bus.publish("incident.step", incident_id=incident_id, node=node,
                            ms=steps[-1]["ms"], data=summary)
    except Exception as e:  # the graph itself should not fail; record it if it does
        log.exception("the pipeline of incident %s failed", incident_id)
        with session() as s:
            inc = s.get(Incident, incident_id)
            inc.steps = steps
            return _close_unfinished(s, inc, f"pipeline: {e!r}")[0]

    with session() as s:
        inc = s.get(Incident, incident_id)
        _findings(inc, state)
        inc.steps = steps
        inc.suppressed_actions = state.get("feedback_suppressed") or []
        inc.llm_calls, inc.tokens_in, inc.tokens_out = usage["calls"], usage["input_tokens"], usage["output_tokens"]
        inc.latency_ms = round((time.perf_counter() - t0) * 1000, 1)
        actions = _actions(s, incident_id)
        outcomes = {o["index"]: o for o in state.get("auto_outcomes") or []}
        for i, a in enumerate(actions):
            if a.status == "running":
                a.status, a.result = _outcome_status(a, outcomes[i] if i in outcomes else _recover(a))
            elif a.status == "pending":
                a.interrupt_id = interrupts.get(i)
                if (ttl := _approval_ttl_s()) > 0:
                    a.expires_at = time.time() + ttl
            s.add(a)
        inc.status = _status(inc, actions)
        s.add(inc)
        _audit(s, incident_id, "system", "incident_completed", status=inc.status, latency_ms=inc.latency_ms)
        s.commit()
        for a in actions:
            s.refresh(a)
    if not interrupts:
        _forget(graph, incident_id)
    out = incident_dict(inc, actions)
    bus.publish("incident.completed", incident=out)
    notify.incident_finished(out)
    return out


def _findings(inc: Incident, state: dict) -> None:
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


def _actions(s, incident_id: str) -> list[ActionRecord]:
    """In the order the agent proposed them."""
    return list(s.exec(select(ActionRecord).where(ActionRecord.incident_id == incident_id)
                       .order_by(ActionRecord.id)).all())


def _plan(s, incident_id: str, state: dict) -> None:
    """Write down what the supervisor decided before anything runs. If the API dies midway,
    recover_interrupted() knows which actions had started and asks the target about them."""
    from agentops_guard.agents.execution import operation_id
    inc = s.get(Incident, incident_id)
    _findings(inc, state)
    s.add(inc)
    for i, (p, d) in enumerate(zip(state.get("proposed_actions") or [], state.get("decisions") or [])):
        a = ActionRecord(incident_id=incident_id, name=d["action"], args=p.get("args") or {},
                         justification=p.get("justification", ""),
                         risk=ACTIONS[d["action"]].risk if d["action"] in ACTIONS else "unknown",
                         verdict=d["verdict"], reason=d["reason"], status=STATUS_OF_VERDICT[d["verdict"]],
                         op_id=operation_id(incident_id, i))
        if a.status == "running":
            a.decided_by, a.decided_at = "supervisor", time.time()
        s.add(a)
        s.flush()  # ids follow the order of the proposals


def _close_unfinished(s, inc: Incident, error: str) -> tuple[dict, list[dict]]:
    """End an incident whose pipeline broke or died. Returns it with the actions that were running.
    Nothing is run again: started actions are checked on the target, and actions still waiting for
    a human expire, because their paused run is gone. The incident can then be re-evaluated."""
    actions, settled = _actions(s, inc.id), []
    for a in actions:
        if a.status == "running":
            a.status, a.result = _outcome_status(a, _recover(a))
            settled.append(a)
        elif a.status == "pending":
            a.status = "expired"
        else:
            continue
        s.add(a)
        _audit(s, inc.id, "system", "action_settled", action=a.name, action_id=a.id, outcome=a.status, result=a.result)
    inc.errors = [*(inc.errors or []), error]
    inc.status = _status(inc, actions) if actions else "failed"
    s.add(inc)
    _audit(s, inc.id, "system", "pipeline_failed", error=error, status=inc.status)
    s.commit()
    try:
        _forget(_graph(), inc.id)
    except Exception:
        log.exception("could not delete the checkpoints of incident %s", inc.id)
    out = incident_dict(inc, actions)
    bus.publish("incident.completed", incident=out)
    notify.incident_finished(out)
    return out, [a.model_dump() for a in settled]


def _status(inc: Incident, actions: list[ActionRecord]) -> str:
    if not inc.is_anomaly:
        return "normal"
    if any(a.status in ("pending", "running") for a in actions):
        return "awaiting_approval"
    if any(a.status == "unknown" for a in actions):
        return "needs_check"        # an action may or may not have happened
    if any(a.status == "failed" for a in actions):
        return "failed"             # an action did not happen
    if any(a.status == "expired" for a in actions):
        return "expired"            # nobody decided in time: re-evaluate before acting
    if actions and all(a.status in ("blocked", "rejected") for a in actions):
        return "contained"          # nothing was allowed to run: needs a human look
    if inc.runbook_match is False:
        return "escalated"          # no runbook covers it: a ticket was opened for a human
    return "resolved"


_graph_cache: tuple | None = None  # (database URL, graph)
_graph_lock = threading.Lock()


def _graph():
    global _graph_cache
    with _graph_lock:  # shared by the worker and the API threads
        url = database_url()
        if _graph_cache is None or _graph_cache[0] != url:
            from agentops_guard.agents.graph import build_graph
            from agentops_guard.console.checkpoints import make_checkpointer
            _graph_cache = (url, build_graph(make_checkpointer(url)))
        return _graph_cache[1]


def _thread(incident_id: str) -> dict:
    return {"configurable": {"thread_id": incident_id}}


def _forget(graph, incident_id: str) -> None:
    """Drop the checkpoints of a finished run; the console tables keep its history."""
    if checkpointer := getattr(graph, "checkpointer", None):
        checkpointer.delete_thread(incident_id)


# ---------------------------------------------------------------- approvals
class ApprovalError(ValueError):
    pass


# One decision at a time: two concurrent resumes of the same run could overwrite each other,
# and two operators deciding the same action must not both get through.
_decision_lock = threading.Lock()


def _approval_ttl_s() -> float:
    """How long a request can wait before its context is considered stale (0: never expires)."""
    return float(os.getenv("APPROVAL_TTL_MINUTES", "60")) * 60


def _paused_run(a: ActionRecord) -> tuple[dict | None, bool]:
    """(outcome the graph already recorded for this action, is the graph still waiting for it)."""
    snapshot = _graph().get_state(_thread(a.incident_id))
    outcome = next((o for o in snapshot.values.get("approvals") or [] if o["action_id"] == a.id), None)
    return outcome, a.interrupt_id in {i.id for i in snapshot.interrupts}


def _resume(a: ActionRecord, approve: bool, operator: str, comment: str, deliver: bool = True) -> dict:
    """Give the operator's answer to the paused graph and return the outcome it recorded.
    With deliver=False an approval only closes the run: the graph checks the target instead of
    running the action."""
    from langgraph.types import Command
    answer = {"approved": approve, "operator": operator, "comment": comment, "action_id": a.id,
              "op_id": a.op_id, "decision_id": uuid.uuid4().hex}
    config = _thread(a.incident_id)
    if deliver:
        config["configurable"]["decision_id"] = answer["decision_id"]
    _graph().invoke(Command(resume={a.interrupt_id: answer}), config)
    return _paused_run(a)[0]


def _rejected(operator: str, comment: str) -> dict:
    return {"approved": False, "operator": operator, "comment": comment, "result": None, "error": None, "effect": None}


def _recover(a: ActionRecord) -> dict:
    """Outcome of an action whose run never reported back. Asks the target, never reruns."""
    from agentops_guard.agents.execution import cut_short
    if a.interrupt_id:
        try:
            outcome, waiting = _paused_run(a)
            if outcome is None and waiting:
                outcome = _resume(a, True, a.decided_by, a.comment or "", deliver=False)
            if outcome:
                return outcome
        except Exception:  # checkpoints unusable: the target can still be asked directly
            log.exception("could not resume the paused run of incident %s", a.incident_id)
    return {"approved": True, "operator": a.decided_by, "comment": a.comment or "",
            **cut_short(a.name, a.op_id)}


def _outcome_status(a: ActionRecord, outcome: dict) -> tuple[str, str | None]:
    """(action status, text shown to the operator). An error alone is never reported as a failure:
    what counts is what the target says."""
    done = "executed" if a.verdict == "executed" else "approved"
    if not outcome.get("approved", True):
        return "rejected", None
    error = outcome["error"]
    if error is None:
        return done, outcome["result"]
    return {
        "done": (done, f"DONE: found on the target after an error ({error})"),
        "not_done": ("failed", f"NOT DONE: refused by the target ({error})"),
    }.get(outcome["effect"], ("unknown", f"UNKNOWN: check the target before doing it again ({error})"))


def _save(s, a: ActionRecord, actor: str, event: str, **detail) -> dict:
    """Commit a change of one action with its audit event, then update the incident."""
    s.add(a)
    _audit(s, a.incident_id, actor, event, action=a.name, action_id=a.id, outcome=a.status, **detail)
    inc = s.get(Incident, a.incident_id)
    siblings = _actions(s, inc.id)
    before, inc.status = inc.status, _status(inc, siblings)
    s.add(inc)
    s.commit()
    s.refresh(a)
    if a.interrupt_id and not any(x.status in ("pending", "running") for x in siblings):
        _forget(_graph(), a.incident_id)
    out = a.model_dump()
    bus.publish("action.decided", action=out, incident_status=inc.status)
    if inc.status != before and inc.status in ("needs_check", "expired"):  # someone has to act
        notify.incident_finished(incident_dict(inc, siblings))
    return out


def _record(s, a: ActionRecord, outcome: dict) -> dict:
    a.status, a.result = _outcome_status(a, outcome)
    a.decided_by, a.comment = outcome["operator"], outcome["comment"] or None
    a.decided_at = a.decided_at or time.time()
    return _save(s, a, f"operator:{a.decided_by}", "action_approved" if outcome["approved"] else "action_rejected",
                 comment=a.comment or "", result=a.result)


def decide_action(action_id: int, approve: bool, operator: str, comment: str = "") -> dict:
    operator = (operator or "").strip()
    if not operator:
        raise ApprovalError("operator name is required")
    with _decision_lock, session() as s:
        a = s.get(ActionRecord, action_id)
        if a is None:
            raise LookupError(action_id)
        if a.status != "pending":
            # Blocked actions are never overridable from the console: the mandate is final.
            raise ApprovalError(f"action is '{a.status}', only pending actions can be decided")
        if s.get(Incident, a.incident_id).status == "running":  # its graph has not paused yet
            raise ApprovalError("the incident is still being processed")
        if _is_stale(a):
            _expire(s, a)
            raise ApprovalError("this request has expired: re-evaluate the incident before deciding")
        if a.interrupt_id:
            outcome, waiting = _paused_run(a)
            if outcome:  # already decided in the graph but not saved here: keep what happened
                return _record(s, a, outcome)
            if not waiting:  # checkpoints lost: fail closed, the operator can still reject
                if approve:
                    raise ApprovalError("the paused run no longer exists, this action can only be rejected")
                return _record(s, a, _rejected(operator, comment))
        if not approve:
            return _record(s, a, _resume(a, False, operator, comment) if a.interrupt_id else _rejected(operator, comment))

        # Written before the action starts: if the API dies midway, the action is not "waiting"
        # any more and recover_interrupted() finds out what happened.
        a.status, a.decided_by, a.decided_at, a.comment = "running", operator, time.time(), comment or None
        _save(s, a, f"operator:{operator}", "action_started")
        if a.interrupt_id:
            try:
                outcome = _resume(a, True, operator, comment) or _recover(a)
            except Exception:  # the graph or its checkpoints broke, not the action
                log.exception("resuming incident %s failed", a.incident_id)
                outcome = _recover(a)
        else:  # queued before interrupts existed, or no checkpointer for this database
            from agentops_guard.agents.execution import run_once
            outcome = {"approved": True, "operator": operator, "comment": comment,
                       **run_once(a.name, a.args, a.op_id)}
        return _record(s, a, outcome)


def recover_interrupted() -> list[dict]:
    """At startup: settle what was running when the API died. Returns the actions concerned."""
    settled = []
    with _decision_lock, session() as s:
        for inc in s.exec(select(Incident).where(Incident.status == "running")).all():
            settled += _close_unfinished(s, inc, "the API stopped while this incident was being processed")[1]
        for a in s.exec(select(ActionRecord).where(ActionRecord.status == "running")).all():  # approved ones
            settled.append(_record(s, a, _recover(a)))
    return settled


def check_action(action_id: int, operator: str) -> dict:
    """Ask the target again about an action whose outcome is unknown. Read-only: runs nothing."""
    from agentops_guard.agents.execution import check_effect
    with _decision_lock, session() as s:
        a = s.get(ActionRecord, action_id)
        if a is None:
            raise LookupError(action_id)
        if a.status != "unknown":
            raise ApprovalError(f"action is '{a.status}', only an unknown outcome can be checked")
        return _checked(s, a, check_effect(a.name, a.op_id), operator, f"operator:{operator}")


def _checked(s, a: ActionRecord, effect: str, by: str, actor: str) -> dict:
    a.status, a.result = _outcome_status(a, {"error": "checked again by " + by, "effect": effect, "result": None})
    return _save(s, a, actor, "action_checked", result=a.result)


def recheck_unknown() -> list[dict]:
    """Ask the target again about every unknown outcome: it may have recorded the operation since.
    Read-only: runs nothing. Returns the actions it settled; the others stay unknown, unaudited."""
    from agentops_guard.agents.execution import check_effect
    with session() as s:
        waiting = s.exec(select(ActionRecord.id, ActionRecord.name, ActionRecord.op_id).where(
            ActionRecord.status == "unknown", ActionRecord.op_id.is_not(None))).all()
    settled = []
    for action_id, name, op_id in waiting:
        effect = check_effect(name, op_id)  # without the lock: a slow target must not block decisions
        if effect == "unknown":
            continue
        with _decision_lock, session() as s:
            a = s.get(ActionRecord, action_id)
            if a is not None and a.status == "unknown":  # an operator may have settled it meanwhile
                settled.append(_checked(s, a, effect, "the console", "system"))
    return settled


# ---------------------------------------------------------------- expiry and re-evaluation
def _is_stale(a: ActionRecord) -> bool:
    return a.expires_at is not None and a.expires_at <= time.time()


def _expire(s, a: ActionRecord) -> None:
    if a.interrupt_id:
        outcome, waiting = _paused_run(a)
        if outcome is None and waiting:
            outcome = _resume(a, False, "system", "expired")  # closes the paused run
        if outcome and outcome["approved"]:  # it had been approved and only the console missed it
            _record(s, a, outcome)
            return
    a.status = "expired"
    _save(s, a, "system", "approval_expired")


def expire_stale() -> int:
    """Close the requests that waited too long. They can no longer be approved."""
    with _decision_lock, session() as s:
        rows = s.exec(select(ActionRecord).where(ActionRecord.status == "pending",
                                                 ActionRecord.expires_at <= time.time())).all()
        for a in rows:
            _expire(s, a)
        return len(rows)


def reevaluate(incident_id: str, operator: str, log_lines: list[str] | None = None) -> Incident:
    """Analyse an incident again when an approval expired or an outcome is unknown, as a new
    incident: current logs if given, current policy, and what already ran. An action that ran, or
    may have, needs a fresh human decision."""
    with _decision_lock:
        with session() as s:
            old = s.get(Incident, incident_id)
            if old is None:
                raise LookupError(incident_id)
            statuses = set(s.exec(select(ActionRecord.status).where(ActionRecord.incident_id == incident_id)).all())
            if not statuses & {"expired", "unknown"} or statuses & {"pending", "running"}:
                raise ApprovalError(f"incident is '{old.status}', only an expired or unknown one can be re-evaluated")
            if old.reevaluated_as:
                raise ApprovalError(f"already re-evaluated as incident {old.reevaluated_as}")
        new = create_incident(log_lines or old.log_lines, source="re-evaluation", reevaluation_of=incident_id)
        with session() as s:
            old = s.get(Incident, incident_id)
            old.reevaluated_as = new.id
            s.add(old)
            _audit(s, incident_id, f"operator:{operator}", "incident_reevaluated", new_incident=new.id,
                   fresh_logs=bool(log_lines))
            s.commit()
    return new


def _already_applied(s, inc: Incident) -> list[str]:
    """Actions that ran, or may have, in the incidents this one re-evaluates."""
    names: set[str] = set()
    while inc.reevaluation_of and (inc := s.get(Incident, inc.reevaluation_of)):
        names.update(s.exec(select(ActionRecord.name).where(
            ActionRecord.incident_id == inc.id,
            ActionRecord.status.in_(["executed", "approved", "running", "unknown"]))).all())
    return sorted(names)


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
