"""Routes of Requirement Intelligence: /api/projects/{ws_id}/requirements/…"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_actor, get_container, get_db
from app.container import Container
from app.delivery import governance
from app.delivery.api_more import _gate
from app.models import PipelineRun, Workspace
from app.pipeline import engine
from app.requirements import backlog, meetings
from app.roles import require

router = APIRouter(prefix="/api/projects/{ws_id}/requirements", tags=["requirement intelligence"])


def _ws(db: Session, ws_id: str) -> Workspace:
    ws = db.get(Workspace, ws_id)
    if ws is None:
        raise HTTPException(404, "Project not found.")
    return ws


@router.get("/summary")
def requirements_summary(ws_id: str, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """Requirement Intelligence of a project. Read only; anyone who may see the project.

    Returns {runs, coverage}. `runs`: the latest requirements runs (at most 10), newest first, each {id, name, label, kind, status, created_at,
    current_stage {stage_no, title, status} or null when every step is finished, gate_b_approved, gate_b_baseline_id, documents [{id, code,
    title, status, approved, version, feature_id, run_id}], requirements {total, accepted, rejected, by_type}}. `coverage`: for the latest
    requirements run approved at Gate B, {run_id, requirements, with_story, without_story [{req_id, statement, type, feature}],
    stories_without_requirement [{id, key, title, status}] (open stories of Delivery traced to no requirement, at most 50), formula}."""
    _ws(db, ws_id)
    require(db, ws_id, actor, "see", "see the requirements")
    return backlog.summary(db, ws_id)


@router.post("/{run_id}/backlog-proposal", status_code=201)
def backlog_proposal(ws_id: str, run_id: str, body: backlog.BacklogIn | None = None, db: Session = Depends(get_db),
                     c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Proposes the Delivery backlog from the approved requirements of a requirements run (action requirements.to_backlog in the Decision
    register). Body: feature_ids (default all), include_types (of business, functional, non_functional, constraint; default functional),
    note. Needs "Plan and update work items" (delivery_work) and Delivery switched on. 409 when Gate B of the run is not approved, or nothing
    is new. Nothing is created before a person with "Approve delivery decisions" approves it, not the proposer. Returns {decision, preview:
    {epics [{feature_id, title, feature_jira_key, existing_id, existing_key}], stories [{req_id, feature_id, title, description,
    acceptance_criteria, requirement_type, citations}], skipped [{req_id, reason, item_key}]}}."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "propose the backlog from requirements", "delivery")
    run = db.get(PipelineRun, run_id)
    if run is None or run.workspace_id != ws.id:
        raise HTTPException(404, "Run not found.")
    if (run.kind or engine.DOCUMENTATION) != engine.REQUIREMENTS:
        raise HTTPException(409, "This is a documentation run. The backlog is proposed from a requirements run.")
    d, preview = backlog.propose(db, ws, run, actor, body or backlog.BacklogIn())
    db.commit()
    return {"decision": governance.view(d), "preview": preview}


# ============================================================================ meetings

@router.get("/meetings")
def requirement_meetings(ws_id: str, limit: int = 200, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """Meetings of the project (recorded in Delivery → Meetings), newest first, each with the requirement lines and open questions the rules
    found in its notes. Read only; anyone who may see the project. Returns {meetings: [{id, title, kind, held_on, attendees, source,
    requirements, questions, requirement_lines: [{line, text, statement, speaker, priority, type, kind, acceptance_criteria: [{line, text}]}],
    question_lines: [{line, text, speaker}]}], counts: {meetings, requirements, questions}}."""
    _ws(db, ws_id)
    require(db, ws_id, actor, "see", "see the requirements")
    out = meetings.project_meetings(db, ws_id, limit)
    db.commit()         # meetings saved before the rules found requirements keep what was found now
    return out


runs = APIRouter(prefix="/api/workspaces/{ws_id}/runs/{run_id}", tags=["requirement intelligence"])


def _run_of(db: Session, ws_id: str, run_id: str) -> PipelineRun:
    _ws(db, ws_id)
    run = db.get(PipelineRun, run_id)
    if run is None or run.workspace_id != ws_id:
        raise HTTPException(404, "Run not found.")
    return run


class MeetingSourcesIn(BaseModel):
    meeting_ids: list[str] = Field(default_factory=list, max_length=500)
    feature_id: str | None = Field(default=None, max_length=36)       # None: every feature of the run


@runs.get("/meeting-sources")
def get_meeting_sources(ws_id: str, run_id: str, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """Meetings of the project as sources of this run: {features: [{id, label}], meetings: [{id, title, kind, held_on, attendees, source,
    requirements, questions, feature_ids, all_features, chosen}], editable}. editable: step 6 (Source discovery) waits for review."""
    run = _run_of(db, ws_id, run_id)
    require(db, ws_id, actor, "see", "see the sources")
    out = meetings.run_sources(db, ws_id, run.id)
    db.commit()
    return {**out, "editable": engine.get_stage(db, run.id, 6).status == "awaiting_review"}


@runs.put("/meeting-sources")
def put_meeting_sources(ws_id: str, run_id: str, body: MeetingSourcesIn, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """Chooses the meetings that are sources of one feature (feature_id) or of every feature of the run (no feature_id). Body: {meeting_ids,
    feature_id?}; meeting sources not in meeting_ids are removed there (an empty list removes them all). Only while step 6 waits for review;
    needs the work permission, as every change of sources. Returns {added, removed, features} and the state as GET gives it."""
    run = _run_of(db, ws_id, run_id)
    require(db, run.id, actor, "work", "change sources")
    try:
        engine.require_status(db, run.id, 6, "awaiting_review")
    except engine.EngineError as e:
        raise HTTPException(409, str(e)) from e
    changed = meetings.choose(db, ws_id, run.id, body.meeting_ids, body.feature_id, actor)
    engine.audit(db, "sources.meetings", workspace_id=ws_id, run_id=run.id, actor=actor, meetings=body.meeting_ids, feature_id=body.feature_id,
                 added=changed["added"], removed=changed["removed"])
    db.commit()
    return {**changed, **meetings.run_sources(db, ws_id, run.id), "editable": True}
