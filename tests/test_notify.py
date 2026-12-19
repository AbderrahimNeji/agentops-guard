"""Webhook notifications, against a real local HTTP server."""
import hashlib
import hmac
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from agentops_guard.console import notify

INC = {"id": "abc123", "status": "awaiting_approval", "sources": ["write_pipeline_failure"], "confidence": 0.93,
       "degraded": False, "actions": [
           {"name": "open_ticket", "status": "executed", "args": {}},
           {"name": "restart_service", "status": "pending", "args": {"target": "datanode"}}]}


@pytest.fixture()
def hook():
    received, codes = [], []

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            received.append({"body": json.loads(body), "raw": body, "headers": {k.lower(): v for k, v in self.headers.items()}})
            code = codes.pop(0) if codes else 200
            self.send_response(code)
            self.end_headers()

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}/hook", received, codes
    srv.shutdown()


@pytest.fixture()
def db_audit(tmp_path):
    from agentops_guard.console import db
    db.reset_engine(f"sqlite:///{tmp_path / 'n.db'}")

    def events():
        with db.session() as s:
            return [(e.event, e.detail) for e in s.exec(db.select(db.AuditEvent)).all()]
    return events


def test_slack_message_for_pending_approval(hook, db_audit, monkeypatch):
    url, received, _ = hook
    monkeypatch.setenv("NOTIFY_WEBHOOK_URL", url)
    monkeypatch.setenv("CONSOLE_URL", "https://ops.example")
    notify.incident_finished(INC).join(5)
    body = received[0]["body"]
    assert "Action waiting for an operator" in body["text"] and "`restart_service(datanode)`" in body["text"]
    assert body["blocks"][1]["elements"][0]["url"] == "https://ops.example/incidents/abc123"
    assert db_audit() == [("notification_sent", {"status": "awaiting_approval", "format": "slack", "result": "HTTP 200"})]


def test_json_format_is_signed(hook, db_audit, monkeypatch):
    url, received, _ = hook
    monkeypatch.setenv("NOTIFY_WEBHOOK_URL", url)
    monkeypatch.setenv("NOTIFY_FORMAT", "json")
    monkeypatch.setenv("NOTIFY_SECRET", "s3cret")
    notify.incident_finished(INC).join(5)
    r = received[0]
    assert r["body"]["event"] == "incident.awaiting_approval"
    assert r["body"]["incident"]["pending_actions"] == ["restart_service(datanode)"]
    expected = "sha256=" + hmac.new(b"s3cret", r["raw"], hashlib.sha256).hexdigest()
    assert r["headers"]["x-agentops-signature"] == expected


def test_retries_server_errors_then_succeeds(hook, db_audit, monkeypatch):
    url, received, codes = hook
    codes.extend([503])
    monkeypatch.setenv("NOTIFY_WEBHOOK_URL", url)
    notify.incident_finished(INC).join(10)
    assert len(received) == 2 and db_audit()[0][0] == "notification_sent"


def test_client_error_is_not_retried_and_is_audited(hook, db_audit, monkeypatch):
    url, received, codes = hook
    codes.extend([404])
    monkeypatch.setenv("NOTIFY_WEBHOOK_URL", url)
    notify.incident_finished(INC).join(10)
    assert len(received) == 1
    assert db_audit() == [("notification_failed", {"status": "awaiting_approval", "format": "slack", "result": "HTTP 404"})]


def test_nothing_sent_for_quiet_outcomes_or_without_url(hook, monkeypatch):
    url, received, _ = hook
    assert notify.incident_finished(INC) is None  # no URL configured
    monkeypatch.setenv("NOTIFY_WEBHOOK_URL", url)
    assert notify.incident_finished({**INC, "status": "resolved"}) is None
    assert received == []
