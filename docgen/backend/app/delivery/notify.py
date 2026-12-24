"""Notices and automation: Microsoft Teams, Slack, and a signed webhook for n8n, Temporal or another workflow engine.

* Chat notices (send): a short text to the Teams incoming webhook (notify.teams_webhook) and the Slack incoming webhook (notify.slack_webhook)
  that are set for the project. Used for decisions that wait (app/delivery/meetings.notify_decision) and the daily test digest
  (app/delivery/test_progress.digest). Only https addresses are used; a failure is logged and never fails the request.
* Automation events (emit): what happened in the platform, as JSON, to automation.webhook_url, for an n8n workflow (Webhook node), a bridge
  that starts or signals a Temporal workflow, or any engine. Every call is signed: header X-Docgen-Signature "sha256=<HMAC of the body with
  the server setting AUTOMATION_WEBHOOK_SECRET>", X-Docgen-Event the event's name. Without the secret nothing is sent. Events are queued on
  the database session and sent only after it commits, so an event that was rolled back is never announced.

  Events (automation.events chooses): decision.proposed, decision.approved, decision.executed, decision.rejected, decision.deferred,
  decision.failed. Body: {"event", "at", "project": {"id", "name"}, "decision": {"id", "number", "action", "title", "status", "risk",
  "proposed_by", "decided_by", "link"}}.

The platform only tells: an engine that wants to change something calls the API like a person, and its changes go through the decision
register like everyone's.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import threading
from datetime import datetime, timezone

import httpx
from sqlalchemy import event
from sqlalchemy.orm import Session

from app.delivery import config

log = logging.getLogger("docgen.delivery.notify")
_L = ("tenant", "business_unit", "project")
EVENTS = ["decision.proposed", "decision.approved", "decision.executed", "decision.rejected", "decision.deferred", "decision.failed"]

config.register(config.Key("notify.slack_webhook", "Slack incoming webhook for decisions that wait and the daily test digest", "str", "", _L,
                           "Notifications", help="An address such as https://hooks.slack.com/services/…. Empty: nothing is sent to Slack."))
config.register(config.Key("automation.webhook_url", "Automation webhook (n8n, Temporal bridge or another engine)", "str", "", _L, "Automation",
                           help="Events of the platform are posted here as signed JSON (header X-Docgen-Signature). Needs the server setting "
                                "AUTOMATION_WEBHOOK_SECRET. https, or http only to localhost. Empty: nothing is sent."))
config.register(config.Key("automation.events", "Events sent to the automation webhook", "list", EVENTS, _L, "Automation",
                           help="Any of: " + ", ".join(EVENTS) + "."))


def _post(url: str, body: bytes, headers: dict[str, str], what: str) -> None:
    def go():
        try:
            httpx.post(url, content=body, headers={"Content-Type": "application/json", **headers}, timeout=10)
        except httpx.HTTPError as e:
            log.warning("%s failed: %s", what, e)
    threading.Thread(target=go, daemon=True).start()


def _value(db: Session, tenant_id: str, project_id: str, key: str):
    try:
        return config.value(db, tenant_id, project_id, key)
    except Exception:  # noqa: BLE001  a notice never fails the request
        return None


def chat_targets(db: Session, tenant_id: str, project_id: str) -> list[tuple[str, str]]:
    """(name, address) of the chat webhooks set for the project: Teams and Slack, https only."""
    out = []
    for name, key in (("Teams", "notify.teams_webhook"), ("Slack", "notify.slack_webhook")):
        url = _value(db, tenant_id, project_id, key)
        if url and str(url).startswith("https://"):
            out.append((name, str(url)))
    return out


def send(db: Session, tenant_id: str, project_id: str, text: str) -> list[str]:
    """Send a short text to every chat webhook of the project, in the background. Returns where it went (Teams, Slack)."""
    sent = []
    for name, url in chat_targets(db, tenant_id, project_id):
        _post(url, json.dumps({"text": text}).encode(), {}, f"{name} notification")
        sent.append(name)
    return sent


# ------------------------------------------------------------------ automation events

def _allowed(url: str) -> bool:
    return url.startswith("https://") or url.startswith(("http://localhost", "http://127.0.0.1"))


def sign(secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def emit(db: Session, tenant_id: str, project_id: str, name: str, data: dict) -> bool:
    """Queue an event for the project's automation webhook; it is sent after the session commits. Returns whether it was queued."""
    from app.config import settings
    secret = settings.automation_webhook_secret
    url = _value(db, tenant_id, project_id, "automation.webhook_url")
    wanted = _value(db, tenant_id, project_id, "automation.events") or EVENTS
    if not secret or not url or not _allowed(str(url)) or name not in wanted:
        return False
    from app.models import Workspace
    ws = db.get(Workspace, project_id)
    body = {"event": name, "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "project": {"id": project_id, "name": ws.name if ws else ""}, **data}
    db.info.setdefault("automation_out", []).append((str(url), json.dumps(body, default=str).encode(), name))
    return True


def decision_event(db: Session, d, kind: str) -> None:
    """Called for every event of the decision register (app/core/register._event)."""
    name = f"decision.{kind}"
    if name not in EVENTS:
        return
    emit(db, d.tenant_id, d.project_id, name, {"decision": {
        "id": d.id, "number": d.number, "action": d.action, "title": d.title, "status": d.status, "risk": d.risk, "proposed_by": d.proposed_by,
        "decided_by": d.decided_by, "link": f"#ws-{d.project_id}/delivery/decisions"}})


@event.listens_for(Session, "after_commit")
def _send_queued(session: Session) -> None:
    out = session.info.pop("automation_out", None)
    if not out:
        return
    from app.config import settings
    secret = settings.automation_webhook_secret or ""
    for url, body, name in out:
        _post(url, body, {"X-Docgen-Event": name, "X-Docgen-Signature": sign(secret, body)}, f"automation event {name}")


@event.listens_for(Session, "after_rollback")
def _drop_queued(session: Session) -> None:
    session.info.pop("automation_out", None)
