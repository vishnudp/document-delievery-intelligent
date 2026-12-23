"""Step 8: Extract and normalize.

Reads every source in the approved source baseline and turns it into citable sections (snippets) with
headings and page numbers. Parsing (HTML, PDF, Word, OCR) runs in the process pool. Scanned pages are read by
app/pipeline/scans.py. A source that changed
after Gate A is still read, and flagged, because Jira and Confluence cannot return an older version.
Retrying keeps sections already extracted for this baseline and only redoes the rest.
"""
from __future__ import annotations

import base64

from sqlalchemy import select

from app.domain import extract as ex
from app.domain import master, swagger
from app.domain.baselines import approved
from app.domain.code import terms_for
from app.domain.issues import jira_keys
from app.domain.storage import run_dir, safe_child
from app.domain.swagger import operations_of
from app.models import Feature, PostmanCollection, Source, SourceDocument
from app.pipeline import scans
from app.pipeline.context import StageContext, StageFailed, StageOutcome
from app.tools.base import ToolResult


async def file_of(c, run_id: str, s: dict) -> ToolResult:
    """The file of a source of the category "attachment": {"base64", "mime"}."""
    if s["external_id"].startswith("upload:"):
        path = safe_child(run_dir(run_id, "uploads"), s["external_id"][7:])
        if not path.is_file():
            return ToolResult(ok=False, error=f"The uploaded file {s['title']} is no longer on disk. Upload it again in step 6.")
        return ToolResult(ok=True, data={"base64": base64.b64encode(path.read_bytes()).decode(), "mime": s.get("mime") or ""})
    if s["external_id"].startswith("jira:"):
        return await c.tools.call("jira.download_attachment", {"attachment_id": s["external_id"][5:]})
    return await c.tools.call("confluence.download_attachment", {"download_path": s.get("ref") or ""})


async def read_source(ctx: StageContext, s: dict) -> tuple[dict, str | None, bool]:
    """Returns (extraction result, current version, mock)."""
    t, w = ctx.container.tools, ctx.container.workers
    cat = s["category"]
    if cat == "jira_issue":
        r = await t.call("jira.get_issue", {"key": s["external_id"]})
        if not r.ok:
            return {"status": "failed", "extractor": "none", "sections": [], "warnings": [r.error]}, None, r.mock
        return await w.run_cpu(ex.extract_jira_issue, r.data), r.data.get("fields", {}).get("updated"), r.mock
    if cat == "confluence_page":
        r = await t.call("confluence.get_page", {"page_id": s["external_id"]})
        if not r.ok:
            return {"status": "failed", "extractor": "none", "sections": [], "warnings": [r.error]}, None, r.mock
        return await w.run_cpu(ex.extract_confluence, r.data), str((r.data.get("version") or {}).get("number")), r.mock
    if cat == "attachment":
        r = await file_of(ctx.container, ctx.run_id, s)
        if not r.ok:
            return {"status": "failed", "extractor": "none", "sections": [], "warnings": [r.error]}, None, r.mock
        res = await w.run_cpu(ex.extract_bytes, r.data["base64"], r.data.get("mime") or s.get("mime") or "", s["title"])
        res = await scans.complete(ctx.container, base64.b64decode(r.data["base64"]), res, lambda text: ctx.item(s["id"], s["title"], "working", text))
        return res, s.get("version"), r.mock
    if cat == "meeting":
        from app.requirements.meetings import read_meeting
        with ctx.container.session_factory() as db:
            return read_meeting(db, s)
    return {"status": "unsupported", "extractor": "none", "sections": [],
            "warnings": [f"{s['title']} is listed as a reference; its content cannot be read here."]}, None, False


