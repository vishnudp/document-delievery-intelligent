"""Step 19: Monitor source changes. Runs a check now (scheduled checks use the same code, see app/scheduler.py),
then waits so you can dismiss changes or start an update run for the affected features."""
from __future__ import annotations

from sqlalchemy import select

from app.domain.monitor import run_check
from app.models import SourceChangeEvent
from app.pipeline.context import StageContext, StageOutcome


async def run(ctx: StageContext) -> StageOutcome:
    ctx.progress("Comparing every approved source with its current version", pct=3)
    res = await run_check(ctx.container, ctx.run_id,
                          progress=lambda fid, label, state, detail, pct=None: ctx.item(fid, label, state, detail, pct))
    with ctx.container.session_factory() as db:
        open_ = db.scalars(select(SourceChangeEvent).where(SourceChangeEvent.run_id == ctx.run_id,
                                                           SourceChangeEvent.status == "open",
                                                           SourceChangeEvent.verdict.in_(("relevant", "missing")))).all()
    warnings = [f"{len(open_)} change(s) affect published documents. Start an update run, or dismiss them with a reason."] \
        if open_ else []
    return StageOutcome(output={**res, "open_relevant": len(open_)}, warnings=warnings, awaiting=True)
