"""Human approval through LangGraph interrupts: real graph, supervisor and checkpointer;
only the detector, diagnostic and action agents are replaced."""
import os
import threading

import pytest
from sqlalchemy import create_engine, text

from agentops_guard.agents import graph as graph_mod
from agentops_guard.console import db, service
from agentops_guard.tools import registry

LOW, HIGH, HIGH2, OUT = "open_ticket", "restart_service", "scale_storage", "restart_all"


@pytest.fixture()
def ran(monkeypatch):
    """Names of the actions that really ran."""
    calls = []
    for name, act in registry.ACTIONS.items():
        monkeypatch.setitem(registry.ACTIONS, name, registry.Action(
            name, act.risk, lambda _n=name, **kw: calls.append(_n) or f"{_n} done"))
    return calls


@pytest.fixture()
def console(tmp_path, monkeypatch, ran):
    """Set TEST_DATABASE_URL to run the same tests on PostgreSQL."""
    url = os.getenv("TEST_DATABASE_URL")
    if url:
        with create_engine(url).begin() as conn:
            conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    db.reset_engine(url or f"sqlite:///{tmp_path / 'console.db'}")
    monkeypatch.setattr(service, "_graph_cache", None)
    return monkeypatch


def propose(monkeypatch, *names, anomaly=True):
    monkeypatch.setattr(graph_mod, "detector_node", lambda s: {"is_anomaly": anomaly, "confidence": 0.95})
    monkeypatch.setattr(graph_mod, "diagnostic_node", lambda s: {"diagnosis": "d", "sources": ["disk_full"]})
    monkeypatch.setattr(graph_mod, "action_node", lambda s: {"proposed_actions": [
        {"name": n, "args": {"target": "x"}, "justification": "j"} for n in names]})


def run_incident():
    out = service.process_incident(service.create_incident(["a log line"]).id)
    return out, {a["name"]: a["id"] for a in out["actions"]}


def restart(monkeypatch):
    """What an API restart does to the graph: everything in memory is gone."""
    monkeypatch.setattr(service, "_graph_cache", None)


def snapshot(incident_id):
    return service._graph().get_state(service._thread(incident_id))


def status(incident_id):
    with db.session() as s:
        return s.get(db.Incident, incident_id).status


def test_graph_pauses_before_a_high_risk_action(console, ran):
    propose(console, LOW, HIGH)
    out, _ = run_incident()
    assert out["status"] == "awaiting_approval"
    assert ran == [LOW]
    assert [i.value["action"] for i in snapshot(out["id"]).interrupts] == [HIGH]


def test_approval_survives_a_restart_and_runs_once(console, ran):
    propose(console, LOW, HIGH)
    out, ids = run_incident()
    restart(console)
    done = service.decide_action(ids[HIGH], True, "alice", "ok")
    assert (done["status"], done["result"], done["decided_by"]) == ("approved", f"{HIGH} done", "alice")
    assert ran == [LOW, HIGH]  # the low-risk action was not replayed
    assert status(out["id"]) == "resolved"


def test_rejection_never_runs_the_action(console, ran):
    propose(console, HIGH)
    out, ids = run_incident()
    assert service.decide_action(ids[HIGH], False, "alice")["status"] == "rejected"
    assert ran == [] and status(out["id"]) == "contained"


def test_actions_are_decided_separately_in_any_order(console, ran):
    propose(console, HIGH, HIGH2)
    out, ids = run_incident()
    service.decide_action(ids[HIGH2], True, "alice")
    assert ran == [HIGH2] and status(out["id"]) == "awaiting_approval"
    restart(console)
    service.decide_action(ids[HIGH], False, "bob")
    assert ran == [HIGH2] and status(out["id"]) == "resolved"


def test_blocked_action_creates_no_interrupt(console, ran):
    propose(console, OUT)
    out, ids = run_incident()
    assert out["actions"][0]["interrupt_id"] is None and not snapshot(out["id"]).interrupts
    with pytest.raises(service.ApprovalError):
        service.decide_action(ids[OUT], True, "alice")
    assert ran == []


