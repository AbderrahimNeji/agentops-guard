"""The ugly paths: an action that crashes (did it happen?) and an approval that comes too
late. Real graph, supervisor, checkpointer and simulated cluster; the other agents are replaced."""
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agentops_guard.agents import supervisor
from agentops_guard.console import db, notify, service
from agentops_guard.tools import cluster, registry
from tests.test_console import _fresh_database
from tests.test_approval_interrupt import HIGH, HIGH2, LOW, propose, restart, run_incident, snapshot, status

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def console(tmp_path, monkeypatch):
    db.reset_engine(_fresh_database(tmp_path))
    monkeypatch.setattr(service, "_graph_cache", None)
    cluster.apply("other:1", "open_ticket", {})  # the target exists and can answer
    return monkeypatch


def crash(monkeypatch, name, error, after_effect=False, refused=False):
    """Make an action raise: before or after it took effect on the target, or because the target
    refused it. Returns its attempts."""
    real, attempts = registry.ACTIONS[name], []

    def run(**kw):
        attempts.append(kw["op_id"])
        if after_effect:
            real.run(**kw)
        if refused:
            cluster.reject(kw["op_id"], name, {})
        raise error
    monkeypatch.setitem(registry.ACTIONS, name, registry.Action(name, real.risk, run, real.check))
    return attempts


def edit(action_id, **values):
    with db.session() as s:
        a = s.get(db.ActionRecord, action_id)
        for k, v in values.items():
            setattr(a, k, v)
        s.add(a)
        s.commit()


# ---------------------------------------------------------------- did it happen?
OUTCOMES = [  # what happened on the target -> what the console may say
    (dict(error=RuntimeError("bad reply"), after_effect=True), "done"),    # it acted, then crashed
    (dict(error=TimeoutError("no answer"), after_effect=True), "done"),
    (dict(error=RuntimeError("refused"), refused=True), "not done"),       # the target says so itself
    (dict(error=TimeoutError("no answer"), refused=True), "not done"),
    (dict(error=TimeoutError("no answer")), "unknown"),                    # no trace proves nothing
    (dict(error=RuntimeError("bad config")), "unknown"),
]


@pytest.mark.parametrize("what, outcome", OUTCOMES)
def test_an_approved_action_that_raises_is_checked_on_the_target(console, what, outcome):
    propose(console, HIGH)
    out, ids = run_incident()
    attempts = crash(console, HIGH, **what)
    done = service.decide_action(ids[HIGH], True, "alice")
    assert (done["status"], status(out["id"])) == {
        "done": ("approved", "resolved"), "not done": ("failed", "failed"), "unknown": ("unknown", "needs_check")}[outcome]
    assert done["result"].startswith(outcome.upper()) and len(attempts) == 1


@pytest.mark.parametrize("what, outcome", OUTCOMES)
def test_an_automatic_action_that_raises_is_checked_too(console, what, outcome):
    propose(console, LOW, HIGH)
    attempts = crash(console, LOW, **what)
    out, ids = run_incident()
    low = out["actions"][0]
    assert low["status"] == {"done": "executed", "not done": "failed", "unknown": "unknown"}[outcome]
    assert low["result"].startswith(outcome.upper()) and low["decided_by"] == "supervisor" and len(attempts) == 1
    # it no longer takes the whole incident down: the other action still reaches a human
    assert out["status"] == "awaiting_approval"
    assert service.decide_action(ids[HIGH], True, "alice")["status"] == "approved"
    assert status(out["id"]) == {"done": "resolved", "not done": "failed", "unknown": "needs_check"}[outcome]
    assert len(attempts) == 1  # resuming the graph did not run it again


