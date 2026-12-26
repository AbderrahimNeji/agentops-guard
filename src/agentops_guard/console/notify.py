"""Outbound notifications when an incident needs people.

Set NOTIFY_WEBHOOK_URL to post a message when an incident ends in one of
NOTIFY_EVENTS (default: awaiting_approval, contained, failed, escalated, needs_check, expired).

- NOTIFY_FORMAT=slack (default): Slack incoming-webhook body (text + blocks),
  also accepted by Mattermost and by Microsoft Teams workflows that read "text".
- NOTIFY_FORMAT=json: the event and the incident summary, signed with
  HMAC-SHA256 in X-AgentOps-Signature when NOTIFY_SECRET is set.

Delivery is best effort, off the request path (a background thread), with a short
timeout and retries; every attempt's outcome is written to the audit trail.
"""
import hashlib
import hmac
import json
import logging
import os
import threading
import time
import urllib.error
import urllib.request

log = logging.getLogger(__name__)

TITLES = {
    "awaiting_approval": "Action waiting for an operator",
    "contained": "Incident contained: every proposed action was blocked",
    "failed": "Incident pipeline failed",
    "needs_check": "Unknown outcome: check the target before doing the action again",
    "expired": "Approval request expired: re-evaluate the incident",
    "escalated": "Unknown incident: no runbook covers it, a ticket was opened",
}


def _events() -> set[str]:
    return {e.strip() for e in os.getenv("NOTIFY_EVENTS", "awaiting_approval,contained,failed,escalated,needs_check,expired").split(",") if e.strip()}


def build_payload(inc: dict, fmt: str) -> dict:
    status = inc["status"]
    url = f"{os.getenv('CONSOLE_URL', 'http://localhost:3000').rstrip('/')}/incidents/{inc['id']}"
    actions = inc.get("actions") or []
    pending = [a for a in actions if a["status"] == "pending"]
    blocked = [a for a in actions if a["status"] == "blocked"]
    summary = {
        "id": inc["id"], "status": status, "runbook": (inc.get("sources") or [None])[0],
        "confidence": inc.get("confidence"), "degraded": inc.get("degraded"),
        "pending_actions": [f"{a['name']}({(a.get('args') or {}).get('target', '')})" for a in pending],
        "blocked_actions": [a["name"] for a in blocked], "url": url,
    }
    if fmt == "json":
        return {"event": f"incident.{status}", "sent_at": time.time(), "incident": summary}
    lines = [f"*{TITLES.get(status, status)}*  ·  incident `{inc['id']}`"]
    if summary["runbook"]:
        conf = f"{inc['confidence']:.0%}" if inc.get("confidence") is not None else "n/a"
        lines.append(f"Runbook: {summary['runbook'].replace('_', ' ')}  ·  detector confidence {conf}"
                     + ("  ·  degraded mode" if inc.get("degraded") else ""))
    if pending:
        lines.append("Waiting: " + ", ".join(f"`{p}`" for p in summary["pending_actions"]))
    if blocked:
        lines.append("Blocked: " + ", ".join(f"`{b}`" for b in summary["blocked_actions"]))
    text = "\n".join(lines)
    return {"text": text, "blocks": [
        {"type": "section", "text": {"type": "mrkdwn", "text": text}},
        {"type": "actions", "elements": [{"type": "button", "text": {"type": "plain_text", "text": "Open in console"},
                                          "url": url}]},
    ]}


def send(url: str, payload: dict, secret: str | None = None, retries: int = 2, timeout: float = 5.0) -> tuple[bool, str]:
    body = json.dumps(payload).encode()
    headers = {"Content-Type": "application/json", "User-Agent": "agentops-guard"}
    if secret:
        headers["X-AgentOps-Signature"] = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    last = ""
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=body, headers=headers), timeout=timeout) as r:
                return True, f"HTTP {r.status}"
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code}"
            if e.code < 500 and e.code != 429:
                break  # client error: retrying will not help
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            last = type(e).__name__
        time.sleep(0.5 * 2**attempt)
    return False, last


def incident_finished(inc: dict) -> threading.Thread | None:
    """Notify about a finished incident if configured; returns the delivery thread (tests join it)."""
    url = os.getenv("NOTIFY_WEBHOOK_URL")
    if not url or inc["status"] not in _events():
        return None
    fmt = os.getenv("NOTIFY_FORMAT", "slack")
    payload = build_payload(inc, fmt)
    secret = os.getenv("NOTIFY_SECRET") if fmt == "json" else None

    def run():
        from agentops_guard.console.db import AuditEvent, session
        ok, detail = send(url, payload, secret)
        if not ok:
            log.warning("notification for %s failed: %s", inc["id"], detail)
        with session() as s:  # the URL is not recorded: it is a secret for Slack webhooks
            s.add(AuditEvent(incident_id=inc["id"], actor="system",
                             event="notification_sent" if ok else "notification_failed",
                             detail={"status": inc["status"], "format": fmt, "result": detail}))
            s.commit()

    t = threading.Thread(target=run, name=f"notify-{inc['id']}", daemon=True)
    t.start()
    return t
