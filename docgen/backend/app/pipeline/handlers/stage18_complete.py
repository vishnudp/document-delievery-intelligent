"""Step 18: Complete and maintain. Checks the pull request, then writes the completion report: what was produced,
from which baselines, who approved what, model usage, and what is still open."""
from __future__ import annotations

from collections import Counter

from sqlalchemy import select

from app.domain.baselines import approved
from app.domain import catalog
from app.domain.storage import run_dir
from app.models import Approval, DocumentVersion, Feature, LLMCall, PipelineRun, Publication, StageRun
from app.pipeline.context import StageContext, StageOutcome


CONFLICT = ("The pull request cannot be merged: the same lines were changed in the docs repository meanwhile. Solve the conflict on GitHub, "
            "or close the pull request and run steps 16 and 17 again.")


async def refresh_pr(container, run_id: str) -> Publication | None:
    with container.session_factory() as db:
        p = db.scalar(select(Publication).where(Publication.run_id == run_id, Publication.status == "published")
                      .order_by(Publication.created_at.desc()))
        if p is None or not p.pr_number:
            return p
        r = await container.tools.call("git.get_pull", {"repo": p.repo, "number": p.pr_number})
        if r.ok:
            p.pr_state = r.data["state"]
            p.link_report = {**p.link_report, "pr_conflict": bool(r.data.get("conflict")) and p.pr_state == "open"}
            if p.pr_state == "merged":
                for f in p.files:
                    v = db.get(DocumentVersion, f.get("doc_version_id")) if f.get("doc_version_id") else None
                    if v and v.status == "approved":
                        v.status = "published"
        db.commit()
        return p


def build_report(db, run_id: str) -> tuple[dict, str]:
    run = db.get(PipelineRun, run_id)
    pub = db.scalar(select(Publication).where(Publication.run_id == run_id, Publication.status == "published")
                    .order_by(Publication.created_at.desc()))
    docs = db.scalars(select(DocumentVersion).where(DocumentVersion.run_id == run_id, DocumentVersion.is_latest.is_(True))
                      .order_by(DocumentVersion.feature_id, DocumentVersion.code)).all()
    calls = db.scalars(select(LLMCall).where(LLMCall.run_id == run_id)).all()
    apps = db.scalars(select(Approval).where(Approval.run_id == run_id).order_by(Approval.at)).all()
    stages = db.scalars(select(StageRun).where(StageRun.run_id == run_id).order_by(StageRun.stage_no)).all()
    feats = {}
    cat = catalog.for_run(db, run_id)
    for v in docs:
        f = feats.setdefault(v.feature_id, {"name": (db.get(Feature, v.feature_id).name), "documents": []})
        f["documents"].append({"code": v.code, "title": cat.title(v.code), "version": v.version, "status": v.status,
                               "origin": v.origin, "citations": len(v.citations), "unknowns": v.unknowns,
                               "open_questions": len(v.open_questions), "path": v.content.get("path"), "stale": v.stale})
    usage = Counter(c.model_alias for c in calls if not c.cache_hit)
    report = {
        "run_id": run_id, "started": run.created_at.isoformat(),
        "features": list(feats.values()),
        "baselines": {k: {"fingerprint": b.fingerprint, "version": b.version, "approved_by": b.decided_by}
                      for k in ("source", "requirement", "architecture", "gap", "documents", "publication")
                      if (b := approved(db, run_id, k))},
        "approvals": [{"step": a.stage_no, "decision": a.decision, "actor": a.actor, "comment": a.comment,
                       "at": a.at.isoformat()} for a in apps],
        "publication": None if pub is None else {"repo": pub.repo, "branch": pub.branch, "pr_url": pub.pr_url,
                                                 "pr_state": pub.pr_state, "commit": pub.commit_sha, "rollback": pub.rollback,
                                                 "mock": pub.mock},
        "llm": {"calls": len(calls), "cache_hits": sum(1 for c in calls if c.cache_hit),
                "rejected_by_guard": sum(1 for c in calls if not c.guard_ok), "by_model": dict(usage)},
        "steps": [{"no": s.stage_no, "status": s.status, "attempts": s.attempt,
                   "seconds": round((s.completed_at - s.started_at).total_seconds(), 1)
                   if s.started_at and s.completed_at else None} for s in stages],
        "open": {"unknown_parts": sum(d["unknowns"] for f in feats.values() for d in f["documents"]),
                 "open_questions": sum(d["open_questions"] for f in feats.values() for d in f["documents"])},
    }
    md = [f"# Completion report, run {run_id[:8]}", ""]
    if pub:
        md += [f"Pull request: {pub.pr_url} ({pub.pr_state}){' (mock)' if pub.mock else ''}", "",
               f"Rollback: {pub.rollback.get('how', '')}", ""]
    else:
        md += ["Not published. The documents are in the app and can be downloaded there.", ""]
    md += ["## Documents", "", "| Feature | Document | Version | Status | Citations | Unknown parts |", "|---|---|---|---|---|---|"]
    for f in feats.values():
        for d in f["documents"]:
            md.append(f"| {f['name']} | {d['code']} {d['title']} | {d['version']} | {d['status']} | {d['citations']} | {d['unknowns']} |")
    md += ["", "## Baselines", ""] + [f"- {k}: v{b['version']} `{b['fingerprint'][:12]}`, approved by {b['approved_by']}"
                                      for k, b in report["baselines"].items()]
    md += ["", "## Approvals", ""] + [f"- Step {a['step']}: {a['decision']} by {a['actor']} at {a['at'][:14]}"
                                      + (f": {a['comment']}" if a["comment"] else "") for a in report["approvals"]]
    md += ["", "## Model use", "", f"{report['llm']['calls']} calls, {report['llm']['cache_hits']} answered from cache, "
           f"{report['llm']['rejected_by_guard']} replies rejected by the validator and corrected or dropped.", ""]
    return report, "\n".join(md) + "\n"


async def run(ctx: StageContext) -> StageOutcome:
    c = ctx.container
    ctx.progress("Checking the pull request", pct=20)
    p = await refresh_pr(c, ctx.run_id)
    ctx.progress("Writing the completion report", pct=60)
    with c.session_factory() as db:
        report, md = build_report(db, ctx.run_id)
        db.get(PipelineRun, ctx.run_id).status = "completed"
        db.commit()
    for i, f in enumerate(report["features"]):
        gaps = sum(d["unknowns"] for d in f["documents"])
        ctx.item(f"feature:{i}", f["name"] or "Feature", "warning" if gaps else "done",
                 f"{len(f['documents'])} document(s)" + (f", {gaps} part(s) not stated in the sources" if gaps else ""))
    (run_dir(ctx.run_id) / "completion-report.md").write_text(md, encoding="utf-8")
    warnings = []
    if p and p.link_report.get("pr_conflict"):
        warnings.append(CONFLICT)
    if p and p.pr_state == "open":
        warnings.append("The pull request is still open. Documents are marked published once it is merged; refresh "
                        "this step after merging.")
    if report["open"]["unknown_parts"]:
        warnings.append(f"{report['open']['unknown_parts']} part(s) of the documents say 'Not stated in the approved sources'.")
    return StageOutcome(output=report, warnings=warnings)