KILLED = """
import os, sys
from agentops_guard.agents import graph
from agentops_guard.console import db, service
from agentops_guard.tools import cluster, registry
name, target_id, moment = sys.argv[1], sys.argv[2], sys.argv[3]
real = registry.ACTIONS[name]
def run(**kw):
    if moment == "after":
        real.run(**kw)
    if moment == "refused":
        cluster.reject(kw["op_id"], name, {})
    os._exit(9)  # like a killed API: no exception, no cleanup
registry.ACTIONS[name] = registry.Action(name, real.risk, run, real.check)
if real.risk == "high":
    service.decide_action(int(target_id), True, "alice")
else:
    graph.detector_node = lambda s: {"is_anomaly": True, "confidence": 0.95}
    graph.diagnostic_node = lambda s: {"diagnosis": "d", "sources": ["disk_full"]}
    graph.action_node = lambda s: {"proposed_actions": [
        {"name": n, "args": {"target": "x"}, "justification": "j"} for n in (name, "restart_service")]}
    service.process_incident(target_id)
"""


def kill_while_running(name, target_id, moment):
    p = subprocess.run([sys.executable, "-c", KILLED, name, str(target_id), moment], cwd=ROOT, capture_output=True,
                       text=True, env={**os.environ, "PYTHONPATH": os.pathsep.join(["src", os.getenv("PYTHONPATH", "")])})
    assert p.returncode == 9, p.stderr


@pytest.mark.parametrize("moment, expected", [("after", "approved"), ("before", "unknown"), ("refused", "failed")])
def test_api_killed_while_an_approved_action_runs(console, moment, expected):
    propose(console, HIGH)
    out, ids = run_incident()
    kill_while_running(HIGH, ids[HIGH], moment)
    restart(console)
    with db.session() as s:
        assert s.get(db.ActionRecord, ids[HIGH]).status == "running"  # not back in the queue
    ran_again = crash(console, HIGH, AssertionError("must not run again"))
    [done] = service.recover_interrupted()
    assert (done["status"], done["decided_by"]) == (expected, "alice") and ran_again == []
    assert service.recover_interrupted() == []
    assert snapshot(out["id"]).values == {}


@pytest.mark.parametrize("moment, expected, incident", [
    ("after", "executed", "expired"), ("before", "unknown", "needs_check"), ("refused", "failed", "failed")])
def test_api_killed_while_an_automatic_action_runs(console, moment, expected, incident):
    iid = service.create_incident(["a log line"]).id
    kill_while_running(LOW, iid, moment)
    with db.session() as s:  # written down before it started
        low, high = service._actions(s, iid)
    assert (low.status, high.status, status(iid)) == ("running", "pending", "running")
    with pytest.raises(service.ApprovalError, match="still being processed"):
        service.decide_action(high.id, True, "alice")

    ran_again = crash(console, LOW, AssertionError("must not run again"))
    [done] = service.recover_interrupted()
    assert (done["id"], done["status"]) == (low.id, expected) and ran_again == []
    with db.session() as s:
        inc, (_, high) = s.get(db.Incident, iid), service._actions(s, iid)
    # nobody was asked about the other action: it needs a new evaluation, not a late approval
    assert (high.status, inc.status, inc.diagnosis) == ("expired", incident, "d") and "API stopped" in inc.errors[-1]
    assert snapshot(iid).values == {} and service.recover_interrupted() == []

    propose(console, LOW, HIGH)
    new = service.process_incident(service.reevaluate(iid, "alice").id)
    # only the action the target refused may run by itself this time; here its stub would raise
    assert new["actions"][0]["status"] == ("unknown" if moment == "refused" else "pending")


def test_incident_cut_short_before_any_decision_is_closed(console):
    iid = service.create_incident(["a log line"]).id
    with db.session() as s:
        inc = s.get(db.Incident, iid)
        inc.status = "running"
        s.add(inc)
        s.commit()
    assert service.recover_interrupted() == [] and status(iid) == "failed"


@pytest.mark.parametrize("name", [LOW, HIGH])
def test_an_action_that_hangs_is_unknown_and_may_still_land(console, name):
    """Slow is not failed: the request can take effect after the console stopped waiting."""
    import threading
    console.setenv("AGENT_BUDGET_EXECUTE", "0.2")
    go, landed, real = threading.Event(), threading.Event(), registry.ACTIONS[name]

    def slow(**kw):
        go.wait(10)
        real.run(**kw)
        landed.set()
    console.setitem(registry.ACTIONS, name, registry.Action(name, real.risk, slow, real.check))
    propose(console, name)
    out, ids = run_incident()
    if name == HIGH:
        service.decide_action(ids[HIGH], True, "alice")
    assert status(out["id"]) == "needs_check"
    assert service.check_action(ids[name], "bob")["status"] == "unknown"
    go.set()
    assert landed.wait(5)
    assert service.check_action(ids[name], "bob")["status"] == ("approved" if name == HIGH else "executed")
    assert status(out["id"]) == "resolved"


