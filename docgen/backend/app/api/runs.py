import asyncio
import json
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_actor, get_container, get_db
from app.api.schemas import RunOut, StageRunOut, StartStageIn
from app.container import Container
from app.models import AuditEvent, LLMCall, PipelineRun, StageEvent, Workspace
from app.pipeline import engine
from app.pipeline.executor import execute_stage
from app.shutdown import stopping
from app.pipeline.stages import RELEASES, release_list, stages_of

router = APIRouter(prefix="/api", tags=["pipeline"])


@router.get("/stages")
def list_stages(request: Request, kind: Literal["documentation", "requirements"] = "documentation", db: Session = Depends(get_db)):
    """Lists the steps of a kind of run (number, key, title, kind: stage or gate, summary and the steps it depends on) and the `releases`
    (quarters) that can be chosen. `kind`: documentation (default, the 19 steps of the documentation pipeline) or requirements (Requirement
    Intelligence: the same steps without 11 and 12, code analysis and Gate C, each with its own number).
    """
    used = {r for rs in db.scalars(select(Workspace.releases).where(Workspace.tenant_id == request.state.tenant_id)) for r in rs or []}   # quarters added elsewhere
    return {"kind": kind, "stages": stages_of(kind), "releases": release_list(used | set(RELEASES))}


def _run(db: Session, run_id: str) -> PipelineRun:
    run = db.get(PipelineRun, run_id)
    if run is None:
        raise HTTPException(404, "Run not found.")
    return run


def _run_out(db: Session, run_id: str) -> RunOut:
    run = _run(db, run_id)
    return RunOut(id=run.id, workspace_id=run.workspace_id, status=run.status, kind=run.kind or engine.DOCUMENTATION, created_at=run.created_at, reopened=engine.reopened_step(db, run_id),
                  stages=[StageRunOut.model_validate(s) for s in run.stages])


@router.get("/runs/{run_id}", response_model=RunOut)
def get_run(run_id: str, db: Session = Depends(get_db)):
    """Returns one run: id, project, status, `kind` (documentation or requirements), created_at, `reopened` (a step opened for a change not made yet) and `stages`, the state of each step
    (status, attempt, model_override, inputs, progress, output, warnings, error, started_at, completed_at).
    """
    return _run_out(db, run_id)


@router.post("/runs/{run_id}/stages/{stage_no}/start", status_code=202)
async def start_stage(run_id: str, stage_no: int, body: StartStageIn | None = None,
                      db: Session = Depends(get_db), c: Container = Depends(get_container),
                      actor: str = Depends(get_actor)):
    """Starts one step of the run in the background, for example Source discovery (step 6); needs the work permission and the previous steps
    finished. Body (optional): `model_override` (model alias for this step) and `inputs` (step-specific; Bulk import (step 2) needs `batch_id`).
    Returns {run_id, stage_no, status: running}; follow progress with the run or events endpoint.
    """
    run = _run(db, run_id)
    from app.roles import require
    require(db, run_id, actor, "work", f"run step {stage_no}")
    override = body.model_override if body else None
    inputs = body.inputs if body else None
    ok, why = engine.can_start(db, run_id, stage_no)
    if not ok:
        raise HTTPException(409, why)
    if stage_no == 2 and not (inputs or {}).get("batch_id"):
        raise HTTPException(422, "Step 2 starts from the import form. Save an import to start it.")
    if override and override not in c.router.config.models:
        raise HTTPException(422, f"Unknown model alias '{override}'.")
    key = f"{run_id}:{stage_no}"
    if c.jobs.is_running(key):
        raise HTTPException(409, "This step is already running.")
    try:
        engine.mark_running(db, run_id, stage_no, override, inputs)
    except engine.EngineError as e:
        raise HTTPException(e.status_code, str(e)) from e
    db.commit()
    workspace_id = run.workspace_id
    c.jobs.submit(key, lambda: execute_stage(c, run_id, stage_no, workspace_id, override))
    return {"run_id": run_id, "stage_no": stage_no, "status": "running"}


STOPPED = "Stopped by {actor}. Nothing that was finished is lost: run the step again to go on."


@router.post("/runs/{run_id}/stages/{stage_no}/stop")
async def stop_stage(run_id: str, stage_no: int, db: Session = Depends(get_db), c: Container = Depends(get_container),
                     actor: str = Depends(get_actor)):
    """Stops a running step, for example writing in step 13 that takes too long or keeps the computer busy; needs the work permission.
    The model calls in flight are cancelled, so a local model stops working too. The step is then marked failed with who stopped it,
    and can be run again. Returns {run_id, stage_no, status: failed}.
    """
    _run(db, run_id)
    from app.roles import require
    require(db, run_id, actor, "work", f"stop step {stage_no}")
    st = engine.get_stage(db, run_id, stage_no)
    if st.status != "running":
        raise HTTPException(409, f"Step {stage_no} is not running.")
    from app.pipeline.autopilot import job_key as quick_key
    await c.jobs.cancel(f"{run_id}:{stage_no}")
    await c.jobs.cancel(quick_key(run_id))      # Quick create runs the steps one after another in one job
    db.expire_all()
    st = engine.get_stage(db, run_id, stage_no)
    if st.status == "running":        # it did not end by itself meanwhile
        engine.fail(db, run_id, stage_no, STOPPED.format(actor=actor))
        engine.audit(db, "stage.stopped", run_id=run_id, stage_no=stage_no, actor=actor)
        db.add(StageEvent(run_id=run_id, stage_no=stage_no, attempt=st.attempt, level="warning", message=STOPPED.format(actor=actor)))
        db.commit()
    return {"run_id": run_id, "stage_no": stage_no, "status": st.status}


