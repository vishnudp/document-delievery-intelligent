"""Durable stage state machine. Every transition is committed before work continues, so a crash loses nothing."""
from __future__ import annotations

from enum import Enum

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditEvent, GapCheck, PipelineRun, StageRun, UiExploration, utcnow
from app.pipeline.stages import STAGE_BY_NO, STAGES, step_label

DOCUMENTATION, REQUIREMENTS = "documentation", "requirements"
KINDS = (DOCUMENTATION, REQUIREMENTS)
NO_CODE = "requirements run: no code"
# steps a kind of run never runs; they are finished by the engine with this reason
SKIPPED: dict[str, dict[int, str]] = {REQUIREMENTS: {11: NO_CODE, 12: NO_CODE}}


class StageStatus(str, Enum):
    LOCKED = "locked"
    READY = "ready"
    RUNNING = "running"
    AWAITING_REVIEW = "awaiting_review"
    COMPLETED = "completed"
    FAILED = "failed"
    STALE = "stale"
    CANCELLED = "cancelled"


STARTABLE = {StageStatus.READY.value, StageStatus.FAILED.value, StageStatus.STALE.value,
             StageStatus.AWAITING_REVIEW.value}


class EngineError(RuntimeError):
    def __init__(self, message: str, status_code: int = 409):
        super().__init__(message)
        self.status_code = status_code


def audit(db: Session, action: str, *, tenant_id=None, workspace_id=None, run_id=None, actor="system", **detail) -> None:
    from app import correlation
    if (rid := correlation.get()) and "request_id" not in detail:      # the request that did it, to follow it through the logs
        detail["request_id"] = rid
    db.add(AuditEvent(tenant_id=tenant_id, workspace_id=workspace_id, run_id=run_id, actor=actor, action=action, detail=detail))


def create_run(db: Session, workspace_id: str, kind: str = DOCUMENTATION) -> PipelineRun:
    if kind not in KINDS:
        raise EngineError(f"A run is of kind {' or '.join(KINDS)}, not {kind!r}.", 422)
    run = PipelineRun(workspace_id=workspace_id, kind=kind)
    db.add(run)
    db.flush()
    for s in STAGES:
        db.add(StageRun(run_id=run.id, stage_no=s.no, stage_key=s.key,
                        status=StageStatus.READY.value if not s.depends_on else StageStatus.LOCKED.value))
    audit(db, "run.created", workspace_id=workspace_id, run_id=run.id, kind=kind)
    return run


def kind_of(db: Session, run_id: str) -> str:
    run = db.get(PipelineRun, run_id)
    return (run.kind if run is not None else None) or DOCUMENTATION


def passed_over(db: Session, run_id: str) -> dict[int, str]:
    """The steps this run never runs, with the reason: in a requirements run, the code analysis and Gate C."""
    return SKIPPED.get(kind_of(db, run_id), {})


def _skip_for_kind(db: Session, run_id: str) -> None:
    """A requirements run has no code: steps 11 and 12 finish by themselves as soon as the step before them is finished, also after a step
    was reopened or sent back. Gate C leaves an architecture baseline without code, approved by the system, because step 13 writes from the
    approved baselines of Gates A, B and C."""
    skip = passed_over(db, run_id)
    for no, reason in skip.items():
        st = get_stage(db, run_id, no)
        if st.status in (StageStatus.COMPLETED.value, StageStatus.RUNNING.value):
            continue
        if not all(get_stage(db, run_id, d).status == StageStatus.COMPLETED.value for d in STAGE_BY_NO[no].depends_on):
            continue
        extra: dict = {}
        if no == 12:
            from app.domain.baselines import create_draft
            from app.models import Approval, Baseline
            from app.pipeline.handlers.stage12_gate_c import analysis_snapshot
            for old in db.scalars(select(Baseline).where(Baseline.run_id == run_id, Baseline.kind == "architecture", Baseline.status == "approved")):
                old.status = "superseded"
            b = create_draft(db, run_id, "architecture", analysis_snapshot(db, run_id))
            b.status, b.decided_by, b.decided_at = "approved", "system", utcnow()
            db.add(Approval(run_id=run_id, stage_no=12, baseline_id=b.id, decision="approve", actor="system", roles=[],
                            comment="Passed over: a requirements run has no code, so there is no architecture and API to review."))
            extra = {"baseline_id": b.id, "fingerprint": b.fingerprint}
        complete(db, run_id, no, {"skipped": True, "reason": reason, **extra}, [])
        st.started_at, st.error = st.completed_at, None
        audit(db, "stage.passed_over", run_id=run_id, stage_no=no, reason=reason)


