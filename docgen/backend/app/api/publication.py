"""Steps 16-19: publication preview files, bundle download, PR status, completion report, change monitoring."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_actor, get_container, get_db
from app.container import Container
from app.domain.features import label
from app.domain.project import for_run
from app.domain.storage import run_dir, safe_child
from app.imports.parser import canon_name
from app.models import Feature, ImportBatch, PipelineRun, Publication, SourceChangeEvent, StageRun
from app.pipeline import engine
from app.pipeline.executor import execute_stage
from app.pipeline.handlers.stage18_complete import CONFLICT, refresh_pr
from app.roles import require

router = APIRouter(prefix="/api", tags=["steps 16-19"])


def _run(db: Session, run_id: str) -> PipelineRun:
    r = db.get(PipelineRun, run_id)
    if r is None:
        raise HTTPException(404, "Run not found.")
    return r


def _pub(p: Publication) -> dict:
    return {k: getattr(p, k) for k in ("id", "status", "repo", "base_branch", "base_sha", "branch", "files",
                                       "commit_sha", "pr_number", "pr_url", "pr_state", "rollback", "error", "mock",
                                       "created_at")} | {"links": {k: v for k, v in p.link_report.items() if k != "base_tree"}}


@router.get("/runs/{run_id}/publication")
def publication(run_id: str, db: Session = Depends(get_db)):
    """Returns the current publication of the run from Publication preview (step 16) and Gate E: publish via PR (step 17): status, docs repository,
    base and new branch, files, commit, pull request number, URL and state, rollback, error and the link check report. Returns null when nothing
    was prepared.
    """
    _run(db, run_id)
    p = db.scalar(select(Publication).where(Publication.run_id == run_id, Publication.status != "superseded")
                  .order_by(Publication.created_at.desc()))
    return _pub(p) if p else None


@router.get("/runs/{run_id}/publication/file")
def publication_file(run_id: str, path: str):
    """Returns one file from the run's publication bundle as text (Markdown, or SVG for diagrams). Query: `path`, the file path inside the bundle.
    """
    try:
        p = safe_child(run_dir(run_id, "bundle"), path)
    except ValueError:
        raise HTTPException(400, "Invalid path.")
    if not p.exists():
        raise HTTPException(404, "File not in the bundle.")
    return PlainTextResponse(p.read_text(encoding="utf-8"),
                             media_type="image/svg+xml" if p.suffix == ".svg" else "text/markdown")


@router.get("/runs/{run_id}/publication/bundle.zip")
def bundle(run_id: str):
    """Downloads the publication bundle of the run as a ZIP file, as it was prepared in Publication preview (step 16)."""
    p = run_dir(run_id) / "preview.zip"
    if not p.exists():
        raise HTTPException(404, "No bundle yet. Run step 16.")
    return FileResponse(p, media_type="application/zip", filename=f"docs-preview-{run_id[:8]}.zip")


@router.post("/runs/{run_id}/publication/refresh")
async def refresh(run_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Asks GitHub for the present state of the run's pull request and stores it. Returns `pr_state` (for example open, merged or closed), `pr_url`
    and `conflict` (a message when the pull request has merge conflicts).
    """
    _run(db, run_id)
    p = await refresh_pr(c, run_id)
    return {"pr_state": p.pr_state if p else None, "pr_url": p.pr_url if p else None, "conflict": CONFLICT if p and p.link_report.get("pr_conflict") else None}


@router.get("/runs/{run_id}/report.md")
def report(run_id: str):
    """Downloads the completion report of the run (Markdown), written in Complete and maintain (step 18)."""
    p = run_dir(run_id) / "completion-report.md"
    if not p.exists():
        raise HTTPException(404, "No report yet. Run step 18.")
    return FileResponse(p, media_type="text/markdown", filename=f"completion-report-{run_id[:8]}.md")


# ------------------------------------------------------------------ step 19

def _ev(e: SourceChangeEvent) -> dict:
    return {k: getattr(e, k) for k in ("id", "feature_id", "check_id", "source_kind", "ref", "title", "old_fingerprint",
                                       "new_fingerprint", "verdict", "detail", "evidence", "affected_docs", "status",
                                       "update_run_id", "detected_at")}


