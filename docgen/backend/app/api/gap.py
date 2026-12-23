"""GAP analysis: an optional check of one feature at a time, offered as soon as the requirements are approved (step 10). A person chooses the
repositories and branches; the results also go into the feature's SDD."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_actor, get_container, get_db
from app.api.sources import _head
from app.container import Container
from app.domain import docbuild, gap, tickets, ui_check
from app.domain.branches import feature_terms
from app.domain.docsite import slug
from app.domain.issues import jira_keys
from app.models import Feature, FeatureRepo, GapCheck, PipelineRun, Repository, Workspace
from app.pipeline import engine
from app.pipeline.gap_check import State, baselines, check, context, job_key, row_of, seconds_per_call
from app.pipeline import ui_run
from app.pipeline.gap_sdd import BY, SDD, update_sdd
from app.pipeline.handlers.stage06_sources import RepoCache, match_repositories
from app.pipeline.handlers.stage13_generate import latest
from app.pipeline.stages import STAGE_BY_NO
from app.roles import require

router = APIRouter(prefix="/api/runs/{run_id}/gap", tags=["GAP analysis"])
AFTER = 10      # its approved requirements are what the code is compared with


def _run(db: Session, run_id: str) -> PipelineRun:
    r = db.get(PipelineRun, run_id)
    if r is None:
        raise HTTPException(404, "Run not found.")
    return r


def _available(db: Session, run_id: str) -> bool:
    return engine.get_stage(db, run_id, AFTER).status in ("completed", "stale") and all(baselines(db, run_id))


def _state(db: Session, run_id: str, fid: str) -> State:
    _run(db, run_id)
    src, req = baselines(db, run_id)
    fs = next((f for f in src.snapshot["features"] if f["feature_id"] == fid), None) if src and req else None
    if fs is None:
        raise HTTPException(404, "This feature has no approved requirements in this run.")
    return State(db, run_id, fs, src, req)


def _live(row: GapCheck | None) -> dict:
    return {"status": row.status if row else "none", "progress": row.progress if row else None, "error": row.error if row else None}


def _choice(db: Session, st: State) -> list[dict]:
    """The repositories to start with: those of the last check, else those of step 6."""
    if st.chosen:
        return [{"id": r["id"], "branch": r["branch"]} for r in st.chosen]
    return [{"id": fr.repo_id, "branch": fr.selected_branch or ""} for fr in db.scalars(
        select(FeatureRepo).where(FeatureRepo.feature_id == st.feature["feature_id"], FeatureRepo.included.is_(True)))]


def _sdd(db: Session, run_id: str, fid: str) -> dict | None:
    v = latest(db, run_id, fid, SDD)
    return {"id": v.id, "title": v.title, "version": v.version, "status": v.status, "created_at": v.created_at,
            "implementation": docbuild.has_implementation(v.content), "by_gap": v.created_by == BY} if v else None


def _summary(db: Session, st: State) -> dict:
    todo = gap.waiting(st.items)
    run_id = st.run_id
    return {"feature_id": st.feature["feature_id"], "label": st.feature["label"], "requirements": len(st.reqs),
            "files": len({i.meta.get("doc") for i in st.code.items.values() if i.pool == "CODE"}), "has_code": bool(st.code.items),
            "counts": gap.counts(st.items), "actions": tickets.actions(st.items), "waiting": len(todo), "checked_by_model": sum(1 for i in st.items if i["method"] == "model"),
            "calls_all": len(st.batches(todo)), "calls_first": len(st.batches(todo[:FIRST])),
            "code_from": st.code_from, "repositories": _choice(db, st), "words": ((st.row.code if st.row else None) or {}).get("words") or [],
            "sdd": _sdd(db, run_id, st.feature["feature_id"]), "playwright": _screens(st), **_live(st.row)}


def _screens(st: State) -> dict | None:
    """Did the last analysis open the portal, and what came of it? None: there was no analysis yet."""
    ui = st.row.ui if st.row else None
    if not ui:
        return None
    now = [g for g in st.items if (r := (ui.get("results") or {}).get(g["requirement"].removeprefix("REQ:"))) and r["text"] == g["text"]]
    return {"used": ui["used"], "at": ui.get("at"), "screens": ui.get("screens", 0), "error": ui.get("error"), "looked_up": len(now),
            "seen": sum(1 for g in now if ui["results"][g["requirement"].removeprefix("REQ:")]["seen"]), "note": ui_check.gap_note(ui)}


def _with_screens(st: State) -> list[dict]:
    found = ((st.row.ui if st.row else None) or {}).get("results") or {}
    return [{**g, "screen": r if (r := found.get(g["requirement"].removeprefix("REQ:"))) and r["text"] == g["text"] else None} for g in st.items]


FIRST = 50      # offered as the first portion


@router.get("")
def overview(run_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Lists every feature that can get a GAP analysis (comparing approved requirements with the code), once Gate B: requirement baseline (step 10)
    is approved. Each feature has its requirement count, result `counts`, how many wait to be checked, the chosen repositories, its latest
    software design document, Playwright state and run status. Also returns `available`, `first` and `seconds_per_call`.
    """
    run = _run(db, run_id)
    src, req = baselines(db, run_id)
    feats = [_summary(db, State(db, run_id, fs, src, req)) for fs in src.snapshot["features"]] if src and req else []
    why = {}
    ws, settings = db.get(Workspace, run.workspace_id), c.settings
    for f in feats:
        row = db.get(Feature, f["feature_id"])
        why[f["feature_id"]] = ui_run.blocked(settings, ui_run.config_for(db, row), ui_run.portals_of(ws), "gapAnalysis") if row else "The feature was replaced."
    feats = [{**f, "playwright_blocked": why[f["feature_id"]]} for f in feats]
    return {"available": _available(db, run_id), "first": FIRST, "features": feats, "seconds_per_call": seconds_per_call(db, run.workspace_id)}