def test_simultaneous_approvals_run_the_action_once(console, ran):
    propose(console, HIGH)
    _, ids = run_incident()
    results = []

    def approve():
        try:
            results.append(service.decide_action(ids[HIGH], True, "alice")["status"])
        except service.ApprovalError:
            results.append("refused")

    threads = [threading.Thread(target=approve) for _ in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(results) == ["approved", "refused", "refused", "refused"] and ran == [HIGH]


def test_decision_lost_before_saving_is_recovered_not_rerun(console, ran):
    propose(console, HIGH)
    _, ids = run_incident()
    with db.session() as s:  # the graph ran the action, then the API died before saving it
        service._resume(s.get(db.ActionRecord, ids[HIGH]), True, "alice", "ok")
    restart(console)
    done = service.decide_action(ids[HIGH], False, "bob")
    assert (done["status"], done["decided_by"]) == ("approved", "alice")  # what really happened
    assert ran == [HIGH]


def make_action(monkeypatch, name, error):
    def boom(**kw):
        raise error
    monkeypatch.setitem(registry.ACTIONS, name, registry.Action(name, "high", boom))


def test_failed_action_is_reported_and_not_retried(console, ran):
    propose(console, HIGH)
    out, ids = run_incident()
    make_action(console, HIGH, RuntimeError("cluster unreachable"))
    done = service.decide_action(ids[HIGH], True, "alice")
    # this action has no way to check the target, so nobody can say it did not happen
    assert done["status"] == "unknown" and "cluster unreachable" in done["result"]
    assert status(out["id"]) == "needs_check"
    with pytest.raises(service.ApprovalError):
        service.decide_action(ids[HIGH], True, "alice")


class ProcessDied(BaseException):
    """Not an Exception: the node cannot catch it, like a killed API."""


@pytest.mark.parametrize("sibling_first", [False, True])
def test_approval_cut_short_is_never_replayed(console, ran, sibling_first):
    propose(console, HIGH, HIGH2)
    out, ids = run_incident()
    working = registry.ACTIONS[HIGH]
    make_action(console, HIGH, ProcessDied())
    with pytest.raises(ProcessDied):
        service.decide_action(ids[HIGH], True, "alice")
    console.setitem(registry.ACTIONS, HIGH, working)
    restart(console)
    if sibling_first:  # resuming the other action must not wake this one up
        service.decide_action(ids[HIGH2], True, "bob")
    with pytest.raises(service.ApprovalError, match="running"):  # not offered for a decision again
        service.decide_action(ids[HIGH], False, "bob")
    [done] = service.recover_interrupted()
    assert done["status"] == "unknown" and done["decided_by"] == "alice" and "UNKNOWN" in done["result"]
    if not sibling_first:
        service.decide_action(ids[HIGH2], True, "bob")
    assert ran == [HIGH2] and status(out["id"]) == "needs_check"


def test_lost_checkpoint_fails_closed(console, ran):
    propose(console, HIGH)
    out, ids = run_incident()
    service._forget(service._graph(), out["id"])
    with pytest.raises(service.ApprovalError, match="only be rejected"):
        service.decide_action(ids[HIGH], True, "alice")
    assert ran == []
    assert service.decide_action(ids[HIGH], False, "alice")["status"] == "rejected"


def test_action_queued_before_the_upgrade_can_still_be_approved(console, ran):
    propose(console, HIGH)
    _, ids = run_incident()
    with db.session() as s:
        a = s.get(db.ActionRecord, ids[HIGH])
        a.interrupt_id = None
        s.add(a)
        s.commit()
    assert service.decide_action(ids[HIGH], True, "alice")["status"] == "approved" and ran == [HIGH]


@pytest.mark.parametrize("names, anomaly", [((), False), ((LOW,), True), ((HIGH,), True)])
def test_checkpoints_are_deleted_when_the_run_is_over(console, names, anomaly):
    propose(console, *names, anomaly=anomaly)
    out, ids = run_incident()
    if HIGH in ids:
        assert snapshot(out["id"]).values
        service.decide_action(ids[HIGH], True, "alice")
    assert snapshot(out["id"]).values == {}


def test_without_a_checkpointer_the_run_ends_without_acting(console, ran):
    propose(console, HIGH)
    state = graph_mod.run_incident(["a log line"])
    assert state["decisions"][0]["verdict"] == "needs_approval" and ran == []
