"""What a person does about a result of the GAP analysis: create a ticket, link one, dismiss the result. And where a project creates tickets.

A ticket is created by `create_ticket` only, with the text a person saw and could change, after they pressed the button. No job and no step calls it."""
from __future__ import annotations

import base64
import re
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_actor, get_container, get_db
from app.api.gap import _state, _with_screens
from app.api.projects import get_project
from app.container import Container
from app.domain import docbuild, gap, project, tickets
from app.domain.issues import jira_keys, jira_url
from app.domain.storage import run_dir, safe_child
from app.models import Feature, GapAction, PipelineRun, Workspace, utcnow
from app.pipeline import engine
from app.pipeline.gap_sdd import update_sdd
from app.roles import can, require
from app.tools.ticket_tool import NAME as OTHER_TOOL

router = APIRouter(tags=["GAP tickets"])
SETTINGS, ITEM = "/api/projects/{ws_id}/tickets", "/api/runs/{run_id}/gap/{fid}/{req_id}"
SENDING = timedelta(minutes=3)      # a reservation older than this is left from a crash


# ------------------------------------------------------------------ where a project creates tickets

def _tools(c: Container) -> dict:
    all_ = c.tools.integrations()
    other = all_.get(OTHER_TOOL)
    return {"jira": {"live": not all_["jira"].mock, "address": None if all_["jira"].mock else c.settings.jira_base_url},
            "other": {"live": not other.mock, "name": c.settings.ticket_tool_name} if other else None}


def _settings(c: Container, ws: Workspace, may: bool) -> dict:
    own = ws.tickets or {}
    return {"on": bool(own.get("on")), "tool": own.get("tool") or tickets.JIRA, "project": own.get("project"), "type": own.get("type"), "labels": own.get("labels") or [],
            "fields": own.get("fields") or {}, "under_feature": own.get("under_feature", True), "may_change": may, **_tools(c),
            "suggested_project": next(iter(project.ProjectSettings(**(ws.settings or {})).jira_project_keys), None)}


