"""Step 19: detect source changes after approval and work out which documents they affect.

A change counts only if it touches evidence the documents actually used:
* Jira or Confluence: the page or issue is re-read and compared section by section with what was extracted;
  it is relevant when a section that a requirement or document cites changed (or new text appeared);
* code: the pinned commit is compared with the branch head; relevant when an analysed file changed;
* a pinned commit that no longer exists (force push) or a source that disappeared is reported as missing.
Affected documents are found by following citations, then marked stale. Published documents stay as they are.
"""
from __future__ import annotations

import hashlib
import re
import uuid

from sqlalchemy import select

from app.domain import extract as ex
from app.domain.baselines import approved
from app.models import Analysis, DocumentVersion, Feature, PipelineRun, SourceChangeEvent, SourceDocument


def _h(t: str) -> str:
    return hashlib.sha256(re.sub(r"\s+", " ", t).strip().encode()).hexdigest()


def _section_changes(old_doc: SourceDocument | None, new_sections: list[dict]) -> tuple[list[str], bool]:
    """(ids of old sections whose text changed or vanished, whether new text appeared)."""
    if old_doc is None:
        return [], bool(new_sections)
    new_hashes = {_h(s["text"]) for s in new_sections}
    old_hashes = {_h(s["text"]) for s in old_doc.sections}
    changed = [s["id"] for s in old_doc.sections if _h(s["text"]) not in new_hashes]
    return changed, bool(new_hashes - old_hashes)


def _affected(db, run_id: str, fid: str, ids: set[str], req_snapshot: dict | None) -> list[dict]:
    reqs = set()
    if req_snapshot:
        rf = next((f for f in req_snapshot["features"] if f["feature_id"] == fid), {"requirements": []})
        for r in rf["requirements"]:
            if set(r.get("citations", [])) & ids:
                reqs.add(f"REQ:{r['req_id']}")
    out = []
    for v in db.scalars(select(DocumentVersion).where(DocumentVersion.run_id == run_id, DocumentVersion.feature_id == fid,
                                                      DocumentVersion.is_latest.is_(True))):
        hit = set(v.citations) & (ids | reqs)
        if hit:
            out.append({"code": v.code, "title": v.title, "version_id": v.id,
                        "reason": f"cites {', '.join(sorted(hit)[:4])}{'…' if len(hit) > 4 else ''}"})
    return out


