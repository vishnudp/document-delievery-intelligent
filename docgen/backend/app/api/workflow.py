"""Confirming input steps (3-6) and deciding gates (7, 10)."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_actor, get_container, get_db
from app.container import Container
from app.models import Approval, Baseline, DocumentVersion, PipelineRun, RequirementSet
from app.pipeline import engine
from app.pipeline.executor import execute_stage
from app.pipeline.proceed import CannotProceed, can_proceed, finish_without_publishing, leave_conflicts_open, proceed
from app.pipeline.stages import STAGE_BY_NO
from app.pipeline.validators import VALIDATORS
from app.domain.baselines import fingerprint, requirement_snapshot
from app.roles import GATE, STANDARD, project_id, require, titles

router = APIRouter(prefix="/api/runs/{run_id}", tags=["workflow"])


def _run(db: Session, run_id: str) -> PipelineRun:
    run = db.get(PipelineRun, run_id)
    if run is None:
        raise HTTPException(404, "Run not found.")
    return run


@router.get("/stages/{stage_no}/check")
def check(run_id: str, stage_no: int, db: Session = Depends(get_db)):
    """Problems that block confirming a waiting step, for the UI to show next to the Confirm button."""
    _run(db, run_id)
    v = VALIDATORS.get(stage_no)
    return {"problems": v(db, run_id) if v else [], "can_proceed": can_proceed(db, run_id, stage_no)}


@router.post("/stages/{stage_no}/confirm")
def confirm(run_id: str, stage_no: int, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """Confirms a step that waits for a person's input, for example Action per feature (step 4) or Source discovery (step 6), so the run can go on
    (needs the work permission). Bulk import (step 2) and the gates are not confirmed here. Returns 422 with `problems` when something still
    needs a decision; otherwise {stage_no, status: completed}.
    """
    _run(db, run_id)
    d = STAGE_BY_NO.get(stage_no)
    if d is None or d.mode != "input" or stage_no == 2:
        raise HTTPException(422, "This step is not confirmed by hand.")
    require(db, run_id, actor, "work", f"confirm step {stage_no}")
    v = VALIDATORS.get(stage_no)
    problems = v(db, run_id) if v else []
    if problems:
        raise HTTPException(422, {"message": "Some things need a decision first.", "problems": problems})
    try:
        engine.confirm(db, run_id, stage_no, actor)
    except engine.EngineError as e:
        raise HTTPException(e.status_code, str(e)) from e
    db.commit()
    return {"stage_no": stage_no, "status": "completed"}


@router.post("/stages/{stage_no}/proceed")
def continue_anyway(run_id: str, stage_no: int, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """Finish a step although something is missing. What was decided is recorded and returned."""
    _run(db, run_id)
    require(db, run_id, actor, "work", f"continue with step {stage_no}")
    try:
        done = proceed(db, run_id, stage_no, actor)
    except CannotProceed as e:
        raise HTTPException(422, str(e)) from e
    except engine.EngineError as e:
        raise HTTPException(e.status_code, str(e)) from e
    db.commit()
    return {"stage_no": stage_no, "status": "completed", "decided": done}


@router.post("/finish-without-publishing", status_code=202)
async def skip_publishing(run_id: str, db: Session = Depends(get_db), actor: str = Depends(get_actor), c: Container = Depends(get_container)):
    """Pass over the preview and the pull request, and write the completion report."""
    ws_id = _run(db, run_id).workspace_id
    require(db, run_id, actor, "work", "finish without publishing")
    try:
        finish_without_publishing(db, run_id, actor)
        db.flush()
        if started := engine.can_start(db, run_id, 18)[0]:
            engine.mark_running(db, run_id, 18, None)
    except CannotProceed as e:
        raise HTTPException(422, str(e)) from e
    db.commit()
    if started:
        c.jobs.submit(f"{run_id}:18", lambda: execute_stage(c, run_id, 18, ws_id, None))
    return {"started": started}


class DecisionIn(BaseModel):
    decision: Literal["approve", "request_changes", "reject"]
    comment: str = Field(default="", max_length=4000)
    return_to: int | None = None
    documents: list[str] = Field(default=[], max_length=2000)  # gate E: versions to approve together with the gate
    accept_problems: bool = False   # approve although conflicts are undecided (gate B) or documents have errors (gate E)


def _approve_documents(db: Session, run_id: str, ids: list[str], actor: str, errors_too: bool) -> None:
    """Approve the listed drafts. Documents with requested changes, and with errors unless `errors_too`, keep their status and block the gate."""
    for v in db.scalars(select(DocumentVersion).where(DocumentVersion.run_id == run_id, DocumentVersion.is_latest.is_(True),
                                                      DocumentVersion.status == "draft")).all():
        bad = any(i["severity"] == "error" for i in v.issues or [])
        if v.id in ids and (errors_too or not bad):
            v.status, v.review_comment, v.reviewed_by = "approved", "", actor
            engine.audit(db, "document.approve", run_id=run_id, actor=actor, version_id=v.id, code=v.code,
                         comment="", with_gate=True, known_errors=bad)
    db.flush()


def _refresh(db: Session, run_id: str, kind: str):
    from app.pipeline.handlers.stage15_gate_d import documents_snapshot
    return {"requirement": requirement_snapshot, "documents": documents_snapshot}.get(kind, lambda *_: None)(db, run_id)


def _approval_blockers(db: Session, run_id: str, kind: str, errors_too: bool = False) -> str | None:
    if kind == "requirement":
        sets = db.scalars(select(RequirementSet).where(RequirementSet.run_id == run_id)).all()
        n = sum(1 for s in sets for c in s.conflicts if not c.get("resolution"))
        return f"Decide the {n} open conflict(s) before approving." if n else None
    if kind == "documents":
        docs = db.scalars(select(DocumentVersion).where(DocumentVersion.run_id == run_id,
                                                        DocumentVersion.is_latest.is_(True))).all()
        pending = [d.title for d in docs if d.status != "approved"]
        errors = [d.title for d in docs if any(i["severity"] == "error" for i in d.issues or [])]
        if pending:
            return f"{len(pending)} document(s) are not approved yet, for example {pending[0]}."
        if errors and not errors_too:
            return f"{len(errors)} document(s) still have errors, for example {errors[0]}."
    return None


@router.post("/gates/{stage_no}/decision")
async def decide(run_id: str, stage_no: int, body: DecisionIn, db: Session = Depends(get_db),
           actor: str = Depends(get_actor), c: Container = Depends(get_container)):
    """Records a decision on an approval gate, for example Gate B: requirement baseline (step 10) or Gate E: publish via PR (step 17). Body:
    `decision` (approve, request_changes or reject), `comment` (required unless approving), `return_to` (step number to go back to), `documents`
    (document version ids to approve with the gate) and `accept_problems` (approve despite open conflicts or document errors). Needs the gate's
    permission. Approving Gate E: publish via PR opens a pull request in the docs repository on GitHub. Returns {decision, baseline_id,
    returned_to}.
    """
    _run(db, run_id)
    d = STAGE_BY_NO.get(stage_no)
    if d is None or d.mode != "gate":
        raise HTTPException(422, "This step is not an approval gate.")
    roles = require(db, run_id, actor, GATE[stage_no], f"decide {d.title}")
    try:
        st = engine.require_status(db, run_id, stage_no, "awaiting_review")
    except engine.EngineError as e:
        raise HTTPException(409, str(e)) from e
    baseline = db.get(Baseline, (st.output or {}).get("baseline_id"))
    if baseline is None or baseline.status != "draft":
        raise HTTPException(409, "The baseline for this gate is no longer current. Run the step again.")
    if body.decision != "approve" and not body.comment.strip():
        raise HTTPException(422, "Say what needs to change, so the next person knows what to fix.")

    if body.decision == "approve":
        if baseline.kind == "documents":
            _approve_documents(db, run_id, body.documents, actor, body.accept_problems)
        if baseline.kind == "requirement" and body.accept_problems:
            leave_conflicts_open(db, run_id, actor)
        blocker = _approval_blockers(db, run_id, baseline.kind, body.accept_problems)
        if blocker:
            raise HTTPException(422, blocker)
        snap = _refresh(db, run_id, baseline.kind)  # include reviewers' edits made after the draft was built
        if snap is not None:
            baseline.snapshot, baseline.fingerprint = snap, fingerprint(snap)
        for old in db.scalars(select(Baseline).where(Baseline.run_id == run_id, Baseline.kind == baseline.kind,
                                                     Baseline.status == "approved")):
            old.status = "superseded"
        baseline.status = "approved"
        target = None
    else:
        baseline.status = "rejected"
        default = d.request_changes_to if body.decision == "request_changes" else d.reject_to
        target = body.return_to or default
        if not target or not (3 <= target < stage_no):
            raise HTTPException(422, f"Choose a step between 3 and {stage_no - 1} to return to.")
    baseline.decided_by, baseline.decided_at = actor, engine.utcnow()
    db.add(Approval(run_id=run_id, stage_no=stage_no, baseline_id=baseline.id, decision=body.decision, actor=actor,
                    roles=[r if r in STANDARD else t for r, t in zip(roles, titles(db, project_id(db, run_id), roles))], comment=body.comment.strip(), return_to=target))
    engine.audit(db, f"gate.{body.decision}", run_id=run_id, actor=actor, stage_no=stage_no,
                 baseline_id=baseline.id, fingerprint=baseline.fingerprint, return_to=target, accepted_problems=body.accept_problems)
    publish = body.decision == "approve" and stage_no == 17
    try:
        if publish:
            # The approval starts the publishing job; the step completes when the pull request is open.
            engine.mark_running(db, run_id, 17, None, {"publish": True})
        elif body.decision == "approve":
            engine.confirm(db, run_id, stage_no, actor, {"approved_by": actor, "fingerprint": baseline.fingerprint})
        else:
            engine.reopen(db, run_id, target, actor)
    except engine.EngineError as e:
        raise HTTPException(e.status_code, str(e)) from e
    db.commit()
    if publish:
        ws_id = db.get(PipelineRun, run_id).workspace_id
        c.jobs.submit(f"{run_id}:17", lambda: _publish_then_warm(c, run_id, ws_id))
    return {"decision": body.decision, "baseline_id": baseline.id, "returned_to": target}


async def _publish_then_warm(c, run_id: str, ws_id: str) -> None:
    """Step 17, then the assistant embeds the passages of the project, so questions about the new documents are answered at once."""
    from app.assistant import knowledge
    await execute_stage(c, run_id, 17, ws_id, None)
    await knowledge.warm(c, ws_id)


@router.get("/approvals")
def approvals(run_id: str, db: Session = Depends(get_db)):
    """Lists every gate decision of the run, oldest first: step number, decision, who decided and with which roles, comment, the step it returned
    to, when, and the baseline id.
    """
    _run(db, run_id)
    rows = db.scalars(select(Approval).where(Approval.run_id == run_id).order_by(Approval.at)).all()
    return [{"stage_no": a.stage_no, "decision": a.decision, "actor": a.actor, "roles": a.roles, "comment": a.comment,
             "return_to": a.return_to, "at": a.at, "baseline_id": a.baseline_id} for a in rows]


@router.get("/baselines/{baseline_id}")
def baseline(run_id: str, baseline_id: str, db: Session = Depends(get_db)):
    """Returns one baseline of the run, the frozen set a gate approves (sources, requirements, architecture or documents): id, kind, version, status
    (draft, approved, rejected, superseded), fingerprint, the full `snapshot`, and who decided and when.
    """
    b = db.get(Baseline, baseline_id)
    if b is None or b.run_id != run_id:
        raise HTTPException(404, "Baseline not found.")
    return {"id": b.id, "kind": b.kind, "version": b.version, "status": b.status, "fingerprint": b.fingerprint,
            "snapshot": b.snapshot, "created_at": b.created_at, "decided_by": b.decided_by, "decided_at": b.decided_at}