def get_stage(db: Session, run_id: str, stage_no: int) -> StageRun:
    st = db.scalar(select(StageRun).where(StageRun.run_id == run_id, StageRun.stage_no == stage_no))
    if st is None:
        raise EngineError(f"stage {stage_no} not found for run {run_id}", 404)
    return st


def can_start(db: Session, run_id: str, stage_no: int) -> tuple[bool, str]:
    """A stale step can only restart once its predecessor is completed again."""
    d = STAGE_BY_NO.get(stage_no)
    if d is None:
        return False, f"unknown stage {stage_no}"
    if not d.implemented:
        return False, f"step {stage_no} ({d.title}) is not implemented yet"
    if stage_no in passed_over(db, run_id):
        return False, f"step {stage_no} ({d.title}) is not part of a {kind_of(db, run_id)} run ({passed_over(db, run_id)[stage_no]})"
    for dep in d.depends_on:
        if get_stage(db, run_id, dep).status != StageStatus.COMPLETED.value:
            shown, title = step_label(kind_of(db, run_id), dep)
            return False, f"Finish step {shown} ({title}) first"
    st = get_stage(db, run_id, stage_no)
    if st.status not in STARTABLE:
        return False, f"step {stage_no} is {st.status.replace('_', ' ')}"
    return True, ""


def mark_running(db: Session, run_id: str, stage_no: int, model_override: str | None,
                 inputs: dict | None = None) -> StageRun:
    ok, why = can_start(db, run_id, stage_no)
    if not ok:
        raise EngineError(why)
    st = get_stage(db, run_id, stage_no)
    st.status = StageStatus.RUNNING.value
    st.attempt += 1
    st.model_override = model_override
    st.inputs = inputs or {}
    st.progress = {"pct": 0, "message": "Queued", "level": "info", "at": utcnow().isoformat()}
    st.error = None
    st.started_at = utcnow()
    st.completed_at = None
    audit(db, "stage.started", run_id=run_id, stage_no=stage_no, attempt=st.attempt, model_override=model_override)
    return st


def _unlock_dependents(db: Session, run_id: str, stage_no: int) -> None:
    for s in STAGES:
        if stage_no in s.depends_on:
            dep_st = get_stage(db, run_id, s.no)
            if dep_st.status == StageStatus.LOCKED.value and all(
                get_stage(db, run_id, d).status == StageStatus.COMPLETED.value for d in s.depends_on
            ):
                dep_st.status = StageStatus.READY.value


def complete(db: Session, run_id: str, stage_no: int, output: dict, warnings: list[str]) -> None:
    st = get_stage(db, run_id, stage_no)
    st.status = StageStatus.COMPLETED.value
    st.output = output
    st.warnings = warnings
    st.completed_at = utcnow()
    _unlock_dependents(db, run_id, stage_no)
    audit(db, "stage.completed", run_id=run_id, stage_no=stage_no, warnings=len(warnings))
    if stage_no + 1 in passed_over(db, run_id):
        _skip_for_kind(db, run_id)


def await_input(db: Session, run_id: str, stage_no: int, output: dict, warnings: list[str]) -> None:
    """Work is prepared; the step now waits for the user to confirm (input steps) or decide (gates)."""
    st = get_stage(db, run_id, stage_no)
    st.status = StageStatus.AWAITING_REVIEW.value
    st.output = output
    st.warnings = warnings
    st.completed_at = utcnow()
    audit(db, "stage.awaiting_review", run_id=run_id, stage_no=stage_no, warnings=len(warnings))


def confirm(db: Session, run_id: str, stage_no: int, actor: str, output_update: dict | None = None) -> None:
    st = get_stage(db, run_id, stage_no)
    if st.status != StageStatus.AWAITING_REVIEW.value:
        raise EngineError(f"step {stage_no} is {st.status.replace('_', ' ')}, not waiting for confirmation")
    complete(db, run_id, stage_no, {**(st.output or {}), **(output_update or {})}, st.warnings or [])
    audit(db, "stage.confirmed", run_id=run_id, actor=actor, stage_no=stage_no)


def pass_over(db: Session, run_id: str, stage_no: int, reason: str) -> None:
    """Finish a step that has nothing to do, without asking anyone to start it."""
    complete(db, run_id, stage_no, {"skipped": True, "reason": reason}, [])
    st = get_stage(db, run_id, stage_no)
    st.started_at, st.error = st.completed_at, None     # it did not run, so there is no running time from an earlier attempt


def require_status(db: Session, run_id: str, stage_no: int, *allowed: str) -> StageRun:
    st = get_stage(db, run_id, stage_no)
    if st.status not in allowed:
        label = STAGE_BY_NO[stage_no].title
        raise EngineError(f"Step {stage_no} ({label}) is {st.status.replace('_', ' ')}; "
                          + ("reopen it to make changes" if st.status == "completed" else "it cannot be changed now"))
    return st


