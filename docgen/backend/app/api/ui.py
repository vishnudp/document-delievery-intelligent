"""Playwright MCP: what each feature uses it for, opening the portal, and the document User Manual/Gap Analysis with Playwright. Beside the steps: no step runs
because of anything here, and no step waits for it."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_actor, get_container, get_db
from app.api.documents import _known
from app.api.site import on_site
from app.api.ui_sign_in import states
from app.container import Container
from app.domain import catalog, project, ui_check
from app.domain.features import in_scope, label
from app.domain.portals import FeatureConfig
from app.models import Analysis, DocumentVersion, Feature, MasterFeature, PipelineRun, UiExploration, Workspace
from app.pipeline import engine, gap_check, ui_manual, ui_run
from app.pipeline.handlers.stage13_generate import latest
from app.pipeline.ui_sign_in import has_screen
from app.roles import require
from app.tools.playwright_mcp import why_not

router = APIRouter(prefix="/api/runs/{run_id}/playwright", tags=["Playwright"])


def _of(db: Session, run_id: str, fid: str | None = None) -> tuple[Workspace, Feature | None]:
    run = db.get(PipelineRun, run_id)
    if run is None:
        raise HTTPException(404, "Run not found.")
    f = db.get(Feature, fid) if fid else None
    if fid and (f is None or f.run_id != run_id):
        raise HTTPException(404, "Feature not found in this run.")
    return db.get(Workspace, run.workspace_id), f


def _live(row: UiExploration | None) -> dict:
    return {"status": row.status if row else "none", "error": row.error if row else None, "progress": (row.progress if row else None) or {}, "read_at": row.read_at if row else None,
            "screens": len(ui_check.opened(row.pages)) if row else 0, "pages": len(row.pages) if row else 0}


def _feature(db: Session, c: Container, ws: Workspace, f: Feature, shown: set[str]) -> dict:
    cfg, portals = ui_run.config_for(db, f), ui_run.portals_of(ws)
    row, v, old = ui_run.row_of(db, f.run_id, f.id), latest(db, f.run_id, f.id, ui_manual.CODE), ui_manual.text_of(db, f)
    return {"feature_id": f.id, "master_id": f.master_id, "label": label(f), "name": f.name, "config": cfg.model_dump(), "blocked": ui_run.blocked(c.settings, cfg, portals), **_live(row),
            "manual": v and {"id": v.id, "title": v.title, "version": v.version, "status": v.status, "created_at": v.created_at, "on_site": v.id in shown,
                             "older": bool(row and row.read_at and v.content.get("screens_at") and row.read_at.isoformat() != v.content["screens_at"])},
            "user_manual": old and {"id": old.id, "run_id": old.run_id, "title": old.title, "version": old.version, "status": old.status, "created_at": old.created_at}}


@router.get("")
def overview(run_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Returns the Playwright overview of the run: whether Playwright is installed, the saved portal sign-ins, whether a window can be shown, the
    project's `portals` with their roles, and for every feature its portal settings, what blocks opening the portal, the state of the last
    exploration and its user manual if one was written from the screens.
    """
    ws, _ = _of(db, run_id)
    shown = on_site(db, ws.id)
    return {"not_installed": why_not(c.settings), "sign_ins": states(c, ws), "window": has_screen(), "portals": [{"id": p.id, "name": p.name, "url": p.url, "roles": [r.name for r in p.roles]} for p in ui_run.portals_of(ws)],
            "features": [_feature(db, c, ws, f, shown) for f in in_scope(db, run_id)]}


@router.get("/progress")
def progress(run_id: str, db: Session = Depends(get_db)):
    """Returns the live state of portal exploration for every feature of the run: per feature id, `status` (none, running, finished, stopped,
    failed), `error`, `progress`, `read_at` and the number of `screens` and `pages` seen. Poll this while an exploration runs.
    """
    _of(db, run_id)
    return {"features": {r.feature_id: _live(r) for r in db.scalars(select(UiExploration).where(UiExploration.run_id == run_id))}}


