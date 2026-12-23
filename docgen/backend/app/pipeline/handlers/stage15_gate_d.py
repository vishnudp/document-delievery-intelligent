"""Step 15: Gate D, document approval. Each document is approved, sent back with a comment, or edited by hand
(a new version, checked like step 14). The gate approves only when every document is approved."""
from __future__ import annotations

import hashlib

from sqlalchemy import select

from app.domain.baselines import create_draft
from app.domain.features import label
from app.models import DocumentVersion, Feature
from app.pipeline.context import StageContext, StageOutcome


def documents_snapshot(db, run_id: str) -> dict:
    rows = db.scalars(select(DocumentVersion).where(DocumentVersion.run_id == run_id,
                                                    DocumentVersion.is_latest.is_(True))).all()
    return {"documents": [{"id": v.id, "feature_id": v.feature_id, "code": v.code, "version": v.version,
                           "status": v.status, "origin": v.origin, "reviewed_by": v.reviewed_by,
                           "sha256": hashlib.sha256(v.markdown.encode()).hexdigest()} for v in rows]}


async def run(ctx: StageContext) -> StageOutcome:
    with ctx.container.session_factory() as db:
        ctx.progress("Preparing the documents for review", pct=40)
        snap = documents_snapshot(db, ctx.run_id)
        b = create_draft(db, ctx.run_id, "documents", snap)
        db.commit()
        names = {fid: label(db.get(Feature, fid)) for fid in dict.fromkeys(d["feature_id"] for d in snap["documents"])}
        pending = sum(1 for d in snap["documents"] if d["status"] != "approved")
    for fid, name in names.items():
        mine = [d for d in snap["documents"] if d["feature_id"] == fid]
        left = sum(1 for d in mine if d["status"] != "approved")
        ctx.item(fid, name, "done", f"{len(mine)} document(s), {left} to review" if left else f"{len(mine)} document(s), all approved")
    return StageOutcome(output={"baseline_id": b.id, "version": b.version, "documents": len(snap["documents"]),
                                "pending": pending}, warnings=[], awaiting=True)
