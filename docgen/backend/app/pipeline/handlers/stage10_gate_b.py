"""Step 10: Gate B, requirement baseline.

Prepares the requirement inventory for the product reviewer, who can accept, reject or edit requirements
(edits keep the original wording and who changed it) and must decide every conflict. Approving freezes the
requirement baseline used by every document generated later.
"""
from __future__ import annotations

from app.domain import master
from app.domain.baselines import create_draft, requirement_snapshot
from app.domain.features import in_scope
from app.pipeline.context import StageContext, StageFailed, StageOutcome


async def run(ctx: StageContext) -> StageOutcome:
    with ctx.container.session_factory() as db:
        ctx.progress("Collecting requirements, conflicts and open questions", pct=30)
        snap = requirement_snapshot(db, ctx.run_id)
        # a platform topic can be documented from code and notes alone
        topics = {f.id for f in in_scope(db, ctx.run_id) if master.is_topic(db, f)}
        if not any(f["requirements"] or f["feature_id"] in topics for f in snap["features"]):
            raise StageFailed("No requirements were produced. Check step 9 before reviewing.")
        b = create_draft(db, ctx.run_id, "requirement", snap)
        db.commit()
        n_conf = sum(1 for f in snap["features"] for c in f["conflicts"] if not c.get("resolution"))
        out = {"baseline_id": b.id, "version": b.version,
               "requirements": sum(len(f["requirements"]) for f in snap["features"]),
               "open_conflicts": n_conf, "open_questions": sum(len(f["open_questions"]) for f in snap["features"])}
    for f in snap["features"]:
        n = sum(1 for x in f["conflicts"] if not x.get("resolution"))
        ctx.item(f["feature_id"], f["label"], "warning" if n or not f["requirements"] else "done",
                 f"{len(f['requirements'])} requirement(s) to review" + (f", {n} conflict(s) to decide" if n else ""))
    warnings = [f"{n_conf} conflict(s) must be decided before approval."] if n_conf else []
    if out["open_questions"]:     # not a blocker: they reach the documents as open questions
        warnings.append(f"{out['open_questions']} open question(s) have no answer yet. Record the answers in Clarify open questions, "
                        "or they appear in the documents as open questions.")
    if not out["requirements"]:
        warnings.append("There are no requirements: these documents are based on code and notes only.")
    return StageOutcome(output=out, warnings=warnings, awaiting=True)
