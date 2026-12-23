"""Runs one stage handler and records the outcome. Called by the job manager."""
from __future__ import annotations

import logging

from app.domain.project import container_for
from app.models import StageRun, Workspace
from app.pipeline import engine
from app.pipeline.context import StageContext, StageFailed
from app.pipeline.handlers import HANDLERS
from app.pipeline.stages import STAGE_BY_NO

log = logging.getLogger("docgen.executor")
NO_REPO = ("This project has no docs repository, so nothing is published. Download the files in step 16. To publish later, set the "
           "repository in the project settings and reopen step 16.")


def _stopped(db, run_id: str, stage_no: int, attempt: int) -> bool:
    """Someone pressed Stop meanwhile (perhaps in another process, which could not cancel this one): keep their decision."""
    st = db.query(StageRun).filter_by(run_id=run_id, stage_no=stage_no).one()
    if st.status != "running" or st.attempt != attempt:
        log.info("step %s of run %s was stopped; its result is dropped", stage_no, run_id)
        return True
    return False


async def execute_stage(container, run_id: str, stage_no: int, workspace_id: str, model_override: str | None) -> None:
    with container.session_factory() as db:
        st = db.query(StageRun).filter_by(run_id=run_id, stage_no=stage_no).one()
        inputs, attempt = dict(st.inputs or {}), st.attempt
        ws = db.get(Workspace, workspace_id)
        snapshot = {
            "id": ws.id, "name": ws.name, "platform": ws.platform, "description": ws.description,
            "releases": ws.releases, "docs_site_url": ws.docs_site_url,
            "enabled_integrations": ws.enabled_integrations, "llm_policy": ws.llm_policy,
        }
        container = container_for(container, ws)   # from here on with the project's own settings
    ctx = StageContext(run_id=run_id, stage_no=stage_no, workspace=snapshot, container=container,
                       model_override=model_override, inputs=inputs, attempt=attempt)
    ctx.progress(f"Started (attempt {attempt})", pct=0)
    try:
        outcome = await HANDLERS[stage_no](ctx)
    except StageFailed as e:
        ctx.progress(str(e), level="error")
        with container.session_factory() as db:
            if not _stopped(db, run_id, stage_no, attempt):
                engine.fail(db, run_id, stage_no, str(e), e.output)
                db.commit()
        return
    except Exception as e:  # unexpected: keep the message, never lose the run
        log.exception("stage %s crashed", stage_no)
        ctx.progress(f"Unexpected error: {type(e).__name__}: {e}", level="error")
        with container.session_factory() as db:
            if not _stopped(db, run_id, stage_no, attempt):
                engine.fail(db, run_id, stage_no, f"Unexpected error: {type(e).__name__}: {e}")
                db.commit()
        return
    n = len(outcome.warnings)
    suffix = f" with {n} warning{'s' if n != 1 else ''}" if n else ""
    if outcome.awaiting:
        ctx.progress(("Ready for your decision" if STAGE_BY_NO[stage_no].mode == "gate" else "Ready for your review")
                     + suffix, pct=100, level="success")
    else:
        ctx.progress("Finished" + suffix, pct=100, level="success")
    with container.session_factory() as db:
        if _stopped(db, run_id, stage_no, attempt):
            return
        if outcome.awaiting:
            engine.await_input(db, run_id, stage_no, outcome.output, outcome.warnings)
        else:
            engine.complete(db, run_id, stage_no, outcome.output, outcome.warnings)
            if stage_no == 16 and outcome.output.get("local_only"):
                engine.pass_over(db, run_id, 17, NO_REPO)
        db.commit()
