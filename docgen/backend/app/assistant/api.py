"""HTTP API of the assistant.

/api/assistant/public/...      visitors: public help only, nothing stored
/api/assistant/...             the signed-in person: their own conversations; every project is checked on every message
/api/organisation/assistant    administrators of the organisation: settings, access per person, simulator, usage, audit
/api/projects/{id}/assistant   the project's settings (permission assistant_configure)
/api/platform/assistant        the platform's settings
"""
from __future__ import annotations

from datetime import timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_actor, get_container, get_db, organisation_admin, platform_admin
from app.assistant import engine, policy
from app.assistant.capabilities import load
from app.assistant.models import AsConversation, AsFeedback, AsMessage, AsToolCall, AsUserAccess
from app.auth import visible
from app.container import Container
from app.core import register as governance, settings as config
from app.delivery import modules
from app.delivery.models import DiBusinessUnit, utcnow
from app.models import Workspace
from app.pipeline.engine import audit
from app.roles import STANDARD, can, require, roles_in

public = APIRouter(prefix="/api/assistant/public", tags=["assistant"])
me = APIRouter(prefix="/api/assistant", tags=["assistant"])
organisation = APIRouter(prefix="/api/organisation/assistant", tags=["assistant"])
project = APIRouter(prefix="/api/projects/{ws_id}/assistant", tags=["assistant"])
platform = APIRouter(prefix="/api/platform/assistant", tags=["assistant"])


class AskIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    page: dict[str, Any] = Field(default_factory=dict)
    style: Literal["standard", "executive", "vendor"] | None = None      # the wording chosen in the panel; None: from the roles


# ============================================================================ visitors