async def run(ctx: StageContext) -> StageOutcome:
    c = ctx.container
    with c.session_factory() as db:
        b = approved(db, ctx.run_id, "source")
        if b is None:
            raise StageFailed("There is no approved source baseline. Approve it at Gate A (step 7).")
        baseline_id, snap = b.id, b.snapshot
        # one without text is read again: it may be a scan from before OCR was installed
        done_ids = {d.source_id or d.postman_id for d in db.scalars(select(SourceDocument).where(
            SourceDocument.run_id == ctx.run_id, SourceDocument.baseline_id == b.id,
            SourceDocument.status.in_(("extracted", "needs_review")))) if d.sections}
        # drop earlier failures and other baselines' output; successful ones for this baseline are kept
        for d in db.scalars(select(SourceDocument).where(SourceDocument.run_id == ctx.run_id)):
            if d.baseline_id != b.id or (d.source_id or d.postman_id) not in done_ids:
                db.delete(d)
        db.commit()
        kept = db.scalars(select(SourceDocument.code).where(SourceDocument.run_id == ctx.run_id)).all()
        next_code = max((int(k[1:]) for k in kept), default=0) + 1
        source_meta = {s.id: (s.ref, s.mime, (s.meta or {})) for s in db.scalars(select(Source).where(Source.run_id == ctx.run_id))}

    jobs = []
    for f in snap["features"]:
        for s in f["sources"]:
            if s["id"] not in done_ids:
                ref, mime, meta = source_meta.get(s["id"], (s["ref"], None, {}))
                jobs.append(("source", f, {**s, "ref": meta.get("download_path") or ref, "mime": mime}))
        for p in f["postman"]:
            if p["id"] not in done_ids:
                jobs.append(("postman", f, p))
    total = len(jobs)
    ctx.progress(f"Reading {total} source(s) for {len(snap['features'])} feature(s)"
                 + (f"; {len(done_ids)} already extracted are kept" if done_ids else ""), pct=3)
    for kind, f, s in jobs:
        ctx.item(s["id"], s.get("title") or s.get("name"), "queued", f["label"])
    done = 0
    codes: dict[str, str] = {}

    async def one(job):
        nonlocal done, next_code
        kind, f, s = job
        title = s.get("title") or s.get("name")
        ctx.item(s["id"], title, "working", "reading")
        if kind == "postman":
            with c.session_factory() as db:
                pc = db.get(PostmanCollection, s["id"])
                reqs = operations_of(pc.content) if pc else []
                if pc and swagger.is_spec(pc.content):
                    feature = db.get(Feature, f["feature_id"])
                    mine = reqs if pc.feature_id or master.is_topic(db, feature) else swagger.about(reqs, terms_for(feature.name, *jira_keys(feature)))
                    reqs = [swagger.outline(pc.content, reqs, mine), *mine]
            res, version, mock = await c.workers.run_cpu(ex.extract_postman, reqs), s["sha256"], s.get("mock", False)
        else:
            res, version, mock = await read_source(ctx, s)
        drift = kind == "source" and s.get("version") and version and str(version) != str(s["version"])
        if drift:
            res["warnings"].append(f"Changed since Gate A (version {s['version']} approved, {version} now). The "
                                   "current content was read; review whether the baseline needs re-approval.")
            if res["status"] == "extracted":
                res["status"] = "needs_review"
        code = codes.setdefault(s["id"], f"D{next_code}")
        if code == f"D{next_code}":
            next_code += 1
        sections = [{"id": f"{code}#{i}", **sec} for i, sec in enumerate(res["sections"], 1)]
        with c.session_factory() as db:
            db.add(SourceDocument(run_id=ctx.run_id, baseline_id=baseline_id, feature_id=f["feature_id"],
                                  source_id=s["id"] if kind == "source" else None,
                                  postman_id=s["id"] if kind == "postman" else None, code=code, title=title,
                                  kind=s.get("category", "postman"), doc_type=s.get("doc_type", "api_spec"),
                                  status=res["status"], extractor=res["extractor"], sections=sections,
                                  text_chars=sum(len(x["text"]) for x in sections), warnings=res["warnings"],
                                  mock=bool(mock)))
            db.commit()
        done += 1
        state = {"extracted": "done", "needs_review": "warning"}.get(res["status"], "failed")
        detail = (f"{len(sections)} section(s) via {res['extractor']}" if sections else
                  (res["warnings"][0] if res["warnings"] else res["status"]))
        ctx.item(s["id"], title, state, detail, pct=5 + 92 * done / max(total, 1))
        return res["status"]

    results = await c.workers.map_isolated(jobs, one)
    statuses = [r.value if r.ok else "failed" for r in results]
    for r in results:
        if not r.ok:
            ctx.item(r.item[2]["id"], r.item[2].get("title") or r.item[2].get("name"), "failed", r.error)
    with c.session_factory() as db:
        docs = list(db.scalars(select(SourceDocument).where(SourceDocument.run_id == ctx.run_id)))
    counts = {k: sum(1 for d in docs if d.status == k) for k in ("extracted", "needs_review", "unsupported", "failed")}
    if docs and not (counts["extracted"] + counts["needs_review"]):
        raise StageFailed("No source could be read. Check the integrations and retry.", {"counts": counts})
    per_feature_empty = [f["label"] for f in snap["features"]
                         if not any(d.feature_id == f["feature_id"] and d.sections for d in docs)]
    warnings = []
    if counts["needs_review"]:
        warnings.append(f"{counts['needs_review']} source(s) need a check: text read from a scan or image, or content changed "
                        "since Gate A.")
    if counts["failed"]:
        warnings.append(f"{counts['failed']} source(s) could not be read. Retry this step to try them again.")
    if counts["unsupported"]:
        warnings.append(f"{counts['unsupported']} source(s) are in formats that cannot be read; they stay as references.")
    if per_feature_empty:
        warnings.append("No readable text for: " + ", ".join(per_feature_empty) + ". Step 9 will have nothing to use.")
    return StageOutcome(output={"baseline_id": baseline_id, "documents": len(docs), "counts": counts,
                                "sections": sum(len(d.sections) for d in docs), "new_this_run": len(statuses)},
                        warnings=warnings)
