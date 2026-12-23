"""Features that use uploaded files instead of Jira and Confluence.

The choice is made for each feature, or for all at once: in step 2 (on the entries of the import), in step 3 or in step 6. It is kept on
the feature master, so a later run starts with it. A feature that uses files only has no Jira keys in the run. Its master feature keeps
them, so its document versions go on counting, and Jira can be switched on again without choosing the issues anew.
"""
from __future__ import annotations

import shutil

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.storage import run_dir
from app.imports.parser import canon_name
from app.models import Feature, ImportEntry, MasterFeature, PipelineRun, Source

NOTE = "Uses uploaded files only. Jira and Confluence are not read."
NO_JIRA = {"jira_key": None, "jira_issues": [], "issue_type": None, "jira_status": None, "fix_versions": [], "parent_key": None,
           "jira_updated": None, "url": None, "candidates": [], "mock": False}


def is_upload(s: Source) -> bool:
    return s.external_id.startswith("upload:")


def remembered(db: Session, ws_id: str) -> tuple[set[str], set[str]]:
    """Jira keys and names of the features that used files only before."""
    rows = db.execute(select(MasterFeature.jira_key, MasterFeature.canon).where(MasterFeature.workspace_id == ws_id, MasterFeature.files_only.is_(True))).all()
    return {k for k, _ in rows if k}, {n for _, n in rows}


def is_remembered(known: tuple[set[str], set[str]], key: str | None, name: str | None) -> bool:
    return key in known[0] if key else bool(name) and canon_name(name) in known[1]


def keep(db: Session, f: Feature) -> None:
    """Remember the choice: for running step 3 again, and for later runs."""
    for e in db.scalars(select(ImportEntry).where(ImportEntry.id.in_(f.entry_ids or []))):
        e.files_only = f.files_only
    if m := db.get(MasterFeature, f.master_id) if f.master_id else None:
        m.files_only = f.files_only


def switch_on(db: Session, f: Feature) -> None:
    """From now on only files. What discovery found in Jira and Confluence is taken out; links and files that people added stay."""
    f.files_only = True
    for k, v in NO_JIRA.items():
        setattr(f, k, v)
    if f.resolution != "excluded":
        f.name, f.resolution = f.name or f.input_label, "manual"
    f.notes = [NOTE]
    for s in db.scalars(select(Source).where(Source.feature_id == f.id, Source.origin == "discovered")):
        db.delete(s)
    keep(db, f)


def uploads(db: Session, feature_id: str) -> list[Source]:
    return [s for s in db.scalars(select(Source).where(Source.feature_id == feature_id, Source.category == "attachment").order_by(Source.title)) if is_upload(s)]


def bring_uploads(db: Session, f: Feature) -> int:
    """A feature that uses files only starts a new run with the files of its last run."""
    if not f.files_only or not f.master_id or uploads(db, f.id):
        return 0
    before = db.scalars(select(Feature).join(PipelineRun, PipelineRun.id == Feature.run_id).where(
        Feature.master_id == f.master_id, Feature.run_id != f.run_id).order_by(PipelineRun.created_at.desc())).all()
    for old in before:
        n = 0
        for s in uploads(db, old.id):
            name = s.external_id[7:]
            path = run_dir(old.run_id, "uploads") / name
            if not path.is_file():
                continue
            shutil.copyfile(path, run_dir(f.run_id, "uploads") / name)
            db.add(Source(run_id=f.run_id, feature_id=f.id, origin="manual", **{k: getattr(s, k) for k in (
                "category", "doc_type", "title", "ref", "external_id", "version", "mime", "size", "verification", "relation", "status", "included", "mock", "meta")}))
            n += 1
        if n:
            db.flush()
            return n
    return 0