@router.get("/runs/{run_id}/changes")
def changes(run_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Lists the source changes detected for the run by Monitor source changes (step 19), newest first: source kind, reference, title, verdict,
    detail, evidence, affected documents, status and any update run. Also returns `schedule_minutes`, how often sources are checked.
    """
    _run(db, run_id)
    rows = db.scalars(select(SourceChangeEvent).where(SourceChangeEvent.run_id == run_id)
                      .order_by(SourceChangeEvent.detected_at.desc())).all()
    feats = {f: label(db.get(Feature, f)) for f in {e.feature_id for e in rows}}
    return {"events": [{**_ev(e), "feature": feats[e.feature_id]} for e in rows],
            "schedule_minutes": for_run(c, db, run_id).settings.monitor_interval_minutes, "mock": c.settings.use_mock_integrations}


class DismissIn(BaseModel):
    ids: list[str] = Field(min_length=1)
    reason: str = Field(min_length=5, max_length=2000)


@router.post("/runs/{run_id}/changes/dismiss")
def dismiss(run_id: str, body: DismissIn, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """Dismisses detected source changes so they no longer ask for an update (needs the publish permission). Body: `ids` (change event ids) and
    `reason`. Returns `dismissed`, the count.
    """
    require(db, run_id, actor, "publish", "dismiss source changes")
    rows = db.scalars(select(SourceChangeEvent).where(SourceChangeEvent.run_id == run_id,
                                                      SourceChangeEvent.id.in_(body.ids))).all()
    for e in rows:
        e.status = "dismissed"
        e.evidence = {**e.evidence, "dismissed": {"by": actor, "reason": body.reason}}
    engine.audit(db, "changes.dismissed", run_id=run_id, actor=actor, count=len(rows), reason=body.reason)
    db.commit()
    return {"dismissed": len(rows)}


class UpdateRunIn(BaseModel):
    event_ids: list[str] = Field(min_length=1)


@router.post("/runs/{run_id}/update-run", status_code=201)
async def update_run(run_id: str, body: UpdateRunIn, db: Session = Depends(get_db), c: Container = Depends(get_container),
               actor: str = Depends(get_actor)):
    """Start a new run for the features these changes affect: step 1 is carried over, step 2 imports the
    features with Update preset and the affected documents recommended, with the change as the reason."""
    _run(db, run_id)
    require(db, run_id, actor, "publish", "start an update run")
    evs = db.scalars(select(SourceChangeEvent).where(SourceChangeEvent.run_id == run_id,
                                                     SourceChangeEvent.id.in_(body.event_ids),
                                                     SourceChangeEvent.status == "open")).all()
    if not evs:
        raise HTTPException(422, "Choose open changes to update.")
    return start_update_run(db, c, run_id, list(evs), actor)


def start_update_run(db: Session, c: Container, run_id: str, evs: list[SourceChangeEvent], actor: str, name: str | None = None) -> dict:
    """A new run for the features these changes affect: step 1 is carried over, step 2 imports the features with Update preset and
    the affected documents recommended, with the change as the reason. Also used by approved documentation update proposals
    (app/docops/proposals.py). Commits."""
    old = _run(db, run_id)
    preset, lines = {}, []
    for e in evs:
        f = db.get(Feature, e.feature_id)
        key = f.jira_key or canon_name(f.name or "")
        p = preset.setdefault(key, {"action": "update", "reasons": {}})
        for d in e.affected_docs:
            p["reasons"].setdefault(d["code"], f"Source change: {e.title}. {e.detail[:200]}")
        line = f"{f.jira_key} {f.name}" if f.jira_key else f.name
        if line not in lines:
            lines.append(line)
    s1 = db.scalar(select(StageRun).where(StageRun.run_id == run_id, StageRun.stage_no == 1))
    new = engine.create_run(db, old.workspace_id, old.kind or engine.DOCUMENTATION)
    db.flush()
    n1 = engine.get_stage(db, new.id, 1)
    n1.status, n1.output, n1.warnings, n1.attempt = "completed", s1.output, s1.warnings, 1
    n1.started_at, n1.completed_at = s1.started_at, s1.completed_at
    engine.get_stage(db, new.id, 2).status = "ready"
    text = "\n".join(lines)
    import hashlib
    batch = ImportBatch(workspace_id=old.workspace_id, run_id=new.id, name=name or f"Update after source changes ({len(lines)})",
                        raw_text=text, browse_items=[], options={"split_commas": False, "preset": preset,
                                                                 "from_run": run_id},
                        text_sha256=hashlib.sha256(text.encode()).hexdigest(), status="processing", created_by=actor)
    db.add(batch)
    db.flush()
    engine.mark_running(db, new.id, 2, None, {"batch_id": batch.id})
    for e in evs:
        e.status, e.update_run_id = "queued", new.id
    engine.audit(db, "run.update_started", workspace_id=old.workspace_id, run_id=new.id, actor=actor, from_run=run_id,
                 events=[e.id for e in evs])
    db.commit()
    ws = old.workspace_id
    c.jobs.submit(f"{new.id}:2", lambda: execute_stage(c, new.id, 2, ws, None))
    return {"run_id": new.id, "features": lines}


# ------------------------------------------------------------------ mock-only helpers

def _mock_only(c: Container):
    if not c.settings.use_mock_integrations:
        raise HTTPException(404, "Only available with mock integrations.")


@router.post("/dev/mock/simulate-change")
def simulate(c: Container = Depends(get_container)):
    """Development only, with mock integrations: makes a change in the mock code so Monitor source changes (step 19) has something to find. Returns
    what was changed.
    """
    _mock_only(c)
    from app.tools import mock_code
    return mock_code.simulate_change()


@router.post("/dev/mock/merge-pr/{number}")
def merge(number: int, c: Container = Depends(get_container)):
    """Development only, with mock integrations: marks a mock pull request as merged. `number` is the pull request number. Returns {number, state}.
    """
    _mock_only(c)
    from app.tools import mock_code
    if number not in mock_code.STATE["prs"]:
        raise HTTPException(404, "No such mock pull request.")
    mock_code.STATE["prs"][number]["state"] = "merged"
    return {"number": number, "state": "merged"}
