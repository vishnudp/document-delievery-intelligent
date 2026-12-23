"""Step 12: Gate C, architecture and API review (optional).

When ARCHITECTURE_REVIEW_REQUIRED is false the gate records that no review was required and completes.
Otherwise a technical reviewer checks endpoints, the reconciliation, diagrams and change impact.
"""
from __future__ import annotations

from sqlalchemy import select

from app.domain.baselines import create_draft
from app.domain.features import label
from app.models import Analysis, Approval, Feature
from app.pipeline.context import StageContext, StageOutcome


def analysis_snapshot(db, run_id: str) -> dict:
    out = []
    for a in db.scalars(select(Analysis).where(Analysis.run_id == run_id)):
        out.append({"feature_id": a.feature_id, "status": a.status, "repos": a.repos, "stats": a.stats,
                    "endpoints": [f"{e['method']} {e['path']}" for e in a.endpoints],
                    "openapi_valid": a.openapi_valid, "openapi_errors": a.openapi_errors,
                    "reconciliation": a.reconciliation.get("summary"), "diagrams": [d["mermaid"] for d in a.diagrams],
                    "change_impact": a.change_impact})
    return {"features": out}


async def run(ctx: StageContext) -> StageOutcome:
    with ctx.container.session_factory() as db:
        ctx.progress("Collecting the analysis for review", pct=40)
        b = create_draft(db, ctx.run_id, "architecture", analysis_snapshot(db, ctx.run_id))
        if not ctx.container.settings.architecture_review_required:
            b.status, b.decided_by = "approved", "system"
            db.add(Approval(run_id=ctx.run_id, stage_no=12, baseline_id=b.id, decision="approve", actor="system",
                            roles=[], comment="Architecture and API review is not required for this deployment "
                                              "(project settings)."))
            db.commit()
            return StageOutcome(output={"baseline_id": b.id, "skipped": True, "fingerprint": b.fingerprint},
                                warnings=["Gate C was skipped: review is not required by configuration."])
        db.commit()
        rows = [(f["feature_id"], label(db.get(Feature, f["feature_id"])), f["stats"] or {}, bool(f["openapi_errors"])) for f in b.snapshot["features"]]
        for fid, name, st, bad in rows:
            ctx.item(fid, name, "warning" if bad else "done", f"{st.get('files', 0)} code file(s), {st.get('endpoints', 0)} endpoint(s) to review"
                     + (", the OpenAPI file has errors" if bad else ""))
        n_invalid = sum(1 for f in b.snapshot["features"] if f["openapi_errors"])
        return StageOutcome(output={"baseline_id": b.id, "version": b.version, "fingerprint": b.fingerprint,
                                    "features": len(b.snapshot["features"])},
                            warnings=[f"{n_invalid} OpenAPI spec(s) have validation errors."] if n_invalid else [],
                            awaiting=True)