@router.get("/{fid}")
def results(run_id: str, fid: str, db: Session = Depends(get_db)):
    """The screens that were opened, and the check of them."""
    _, f = _of(db, run_id, fid)
    row = ui_run.row_of(db, run_id, fid)
    pages = row.pages if row else []
    a = db.scalar(select(Analysis).where(Analysis.run_id == run_id, Analysis.feature_id == fid))
    cfg = (row.config if row else None) or {}
    keep = ("path", "portal", "role", "ok", "svg", "problems", "headings", "buttons", "fields", "step")
    return {"pages": [{"title": ui_check.title_of(p), **{k: p.get(k) for k in keep}} for p in pages],
            "check": ui_check.check_report(pages, a.endpoints if a else [], bool(cfg.get("networkCapture"))) if cfg.get("uiValidation") or cfg.get("networkCapture") else None}


@router.put("/{fid}/config")
def configure(run_id: str, fid: str, body: FeatureConfig, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Kept with the feature, so every later run uses it too."""
    ws, f = _of(db, run_id, fid)
    require(db, run_id, actor, "work", "change what Playwright is used for")
    m = db.get(MasterFeature, f.master_id) if f.master_id else None
    if m is None:
        raise HTTPException(409, "This feature is not in the project's feature list. Finish step 3 first.")
    m.playwright = body.model_dump()
    engine.audit(db, "playwright.configured", workspace_id=ws.id, run_id=run_id, actor=actor, feature=m.name, config=m.playwright)
    db.commit()
    return _feature(db, c, ws, f, on_site(db, ws.id))


class ExploreIn(BaseModel):
    manual: bool = False      # make the document from what was seen


@router.post("/{fid}/explore", status_code=202)
async def explore(run_id: str, fid: str, body: ExploreIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Opens the running portal with Playwright for one feature in the background and records the screens it sees (needs the work permission). Body:
    `manual` (true also writes a user manual document from what was seen). Returns `started: true`; follow it with the progress endpoint.
    """
    ws, f = _of(db, run_id, fid)
    require(db, run_id, actor, "work", "open the portal")
    if why := ui_run.blocked(c.settings, ui_run.config_for(db, f), ui_run.portals_of(ws), "userManual" if body.manual else None):
        raise HTTPException(422, why)
    row = ui_run.row_of(db, run_id, fid)
    if c.jobs.is_running(ui_run.job_key(run_id, fid)) or c.jobs.is_running(gap_check.job_key(run_id, fid)) and row and row.status == "running":
        raise HTTPException(409, "The portal is being opened for this feature already.")
    row = row or UiExploration(run_id=run_id, feature_id=fid, pages=[], config={})
    row.status, row.error, row.progress, row.started_by = "running", None, {}, actor
    db.add(row)
    engine.audit(db, "playwright.explored", workspace_id=ws.id, run_id=run_id, actor=actor, feature_id=fid, manual=body.manual)
    db.commit()
    then = (lambda s: _create(s, c, ws.id, run_id, fid, actor)) if body.manual else None
    c.jobs.submit(ui_run.job_key(run_id, fid), lambda: ui_run.explore(c, run_id, fid, then))
    return {"started": True}


@router.post("/{fid}/stop")
async def stop(run_id: str, fid: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Stops the portal exploration of one feature. What was seen so far is kept. Returns the feature's live state."""
    _of(db, run_id, fid)
    require(db, run_id, actor, "work", "stop this")
    await c.jobs.cancel(ui_run.job_key(run_id, fid))
    db.rollback()
    row = ui_run.row_of(db, run_id, fid)
    if row and row.status == "running" and not c.jobs.is_running(gap_check.job_key(run_id, fid)):
        row.status = "stopped"
        db.commit()
    return _live(row)


def _create(db: Session, c: Container, ws_id: str, run_id: str, fid: str, actor: str) -> DocumentVersion:
    ws = db.get(Workspace, ws_id)
    v = ui_manual.create(db, run_id, fid, actor, project.container_for(c, ws).settings.docs_features_path, _known(db, run_id, fid))
    engine.audit(db, "document.added", workspace_id=ws_id, run_id=run_id, actor=actor, version_id=v.id, code=catalog.MANUAL_UI)
    return v


@router.post("/{fid}/manual", status_code=201)
def create_manual(run_id: str, fid: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """A new version from the screens that were read last, without opening the portal again."""
    ws, f = _of(db, run_id, fid)
    require(db, run_id, actor, "work", "create documents")
    if not ui_run.config_for(db, f).userManual:
        raise HTTPException(422, "Playwright is not used for the User Manual of this feature.")
    try:
        _create(db, c, ws.id, run_id, fid, actor)
    except ValueError as e:
        raise HTTPException(409, f"{e} Open the portal first.") from e
    db.commit()
    return _feature(db, c, ws, f, on_site(db, ws.id))


