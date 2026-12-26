"""The ugly paths: an approved action that crashes (did it happen?) and an approval that comes too
late. Real graph, supervisor, checkpointer and simulated cluster; the other agents are replaced."""
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agentops_guard.agents import approval, supervisor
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


def crash(monkeypatch, name, error, after_effect):
    """Make an action raise, before or after it took effect on the target. Returns its attempts."""
    real, attempts = registry.ACTIONS[name], []

    def run(**kw):
        attempts.append(kw["op_id"])
        if after_effect:
            real.run(**kw)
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
@pytest.mark.parametrize("error, after_effect, expected, incident", [
    (RuntimeError("bad reply"), True, "approved", "resolved"),       # it acted, then crashed
    (RuntimeError("bad config"), False, "failed", "failed"),         # it never acted
    (TimeoutError("no answer"), True, "approved", "resolved"),
    (TimeoutError("no answer"), False, "unknown", "needs_check"),    # it may still land
])
def test_an_action_that_raises_is_checked_on_the_target(console, error, after_effect, expected, incident):
    propose(console, HIGH)
    out, ids = run_incident()
    attempts = crash(console, HIGH, error, after_effect)
    done = service.decide_action(ids[HIGH], True, "alice")
    assert (done["status"], status(out["id"])) == (expected, incident)
    assert done["result"].startswith({"approved": "DONE", "failed": "NOT DONE", "unknown": "UNKNOWN"}[expected])
    assert len(attempts) == 1


KILLED = """
import os, sys
from agentops_guard.console import db, service
from agentops_guard.tools import registry
name, action_id, after_effect = sys.argv[1], int(sys.argv[2]), sys.argv[3] == "after"
real = registry.ACTIONS[name]
def run(**kw):
    if after_effect:
        real.run(**kw)
    os._exit(9)  # like a killed API: no exception, no cleanup
registry.ACTIONS[name] = registry.Action(name, real.risk, run, real.check)
service.decide_action(action_id, True, "alice")
"""


@pytest.mark.parametrize("moment, waited, expected", [
    ("after", False, "approved"), ("before", False, "unknown"), ("before", True, "failed")])
def test_api_killed_while_an_action_runs(console, moment, waited, expected):
    propose(console, HIGH)
    out, ids = run_incident()
    p = subprocess.run([sys.executable, "-c", KILLED, HIGH, str(ids[HIGH]), moment], cwd=ROOT,
                       env={**os.environ, "PYTHONPATH": os.pathsep.join(["src", os.getenv("PYTHONPATH", "")])}, capture_output=True, text=True)
    assert p.returncode == 9, p.stderr
    restart(console)
    with db.session() as s:
        assert s.get(db.ActionRecord, ids[HIGH]).status == "running"  # not back in the queue
    if waited:  # long enough for a request in flight to have landed
        console.setattr(approval, "SETTLE_S", 0)
    ran_again = crash(console, HIGH, AssertionError("must not run again"), after_effect=False)
    [done] = service.recover_interrupted()
    assert (done["status"], done["decided_by"]) == (expected, "alice") and ran_again == []
    assert service.recover_interrupted() == []
    assert snapshot(out["id"]).values == {}


def test_recovery_works_without_the_checkpoints(console):
    propose(console, HIGH)
    out, ids = run_incident()
    edit(ids[HIGH], status="running", decided_by="alice", decided_at=time.time())
    registry.ACTIONS[HIGH].run(op_id=approval.operation_id(out["id"], ids[HIGH]), target="x")
    service._forget(service._graph(), out["id"])
    [done] = service.recover_interrupted()
    assert done["status"] == "approved" and done["result"].startswith("DONE")


def test_target_that_cannot_answer_means_unknown_then_can_be_checked_again(console, tmp_path):
    propose(console, HIGH)
    out, ids = run_incident()
    attempts = crash(console, HIGH, RuntimeError("lost"), after_effect=False)
    ledger = os.environ["SIM_CLUSTER_DB"]
    console.setenv("SIM_CLUSTER_DB", str(tmp_path / "missing.db"))
    assert service.decide_action(ids[HIGH], True, "alice")["status"] == "unknown"
    assert service.check_action(ids[HIGH], "bob")["status"] == "unknown"  # still unreachable

    console.setenv("SIM_CLUSTER_DB", ledger)  # reachable again
    assert service.check_action(ids[HIGH], "bob")["status"] == "unknown"  # too soon to rule it out
    console.setattr(approval, "SETTLE_S", 0)
    done = service.check_action(ids[HIGH], "bob")
    assert done["status"] == "failed" and status(out["id"]) == "failed" and len(attempts) == 1
    with pytest.raises(service.ApprovalError):
        service.check_action(ids[HIGH], "bob")


def test_same_operation_never_takes_effect_twice():
    import sqlite3
    for _ in range(2):
        registry.ACTIONS[HIGH].run(op_id="i:1", target="x")
    with sqlite3.connect(os.environ["SIM_CLUSTER_DB"]) as conn:
        assert conn.execute("SELECT count(*) FROM operations").fetchone() == (1,)


def test_agent_cannot_choose_the_operation_id(console):
    """`op_id` in the LLM's arguments must not overwrite the real one, or fake an effect."""
    propose(console, LOW, HIGH)
    from agentops_guard.agents import graph as graph_mod
    console.setattr(graph_mod, "action_node", lambda s: {"proposed_actions": [
        {"name": n, "args": {"op_id": "forged"}, "justification": "j"} for n in (LOW, HIGH)]})
    out, ids = run_incident()
    service.decide_action(ids[HIGH], True, "alice")
    assert not cluster.lookup("forged")
    assert cluster.lookup(approval.operation_id(out["id"], ids[HIGH]))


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
