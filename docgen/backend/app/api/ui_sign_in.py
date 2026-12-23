"""Sign in to a portal for Playwright from the app (app/pipeline/ui_sign_in.py)."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy.orm import Session

from app.api.deps import get_actor, get_container, get_db
from app.api.projects import get_project
from app.container import Container
from app.domain.portals import Portal
from app.domain.project import ProjectSettings
from app.models import Workspace
from app.pipeline import engine
from app.pipeline.ui_sign_in import KEYS, Open, SignIns, has_screen
from app.roles import require
from app.tools.playwright_mcp import BrowserError, why_not

router = APIRouter(prefix="/api/projects/{ws_id}/sign-in", tags=["Playwright"])


def _open_ones(request: Request) -> SignIns:
    return request.app.state.sign_ins


def _lead(db: Session, ws_id: str, actor: str) -> Workspace:
    ws = get_project(db, ws_id)
    require(db, ws_id, actor, "settings", "sign in to a portal for this project")
    return ws


def _portals(ws: Workspace) -> list[Portal]:
    return ProjectSettings(**(ws.settings or {})).portals


def _role(ws: Workspace, portal_id: str, role: str) -> tuple[Portal, int]:
    for p in _portals(ws):
        if p.id == portal_id:
            for i, r in enumerate(p.roles):
                if r.name == role:
                    return p, i
    raise HTTPException(404, "This portal or role is not saved in the project settings.")


def _file(c: Container, name: str) -> Path:
    return Path(c.settings.playwright_sign_ins).resolve() / f"{name}.json"


def _own(ws: Workspace, portal: Portal, i: int) -> str:
    """A name that no other project and no other role uses."""
    taken = {r.sign_in for p in _portals(ws) for r in p.roles}
    now, start = portal.roles[i].sign_in, f"{ws.id[:8]}-{portal.id}"[:34]
    if now and now.startswith(f"{ws.id[:8]}-"):
        return now
    return next(n for n in (f"{start}-{k}" for k in range(1, 100)) if n not in taken)


def _set(db: Session, ws: Workspace, portal: Portal, i: int, name: str | None) -> None:
    own = ProjectSettings(**(ws.settings or {}))
    next(p for p in own.portals if p.id == portal.id).roles[i].sign_in = name
    ws.settings = {k: v for k, v in own.model_dump().items() if v is not None and v != []}


def states(c: Container, ws: Workspace) -> list[dict]:
    """For each role: a visitor, or signed in and since when."""
    out = []
    for p in _portals(ws):
        for r in p.roles:
            f = _file(c, r.sign_in) if r.sign_in else None
            at = datetime.fromtimestamp(f.stat().st_mtime, timezone.utc) if f and f.exists() else None
            out.append({"portal": p.id, "portal_name": p.name, "role": r.name, "state": "visitor" if not r.sign_in else "saved" if at else "missing", "at": at})
    return out


@router.get("")
def overview(ws_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Lists the sign-ins the project keeps for its portals (needs the settings permission): per portal and role, the `state` (visitor, saved or
    missing) and when it was saved. Also returns whether Playwright is installed and whether a window can be shown.
    """
    ws = _lead(db, ws_id, actor)
    return {"roles": states(c, ws), "not_installed": why_not(c.settings), "window": has_screen()}


class StartIn(BaseModel):
    portal: str
    role: str
    window: bool = False      # a window on the computer where the app runs, instead of a picture here


