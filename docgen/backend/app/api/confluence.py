"""Documents as Confluence pages: whether a project allows it, where they go, and writing one version of one document."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_actor, get_container, get_db
from app.api.projects import get_project
from app.api.site import _versions
from app.container import Container
from app.domain import catalog, confluence_pages, menu
from app.models import ConfluencePage, DocumentVersion, MasterFeature, Workspace
from app.pipeline import engine
from app.roles import can, require

router = APIRouter(prefix="/api/projects/{ws_id}/confluence", tags=["confluence"])


def _connected(c: Container) -> dict:
    i = c.tools.integrations()["confluence"]
    return {"live": not i.mock, "address": None if i.mock else c.settings.confluence_base_url}


@router.get("")
def get_state(ws_id: str, feature_id: str | None = None, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """The setting, and every document with its versions and the page it has in Confluence."""
    ws = get_project(db, ws_id)
    require(db, ws_id, actor, "see", "see the Confluence pages")
    return _state(db, c, ws, feature_id, "confluence" in can(db, ws_id, actor))


def _state(db: Session, c: Container, ws: Workspace, feature_id: str | None, may: bool) -> dict:
    cat = catalog.for_workspace(db, ws.id)
    order = {cat.doc_key(x): i for i, x in enumerate(cat.shown)}
    own = ws.confluence or {}
    pages = {(p.master_id, p.doc_key): p for p in db.scalars(select(ConfluencePage).where(ConfluencePage.workspace_id == ws.id))}
    masters = {m.id: m for m in db.scalars(select(MasterFeature).where(MasterFeature.workspace_id == ws.id))}
    docs: dict[str, list] = {}
    for (fid, key), rows in _versions(db, ws.id).items():
        if fid not in masters or (feature_id and fid != feature_id):
            continue
        p = pages.get((fid, key))
        docs.setdefault(fid, []).append({
            "key": key, "title": cat.by_code.get(rows[0].code, {}).get("title", rows[0].title),
            "versions": [{"id": v.id, "version": v.version, "status": v.status} for v in rows],
            "page": p and p.version and {"url": p.url, "version_id": p.version_id, "version": p.version, "written_by": p.written_by, "written_at": p.written_at}})
    return {"on": bool(own.get("on")), "space": own.get("space"), "parent": own.get("parent"), "may_change": may, **_connected(c),
            "features": [{"id": m.id, "name": m.name, "documents": sorted(docs[m.id], key=lambda d: order.get(d["key"], 99))} for m in menu.ordered(masters.values()) if m.id in docs]}


@router.get("/spaces")
async def spaces(ws_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Lists the Confluence spaces the connection can see, so a space can be chosen for publishing. Needs the `confluence` permission in the
    project. Returns `spaces`, a list of {key, name}; returns 502 if Confluence does not answer.
    """
    require(db, ws_id, actor, "confluence", "choose the Confluence space")
    r = await c.tools.call("confluence.list_spaces", {})
    if not r.ok:
        raise HTTPException(502, "Confluence did not list its spaces. Type the key of the space instead.")
    return {"spaces": [{"key": s["key"], "name": s["name"]} for s in r.data.get("results", [])]}


class AllowIn(BaseModel):
    on: bool
    space: str = Field(default="", max_length=255)      # its key
    parent: str = Field(default="", max_length=1000)    # address or id of a page; empty: the top of the space


@router.put("")
async def allow(ws_id: str, body: AllowIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Allow or forbid writing. Nothing is written here; the space and the page are only looked up."""
    ws = get_project(db, ws_id)
    require(db, ws_id, actor, "confluence", "allow writing to Confluence")
    own = {**(ws.confluence or {}), "on": False}
    if body.on:
        if not body.space.strip():
            raise HTTPException(422, "Choose the Confluence space first.")
        try:
            space = await confluence_pages.find_space(c, body.space.strip())
            own = {"on": True, "space": space, "parent": await confluence_pages.find_parent(c, space, body.parent)}
        except confluence_pages.CannotWrite as e:
            raise HTTPException(422, str(e)) from e
    ws.confluence = own
    engine.audit(db, "confluence.allowed" if body.on else "confluence.forbidden", workspace_id=ws_id, actor=actor, space=(own.get("space") or {}).get("key"), parent=(own.get("parent") or {}).get("title"))
    db.commit()
    return _state(db, c, ws, None, True)


class WriteIn(BaseModel):
    version_id: str
    replace: bool = False      # also when somebody changed the page in Confluence


@router.post("/pages")
async def write_page(ws_id: str, body: WriteIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Write exactly this version to its page. 412: the page was changed in Confluence, and `replace` is needed."""
    ws = get_project(db, ws_id)
    require(db, ws_id, actor, "confluence", "write documents to Confluence")
    v = db.get(DocumentVersion, body.version_id)
    if v is None or confluence_pages.workspace_of(db, v) != ws_id:
        raise HTTPException(404, "This version no longer exists. Reload the page.")
    if not (ws.confluence or {}).get("on"):
        raise HTTPException(403, "Writing to Confluence is not allowed for this project. It can be allowed in the settings, under Confluence.")
    try:
        out = await confluence_pages.write(c, db, ws, v, actor, body.replace)
    except confluence_pages.ChangedThere as e:
        raise HTTPException(412, str(e)) from e
    except confluence_pages.CannotWrite as e:
        raise HTTPException(502, str(e)) from e
    engine.audit(db, "confluence.written", workspace_id=ws_id, run_id=v.run_id, actor=actor, version_id=v.id, title=out["title"], version=v.version, url=out["url"])
    db.commit()
    return out