def test_a_lost_record_is_unknown_not_a_failure(console):
    propose(console, HIGH)
    out, ids = run_incident()
    crash(console, HIGH, RuntimeError("lost"), after_effect=True)
    import sqlite3
    real = registry.ACTIONS[HIGH]

    def forgetful(op_id):  # the action happened, then the target lost its record
        with sqlite3.connect(os.environ["SIM_CLUSTER_DB"]) as conn:
            conn.execute("DELETE FROM operation_log WHERE op_id = ?", (op_id,))
        return cluster.lookup(op_id)
    console.setitem(registry.ACTIONS, HIGH, registry.Action(HIGH, "high", real.run, forgetful))
    assert service.decide_action(ids[HIGH], True, "alice")["status"] == "unknown"


def test_recovery_works_without_the_checkpoints(console):
    propose(console, HIGH)
    out, ids = run_incident()
    edit(ids[HIGH], status="running", decided_by="alice", decided_at=time.time())
    registry.ACTIONS[HIGH].run(op_id=out["actions"][0]["op_id"], target="x")
    service._forget(service._graph(), out["id"])
    [done] = service.recover_interrupted()
    assert done["status"] == "approved" and done["result"].startswith("DONE")


def audit(incident_id, event):
    with db.session() as s:
        return [e.actor for e in s.exec(db.select(db.AuditEvent).where(
            db.AuditEvent.incident_id == incident_id, db.AuditEvent.event == event)).all()]


@pytest.mark.parametrize("name", [LOW, HIGH])
@pytest.mark.parametrize("record, expected", [(cluster.apply, "done"), (cluster.reject, "failed")])
def test_unknown_is_rechecked_without_an_operator(console, name, record, expected):
    attempts = crash(console, name, TimeoutError("no answer"))
    propose(console, name)
    out, ids = run_incident()
    if name == HIGH:
        service.decide_action(ids[HIGH], True, "alice")
    # still no trace: it stays unknown, and the audit trail is not filled with empty checks
    assert service.recheck_unknown() == [] and status(out["id"]) == "needs_check"
    assert audit(out["id"], "action_checked") == []
    record(out["actions"][0]["op_id"], name, {})  # the target records it later
    [done] = service.recheck_unknown()
    if expected == "done":
        expected = "approved" if name == HIGH else "executed"
    assert done["status"] == expected and status(out["id"]) == ("failed" if expected == "failed" else "resolved")
    assert audit(out["id"], "action_checked") == ["system"]
    assert len(attempts) == 1 and service.recheck_unknown() == []  # nothing was run again


def test_recheck_skips_actions_without_an_id_and_keeps_an_operators_answer(console):
    crash(console, HIGH, TimeoutError("no answer"))
    propose(console, HIGH)
    out, ids = run_incident()
    service.decide_action(ids[HIGH], True, "alice")
    op_id = out["actions"][0]["op_id"]
    cluster.apply(op_id, HIGH, {})
    edit(ids[HIGH], op_id=None)
    assert service.recheck_unknown() == [] and status(out["id"]) == "needs_check"
    edit(ids[HIGH], op_id=op_id)
    act = registry.ACTIONS[HIGH]

    def operator_is_faster(asked):
        console.setitem(registry.ACTIONS, HIGH, act)
        service.check_action(ids[HIGH], "bob")  # would deadlock if the lock were held here
        return act.check(asked)
    console.setitem(registry.ACTIONS, HIGH, registry.Action(HIGH, "high", act.run, operator_is_faster))
    assert service.recheck_unknown() == []
    assert audit(out["id"], "action_checked") == ["operator:bob"] and status(out["id"]) == "resolved"