@router.post("", status_code=201)
async def start(ws_id: str, body: StartIn, request: Request, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Opens a browser on a portal so a person can sign in for one role (needs the settings permission). Body: `portal` (portal id), `role` (role
    name) and `window` (show a window on the server computer instead of pictures here). Returns the browser view: session id, host, title, `asks`
    (what the page still asks for), `image` (a picture of the page) and `seen` (its fingerprint).
    """
    ws = _lead(db, ws_id, actor)
    portal, _ = _role(ws, body.portal, body.role)
    db.rollback()      # opening takes seconds
    try:
        _, v = await _open_ones(request).start(c.settings, ws_id, portal, body.role, actor, body.window)
    except (BrowserError, ValueError) as e:
        raise HTTPException(422, str(e)) from e
    return v


@router.post("/visitor")
def visitor(ws_id: str, body: StartIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Open the portal without a sign-in for this role, and delete a session that was saved here."""
    ws = _lead(db, ws_id, actor)
    portal, i = _role(ws, body.portal, body.role)
    old = portal.roles[i].sign_in
    _set(db, ws, portal, i, None)
    engine.audit(db, "playwright.visitor", workspace_id=ws_id, actor=actor, portal=portal.name, role=body.role)
    db.commit()
    if old and old.startswith(f"{ws.id[:8]}-"):
        _file(c, old).unlink(missing_ok=True)
    return {"roles": states(c, ws)}


def _mine(request: Request, ws_id: str, sid: str, actor: str) -> Open:
    o = _open_ones(request).get(sid, ws_id, actor)
    if o is None:
        raise HTTPException(410, "This sign-in has ended, because nothing happened for a while or the app was restarted. Open it again.")
    return o


async def _do(request: Request, o: Open, act: str, **args) -> dict:
    try:
        return await _open_ones(request).act(o, act, **args)
    except BrowserError as e:
        raise HTTPException(409, str(e)) from e
    except ValueError as e:      # it was sent to an address that may not be opened
        await _open_ones(request).close(o.id)
        raise HTTPException(410, str(e)) from e


@router.get("/{sid}")
async def look(ws_id: str, sid: str, request: Request, seen: str = "", actor: str = Depends(get_actor)):
    """Returns the present view of an open sign-in browser: host, title, `asks`, `image` and `seen`. Query: `seen` (the fingerprint already shown;
    when the page has not changed, `image` is null). Returns 410 when the sign-in has ended.
    """
    v = await _do(request, _mine(request, ws_id, sid, actor), "look")
    return {**v, "image": None} if v["seen"] == seen else v


class ActIn(BaseModel):
    do: Literal["click", "scroll", "text", "key", "fill", "back", "reload"]
    x: float = Field(default=0, ge=0, le=4000)
    y: float = Field(default=0, ge=0, le=4000)
    by: float = Field(default=0, ge=-3000, le=3000)
    text: SecretStr = Field(default=SecretStr(""), max_length=500)
    user: SecretStr = Field(default=SecretStr(""), max_length=200)
    password: SecretStr = Field(default=SecretStr(""), max_length=200)


@router.post("/{sid}/act")
async def act(ws_id: str, sid: str, body: ActIn, request: Request, actor: str = Depends(get_actor)):
    """Does one action in an open sign-in browser. Body: `do` (click, scroll, text, key, fill, back or reload), `x`/`y` (position for click and
    scroll), `by` (scroll distance), `text` (text to type or key name) and `user`/`password` (for fill; never stored). Returns the new view.
    """
    o, text = _mine(request, ws_id, sid, actor), body.text.get_secret_value()
    if body.do == "key" and text not in KEYS:
        raise HTTPException(422, "This key is not passed on.")
    args = {"click": {"x": body.x, "y": body.y}, "scroll": {"x": body.x, "y": body.y, "y2": body.by}, "text": {"text": text}, "key": {"text": text},
            "fill": {"user": body.user.get_secret_value(), "password": body.password.get_secret_value()}}.get(body.do, {})
    return await _do(request, o, body.do, **args)


class SaveIn(BaseModel):
    anyway: bool = False


@router.post("/{sid}/save")
async def save(ws_id: str, sid: str, body: SaveIn, request: Request, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Saves the signed-in browser session for the portal role, so Playwright can open the portal as that role later, then closes the browser. Body:
    `anyway` (save even when the page still seems to ask for a sign-in). Returns `roles`, the sign-in state of every role.
    """
    ws, o = _lead(db, ws_id, actor), _mine(request, ws_id, sid, actor)
    portal, i = _role(ws, o.portal.id, o.role)
    name = _own(ws, portal, i)
    db.rollback()
    v = await _do(request, o, "look")
    if v["asks"] and not body.anyway:
        raise HTTPException(409, {"password": "The page still asks for the password. Finish the sign-in first.", "page": "This is still the sign-in page. Finish the sign-in first.",
                                  "link": "The page still shows a button to log in, so you are probably not signed in yet."}[v["asks"]])
    try:
        await _open_ones(request).save(o, _file(c, name))
    except BrowserError as e:
        raise HTTPException(409, str(e)) from e
    ws = get_project(db, ws_id)
    portal, i = _role(ws, o.portal.id, o.role)
    _set(db, ws, portal, i, name)
    engine.audit(db, "playwright.signed_in", workspace_id=ws_id, actor=actor, portal=portal.name, role=o.role)
    db.commit()
    await _open_ones(request).close(sid)
    return {"roles": states(c, ws)}


@router.delete("/{sid}")
async def close(ws_id: str, sid: str, request: Request, actor: str = Depends(get_actor)):
    """Closes an open sign-in browser without saving. Returns `closed: true`."""
    if o := _open_ones(request).get(sid, ws_id, actor):
        await _open_ones(request).close(o.id)
    return {"closed": True}
