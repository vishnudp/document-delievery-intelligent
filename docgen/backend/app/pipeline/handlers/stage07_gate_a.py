"""Step 7: Gate A, source baseline.

Freezes everything chosen in steps 3-6 into a draft baseline (sources with versions, repositories pinned to
commit SHAs, Postman collections by content hash, acknowledged gaps) and waits for a documentation lead.
Approving makes it the only input for steps 8 onward; later changes in Jira, Confluence or Git do not leak in.
"""
from __future__ import annotations

from app.domain.baselines import create_draft, source_snapshot
from app.domain.expectations import blocking
from app.pipeline.context import StageContext, StageFailed, StageOutcome


async def run(ctx: StageContext) -> StageOutcome:
    with ctx.container.session_factory() as db:
        ctx.progress("Collecting the selected features, sources, repositories and collections", pct=20)
        snap = source_snapshot(db, ctx.run_id)
        if not snap["features"]:
            raise StageFailed("There are no features to document.")
        blockers = [(f["label"], e["label"]) for f in snap["features"] for e in blocking(f["expectations"])]
        if blockers:
            raise StageFailed("Step 6 still has unresolved gaps: " + "; ".join(f"{a}: {b}" for a, b in blockers[:5]))
        ctx.progress("Pinning versions and computing the baseline fingerprint", pct=70)
        b = create_draft(db, ctx.run_id, "source", snap)
        db.commit()
        n_src = sum(len(f["sources"]) for f in snap["features"])
        n_repo = sum(1 for f in snap["features"] for r in f["repositories"] if r["included"])
        out = {"baseline_id": b.id, "version": b.version, "fingerprint": b.fingerprint,
               "features": len(snap["features"]), "sources": n_src, "repositories": n_repo,
               "suggested_sources": sum(1 for f in snap["features"] for s in f["sources"]
                                        if s["verification"] == "suggested"),
               "acknowledged_gaps": sum(len(f["acknowledged_gaps"]) for f in snap["features"])}
    warnings = []
    if out["suggested_sources"]:
        warnings.append(f"{out['suggested_sources']} included source(s) are suggestions (matched by title, not "
                        "linked from Jira). Check them before approving.")
    if out["acknowledged_gaps"]:
        warnings.append(f"{out['acknowledged_gaps']} missing source(s) were acknowledged in step 6.")
    if any(s["mock"] for f in snap["features"] for s in f["sources"]):
        warnings.append("Some sources are mock data. Do not approve a mock baseline for real documentation.")
    return StageOutcome(output=out, warnings=warnings, awaiting=True)