@router.get(SETTINGS)
def get_settings(ws_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Returns where tickets for gaps are created in this project: `on`, `tool` (jira or other), Jira `project`, issue `type`, `labels`, required
    `fields`, `under_feature` (put tickets under the feature's Epic), `may_change` and a `suggested_project`. Read only.
    """
    ws = get_project(db, ws_id)
    require(db, ws_id, actor, "see", "see where tickets are created")
    return _settings(c, ws, "settings" in can(db, ws_id, actor))


async def _types(c: Container, key: str) -> dict:
    key = key.strip().upper()
    r = await c.tools.call("jira.ticket_types", {"project": key}, refresh=True) if re.fullmatch(r"[A-Z][A-Z0-9_]{1,19}", key) else None
    if r is None or not r.ok:
        gone = r is None or "404" in (r.error or "")
        raise HTTPException(422 if gone else 502, f"Jira has no project {key}, or this app may not see it." if gone else f"Jira could not be asked: {r.error}")
    return r.data


async def _asked(c: Container, key: str, type_id: str) -> list[dict]:
    r = await c.tools.call("jira.ticket_fields", {"project": key, "type_id": type_id}, refresh=True)
    if not r.ok:
        raise HTTPException(502, f"Jira did not say which fields it needs: {r.error}")
    return tickets.asked_fields(r.data["fields"])


@router.get(SETTINGS + "/jira/{key}")
async def jira_project(ws_id: str, key: str, type_id: str | None = None, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Issue types of a Jira project, and with `type_id` the required fields the app cannot fill in itself. Read only."""
    require(db, ws_id, actor, "settings", "choose where tickets are created")
    d = await _types(c, key)
    return {**d, "asked": await _asked(c, d["key"], type_id) if type_id and any(t["id"] == type_id for t in d["types"]) else []}


class SettingsIn(BaseModel):
    on: bool
    tool: Literal["jira", "other"] = "jira"
    project: str = Field(default="", max_length=20)
    type_id: str = Field(default="", max_length=20, pattern=r"^\d*$")
    labels: list[str] = Field(default=[], max_length=10)
    fields: dict[str, str] = Field(default={}, max_length=30)       # id of a required field -> its value
    under_feature: bool = True      # offer the Epic of the feature as the parent


@router.put(SETTINGS)
async def save_settings(ws_id: str, body: SettingsIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Allow or forbid creating tickets. Nothing is created here; Jira is only asked whether it would work."""
    ws = get_project(db, ws_id)
    require(db, ws_id, actor, "settings", "choose where tickets are created")
    own = {**(ws.tickets or {}), "on": False}
    if body.on and body.tool == tickets.OTHER:
        if not _tools(c)["other"]:
            raise HTTPException(422, "No other ticketing tool is connected. An administrator does that under Organisation, Connections.")
        own = {**own, "on": True, "tool": body.tool}
    elif body.on:
        labels = list(dict.fromkeys(x.strip() for x in body.labels if x.strip()))
        if bad := [x for x in labels if re.search(r"\s", x) or len(x) > 255]:
            raise HTTPException(422, f"A Jira label has no spaces: {bad[0]}")
        d = await _types(c, body.project)
        kind = next((t for t in d["types"] if t["id"] == body.type_id), None)
        if kind is None:
            raise HTTPException(422, "Choose the type of the tickets.")
        if not d["may_create"]:
            raise HTTPException(422, f"The Jira account of this app may not create issues in {d['key']}. Ask a Jira administrator for the permission “Create issues”.")
        given = {}
        for f in await _asked(c, d["key"], kind["id"]):
            v = body.fields.get(f["id"], "").strip()
            if f["kind"] == "unknown":
                raise HTTPException(422, f"Jira needs “{f['name']}” for a {kind['name']}, and this app cannot fill in that kind of field. Choose another type.")
            if not v or len(v) > 5000 or (f["options"] and v not in {o["id"] for o in f["options"]}) or (f["kind"] == "number" and not re.fullmatch(r"-?\d+(\.\d+)?", v)):
                raise HTTPException(422, f"Jira needs “{f['name']}” for a {kind['name']}. Fill it in.")
            given[f["id"]] = {"name": f["name"], "kind": f["kind"], "value": v}
        own = {"on": True, "tool": body.tool, "project": {"key": d["key"], "name": d["name"]}, "type": kind, "labels": labels, "fields": given, "under_feature": body.under_feature}
    ws.tickets = own
    engine.audit(db, "tickets.allowed" if body.on else "tickets.forbidden", workspace_id=ws_id, actor=actor, tool=own.get("tool"), project=(own.get("project") or {}).get("key"))
    db.commit()
    return _settings(c, ws, True)


# ------------------------------------------------------------------ one result

def _item(db: Session, run_id: str, fid: str, req_id: str):
    st = _state(db, run_id, fid)
    g = next((i for i in _with_screens(st) if i["requirement"] == f"REQ:{req_id}"), None)
    if g is None:
        raise HTTPException(404, "This result no longer exists. Reload the page.")
    return st, g


def _result(db: Session, run_id: str, fid: str, req_id: str) -> dict:
    return _item(db, run_id, fid, req_id)[1]


def _common(st) -> set[str]:
    return gap.stems(st.feature["name"] or "")


def _parents(f: Feature | None) -> list[dict]:
    """The Epics of the feature, which a new ticket can be put under."""
    if f is None or f.mock and not jira_keys(f):
        return []
    rows = f.jira_issues or ([{"key": f.jira_key, "summary": f.name, "type": f.issue_type}] if f.jira_key else [])
    return [{"key": i["key"], "name": i.get("summary") or i["key"]} for i in rows if i.get("type") == "Epic"]


def _where(c: Container, ws: Workspace) -> dict:
    """Where a new ticket would go, or why it cannot."""
    own, t = ws.tickets or {}, _tools(c)
    tool = own.get("tool") or tickets.JIRA
    if not own.get("on"):
        return {"ready": False, "tool": tool, "name": "", "why": "Nobody has chosen yet where this project creates tickets."}
    if tool == tickets.OTHER:
        return {"ready": bool(t["other"]), "tool": tool, "name": c.settings.ticket_tool_name, "mock": bool(t["other"]) and not t["other"]["live"],
                "why": None if t["other"] else "The other ticketing tool is no longer set up on the server."}
    return {"ready": True, "tool": tool, "name": f"Jira, project {own['project']['key']}", "type": own["type"]["name"], "labels": own.get("labels") or [], "mock": not t["jira"]["live"], "why": None}


@router.get(ITEM + "/ticket")
def prepare(run_id: str, fid: str, req_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """A ticket to start from: title, text, acceptance criteria and evidence. Nothing is sent."""
    require(db, run_id, actor, "tickets", "prepare a ticket")
    st, g = _item(db, run_id, fid, req_id)
    ws, parents = db.get(Workspace, st.ws_id), _parents(db.get(Feature, fid))
    where = _where(c, ws)
    jira = where["tool"] == tickets.JIRA
    d = tickets.draft(st, g, g["screen"])
    return {**d, "picture": d["picture"] if jira else None, "where": where, "parents": parents if jira else [],
            "parent": parents[0]["key"] if jira and len(parents) == 1 and (ws.tickets or {}).get("under_feature", True) else None}


@router.get(ITEM + "/similar")
async def find_similar(run_id: str, fid: str, req_id: str, words: str = "", closed: bool = False, db: Session = Depends(get_db), c: Container = Depends(get_container),
                       actor: str = Depends(get_actor)):
    """Jira issues that may be about this already. Read only."""
    require(db, run_id, actor, "tickets", "look for tickets")
    st, g = _item(db, run_id, fid, req_id)
    ws, f = db.get(Workspace, st.ws_id), db.get(Feature, fid)
    own = ws.tickets or {}
    keys = project.ProjectSettings(**(ws.settings or {})).jira_project_keys + [(own.get("project") or {}).get("key")] + [k.rsplit("-", 1)[0] for k in jira_keys(f)]
    found = await tickets.similar(c, g["text"], _common(st), [k for k in dict.fromkeys(keys) if k], [p["key"] for p in _parents(f)], words[:200], closed)
    linked = {t["key"] for t in g["tickets"]}
    return {"rows": [{**r, "url": None if found.mock else jira_url(c.settings, r["key"]), "linked": r["key"] in linked} for r in found.rows],
            "words": found.words, "error": found.error, "mock": found.mock}


def _row(st, g: dict, run_id: str, actor: str, kind: str, **more) -> GapAction:
    return GapAction(workspace_id=st.ws_id, feature_key=st.feature_key, text_key=tickets.text_key(g["text"]), run_of=run_id, requirement=g["requirement"].removeprefix("REQ:"),
                     text=g["text"], kind=kind, found=docbuild.effective_class(g), by=actor, **{"origin": "", "tool": "", "key": "", "title": "", "why": "", "reason": "", **more})


class TicketIn(BaseModel):
    title: str = Field(min_length=3, max_length=250)
    description: str = Field(min_length=1, max_length=20_000)
    criteria: list[str] = Field(default=[], max_length=50)
    evidence: str = Field(default="", max_length=10_000)
    picture: bool = False
    parent: str | None = Field(default=None, pattern=r"^[A-Z][A-Z0-9_]+-\d+$")
    again: bool = False     # also when this result has a ticket


def _picture(run_id: str, svg: str) -> bytes | None:
    """The picture of the screen, taken out of the file that holds it."""
    try:
        m = re.search(r"data:image/jpeg;base64,([A-Za-z0-9+/=]+)", safe_child(run_dir(run_id, "diagrams"), svg).read_text(encoding="utf-8"))
        return base64.b64decode(m[1]) if m else None
    except (OSError, ValueError):
        return None


@router.post(ITEM + "/ticket", status_code=201)
async def create_ticket(run_id: str, fid: str, req_id: str, body: TicketIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Create the ticket a person has read and confirmed."""
    require(db, run_id, actor, "tickets", "create a ticket")
    st, g = _item(db, run_id, fid, req_id)
    ws = db.get(Workspace, st.ws_id)
    where, own = _where(c, ws), dict(ws.tickets or {})
    if not where["ready"]:
        raise HTTPException(409, f"{where['why']} An administrator or a documentation lead chooses it in the settings, under Tickets.")
    if g["tickets"] and not body.again:
        raise HTTPException(409, f"This result has the ticket {g['tickets'][0]['key']} already. Reload the page.")
    if body.parent and body.parent not in {p["key"] for p in _parents(db.get(Feature, fid))}:
        raise HTTPException(422, f"{body.parent} is not an Epic of this feature.")
    title = re.sub(r"\s+", " ", body.title).strip()
    if len(title) < 3 or not body.description.strip():
        raise HTTPException(422, "A ticket needs a title and a description.")
    # reserved first, so two people or a double click do not create two tickets
    db.execute(delete(GapAction).where(GapAction.kind == "ticket", GapAction.key == "", GapAction.at < utcnow() - SENDING))
    row = _row(st, g, run_id, actor, "ticket", origin="created", title=title)
    db.add(row)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "A ticket for this result is being created right now. Reload the page in a moment.") from None

    text, warning = tickets.compose(body.description, body.criteria, body.evidence, actor), None
    try:
        if own.get("tool") == tickets.OTHER:
            r = await c.tools.call(f"{OTHER_TOOL}.create", {"title": title, "description": text}, allow_write=True)
        else:
            r = await c.tools.call("jira.create_issue", {"fields": tickets.jira_fields(own, title, text, body.parent)}, allow_write=True)
    except BaseException:
        db.delete(row)
        db.commit()
        raise
    if not r.ok:
        db.delete(row)
        engine.audit(db, "gap.ticket_failed", run_id=run_id, workspace_id=st.ws_id, actor=actor, requirement=req_id, error=(r.error or "")[:300])
        db.commit()
        if (r.data or {}).get("unknown"):
            raise HTTPException(502, f"{r.error} It is not known whether the ticket was created. Look for its title there first. If it exists, link it; do not send it again.")
        raise HTTPException(422, f"No ticket was created. {r.error}")
    row.key, row.url, row.mock = r.data["key"], None if r.mock else r.data.get("url"), r.mock
    row.tool = c.settings.ticket_tool_name if own.get("tool") == tickets.OTHER else tickets.JIRA
    row.at = utcnow()
    engine.audit(db, "gap.ticket_created", run_id=run_id, workspace_id=st.ws_id, actor=actor, requirement=req_id, ticket=row.key, tool=row.tool)
    db.commit()
    if row.tool == tickets.JIRA:
        if body.picture and (svg := (g["screen"] or {}).get("svg")):
            img = _picture(run_id, svg)
            sent = img and await c.tools.call("jira.attach_file", {"key": row.key, "name": "screen.jpg", "mime": "image/jpeg", "base64_content": base64.b64encode(img).decode()}, allow_write=True)
            if not sent or not sent.ok:
                warning = f"{row.key} was created, but the picture could not be attached."
        now = await c.tools.call("jira.get_issue", {"key": row.key}, refresh=True)      # its first status
        if now.ok:
            _refresh(row, tickets.state_of(now.data))
            db.commit()
    return {"ticket": tickets.ticket_out(row), "warning": warning, "item": _result(db, run_id, fid, req_id)}


def _refresh(row: GapAction, s: dict) -> None:
    row.title, row.status, row.closed = s["title"] or row.title, s["status"], s["closed"]


class LinkIn(BaseModel):
    key: str = Field(min_length=1, max_length=1000)      # a key, or the address of the ticket
    url: str = Field(default="", max_length=1000)
    other: bool = False     # a ticket of another tool: it is written down, not looked up


@router.post(ITEM + "/link", status_code=201)
async def link(run_id: str, fid: str, req_id: str, body: LinkIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Remember a ticket that exists. Nothing is changed in the ticketing tool."""
    require(db, run_id, actor, "tickets", "link a ticket")
    st, g = _item(db, run_id, fid, req_id)
    if body.other:
        if body.url and not re.fullmatch(r"https?://[^\s/@]+(/\S*)?", body.url.strip()):
            raise HTTPException(422, "The address of the ticket starts with http:// or https://.")
        row = _row(st, g, run_id, actor, "ticket", origin="linked", tool=c.settings.ticket_tool_name if _tools(c)["other"] else "Other tool", key=body.key.strip()[:120], url=body.url.strip() or None)
    else:
        m = tickets.KEY.search(body.key.upper())
        if m is None:
            raise HTTPException(422, "A Jira key looks like KB-123.")
        r = await c.tools.call("jira.get_issue", {"key": m[0]}, refresh=True)
        if not r.ok:
            gone = "404" in (r.error or "")
            raise HTTPException(422 if gone else 502, f"{m[0]} was not found in Jira, or this app may not see it." if gone else f"Jira could not be asked: {r.error}")
        s = tickets.state_of(r.data)
        row = _row(st, g, run_id, actor, "ticket", origin="linked", tool=tickets.JIRA, key=s["key"], url=None if r.mock else jira_url(c.settings, s["key"]), mock=r.mock)
        _refresh(row, s)
    db.add(row)
    engine.audit(db, "gap.ticket_linked", run_id=run_id, workspace_id=st.ws_id, actor=actor, requirement=req_id, ticket=row.key, tool=row.tool)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, f"{row.key} is linked to this result already.") from None
    return _result(db, run_id, fid, req_id)


class DismissIn(BaseModel):
    why: Literal["false_positive", "not_needed"]
    reason: str = Field(min_length=3, max_length=2000)




@router.post(ITEM + "/dismiss", status_code=201)
def dismiss(run_id: str, fid: str, req_id: str, body: DismissIn, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """Not a gap: the result stays visible with the reason, here and in later runs, and is no longer counted."""
    require(db, run_id, actor, "gap_results", "dismiss GAP results")
    reason = re.sub(r"\s+", " ", body.reason).strip()
    if len(reason) < 3:
        raise HTTPException(422, "Give a reason. Others see it in the next run.")
    st, g = _item(db, run_id, fid, req_id)
    db.add(_row(st, g, run_id, actor, "dismissed", why=body.why, reason=reason))
    engine.audit(db, "gap.dismissed", run_id=run_id, workspace_id=st.ws_id, actor=actor, requirement=req_id, why=body.why, reason=reason[:300])
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "This result was dismissed already. Reload the page.") from None
    update_sdd(db, run_id, fid)
    db.commit()
    return _result(db, run_id, fid, req_id)


@router.delete(ITEM + "/actions/{action_id}")
def take_back(run_id: str, fid: str, req_id: str, action_id: str, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """Remove the link to a ticket, or count a dismissed result again. The ticket itself stays as it is."""
    st, g = _item(db, run_id, fid, req_id)
    a = db.get(GapAction, action_id)
    if a is None or (a.workspace_id, a.feature_key, a.text_key) != (st.ws_id, st.feature_key, tickets.text_key(g["text"])) or (a.kind == "ticket" and not a.key):
        raise HTTPException(404, "This was removed already. Reload the page.")
    require(db, run_id, actor, "gap_results" if a.kind == "dismissed" else "tickets", "take this back")
    engine.audit(db, "gap.dismissed_undone" if a.kind == "dismissed" else "gap.ticket_unlinked", run_id=run_id, workspace_id=st.ws_id, actor=actor, requirement=req_id, ticket=a.key or None)
    dismissed = a.kind == "dismissed"
    db.delete(a)
    db.flush()
    if dismissed:
        update_sdd(db, run_id, fid)
    db.commit()
    return _result(db, run_id, fid, req_id)


@router.post("/api/runs/{run_id}/gap/{fid}/tickets/refresh")
async def refresh_tickets(run_id: str, fid: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Ask Jira for the present status of the tickets of this feature. Nothing is changed in Jira."""
    require(db, run_id, actor, "see", "read the tickets")
    st = _state(db, run_id, fid)
    rows = list(db.scalars(select(GapAction).where(GapAction.workspace_id == st.ws_id, GapAction.feature_key == st.feature_key, GapAction.kind == "ticket",
                                                   GapAction.tool == tickets.JIRA, GapAction.key != "")))
    keys = sorted({a.key for a in rows})
    got = await c.workers.gather_io(c.tools.call("jira.search", {"jql": f"key in ({', '.join(keys[n:n + 50])})", "max_results": 100, "fields": tickets.FIELDS}, refresh=True)
                                    for n in range(0, len(keys), 50))
    if any(isinstance(r, BaseException) or not r.ok for r in got):       # one deleted ticket makes Jira refuse the whole question
        one = await c.workers.gather_io(c.tools.call("jira.get_issue", {"key": k}, refresh=True) for k in keys[:100])
        now = [r.data for r in one if not isinstance(r, BaseException) and r.ok]
    else:
        now = [i for r in got for i in r.data.get("issues", [])]
    found = {i["key"]: tickets.state_of(i) for i in now}
    for a in rows:
        if s := found.get(a.key):
            _refresh(a, s)
    db.commit()
    return {"asked": len(keys), "found": len(found), "items": _with_screens(_state(db, run_id, fid))}