@router.get("/progress")
def progress(run_id: str, db: Session = Depends(get_db)):
    """Returns the live state of the GAP analysis for every feature of the run: per feature id, `status` (none, running, finished, stopped, failed),
    `progress` ({total, done}) and `error`. Poll this while an analysis runs.
    """
    _run(db, run_id)
    return {"features": {r.feature_id: _live(r) for r in db.query(GapCheck).filter_by(run_id=run_id)}}


@router.get("/{fid}")
def results(run_id: str, fid: str, db: Session = Depends(get_db)):
    """Returns the GAP analysis result of one feature: `items`, one per approved requirement, with its classification (implemented, partial,
    not_found, cannot_verify), method, evidence from the code and, if the portal was opened, what was seen on screen.
    """
    return {"items": _with_screens(_state(db, run_id, fid))}


@router.get("/{fid}/branches")
async def suggested_branches(run_id: str, fid: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """For every repository of the project: the branch that fits this feature, as step 6 would choose it."""
    run = _run(db, run_id)
    st = _state(db, run_id, fid)
    if "github" not in (db.get(Workspace, run.workspace_id).enabled_integrations or []):
        return {"repositories": {}}
    repos = [{"id": r.id, "full_name": r.full_name, "branch": r.branch} for r in
             db.scalars(select(Repository).where(Repository.workspace_id == run.workspace_id, Repository.status == "ok"))]
    row = db.get(Feature, fid)
    f = {"name": row.name, "jira_key": row.jira_key, "jira_issues": row.jira_issues}
    cc = context(c, db, run_id, None).container
    rows = await match_repositories(cc, f, repos, RepoCache(cc.tools, {r["full_name"]: {r["branch"]} - {None} for r in repos}, feature_terms(f["name"], *jira_keys(f))))
    return {"repositories": {r["repo"]["id"]: {"branch": (r["selection"]["selected"] or {}).get("name"), "why": r["selection"]["rationale"],
                                               "candidates": [b["name"] for b in r["selection"]["candidates"]]} for r in rows}}


class RepoChoice(BaseModel):
    id: str
    branch: str = Field(min_length=1, max_length=200)


class CheckIn(BaseModel):
    repositories: list[RepoChoice] | None = Field(default=None, min_length=1, max_length=20)     # None: the code that was read before
    words: list[str] = Field(default_factory=list, max_length=10)           # to look for in the code, instead of the feature's name
    limit: int | None = Field(default=None, ge=0, le=5000)                  # the next N; None: all that are waiting; 0: compare words only
    requirements: list[str] | None = Field(default=None, min_length=1, max_length=200)   # or exactly these
    model: str | None = None
    playwright: bool | None = None      # True: open the running portal as well. False: without it. None: keep what the last analysis saw


@router.post("/{fid}", status_code=202)
async def start(run_id: str, fid: str, body: CheckIn, db: Session = Depends(get_db), c: Container = Depends(get_container),
                actor: str = Depends(get_actor)):
    """Starts the GAP analysis of one feature in the background (needs the work permission and an approved Gate B: requirement baseline). Body (all
    optional): `repositories` ([{id, branch}], otherwise the code read before), `words` to look for in the code, `limit` (check the next N
    requirements; 0 compares words only), `requirements` (exact ids), `model`, and `playwright` (also open the running portal). Returns `started:
    true`; follow it with the progress endpoint.
    """
    require(db, run_id, actor, "work", "run the GAP analysis")
    if not _available(db, run_id):
        raise HTTPException(409, f"The GAP analysis is offered when step {AFTER} ({STAGE_BY_NO[AFTER].title}) is finished.")
    if c.jobs.is_running(job_key(run_id, fid)):
        raise HTTPException(409, "This feature is being checked already.")
    st = _state(db, run_id, fid)
    chosen = None
    if body.repositories:
        ws_id, chosen = db.get(PipelineRun, run_id).workspace_id, []
        for x in body.repositories:
            r = db.get(Repository, x.id)
            if r is None or r.workspace_id != ws_id:
                raise HTTPException(404, "Repository not found in this project.")
            if any(y["id"] == r.id for y in chosen):
                raise HTTPException(422, f"{r.full_name} is listed twice.")
            head = await _head(c, r.full_name, x.branch.strip())
            chosen.append({"id": r.id, "repo": r.full_name, "kind": r.kind, "branch": x.branch.strip(), "sha": head["sha"], "date": head.get("date"), "mock": r.mock})
    elif not st.code.items:
        raise HTTPException(422, "No code was read for this feature yet. Choose a repository and a branch.")
    ids = [i for i in body.requirements if i in st.reqs] if body.requirements else None
    if ids == [] or (ids is None and not chosen and body.limit != 0 and not gap.waiting(st.items)):
        raise HTTPException(422, "Nothing is left to check for this feature.")
    if c.jobs.is_running(job_key(run_id, fid)):       # started by someone else while the branches were looked up
        raise HTTPException(409, "This feature is being checked already.")
    if body.playwright:
        f = db.get(Feature, fid)
        if why := ui_run.blocked(c.settings, ui_run.config_for(db, f), ui_run.portals_of(db.get(Workspace, db.get(PipelineRun, run_id).workspace_id)), "gapAnalysis"):
            raise HTTPException(422, f"{why} Choose “Without Playwright”, or set it up first.")
        if c.jobs.is_running(ui_run.job_key(run_id, fid)):
            raise HTTPException(409, "The portal is being opened for this feature. Start the GAP analysis when that is finished.")
    words = [w for w in dict.fromkeys(w.strip().lower()[:60] for w in body.words) if len(w) > 2]
    if body.words and not words:
        raise HTTPException(422, "Enter words of at least three letters to look for.")
    row = st.row or GapCheck(run_id=run_id, feature_id=fid, items={}, code={}, ui={})
    row.status, row.error, row.started_by = "running", None, actor
    row.progress = {"total": len(ids) if ids else 0, "done": 0}
    db.add(row)
    engine.audit(db, "gap.started", run_id=run_id, actor=actor, feature_id=fid, requirements=len(ids) if ids else body.limit, model=body.model, playwright=body.playwright,
                 repositories=[f"{r['repo']}@{r['branch']}" for r in chosen or []])
    db.commit()
    c.jobs.submit(job_key(run_id, fid), lambda: check(c, run_id, fid, ids=ids, limit=body.limit, repositories=chosen, words=words, model=body.model,
                                                   playwright=body.playwright, actor=actor))
    return {"started": True}


@router.post("/{fid}/stop")
async def stop(run_id: str, fid: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Stops the running GAP analysis of one feature. Results already written are kept. Returns the feature's live state (status, progress, error).
    """
    require(db, run_id, actor, "work", "stop the GAP analysis")
    await c.jobs.cancel(job_key(run_id, fid))
    db.rollback()      # read what the job has just written
    if (row := row_of(db, run_id, fid)) and row.status == "running":     # cancelled before it began
        row.status = "stopped"
        db.commit()
    return _live(row)


class OverrideIn(BaseModel):
    classification: Literal["implemented", "partial", "not_found", "cannot_verify"] | None
    note: str = Field(default="", max_length=2000)


@router.patch("/{fid}/{req_id}")
def override(run_id: str, fid: str, req_id: str, body: OverrideIn, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """A person's own result for a requirement. The result found before stays visible."""
    require(db, run_id, actor, "gap_results", "change GAP results")
    st = _state(db, run_id, fid)
    if req_id not in st.reqs:
        raise HTTPException(404, "Requirement not found.")
    if body.classification and not body.note.strip():
        raise HTTPException(422, "Explain the change; it is shown in the report.")
    row = st.row or GapCheck(run_id=run_id, feature_id=fid, items={}, progress={}, code={}, status="none", started_by=actor)
    ov = {"classification": body.classification, "note": body.note.strip(), "by": actor, "text": st.reqs[req_id]["statement"]} if body.classification else None
    row.items = {**row.items, req_id: {**(row.items.get(req_id) or {}), "override": ov}}
    db.add(row)
    engine.audit(db, "gap.override", run_id=run_id, actor=actor, feature_id=fid, requirement=req_id, classification=body.classification)
    db.flush()
    update_sdd(db, run_id, fid)
    db.commit()
    return next(i for i in _state(db, run_id, fid).items if i["requirement"] == f"REQ:{req_id}")


@router.get("/{fid}/report.md")
def report(run_id: str, fid: str, db: Session = Depends(get_db)):
    """Downloads the GAP analysis of one feature as a Markdown report: each requirement with its classification and evidence. Returns 404 when no
    code was read for the feature.
    """
    st = _state(db, run_id, fid)
    if not st.items:
        raise HTTPException(404, "No code was read for this feature, so there is no report.")
    name = st.feature["name"] or st.feature["label"]
    md = gap.report(f"{name}: GAP analysis", st.items, st.ev, baselines(db, run_id)[1].version, st.code_from_text(), st.row.ui if st.row else None)
    return Response(md, media_type="text/markdown; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{slug(name)}-gap-analysis.md"'})