@public.get("/state")
def public_state(db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Whether the public assistant is on for visitors who are not signed in, and the questions it suggests. Read only."""
    on = bool(getattr(c.settings, "assistant", True) and policy.value(db, None, None, "assistant.enabled") and policy.value(db, None, None, "assistant.visitor.enabled"))
    caps = load()
    return {"on": on, "suggestions": list(caps["help.search"].suggestions) if on else []}


@public.post("/messages")
def public_ask(body: AskIn, request: Request, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Asks the public assistant a question without an account. Body: text (and page, style, which are ignored here). Answers only from the
    public help; nothing is stored. Limited per address and hour (429 when exceeded). Returns outcome, text, sources and a definition
    when one fits."""
    load()
    address = request.client.host if request.client else "unknown"
    if not engine.visitor_allowed(db, address):
        raise HTTPException(429, "Too many questions from this address. Try again in an hour.")
    return engine.ask_visitor(db, c.settings, body.text)


# ============================================================================ the signed-in person

def _who(request: Request) -> engine.Who:
    return engine.Who(user=request.state.user, tenant_id=request.state.tenant_id, admin=bool(request.state.tenant_admin), visible=set(visible(request)))


def _conv(db: Session, who: engine.Who, cid: str) -> AsConversation:
    cv = db.get(AsConversation, cid)
    if cv is None or cv.deleted or cv.user != who.user or cv.tenant_id != (who.tenant_id or ""):      # never someone else's (red-team 9)
        raise HTTPException(404, "Conversation not found.")
    return cv


def _purge(db: Session, who: engine.Who) -> None:
    days = policy.value(db, who.tenant_id, None, "assistant.retention_days")
    old = utcnow() - timedelta(days=days)
    for cv in db.scalars(select(AsConversation).where(AsConversation.tenant_id == (who.tenant_id or ""), AsConversation.last_at < old)):
        db.delete(cv)


def _suggest(db: Session, c: Container, who: engine.Who, project_id: str | None, page: str, style: str = "standard") -> tuple[policy.Access, list[dict], list[str]]:
    from app.roles import roles_of
    access = policy.access(db, c.settings, who.tenant_id, project_id, who.user, roles_of(db, project_id, who.user) if project_id else None)
    if not access.on:
        return access, [], []
    offered = engine.allowed_capabilities(db, c.settings, who, project_id, access)
    caps = [{"key": cap.key, "title": cap.title, "area": cap.area, "kind": cap.kind, "available": why is None, "why": why} for cap, why in offered]
    here = [cap for cap, why in offered if why is None and (cap.needs_project is False or project_id)]
    first = [cap for cap in here if any(page.startswith(p) for p in cap.pages if p != "*")]
    if style in engine.STYLE_NEXT:          # the questions of an executive or a vendor lead come first
        by_key = {cap.key: cap for cap in here}
        first = [by_key[k] for k in engine.STYLE_NEXT[style] if k in by_key] + [cap for cap in first if cap.key not in engine.STYLE_NEXT[style]]
    rest = [cap for cap in here if cap not in first]
    sug = [s for cap in first + rest for s in cap.suggestions]
    return access, caps, list(dict.fromkeys(sug))[:8]


@me.get("/state")
def state(request: Request, project_id: str | None = None, page: str = "", style: str | None = None, db: Session = Depends(get_db),
          c: Container = Depends(get_container)):
    """What the assistant offers the signed-in person now. Query: project_id (a hint; ignored when the person cannot see the project), page
    (the screen they are on) and style (standard, executive or vendor). Returns on and why, whether it may prepare changes (actions), the
    capabilities with the reason any is unavailable, up to 8 suggested questions and the style used."""
    who = _who(request)
    if project_id and project_id not in who.visible:
        project_id = None      # the page is a hint, never a right
    if not who.tenant_id:
        return {"on": False, "why": "You are not in an organisation yet.", "capabilities": [], "suggestions": []}
    how = engine.style_of(db, who, project_id, style)
    access, caps, sug = _suggest(db, c, who, project_id, page, how)
    return {"on": access.on, "why": access.why, "actions": access.actions, "capabilities": caps, "suggestions": sug, "project_id": project_id,
            "style": how, "style_by_role": engine.style_of(db, who, project_id, None)}


@me.get("/conversations")
def conversations(request: Request, q: str = "", db: Session = Depends(get_db)):
    """Lists the person's own conversations, newest first, at most 100. Query: q finds text in titles and messages. Conversations older than
    the retention setting are deleted first. Returns id, title, project_id and times."""
    who = _who(request)
    _purge(db, who)
    db.commit()
    sel = select(AsConversation).where(AsConversation.tenant_id == (who.tenant_id or ""), AsConversation.user == who.user, AsConversation.deleted.is_(False))
    if q.strip():
        like = f"%{q.strip()[:80]}%"
        sel = sel.where(AsConversation.id.in_(select(AsMessage.conversation_id).where(AsMessage.text.ilike(like))) | AsConversation.title.ilike(like))
    return {"conversations": [engine.conversation_view(cv) for cv in db.scalars(sel.order_by(AsConversation.last_at.desc()).limit(100))]}


class ConvIn(BaseModel):
    title: str = Field(default="New conversation", min_length=1, max_length=200)


@me.post("/conversations", status_code=201)
def new_conversation(body: ConvIn, request: Request, db: Session = Depends(get_db)):
    """Starts a new conversation for the person. Body: title (default New conversation). Stored until deleted or past the retention period.
    Returns the conversation."""
    who = _who(request)
    if not who.tenant_id:
        raise HTTPException(403, "You are not in an organisation yet.")
    cv = AsConversation(tenant_id=who.tenant_id, user=who.user, title=body.title, scope={})
    db.add(cv)
    db.commit()
    return engine.conversation_view(cv)


@me.patch("/conversations/{cid}")
def rename(cid: str, body: ConvIn, request: Request, db: Session = Depends(get_db)):
    """Renames one of the person's conversations. Body: title. Returns the conversation."""
    cv = _conv(db, _who(request), cid)
    cv.title = body.title
    db.commit()
    return engine.conversation_view(cv)


@me.delete("/conversations/{cid}", status_code=204)
def delete_conversation(cid: str, request: Request, db: Session = Depends(get_db)):
    """Deletes one of the person's conversations with all its messages. Returns no content (204)."""
    cv = _conv(db, _who(request), cid)
    db.delete(cv)
    db.commit()


@me.get("/conversations/{cid}/messages")
def messages(cid: str, request: Request, db: Session = Depends(get_db)):
    """All messages of one of the person's conversations, oldest first: role, text, outcome, capability used, data (tables, figures,
    sources), any change card and model. Answers about projects the person can no longer see are hidden."""
    who = _who(request)
    cv = _conv(db, who, cid)
    rows = db.scalars(select(AsMessage).where(AsMessage.conversation_id == cv.id).order_by(AsMessage.created_at, AsMessage.role.desc()))
    return {"conversation": engine.conversation_view(cv), "messages": [engine.message_view(m, who.visible) for m in rows]}


@me.post("/conversations/{cid}/messages", status_code=201)
async def send(cid: str, body: AskIn, request: Request, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Asks the assistant a question in a conversation. Body: text, page (the screen, project_id, item and so on, as context) and style. The
    question (with personal data masked) and the answer are stored. It reads only what the person may see; a change is never made here,
    only prepared as a card that the person confirms with POST /api/assistant/messages/{message_id}/confirm. Limited per hour (429).
    Returns the answer message."""
    who = _who(request)
    cv = _conv(db, who, cid)
    limit = policy.value(db, who.tenant_id, None, "assistant.rate_per_hour")
    recent = db.scalar(select(func.count()).select_from(AsMessage).join(AsConversation, AsConversation.id == AsMessage.conversation_id)
                       .where(AsConversation.user == who.user, AsConversation.tenant_id == who.tenant_id, AsMessage.role == "user",
                              AsMessage.created_at > utcnow() - timedelta(hours=1)))
    if recent >= limit:
        raise HTTPException(429, f"You asked {recent} questions in the last hour; the limit is {limit}. Try again later.")
    out = await engine.ask(db, c, who, cv, body.text, body.page, body.style)
    db.commit()
    return engine.message_view(out, who.visible)


STEP_TEXT = {"understanding": "Reading your question", "routing": "Finding what you mean", "reading": "Reading the records", "phrasing": "Phrasing the answer"}


@me.post("/conversations/{cid}/messages/stream")
async def send_stream(cid: str, body: AskIn, request: Request, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """The same answer as POST .../messages, as server-sent events: `step` while it works, `delta` pieces of the text, then `done` with
    the whole message. The text is sent once its figures are checked, so nothing shown is ever taken back."""
    import asyncio
    import json as _json

    from fastapi.responses import StreamingResponse

    from app.core import load as lg
    who = _who(request)
    cv = _conv(db, who, cid)
    limit = policy.value(db, who.tenant_id, None, "assistant.rate_per_hour")
    recent = db.scalar(select(func.count()).select_from(AsMessage).join(AsConversation, AsConversation.id == AsMessage.conversation_id)
                       .where(AsConversation.user == who.user, AsConversation.tenant_id == who.tenant_id, AsMessage.role == "user",
                              AsMessage.created_at > utcnow() - timedelta(hours=1)))
    if recent >= limit:
        raise HTTPException(429, f"You asked {recent} questions in the last hour; the limit is {limit}. Try again later.")
    q: asyncio.Queue = asyncio.Queue()

    def on_step(name: str, info: dict) -> None:
        q.put_nowait(("step", {"step": name, "text": STEP_TEXT.get(name, name), **info}))

    async def work():
        lg.STEPS.set(on_step)
        try:
            # The request's session may be closed by now (the stream runs after the endpoint returned), and a closed session forgets
            # the conversation: its memory (the question that waits for "Which project?", the project, the period) would not be
            # saved. So the conversation is loaded again here.
            conv = db.merge(cv)
            out = await engine.ask(db, c, who, conv, body.text, body.page, body.style)
            db.commit()
            q.put_nowait(("answer", engine.message_view(out, who.visible)))
        except Exception as e:      # never the inside of an error
            db.rollback()
            q.put_nowait(("error", {"detail": getattr(e, "detail", None) or "The answer could not be made. Nothing was changed. Try again."}))

    def event(kind: str, data: dict) -> str:
        return f"event: {kind}\ndata: {_json.dumps(data, default=str)}\n\n"

    async def stream():
        task = asyncio.create_task(work())
        try:
            while True:
                kind, data = await q.get()
                if kind == "step":
                    yield event("step", data)
                    continue
                if kind == "error":
                    yield event("error", data)
                    return
                words = (data.get("text") or "").split(" ")
                for i in range(0, len(words), 6):           # the checked text, a few words at a time
                    yield event("delta", {"text": " ".join(words[i:i + 6]) + (" " if i + 6 < len(words) else "")})
                    await asyncio.sleep(0.015)
                yield event("done", data)
                return
        finally:
            if not task.done():
                await task          # the answer is kept even when the client went away

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@me.get("/conversations/{cid}/export")
def export_conversation(cid: str, request: Request, format: Literal["md", "json"] = "md", db: Session = Depends(get_db)):
    """The conversation as the person sees it (answers of projects they lost access to stay hidden), as Markdown or JSON."""
    from fastapi.responses import Response
    who = _who(request)
    cv = _conv(db, who, cid)
    rows = [engine.message_view(m, who.visible) for m in db.scalars(select(AsMessage).where(AsMessage.conversation_id == cv.id)
                                                                     .order_by(AsMessage.created_at, AsMessage.role.desc()))]
    name = "".join(ch if ch.isalnum() or ch in " -_" else "_" for ch in cv.title)[:60].strip() or "conversation"
    if format == "json":
        import json as _json
        body = _json.dumps({"conversation": engine.conversation_view(cv), "exported_at": utcnow().isoformat(), "messages": rows}, indent=2, default=str)
        return Response(body, media_type="application/json", headers={"Content-Disposition": f'attachment; filename="{name}.json"'})
    md = [f"# {cv.title}", "", f"Exported {utcnow().strftime('%Y-%m-%d %H:%M')} UTC. Figures are as they were when each answer was given.", ""]
    for m in rows:
        md.append(f"**{'You' if m['role'] == 'user' else 'Assistant'}** · {(m.get('at') or '')[:16].replace('T', ' ')}"
                  + (f" · reference {m['ref']}" if m.get("ref") and m["role"] == "assistant" else ""))
        md.append("")
        md.append(m["text"] or "")
        d = m.get("data") or {}
        cols, data = d.get("columns") or [], d.get("rows") or []
        if cols and data:
            md += ["", "| " + " | ".join(str(c) for c in cols) + " |", "|" + "---|" * len(cols)]
            md += ["| " + " | ".join(str(r.get(c, "")).replace("|", "/").replace("\n", " ") for c in cols) + " |" for r in data[:100]]
        if d.get("sources"):
            md += ["", "Sources: " + "; ".join(str(s.get("title", "")) for s in d["sources"][:12])]
        if d.get("untrusted"):
            md += ["", "_Quoted from documents and notes as written; not checked by the assistant._"]
        md.append("")
    return Response("\n".join(md), media_type="text/markdown; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{name}.md"'})


class ConfirmIn(BaseModel):
    note: str = Field(default="", max_length=2000)


@me.post("/messages/{message_id}/confirm")
def confirm(message_id: str, body: ConfirmIn, request: Request, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """The person confirms a prepared change. Every check runs again; then it is proposed in the Decision register (or, for a low-risk
    draft, written). Confirming twice does nothing twice."""
    who = _who(request)
    m = db.get(AsMessage, message_id)
    cv = _conv(db, who, m.conversation_id) if m else None
    if m is None or cv is None or not m.card:
        raise HTTPException(404, "There is nothing to confirm.")
    card = dict(m.card)
    if card.get("status") != "prepared":
        return {"card": card, "message": engine.message_view(m, who.visible)}
    pid = card.get("project_id")
    if card["kind"] == "open":
        raise HTTPException(422, "This is a link, not a change.")
    if not pid or pid not in who.visible:
        raise HTTPException(404, "Project not found.")
    from app.roles import roles_of
    access = policy.access(db, c.settings, who.tenant_id, pid, who.user, roles_of(db, pid, who.user))
    if not access.on or access.actions == "read_only":
        raise HTTPException(403, access.why or "The assistant is read-only for you here.")
    require(db, pid, who.user, "delivery_work", "confirm a change prepared by the assistant")
    ws = db.get(Workspace, pid)
    a = governance.ACTIONS.get(card["action"])
    if card["kind"] == "propose":
        if a is None:
            raise HTTPException(404, "That change is not known.")
        st = modules.state(db, c.settings, ws.tenant_id, ws.id, a.module)
        if not st.on:
            raise HTTPException(409, st.reason)
        payload, impact = card["payload"], None
        if a.key == "work.scope_change":
            from app.delivery import work
            from app.delivery.api import _scope_impact
            payload = work.scope_change_payload(db, ws.id, work.ScopeChange.model_validate(payload))      # checked again, revisions now
            impact = _scope_impact(db, ws, payload)
        d = governance.propose(db, ws.tenant_id, ws.id, a.key, payload, actor=who.user, title=card["title"],
                               summary=(card.get("summary") or "") + (f" Note: {body.note}" if body.note else "") + " (Prepared by the assistant, confirmed by the person.)",
                               impact=impact, period_id=card.get("period_id"), origin="assistant")
        card.update(status="confirmed", decision_id=d.id, decision_number=d.number, decision_status=d.status, link=f"#ws-{pid}/delivery/decisions")
        outcome, reason = "proposed", f"decision #{d.number} ({d.status})"
    elif card["kind"] == "do" and card["action"] == "report.write":
        st = modules.state(db, c.settings, ws.tenant_id, ws.id, "documents")
        if not st.on:
            raise HTTPException(409, st.reason)
        from app.delivery.assistant import save_report
        try:
            res = save_report(db, ws.tenant_id, ws.id, who.user, card["payload"])
        except ValueError as e:
            raise HTTPException(422, str(e))
        card.update(status="done", **res)
        outcome, reason = "executed", res["title"]
    else:
        raise HTTPException(422, "This change cannot be confirmed here.")
    m.card = card
    db.add(AsToolCall(message_id=m.id, tenant_id=who.tenant_id, project_id=pid, capability=f"confirm:{card['action']}", outcome=outcome, reason=reason))
    audit(db, "as.confirmed", tenant_id=who.tenant_id, workspace_id=pid, actor=who.user, message=m.id, change=card["action"], outcome=outcome)
    db.commit()
    return {"card": card, "message": engine.message_view(m, who.visible)}


class FeedbackIn(BaseModel):
    rating: Literal["helpful", "not_helpful", "incorrect", "outdated", "missing", "wrong_figure", "wrong_permission"]
    note: str = Field(default="", max_length=2000)


@me.post("/messages/{message_id}/feedback", status_code=201)
def feedback(message_id: str, body: FeedbackIn, request: Request, db: Session = Depends(get_db)):
    """Rates an answer of the assistant. Body: rating (helpful, not_helpful, incorrect, outdated, missing, wrong_figure or wrong_permission)
    and note. Stored for the organisation's usage report. Returns ok."""
    who = _who(request)
    m = db.get(AsMessage, message_id)
    if m is None or m.role != "assistant":
        raise HTTPException(404, "Message not found.")
    _conv(db, who, m.conversation_id)
    db.add(AsFeedback(message_id=m.id, tenant_id=who.tenant_id, user=who.user, rating=body.rating, note=body.note))
    db.commit()
    return {"ok": True}


# ============================================================================ settings at each level

class SetIn(BaseModel):
    value: Any = None
    locked: bool = False


def _settings_out(db: Session, tenant_id: str | None, level: str, scope_id: str, project_id: str | None = None) -> dict:
    return {"level": level, "scope_id": scope_id, "settings": policy.describe(db, tenant_id, level, scope_id, project_id)}


def _set(db: Session, actor: str, tenant_id: str | None, level: str, scope_id: str, key: str, body: SetIn, project_id: str | None = None) -> dict:
    if not key.startswith("assistant."):
        raise HTTPException(404, "There is no assistant setting called that.")
    before, after = config.set_value(db, actor, tenant_id, level, scope_id, key, body.value, body.locked, project_id)
    audit(db, "as.setting.changed", tenant_id=tenant_id, workspace_id=project_id, actor=actor, key=key, level=level, before=before, after=after)
    db.commit()
    return _settings_out(db, tenant_id, level, scope_id, project_id)


@platform.get("/config")
def platform_config(db: Session = Depends(get_db), _: str = Depends(platform_admin)):
    """Assistant settings at platform level, the defaults for every organisation, with their values and where each comes from. Platform
    administrators only."""
    return _settings_out(db, None, "platform", config.PLATFORM_ID)


@platform.put("/config/{key}")
def set_platform(key: str, body: SetIn, db: Session = Depends(get_db), actor: str = Depends(platform_admin)):
    """Sets one assistant setting (key starting with assistant.) at platform level. Body: value (null removes it) and locked. Platform
    administrators only; changes it at once and audits it. Returns the settings."""
    return _set(db, actor, None, "platform", config.PLATFORM_ID, key, body)


def _org_scope(db: Session, tid: str, level: str, scope_id: str | None) -> tuple[str, str | None]:
    """An organisation administrator sets the organisation, its units and its projects; never the platform (red-team 18)."""
    if level == "tenant":
        return tid, None
    if level == "business_unit":
        u = db.get(DiBusinessUnit, scope_id or "")
        if u is None or u.tenant_id != tid:
            raise HTTPException(404, "Business unit not found.")
        return u.id, None
    if level == "project":
        ws = db.get(Workspace, scope_id or "")
        if ws is None or ws.tenant_id != tid:
            raise HTTPException(404, "Project not found.")
        return ws.id, ws.id
    raise HTTPException(403, "An organisation administrator can set the organisation, its business units and its projects.")


@organisation.get("/config")
def org_config(request: Request, level: str = "tenant", scope_id: str | None = None, db: Session = Depends(get_db), _: str = Depends(organisation_admin)):
    """Assistant settings for the organisation (level tenant), a business unit or a project, chosen by query level and scope_id. Returns
    every setting with its value and where it comes from. Organisation administrators only."""
    tid = request.state.tenant_id
    sid, pid = _org_scope(db, tid, level, scope_id)
    return _settings_out(db, tid, level, sid, pid)


@organisation.put("/config/{key}")
def set_org(key: str, body: SetIn, request: Request, level: str = "tenant", scope_id: str | None = None, db: Session = Depends(get_db),
            actor: str = Depends(organisation_admin)):
    """Sets one assistant setting (key starting with assistant.) for the organisation, a business unit or a project (query level and
    scope_id). Body: value and locked. Organisation administrators only; changes it at once and audits it. Returns the settings."""
    tid = request.state.tenant_id
    sid, pid = _org_scope(db, tid, level, scope_id)
    return _set(db, actor, tid, level, sid, key, body, pid)


@project.get("/config")
def project_config(ws_id: str, db: Session = Depends(get_db)):
    """Assistant settings of this project, with their values and where each comes from. Read only."""
    ws = db.get(Workspace, ws_id)
    return _settings_out(db, ws.tenant_id, "project", ws.id, ws.id)


@project.put("/config/{key}")
def set_project(ws_id: str, key: str, body: SetIn, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """Sets one assistant setting (key starting with assistant.) for this project. Body: value and locked. Needs assistant_configure;
    changes it at once and audits it. Returns the project's settings."""
    require(db, ws_id, actor, "assistant_configure", "change the assistant's settings")
    ws = db.get(Workspace, ws_id)
    return _set(db, actor, ws.tenant_id, "project", ws.id, key, body, ws.id)


# ============================================================================ the organisation: people, simulator, usage, audit

class AccessIn(BaseModel):
    user: str = Field(min_length=1, max_length=120)
    enabled: bool = True
    read_only: bool = False
    note: str = Field(default="", max_length=500)


@organisation.get("/users")
def users(request: Request, db: Session = Depends(get_db), _: str = Depends(organisation_admin)):
    """Lists the people of the organisation whose assistant access is set by hand: enabled, read_only, note, who set it and when.
    Organisation administrators only."""
    rows = db.scalars(select(AsUserAccess).where(AsUserAccess.tenant_id == request.state.tenant_id).order_by(AsUserAccess.user))
    return {"users": [{"user": r.user, "enabled": r.enabled, "read_only": r.read_only, "note": r.note, "set_by": r.set_by, "set_at": r.set_at.isoformat()} for r in rows]}


@organisation.put("/users")
def set_user(body: AccessIn, request: Request, db: Session = Depends(get_db), actor: str = Depends(organisation_admin)):
    """Sets one person's assistant access. Body: user, enabled, read_only and note. Sending enabled true, read_only false and no note
    removes the exception, so roles and settings decide again. Organisation administrators only; audited. Returns the list of users."""
    from app.models import TenantMember
    tid = request.state.tenant_id
    if db.get(TenantMember, (tid, body.user)) is None:
        raise HTTPException(404, "That person is not in your organisation.")
    r = db.scalar(select(AsUserAccess).where(AsUserAccess.tenant_id == tid, AsUserAccess.user == body.user))
    if body.enabled and not body.read_only and not body.note:
        if r is not None:
            db.delete(r)      # back to what the settings and roles say
    else:
        if r is None:
            r = AsUserAccess(tenant_id=tid, user=body.user, set_by=actor)
            db.add(r)
        r.enabled, r.read_only, r.note, r.set_by, r.set_at = body.enabled, body.read_only, body.note, actor, utcnow()
    audit(db, "as.user_access", tenant_id=tid, actor=actor, user=body.user, enabled=body.enabled, read_only=body.read_only)
    db.commit()
    return users(request, db)


class SimulateIn(BaseModel):
    project_id: str
    role: str | None = None
    user: str | None = None


@organisation.post("/simulate")
def simulate(body: SimulateIn, request: Request, db: Session = Depends(get_db), c: Container = Depends(get_container), _: str = Depends(organisation_admin)):
    """What a role (or a person) could ask in a project, and why each other capability is refused. Nothing is run."""
    tid = request.state.tenant_id
    ws = db.get(Workspace, body.project_id)
    if ws is None or ws.tenant_id != tid:
        raise HTTPException(404, "Project not found.")
    roles = roles_in(db, ws)
    if body.user:
        from app.roles import roles_of
        mine = roles_of(db, ws.id, body.user)
        may = can(db, ws.id, body.user)
        who_text = body.user
    elif body.role:
        if body.role not in roles:
            raise HTTPException(404, "That role does not exist here.")
        mine, may, who_text = [body.role], roles[body.role].can, roles[body.role].title
    else:
        raise HTTPException(422, "Choose a role or a person.")
    access = policy.access(db, c.settings, tid, ws.id, body.user, mine)
    if not access.on:
        return {"who": who_text, "project": ws.name, "on": False, "why": access.why, "capabilities": []}
    out = []
    for cap, why in engine.allowed_capabilities(db, c.settings, engine.Who(user=body.user or "simulated", tenant_id=tid), ws.id, access, frozenset(may)):
        out.append({"key": cap.key, "title": cap.title, "area": cap.area, "kind": cap.kind, "classification": cap.classification,
                    "available": why is None, "why": why, "can_change": cap.kind == "action" and why is None and "delivery_work" in may})
    return {"who": who_text, "project": ws.name, "on": True, "actions": access.actions, "classifications": access.classes, "capabilities": out}


@organisation.get("/usage")
def usage(request: Request, days: int = 30, db: Session = Depends(get_db), _: str = Depends(organisation_admin)):
    """Counts only. The text of questions and answers is not shown here."""
    tid = request.state.tenant_id
    since = utcnow() - timedelta(days=max(1, min(days, 365)))
    m = select(AsMessage).where(AsMessage.tenant_id == tid, AsMessage.role == "assistant", AsMessage.created_at >= since).subquery()
    by_outcome = dict(db.execute(select(m.c.outcome, func.count()).group_by(m.c.outcome)).all())
    by_intent = [{"capability": k or "–", "answers": n} for k, n in db.execute(select(m.c.intent, func.count()).group_by(m.c.intent).order_by(func.count().desc()).limit(20))]
    by_day = [{"day": str(d), "answers": n} for d, n in db.execute(select(func.date(m.c.created_at), func.count()).group_by(func.date(m.c.created_at)).order_by(func.date(m.c.created_at)))]
    people = db.scalar(select(func.count(func.distinct(AsConversation.user))).where(AsConversation.tenant_id == tid, AsConversation.last_at >= since))
    lat = db.scalar(select(func.avg(m.c.latency_ms)))
    fb = dict(db.execute(select(AsFeedback.rating, func.count()).where(AsFeedback.tenant_id == tid, AsFeedback.created_at >= since).group_by(AsFeedback.rating)).all())
    calls = dict(db.execute(select(AsToolCall.outcome, func.count()).where(AsToolCall.tenant_id == tid, AsToolCall.created_at >= since).group_by(AsToolCall.outcome)).all())
    from app.assistant import embed
    from app.core import load as lg
    from app.llm.prices import price_list
    tok = [{"model": mdl or "–", "answers": n, "tokens_in": int(i or 0), "tokens_out": int(o or 0)} for mdl, n, i, o in db.execute(
        select(m.c.model, func.count(), func.sum(m.c.tokens_in), func.sum(m.c.tokens_out)).where(m.c.model.is_not(None)).group_by(m.c.model))]
    for r in tok:       # local models cost nothing at list price; a model with a list price is costed with it
        p = price_list().find(r["model"].split(" ")[0])
        r["cost_usd"] = round(sum(p.cost(r["tokens_in"], r["tokens_out"])), 4) if p else 0.0
        r["priced"] = bool(p)
    recent = [{"at": x.created_at.isoformat(), "capability": x.intent or "–", "model": x.model, "tokens_in": x.tokens_in or 0, "tokens_out": x.tokens_out or 0,
               "ms": x.latency_ms} for x in db.scalars(select(AsMessage).where(AsMessage.tenant_id == tid, AsMessage.role == "assistant",
               AsMessage.created_at >= since, AsMessage.model.is_not(None)).order_by(AsMessage.created_at.desc()).limit(50))]
    return {"days": days, "answers": sum(by_outcome.values()), "people": people, "avg_latency_ms": round(lat or 0), "by_outcome": by_outcome,
            "by_capability": by_intent, "by_day": by_day, "feedback": fb, "tool_calls": calls,
            "tokens": {"in": sum(r["tokens_in"] for r in tok), "out": sum(r["tokens_out"] for r in tok), "cost_usd": round(sum(r["cost_usd"] for r in tok), 4),
                       "by_model": tok, "recent": recent},
            "load": lg.state(), "embeddings": embed.embedder(request.app.state.container.settings).state()}


@organisation.get("/audit")
def audit_trail(request: Request, user: str | None = None, capability: str | None = None, outcome: str | None = None, limit: int = 200,
                db: Session = Depends(get_db), _: str = Depends(organisation_admin)):
    """Which person used which capability on which project, with the outcome. No text of conversations."""
    tid = request.state.tenant_id
    q = (select(AsToolCall, AsConversation.user, AsConversation.id).join(AsMessage, AsMessage.id == AsToolCall.message_id)
         .join(AsConversation, AsConversation.id == AsMessage.conversation_id).where(AsToolCall.tenant_id == tid))
    if user:
        q = q.where(AsConversation.user == user)
    if capability:
        q = q.where(AsToolCall.capability == capability)
    if outcome:
        q = q.where(AsToolCall.outcome == outcome)
    names = dict(db.execute(select(Workspace.id, Workspace.name).where(Workspace.tenant_id == tid)).all())
    rows = db.execute(q.order_by(AsToolCall.created_at.desc()).limit(max(1, min(limit, 1000))))
    return {"calls": [{"at": t.created_at.isoformat(), "user": u, "conversation": cid, "capability": t.capability, "outcome": t.outcome, "reason": t.reason,
                       "project": names.get(t.project_id, "–") if t.project_id else "–", "inputs": t.inputs, "ms": t.duration_ms} for t, u, cid in rows]}


@organisation.get("/catalogue")
def catalogue(_: str = Depends(organisation_admin)):
    """Every capability the parts of the platform registered: the plug-in list."""
    return {"capabilities": [{"key": c.key, "title": c.title, "area": c.area, "module": c.module, "permission": c.permission,
                              "classification": c.classification, "kind": c.kind, "visitor": c.visitor, "description": c.description}
                             for c in load().values()],
            "roles": sorted(STANDARD)}