def test_the_api_rechecks_in_the_background(console):
    import threading
    from agentops_guard.api import main
    called = {n: threading.Event() for n in ("expire_stale", "recheck_unknown")}
    for n, event in called.items():
        def job(event=event):
            event.set()
            raise RuntimeError("one failure does not stop the loop")
        console.setattr(service, n, job)

    class Fast(threading.Event):
        def wait(self, timeout=None):
            return super().wait(0.01 if timeout == 30 else timeout)
    console.setattr(main, "threading", type("T", (), {"Event": Fast, "Thread": threading.Thread}))
    with TestClient(main.app):
        for event in called.values():
            assert event.wait(5)
            event.clear()
            assert event.wait(5)


def test_target_that_cannot_answer_means_unknown_then_can_be_checked_again(console):
    propose(console, HIGH)
    out, ids = run_incident()
    attempts = crash(console, HIGH, RuntimeError("lost"), after_effect=True)
    act = registry.ACTIONS[HIGH]

    def unreachable(op_id):
        raise ConnectionError("no route to the target")
    console.setitem(registry.ACTIONS, HIGH, registry.Action(HIGH, "high", act.run, unreachable))
    assert service.decide_action(ids[HIGH], True, "alice")["status"] == "unknown"
    assert service.check_action(ids[HIGH], "bob")["status"] == "unknown"
    console.setitem(registry.ACTIONS, HIGH, registry.Action(HIGH, "high", act.run, act.check))  # reachable again
    assert service.check_action(ids[HIGH], "bob")["status"] == "approved"
    assert status(out["id"]) == "resolved" and len(attempts) == 1
    with pytest.raises(service.ApprovalError):
        service.check_action(ids[HIGH], "bob")


def test_an_unknown_outcome_can_be_reevaluated_but_never_repeats_by_itself(console):
    propose(console, LOW)
    crash(console, LOW, TimeoutError())
    out, _ = run_incident()
    assert out["status"] == "needs_check"
    new = service.process_incident(service.reevaluate(out["id"], "alice").id)
    assert new["actions"][0]["status"] == "pending" and "may have" in new["actions"][0]["reason"]


def test_a_refused_operation_can_never_land_later():
    cluster.reject("i:1", HIGH, {})
    with pytest.raises(RuntimeError, match="refused"):
        registry.ACTIONS[HIGH].run(op_id="i:1", target="x")
    assert cluster.lookup("i:1") == "rejected"


def test_automatic_outcomes_do_not_count_as_operator_decisions(console):
    from agentops_guard.console import feedback
    propose(console, LOW)
    crash(console, LOW, TimeoutError())
    run_incident()
    assert feedback.action_stats() == []


def test_same_operation_never_takes_effect_twice():
    import sqlite3
    for _ in range(2):
        registry.ACTIONS[HIGH].run(op_id="i:1", target="x")
    with sqlite3.connect(os.environ["SIM_CLUSTER_DB"]) as conn:
        assert conn.execute("SELECT count(*) FROM operation_log").fetchone() == (1,)


def test_agent_cannot_choose_the_operation_id(console):
    """`op_id` in the LLM's arguments must not overwrite the real one, or fake an effect."""
    propose(console, LOW, HIGH)
    from agentops_guard.agents import graph as graph_mod
    console.setattr(graph_mod, "action_node", lambda s: {"proposed_actions": [
        {"name": n, "args": {"op_id": "forged"}, "justification": "j"} for n in (LOW, HIGH)]})
    out, ids = run_incident()
    service.decide_action(ids[HIGH], True, "alice")
    assert cluster.lookup("forged") is None
    assert [cluster.lookup(a["op_id"]) for a in out["actions"]] == ["done", "done"]
    assert len({a["op_id"] for a in out["actions"]}) == 2


# ---------------------------------------------------------------- too late
def test_expired_request_cannot_be_approved(console):
    propose(console, LOW, HIGH)
    out, ids = run_incident()
    attempts = crash(console, HIGH, AssertionError("must not run"), after_effect=False)
    edit(ids[HIGH], expires_at=time.time() - 1)
    with pytest.raises(service.ApprovalError, match="expired"):
        service.decide_action(ids[HIGH], True, "alice")
    assert status(out["id"]) == "expired" and attempts == []
    assert snapshot(out["id"]).values == {}  # the paused run is closed
    with pytest.raises(service.ApprovalError):
        service.decide_action(ids[HIGH], True, "alice")