def fail(db: Session, run_id: str, stage_no: int, error: str, output: dict | None = None) -> None:
    st = get_stage(db, run_id, stage_no)
    st.status = StageStatus.FAILED.value
    st.error = error
    if output is not None:
        st.output = output
    st.completed_at = utcnow()
    audit(db, "stage.failed", run_id=run_id, stage_no=stage_no, error=error[:500])


def reopen(db: Session, run_id: str, stage_no: int, actor: str = "local-user", edit: bool = False) -> list[int]:
    """Make a finished step editable again. Later finished steps keep their outputs but become STALE;
    later steps that were merely unlocked are locked again. Returns the stale step numbers.
    `edit`: a person wants to change what they entered, so a step that waits for a person opens as it was left.
    A step that this kind of run passes over is not opened: the first step after it that it runs is (Gate D sends a requirements run back
    to step 13, not to the code analysis)."""
    skip = passed_over(db, run_id)
    while stage_no in skip:
        stage_no += 1
    st = get_stage(db, run_id, stage_no)
    if st.status not in (StageStatus.COMPLETED.value, StageStatus.FAILED.value, StageStatus.STALE.value,
                         StageStatus.AWAITING_REVIEW.value):
        raise EngineError(f"step {stage_no} is {st.status} and cannot be reopened")
    before = {s.no: get_stage(db, run_id, s.no).status for s in STAGES if s.no >= stage_no}
    ready = all(get_stage(db, run_id, d).status == StageStatus.COMPLETED.value for d in STAGE_BY_NO[stage_no].depends_on)
    st.status = (StageStatus.AWAITING_REVIEW if edit and ready and st.output and 3 <= stage_no <= 6 else StageStatus.READY).value
    stale: list[int] = []
    for s in STAGES:
        if s.no <= stage_no:
            continue
        later = get_stage(db, run_id, s.no)
        if later.status == StageStatus.RUNNING.value:
            raise EngineError(f"step {s.no} is running; wait for it to finish first")
        if later.status in (StageStatus.COMPLETED.value, StageStatus.STALE.value, StageStatus.FAILED.value,
                            StageStatus.AWAITING_REVIEW.value) and later.output:
            later.status = StageStatus.STALE.value
            stale.append(s.no)
        elif later.status == StageStatus.READY.value:
            later.status = StageStatus.LOCKED.value
    audit(db, "stage.reopened", run_id=run_id, actor=actor, stage_no=stage_no, stale=stale, before=before)
    return stale


def _last_reopened(db: Session, run_id: str) -> AuditEvent | None:
    last = db.scalar(select(AuditEvent).where(AuditEvent.run_id == run_id).order_by(AuditEvent.at.desc()).limit(1))
    return last if last and last.action == "stage.reopened" else None


def reopened_step(db: Session, run_id: str) -> int | None:
    """The step that was opened for a change, as long as nothing was changed or run since."""
    e = _last_reopened(db, run_id)
    return e.detail.get("stage_no") if e else None


def undo_reopen(db: Session, run_id: str, actor: str) -> int:
    """Nothing was changed after all: every step is again as it was before it was opened."""
    e = _last_reopened(db, run_id)
    if e is None:
        raise EngineError("Something was changed or run since this step was opened, so it cannot be put back. Run it again.")
    no, stale = e.detail["stage_no"], e.detail.get("stale") or []
    before = {int(k): v for k, v in (e.detail.get("before") or {}).items()}
    if not before:      # opened with an earlier version of this app: finished steps were finished, the last one may have waited for a person
        before = {n: StageStatus.COMPLETED.value for n in [no, *stale]}
        if stale and STAGE_BY_NO[stale[-1]].mode != "auto":
            before[stale[-1]] = StageStatus.AWAITING_REVIEW.value
    for n, status in before.items():
        get_stage(db, run_id, n).status = status
    audit(db, "stage.kept", run_id=run_id, actor=actor, stage_no=no)
    return no


def recover_interrupted(db: Session) -> int:
    """On startup, any stage left RUNNING by a crash or restart becomes FAILED so it can be retried."""
    rows = db.scalars(select(StageRun).where(StageRun.status == StageStatus.RUNNING.value)).all()
    for st in rows:
        st.status = StageStatus.FAILED.value
        st.error = "Interrupted by a server restart. Retry this step; completed steps are kept."
        audit(db, "stage.interrupted", run_id=st.run_id, stage_no=st.stage_no)
    for model in (GapCheck, UiExploration):
        for g in db.scalars(select(model).where(model.status == "running")):
            g.status = "stopped"
    return len(rows)
