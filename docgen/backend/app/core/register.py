"""Human in the loop: actions, how each is handled, and the Decision and Approval Register.

An action is anything that changes delivery data or another system: a sprint scope change, applying an import, activating a sizing
model, approving a release. It is never carried out directly. It is proposed, and its policy decides what happens:

* manual   : a recommendation. It is shown; a person with the permission may apply it themselves, or dismiss it.
* approval : a decision waits for a person with the permission. Approve (as proposed or modified), reject or defer.
* auto     : carried out at once and recorded. Only for actions that allow it; never for those that always need approval.

The policy comes from the settings autonomy.<action>, else governance.default_mode, at the levels organisation, business unit,
project and workflow (app/delivery/config.py). The executor of an action runs only for a decision that is approved or auto, with the
payload that was approved, and checks that what it changes has not changed since it was proposed.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException
from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import settings as config
from app.delivery.models import DiDecision, DiDecisionEvent, utcnow
from app.pipeline.engine import audit

MODES = ("manual", "approval", "auto")
OPEN = ("recommended", "proposed", "deferred")
CLOSED = ("rejected", "executed", "failed", "auto_executed", "withdrawn", "done")
RISKS = ("low", "medium", "high", "critical")


class Stale(Exception):
    """What the action changes was changed after it was proposed."""


@dataclass(frozen=True)
class Context:
    db: Session
    tenant_id: str
    project_id: str
    actor: str
    decision_id: str


@dataclass(frozen=True)
class Action:
    key: str
    title: str
    module: str
    permission: str                                   # needed to approve or to apply it
    payload: type[BaseModel] | None = None
    execute: Callable[[Context, dict], dict] | None = None      # None: advice only; approving it means accepting the advice
    risk: str = "medium"
    always_approval: bool = False                    # production, baselines, sizing models, other systems, deletion
    allow_auto: bool = False                         # may "auto" be chosen at all


ACTIONS: dict[str, Action] = {}


def register(a: Action) -> Action:
    assert a.risk in RISKS and not (a.always_approval and a.allow_auto), a.key
    ACTIONS[a.key] = a
    choices = ("approval",) if a.always_approval else ("manual", "approval", "auto") if a.allow_auto else ("manual", "approval")
    config.register(config.Key(f"autonomy.{a.key}", a.title, "enum", None, ("tenant", "business_unit", "project", "workflow"), "Approval policies", choices,
                               help="Not set: the default way of handling recommendations." + (" Always needs approval." if a.always_approval else "")))
    return a


def fingerprint(payload: dict) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


def mode_of(db: Session, tenant_id: str, project_id: str, action: Action, workflow: str | None = None) -> str:
    extra = [("workflow", f"{project_id}:{workflow}")] if workflow else []      # as app/delivery/api.py names a workflow of a project
    own = config.resolve(db, tenant_id, project_id, f"autonomy.{action.key}", extra)
    mode = own.value if own.value else config.value(db, tenant_id, project_id, "governance.default_mode", extra)
    if action.always_approval:
        return "approval"
    if mode == "auto" and not action.allow_auto:
        return "approval"
    return mode


def _clean(action: Action, payload: dict) -> dict:
    if action.payload is None:
        return payload or {}
    try:
        return action.payload.model_validate(payload or {}).model_dump(mode="json")
    except ValidationError as e:
        raise HTTPException(422, "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors())) from e


def _event(db: Session, d: DiDecision, kind: str, actor: str, **detail) -> None:
    db.add(DiDecisionEvent(tenant_id=d.tenant_id, decision_id=d.id, kind=kind, actor=actor, detail=detail))
    audit(db, f"di.decision.{kind}", tenant_id=d.tenant_id, workspace_id=d.project_id, actor=actor, decision=d.id, number=d.number, what=d.action)
    try:                    # the automation webhook (n8n, Temporal), sent after the commit; never fails the decision
        from app.delivery.notify import decision_event
        decision_event(db, d, kind)
    except Exception:  # noqa: BLE001
        pass


def propose(db: Session, tenant_id: str, project_id: str, action_key: str, payload: dict, *, actor: str, title: str, summary: str = "",
            origin: str = "person", options: list | None = None, recommendation: dict | None = None, evidence: list | None = None,
            impact: dict | None = None, risk: str | None = None, period_id: str | None = None, workflow: str | None = None) -> DiDecision:
    """Record a proposed action and handle it by its policy. An agent passes origin "agent:<key>"; it can only propose."""
    a = ACTIONS.get(action_key)
    if a is None:
        raise HTTPException(404, f"There is no action called {action_key}.")
    clean = _clean(a, payload)
    mode = mode_of(db, tenant_id, project_id, a, workflow)
    number = (db.scalar(select(func.max(DiDecision.number)).where(DiDecision.project_id == project_id)) or 0) + 1
    rec = dict(recommendation or {})
    rec.setdefault("ai_generated", origin.startswith("agent:"))
    d = DiDecision(tenant_id=tenant_id, project_id=project_id, number=number, action=a.key, title=title[:300], summary=summary,
                   status="recommended" if mode == "manual" else "proposed", mode=mode, risk=risk or a.risk, payload=clean,
                   fingerprint=fingerprint(clean), options=options or [], recommendation=rec, evidence=evidence or [], impact=impact or {},
                   period_id=period_id, origin=origin, proposed_by=actor)
    db.add(d)
    db.flush()
    _event(db, d, "proposed", actor, mode=mode, payload=clean)
    if mode == "auto":
        _carry_out(db, d, a, clean, actor, auto=True)
    else:
        from app.delivery.meetings import notify_decision   # Teams and Slack, only when a webhook is set
        notify_decision(db, d)
    return d


def _carry_out(db: Session, d: DiDecision, a: Action, payload: dict, actor: str, auto: bool = False) -> None:
    if a.execute is None:
        d.status, d.executed_at, d.result = "done", utcnow(), {"note": "Advice accepted. Nothing is changed by the app."}
        _event(db, d, "done", actor)
        return
    ctx = Context(db, d.tenant_id, d.project_id, actor, d.id)
    try:
        with db.begin_nested():
            result = a.execute(ctx, payload) or {}
    except Stale as e:
        d.status, d.result = "failed", {"error": str(e), "stale": True}
        _event(db, d, "failed", actor, error=str(e))
        return
    except HTTPException as e:
        d.status, d.result = "failed", {"error": str(e.detail)}
        _event(db, d, "failed", actor, error=str(e.detail))
        return
    d.status, d.executed_at, d.result = "auto_executed" if auto else "executed", utcnow(), result
    _event(db, d, "executed", actor, result=result)


def get(db: Session, project_id: str, decision_id: str) -> DiDecision:
    d = db.get(DiDecision, decision_id)
    if d is None or d.project_id != project_id:
        raise HTTPException(404, "Decision not found.")
    return d


def decide(db: Session, d: DiDecision, actor: str, verdict: str, *, reason: str = "", payload: dict | None = None,
           may_approve_own: bool | None = None) -> DiDecision:
    """approve | modify | reject | defer for a proposed decision; apply | dismiss for a recommendation. The caller checked the permission."""
    a = ACTIONS[d.action]
    if d.status not in OPEN:
        raise HTTPException(409, f"Decision {d.number} is {d.status} already.")
    if verdict in ("approve", "modify", "apply"):
        if may_approve_own is None:
            may_approve_own = bool(config.value(db, d.tenant_id, d.project_id, "governance.self_approval"))
        if d.status != "recommended" and d.proposed_by == actor and not may_approve_own:
            raise HTTPException(403, "Somebody else must approve what you proposed (setting: The person who proposes may also approve).")
        chosen = d.payload
        if verdict == "modify":
            if payload is None:
                raise HTTPException(422, "Give the changed proposal.")
            chosen = _clean(a, payload)
            if chosen == d.payload:
                verdict = "approve"
            else:
                d.approved_payload, d.fingerprint = chosen, fingerprint(chosen)
        elif fingerprint(d.payload) != d.fingerprint:
            raise HTTPException(409, "The proposal was changed after it was made. Look at it again.")
        d.decided_by, d.decided_at, d.reason = actor, utcnow(), reason
        d.outcome = "modified" if verdict == "modify" else "accepted"
        d.status, d.version = "approved", d.version + 1
        _event(db, d, "modified" if verdict == "modify" else "approved", actor, reason=reason, **({"payload": chosen} if verdict == "modify" else {}))
        _carry_out(db, d, a, chosen, actor)
    elif verdict in ("reject", "dismiss"):
        if not reason.strip():
            raise HTTPException(422, "Say why, so that the reason is kept with the decision.")
        d.status, d.decided_by, d.decided_at, d.reason, d.version = "rejected", actor, utcnow(), reason, d.version + 1
        d.outcome = "ignored" if verdict == "dismiss" else "rejected"
        _event(db, d, "rejected", actor, reason=reason)
    elif verdict == "defer":
        d.status, d.decided_by, d.decided_at, d.reason, d.outcome, d.version = "deferred", actor, utcnow(), reason, "deferred", d.version + 1
        _event(db, d, "deferred", actor, reason=reason)
    else:
        raise HTTPException(422, "Choose approve, modify, reject, defer, apply or dismiss.")
    db.flush()
    return d


def withdraw(db: Session, d: DiDecision, actor: str, reason: str) -> None:
    if d.status not in OPEN:
        raise HTTPException(409, f"Decision {d.number} is {d.status} already.")
    if d.proposed_by != actor:
        raise HTTPException(403, "Only the person who proposed it can withdraw it.")
    d.status, d.reason, d.version = "withdrawn", reason, d.version + 1
    _event(db, d, "withdrawn", actor, reason=reason)


def record_outcome(db: Session, d: DiDecision, actor: str, rating: str, note: str) -> None:
    """How it turned out, later: so that recommendations can be compared with what happened. Nothing is trained on it."""
    if rating not in ("better", "as_expected", "worse", "unknown"):
        raise HTTPException(422, "Choose better, as_expected, worse or unknown.")
    d.outcome_rating, d.outcome_note, d.outcome_at = rating, note, utcnow()
    if d.outcome is None and d.status in ("recommended", "proposed"):
        d.outcome = "ignored"
    _event(db, d, "outcome", actor, rating=rating, note=note)


def view(d: DiDecision, events: list[DiDecisionEvent] | None = None) -> dict:
    a = ACTIONS.get(d.action)
    out = {"id": d.id, "number": d.number, "action": d.action, "action_title": a.title if a else d.action, "module": a.module if a else None,
           "permission": a.permission if a else None, "title": d.title, "summary": d.summary, "status": d.status, "mode": d.mode, "risk": d.risk,
           "payload": d.payload, "approved_payload": d.approved_payload, "options": d.options, "recommendation": d.recommendation,
           "evidence": d.evidence, "impact": d.impact, "period_id": d.period_id, "origin": d.origin, "proposed_by": d.proposed_by,
           "proposed_at": d.proposed_at.isoformat(), "decided_by": d.decided_by, "decided_at": d.decided_at.isoformat() if d.decided_at else None,
           "reason": d.reason, "executed_at": d.executed_at.isoformat() if d.executed_at else None, "result": d.result, "outcome": d.outcome,
           "outcome_rating": d.outcome_rating, "outcome_note": d.outcome_note, "version": d.version,
           "can_execute": bool(a and a.execute)}
    if events is not None:
        out["events"] = [{"kind": e.kind, "actor": e.actor, "detail": e.detail, "at": e.at.isoformat()} for e in events]
    return out


def summary(db: Session, project_id: str) -> dict[str, Any]:
    rows = db.execute(select(DiDecision.status, DiDecision.outcome, func.count()).where(DiDecision.project_id == project_id)
                      .group_by(DiDecision.status, DiDecision.outcome)).all()
    by_status: dict[str, int] = {}
    by_outcome: dict[str, int] = {}
    for status, outcome, n in rows:
        by_status[status] = by_status.get(status, 0) + n
        if outcome:
            by_outcome[outcome] = by_outcome.get(outcome, 0) + n
    return {"by_status": by_status, "by_outcome": by_outcome, "open": sum(by_status.get(s, 0) for s in OPEN)}
