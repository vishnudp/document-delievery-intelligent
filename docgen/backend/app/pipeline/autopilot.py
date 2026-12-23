"""Documents created without Jira: runs steps 7 to 14 in one go and stops at Gate D, where a person reviews the result.

The gates on the way (sources, requirements, analysis) protect a long run with many features and many sources.
Here one person has just chosen every source on one form, so these gates are passed by the system and recorded as
passed without a review. Nothing is approved in anyone's name, and nothing can be published before Gates D and E.
"""
from __future__ import annotations

import logging

from app.models import Approval, Baseline
from app.pipeline import engine
from app.pipeline.executor import execute_stage

log = logging.getLogger("docgen.autopilot")
REVIEW = 15   # Gate D


NOTHING = [{"feature_id": "", "code": ""}]     # for step 13: keep every document that exists


def job_key(run_id: str) -> str:
    return f"{run_id}:quick"


def _pass_gate(db, run_id: str, stage_no: int, started_by: str) -> None:
    st = engine.get_stage(db, run_id, stage_no)
    b = db.get(Baseline, (st.output or {}).get("baseline_id"))
    for old in db.query(Baseline).filter_by(run_id=run_id, kind=b.kind, status="approved"):
        old.status = "superseded"
    b.status, b.decided_by, b.decided_at = "approved", "system", engine.utcnow()
    db.add(Approval(run_id=run_id, stage_no=stage_no, baseline_id=b.id, decision="approve", actor="system", roles=[],
                    comment=f"Passed without a review: {started_by} had these documents written in one go. They are "
                            "reviewed at Gate D before they can be published."))
    engine.confirm(db, run_id, stage_no, "system", {"approved_by": "system", "fingerprint": b.fingerprint})


async def run_quick(c, run_id: str, workspace_id: str, started_by: str, only: list[dict] | None = None, model: str | None = None) -> None:
    """Continue from the first step that is not finished. `only`: documents step 13 writes (again), with `model` if one was chosen."""
    for no in (1, *range(7, REVIEW + 1)):
        with c.session_factory() as db:
            if engine.get_stage(db, run_id, no).status == "completed":
                continue
            try:
                engine.mark_running(db, run_id, no, model if no == 13 else None, {"only": only or NOTHING} if no == 13 and only is not None else None)
            except engine.EngineError as e:   # someone took over in the pipeline view
                log.info("quick run %s stopped before step %s: %s", run_id, no, e)
                return
            db.commit()
        await execute_stage(c, run_id, no, workspace_id, model if no == 13 else None)
        with c.session_factory() as db:
            status = engine.get_stage(db, run_id, no).status
            if status == "awaiting_review" and no != REVIEW:
                _pass_gate(db, run_id, no, started_by)
                db.commit()
            elif status != "completed":
                return
