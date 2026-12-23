"""The public documentation site of a project: what is on it, and bringing it up to date."""
from __future__ import annotations

import io
import re
import zipfile

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_actor, get_container, get_db
from app.api.projects import get_project
from app.api.site import build_site
from app.container import Container
from app.domain import catalog, public_site
from app.models import Workspace
from app.pipeline import engine
from app.roles import require

router = APIRouter(prefix="/api/projects/{ws_id}/public-site", tags=["public site"])


def _address(db: Session, ws: Workspace) -> str:
    """What was chosen, or one made from the name."""
    if chosen := (ws.public_site or {}).get("address"):
        return chosen
    return public_site.free(public_site.slug(ws.name), _taken(db, ws))


def _taken(db: Session, ws: Workspace) -> set[str]:
    """By other projects of the same organisation. With one organisation there are no others; with several, its own address comes first."""
    return {(x or {}).get("address") for x in db.scalars(select(Workspace.public_site).where(Workspace.id != ws.id, Workspace.tenant_id == ws.tenant_id))}


def _state(db: Session, c: Container, ws: Workspace) -> dict:
    own = {"on": False, "documents": public_site.DEFAULT, **(ws.public_site or {})}
    cat, whole = catalog.for_workspace(db, ws.id), build_site(db, ws.id, approved=True)
    b = public_site.build(db, whole, own["documents"], c.settings)
    n: dict[str, int] = {}
    for f in whole["features"]:
        for d in f["documents"]:
            n[d["key"]] = n.get(d["key"], 0) + 1
    live = public_site.published(c.settings, ws.id)
    base, above = (c.settings.public_site_url or "/public").rstrip("/"), public_site.above(db, ws)
    return {"on": own["on"], "address": _address(db, ws), "base": f"{base}/{above}", "url": live and f"{base}/{live['address']}/", "documents": own["documents"],
            "types": [{"key": k, "title": cat.title(code), "approved": n.get(k, 0)} for code in cat.shown if (k := cat.doc_key(code)) not in public_site.NEVER],
            "pages": [{"feature": f["name"], "title": d["title"], "version": d["version"]} for f in b.site["features"] for d in f["documents"]],
            "published_at": live and live["at"], "changed": bool(live) and live["fingerprint"] != b.fingerprint,
            "ready": public_site.frontend(c.settings) is not None, "folder": str(public_site.folder(c.settings) / "current" / (live["address"] if live else above + _address(db, ws)))}


@router.get("")
def get_state(ws_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Returns the public docs site settings of a project: `on`, its `address` and full `url` when published, the chosen document types, the
    document `types` with how many approved documents each has, the `pages` that would be published, `published_at` and `changed` (the approved
    documents differ from what is published).
    """
    return _state(db, c, get_project(db, ws_id))


class PublicIn(BaseModel):
    on: bool
    documents: list[str] = Field(max_length=100)
    address: str | None = Field(default=None, max_length=60)      # None: as it is


@router.put("")
def publish(ws_id: str, body: PublicIn, background: BackgroundTasks, db: Session = Depends(get_db), c: Container = Depends(get_container),
            actor: str = Depends(get_actor)):
    """Save the choice and write the public site: the approved documents of the chosen types, or nothing of this project."""
    ws = get_project(db, ws_id)
    require(db, ws_id, actor, "site", "change the public site")
    cat = catalog.for_workspace(db, ws_id)
    keys = [k for code in cat.shown if (k := cat.doc_key(code)) in body.documents and k not in public_site.NEVER]
    if body.on and not keys:
        raise HTTPException(422, "Choose at least one document type.")
    address = _address(db, ws) if body.address is None else body.address.strip().lower()
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", address):
        raise HTTPException(422, "Use small letters, digits and single hyphens for the address, for example my-project.")
    if address in _taken(db, ws):
        raise HTTPException(409, f"Another project already uses the address '{address}'.")
    ws.public_site = {"on": body.on, "documents": keys, "address": address}
    b = public_site.build(db, build_site(db, ws_id, approved=True), keys, c.settings) if body.on else None
    try:
        db.flush()
        public_site.write(c.settings, ws_id, b, public_site.paths(db))
    except public_site.NotBuilt as e:
        raise HTTPException(409, str(e)) from e
    engine.audit(db, "public_site.updated", workspace_id=ws_id, actor=actor, on=body.on, address=address, documents=keys, pages=b.pages if b else 0)
    db.commit()
    if body.on:      # the assistant embeds the passages now (disk store), so the first question does not wait
        from app.assistant import knowledge
        background.add_task(knowledge.warm, c, ws_id)
    return _state(db, c, ws)


@router.get("/site.zip")
def download(ws_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """The public site of this project as files, for any web server."""
    require(db, ws_id, actor, "site", "download the public site")
    live = public_site.published(c.settings, ws_id)
    if live is None:
        raise HTTPException(404, "This project is not on the public site.")
    root = public_site.folder(c.settings) / "current" / live["address"]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(root.resolve().rglob("*")):
            if p.is_file():
                z.write(p, p.relative_to(root.resolve()).as_posix())
    return Response(buf.getvalue(), media_type="application/zip", headers={"Content-Disposition": 'attachment; filename="' + live["address"].replace("/", "-") + '-docs-site.zip"'})