async def run_check(container, run_id: str, progress=None) -> dict:
    say = progress or (lambda *a, **k: None)
    t = container.tools
    check_id = str(uuid.uuid4())
    found: list[dict] = []
    with container.session_factory() as db:
        src, req = approved(db, run_id, "source"), approved(db, run_id, "requirement")
        if src is None:
            return {"check_id": check_id, "events": 0, "relevant": 0, "note": "No approved source baseline."}
        ws_id = db.get(PipelineRun, run_id).workspace_id
        feats = src.snapshot["features"]
    for i, fs in enumerate(feats, 1):
        fid, label = fs["feature_id"], fs["label"]
        say(fid, label, "working", "checking sources")
        with container.session_factory() as db:
            docs = {d.source_id: d for d in db.scalars(select(SourceDocument).where(
                SourceDocument.run_id == run_id, SourceDocument.feature_id == fid, SourceDocument.source_id.is_not(None)))}
            a = db.scalar(select(Analysis).where(Analysis.run_id == run_id, Analysis.feature_id == fid))
            f = db.get(Feature, fid)
        events = []
        for s in fs["sources"]:
            if s["category"] == "jira_issue":
                r = await t.call("jira.get_issue", {"key": s["external_id"]})
                if not r.ok:
                    events.append(dict(kind="jira", ref=s["external_id"], title=s["title"], old=s.get("version"), new=None,
                                       verdict="missing", detail=f"The issue can no longer be read: {r.error}", ids=set()))
                    continue
                new_v = r.data.get("fields", {}).get("updated")
                if new_v == s.get("version"):
                    continue
                new_secs = ex.extract_jira_issue(r.data)["sections"]
            elif s["category"] == "confluence_page":
                r = await t.call("confluence.get_page", {"page_id": s["external_id"]})
                if not r.ok:
                    events.append(dict(kind="confluence", ref=s["ref"], title=s["title"], old=s.get("version"), new=None,
                                       verdict="missing", detail=f"The page can no longer be read: {r.error}", ids=set()))
                    continue
                new_v = str((r.data.get("version") or {}).get("number"))
                if new_v == str(s.get("version")):
                    continue
                new_secs = ex.extract_confluence(r.data)["sections"]
            else:
                continue
            changed, added = _section_changes(docs.get(s["id"]), new_secs)
            kind = "jira" if s["category"] == "jira_issue" else "confluence"
            if s.get("version") in (None, "None") and not (changed or added):
                continue  # no version was recorded at approval; the content is unchanged, so nothing to report
            if changed or added:
                detail = (f"Version {s.get('version')} → {new_v}. "
                          + (f"{len(changed)} cited section(s) changed: {', '.join(changed[:5])}. " if changed else "")
                          + ("New text was added. " if added else ""))
                events.append(dict(kind=kind, ref=s["ref"], title=s["title"], old=s.get("version"), new=new_v,
                                   verdict="relevant", detail=detail.strip(),
                                   ids=set(changed) or {sec["id"] for sec in (docs.get(s["id"]).sections if docs.get(s["id"]) else [])},
                                   evidence={"changed_sections": changed, "new_text": added}))
            else:
                events.append(dict(kind=kind, ref=s["ref"], title=s["title"], old=s.get("version"), new=new_v,
                                   verdict="not_relevant", detail=f"Version {s.get('version')} → {new_v}, but no extracted "
                                   "text changed (for example only the status or a comment).", ids=set()))
        for r in fs["repositories"]:
            if not r["included"] or not r.get("sha"):
                continue
            pinned = await t.call("git.get_commit", {"repo": r["repo"], "ref": r["sha"]})
            if not pinned.ok:
                events.append(dict(kind="code", ref=f"{r['repo']}@{r['sha'][:10]}", title=r["repo"], old=r["sha"], new=None,
                                   verdict="missing", detail="The pinned commit no longer exists (history was rewritten). "
                                   "The documents still record it; choose a new commit in an update run.", ids=set()))
                continue
            head = await t.call("git.get_commit", {"repo": r["repo"], "ref": r["branch"]})
            if not head.ok or head.data["sha"] == r["sha"]:
                pass
            else:
                cmp = await t.call("git.compare", {"repo": r["repo"], "base": r["sha"], "head": head.data["sha"]})
                files = [x["path"] for x in (cmp.data or {}).get("files", [])] if cmp.ok else []
                analysed = {x["path"]: x for x in (a.files if a else []) if x["repo"] == r["repo"]}
                hit = [p for p in files if p in analysed]
                if hit:
                    ids = {sec["id"] for p in hit for sec in analysed[p]["sections"]}
                    ids |= {f"API:{e['method']} {e['path']}" for e in (a.endpoints if a else [])
                            if e["repo"] == r["repo"] and e["file"] in hit}
                    events.append(dict(kind="code", ref=f"{r['repo']}:{r['branch']}", title=r["repo"], old=r["sha"],
                                       new=head.data["sha"], verdict="relevant",
                                       detail=f"{len(files)} file(s) changed on {r['branch']} since the pinned commit; "
                                              f"{len(hit)} {'was' if len(hit) == 1 else 'were'} analysed for this feature: {', '.join(hit)}.",
                                       ids=ids, evidence={"files": files, "analysed": hit}))
                else:
                    events.append(dict(kind="code", ref=f"{r['repo']}:{r['branch']}", title=r["repo"], old=r["sha"],
                                       new=head.data["sha"], verdict="not_relevant",
                                       detail=f"{len(files)} file(s) changed on {r['branch']} ({', '.join(files[:3])}), none of "
                                              "them used for this feature's documents.", ids=set(),
                                       evidence={"files": files}))
        with container.session_factory() as db:
            n_rel = 0
            for e in events:
                dup = db.scalar(select(SourceChangeEvent).where(
                    SourceChangeEvent.run_id == run_id, SourceChangeEvent.feature_id == fid,
                    SourceChangeEvent.ref == e["ref"], SourceChangeEvent.new_fingerprint == e["new"],
                    SourceChangeEvent.status.in_(("open", "queued", "dismissed"))))
                if dup:
                    continue
                affected = _affected(db, run_id, fid, e["ids"], req.snapshot if req else None) if e["ids"] else []
                db.add(SourceChangeEvent(workspace_id=ws_id, run_id=run_id, feature_id=fid, check_id=check_id,
                                         source_kind=e["kind"], ref=e["ref"], title=e["title"],
                                         old_fingerprint=str(e["old"]) if e["old"] else None,
                                         new_fingerprint=str(e["new"]) if e["new"] else None, verdict=e["verdict"],
                                         detail=e["detail"], evidence=e.get("evidence", {}),
                                         affected_docs=[{k: d[k] for k in ("code", "title", "reason")} for d in affected]))
                for d in affected:
                    v = db.get(DocumentVersion, d["version_id"])
                    v.stale = True
                    v.stale_reasons = [*v.stale_reasons, {"ref": e["ref"], "detail": e["detail"][:300], "check_id": check_id}]
                n_rel += e["verdict"] in ("relevant", "missing")
                found.append(e)
            db.commit()
        rel = [e for e in events if e["verdict"] in ("relevant", "missing")]
        say(fid, label, "warning" if rel else "done",
            f"{len(rel)} change(s) affect the documents, {len(events) - len(rel)} do not" if events else "no changes",
            pct=5 + 90 * i / len(feats))
    return {"check_id": check_id, "events": len(found),
            "relevant": sum(1 for e in found if e["verdict"] in ("relevant", "missing"))}