def test_only_stale_requests_expire(console):
    propose(console, HIGH, HIGH2)
    out, ids = run_incident()
    assert service.expire_stale() == 0
    edit(ids[HIGH], expires_at=time.time() - 1)
    assert service.expire_stale() == 1 and status(out["id"]) == "awaiting_approval"
    assert service.decide_action(ids[HIGH2], True, "alice")["status"] == "approved"


def test_zero_disables_the_expiry(console):
    console.setenv("APPROVAL_TTL_MINUTES", "0")
    propose(console, HIGH)
    out, _ = run_incident()
    assert out["actions"][0]["expires_at"] is None and service.expire_stale() == 0


def test_reevaluation_needs_a_fresh_decision_and_does_not_repeat_what_ran(console):
    propose(console, LOW, HIGH)
    out, ids = run_incident()
    with pytest.raises(service.ApprovalError):  # still waiting: nothing to re-evaluate
        service.reevaluate(out["id"], "alice")
    edit(ids[HIGH], expires_at=time.time() - 1)
    service.expire_stale()

    new = service.process_incident(service.reevaluate(out["id"], "alice", ["a newer log line"]).id)
    assert (new["reevaluation_of"], new["log_lines"]) == (out["id"], ["a newer log line"])
    # LOW ran by itself the first time; repeating it now needs a human
    assert {a["name"]: a["status"] for a in new["actions"]} == {LOW: "pending", HIGH: "pending"}
    assert "already ran" in next(a["reason"] for a in new["actions"] if a["name"] == LOW)
    with pytest.raises(service.ApprovalError, match="already re-evaluated"):
        service.reevaluate(out["id"], "alice")


def test_already_applied_never_unblocks_an_action():
    d = supervisor.decide({"name": "restart_all"}, {"already_applied": ["restart_all"]}, supervisor.load_policy())
    assert d["verdict"] == "blocked"


def test_operators_are_notified_when_they_have_to_act(console):
    sent = []
    console.setattr(notify, "incident_finished", lambda inc: sent.append(inc["status"]))
    propose(console, HIGH)
    _, ids = run_incident()
    crash(console, HIGH, TimeoutError(), after_effect=False)
    service.decide_action(ids[HIGH], True, "alice")
    _, ids = run_incident()
    edit(ids[HIGH], expires_at=time.time() - 1)
    service.expire_stale()
    assert sent == ["awaiting_approval", "needs_check", "awaiting_approval", "expired"]


def test_api_checks_and_reevaluates(console):
    from agentops_guard.api.main import app
    from agentops_guard.console import auth
    console.setattr(service.worker, "submit", lambda iid: service.process_incident(iid))
    auth._failures.clear()
    for name, role in [("alice", "operator"), ("vera", "viewer")]:
        auth.create_user(name, f"{name}-password", role)
    c = TestClient(app)

    def login(name):
        assert c.post("/api/auth/login", json={"username": name, "password": f"{name}-password"}).status_code == 200

    propose(console, HIGH, HIGH2)
    out, ids = run_incident()
    crash(console, HIGH, TimeoutError(), after_effect=False)
    service.decide_action(ids[HIGH], True, "alice")
    edit(ids[HIGH2], expires_at=time.time() - 1)
    login("vera")
    assert c.get("/api/approvals").json() == []  # an expired request is never offered
    assert c.post(f"/api/actions/{ids[HIGH]}/check").status_code == 403
    assert c.post(f"/api/incidents/{out['id']}/reevaluate", json={}).status_code == 403
    login("alice")
    assert c.post(f"/api/actions/{ids[HIGH]}/check").json()["status"] == "unknown"
    assert c.post(f"/api/actions/{ids[HIGH2]}/check").status_code == 409
    assert c.post(f"/api/actions/{ids[HIGH2]}/approve", json={}).status_code == 409
    r = c.post(f"/api/incidents/{out['id']}/reevaluate", json={"log_lines": ["now"]})
    assert r.status_code == 202 and r.json()["source"] == "re-evaluation"
    assert c.post(f"/api/incidents/{out['id']}/reevaluate", json={}).status_code == 409