@router.get("/runs/{run_id}/audit")
def run_audit(run_id: str, db: Session = Depends(get_db)):
    """Returns the audit log of the run, oldest first: when, who (`actor`), what (`action`) and the `detail` of each event, such as approvals, edits
    and decisions.
    """
    _run(db, run_id)
    rows = db.scalars(select(AuditEvent).where(AuditEvent.run_id == run_id).order_by(AuditEvent.at)).all()
    return [{"at": r.at, "actor": r.actor, "action": r.action, "detail": r.detail} for r in rows]


@router.get("/runs/{run_id}/llm-calls")
def run_llm_calls(run_id: str, db: Session = Depends(get_db)):
    """Lists every model call made in the run, oldest first: time, step number, prompt and version, model, provider, whether the answer came from
    the cache, latency and whether the output passed its checks (`guard_ok`, `guard_errors`).
    """
    _run(db, run_id)
    rows = db.scalars(select(LLMCall).where(LLMCall.run_id == run_id).order_by(LLMCall.at)).all()
    return [{"at": r.at, "stage_no": r.stage_no, "prompt": f"{r.prompt_id}@{r.prompt_version}",
             "model": r.model_alias, "provider": r.provider, "cache_hit": r.cache_hit,
             "latency_ms": r.latency_ms, "guard_ok": r.guard_ok,
             "guard_errors": (r.guard_report or {}).get("errors", [])} for r in rows]


@router.post("/runs/{run_id}/stages/{stage_no}/reopen")
def reopen_stage(run_id: str, stage_no: int, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """Make a finished step editable again. Later finished steps keep their output and are marked stale."""
    _run(db, run_id)
    from app.roles import require
    require(db, run_id, actor, "work", f"reopen step {stage_no}")
    try:
        stale = engine.reopen(db, run_id, stage_no, actor, edit=True)
    except engine.EngineError as e:
        raise HTTPException(e.status_code, str(e)) from e
    db.commit()
    while stage_no in engine.passed_over(db, run_id):      # a requirements run opens step 13 for 11 or 12
        stage_no += 1
    return {"stage_no": stage_no, "status": engine.get_stage(db, run_id, stage_no).status, "stale": stale}


@router.post("/runs/{run_id}/undo-reopen")
def undo_reopen(run_id: str, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """Put a step back that was opened for a change, when nothing was changed."""
    _run(db, run_id)
    from app.roles import require
    require(db, run_id, actor, "work", "put this step back")
    try:
        no = engine.undo_reopen(db, run_id, actor)
    except engine.EngineError as e:
        raise HTTPException(e.status_code, str(e)) from e
    db.commit()
    return {"stage_no": no}


def _event_json(e: StageEvent) -> dict:
    return {"seq": e.id, "stage_no": e.stage_no, "attempt": e.attempt, "level": e.level, "message": e.message,
            "pct": e.pct, "data": e.data, "at": e.at.isoformat()}


@router.get("/runs/{run_id}/events")
async def run_events(run_id: str, request: Request, after: int = 0, follow: bool = True,
                     last_event_id: str | None = Header(default=None), c: Container = Depends(get_container)):
    """Server-Sent Events: `stage_event` for each activity-log line, `run` whenever step status or progress
    changes. Reconnecting browsers resume from Last-Event-ID. `follow=false` returns the backlog and ends."""
    with c.session_factory() as db:
        _run(db, run_id)
    start = max(after, int(last_event_id) if (last_event_id or "").isdigit() else 0)

    async def stream():
        seq, last_snapshot, quiet = start, None, 0.0
        yield "retry: 2000\n\n"
        while not stopping():
            with c.session_factory() as db:
                if db.get(PipelineRun, run_id) is None:
                    return   # its project was deleted
                events = db.scalars(select(StageEvent).where(StageEvent.run_id == run_id, StageEvent.id > seq)
                                    .order_by(StageEvent.id).limit(500)).all()
                snapshot = _run_out(db, run_id).model_dump_json()
            for e in events:
                seq = e.id
                yield f"id: {e.id}\nevent: stage_event\ndata: {json.dumps(_event_json(e))}\n\n"
            if snapshot != last_snapshot:
                last_snapshot = snapshot
                yield f"event: run\ndata: {snapshot}\n\n"
                quiet = 0.0
            if not follow or await request.is_disconnected():
                return
            if events:
                quiet = 0.0
            quiet += 0.5
            if quiet >= 15:
                yield ": keep-alive\n\n"
                quiet = 0.0
            await asyncio.sleep(0.5)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})