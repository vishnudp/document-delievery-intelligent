"""The feature master: one lasting record per feature of a project, shared by all its runs.

A run works on its own `Feature` rows; each points to a master feature. Document versions belong to the master
feature, so a document's version number keeps counting when the feature is documented again in another run.
Category "product" is a feature (usually a Jira issue); "other" is a platform topic such as System Architecture.
"""
from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain import menu
from app.imports.parser import canon_name
from app.models import DocumentVersion, Feature, ImportEntry, MasterFeature, PipelineRun


TOPICS = ("Platform Overview", "System Architecture", "Data Pipeline", "Monitoring")


def quarters(*texts: str | None) -> list[str]:
    """The quarters named in the first text that names any: "Q7 | Event Hub" gives Q7."""
    for t in texts:
        found = {int(n) for n in re.findall(r"(?<![A-Za-z0-9])Q\s?-?(\d{1,2})(?!\d)", t or "", re.I)} - {0}
        if found:
            return [f"Q{n}" for n in sorted(found)]
    return []


def seed(db: Session, ws_id: str) -> None:
    """The topics every project starts with."""
    for t in TOPICS:
        ensure(db, ws_id, None, t, "other")


def find(db: Session, ws_id: str, key: str | None, name: str | None) -> MasterFeature | None:
    q = select(MasterFeature).where(MasterFeature.workspace_id == ws_id)
    if key:
        return db.scalar(q.where(MasterFeature.jira_key == key))
    canon = canon_name(name or "")
    return db.scalar(q.where(MasterFeature.canon == canon, MasterFeature.jira_key.is_(None))) if canon else None


def ensure(db: Session, ws_id: str, key: str | None, name: str, category: str = "product", actor: str = "system",
           releases: list[str] = ()) -> MasterFeature:
    m = find(db, ws_id, key, name)
    if m is None:
        m = MasterFeature(workspace_id=ws_id, name=name[:300], canon=canon_name(name)[:300], category=category, jira_key=key,
                          counters={}, releases=[], created_by=actor)
        db.add(m)
        db.flush()
    elif key and name and m.name != name:   # the title changed in Jira
        m.name, m.canon = name[:300], canon_name(name)[:300]
    if category == "product" and (new := set(releases or quarters(name)) - set(m.releases or [])):
        m.releases = sorted({*(m.releases or []), *new}, key=lambda r: int(r[1:]))
    return m


def link_run(db: Session, run_id: str) -> None:
    """Point every resolved feature of a run to its master feature, adding the ones that are new."""
    ws_id = db.get(PipelineRun, run_id).workspace_id
    left = set()
    for f in db.scalars(select(Feature).where(Feature.run_id == run_id, Feature.resolution.in_(("resolved", "manual")))):
        if f.name or f.jira_key:
            titles = [q for i in f.jira_issues or [] for q in quarters(i["summary"])]
            m = (_without_jira(db, ws_id, f) if f.files_only else None) or ensure(
                db, ws_id, f.jira_key, f.name or f.jira_key, releases=titles or quarters(f.name, " ".join(f.fix_versions or [])))
            left |= {f.master_id} - {None, m.id}
            f.master_id, m.files_only = m.id, f.files_only
            if f.jira_issues:
                m.jira_issues = f.jira_issues   # a later run starts with the same issues
    db.flush()
    for mid in left:   # the first match, replaced by another choice: not kept in the list unless something uses it
        m = db.get(MasterFeature, mid)
        used = db.scalar(select(Feature.id).where(Feature.master_id == mid).limit(1)) or db.scalar(
            select(DocumentVersion.id).where(DocumentVersion.master_id == mid).limit(1))
        if m and not used and m.created_by == "system" and m.category == "product":
            menu.lift(db, m)
            db.delete(m)


def _without_jira(db: Session, ws_id: str, f: Feature) -> MasterFeature | None:
    """A feature that uses files only has no Jira key in the run, but stays the same feature as before."""
    if f.master_id:
        return db.get(MasterFeature, f.master_id)
    keys = [e.jira_key for e in db.scalars(select(ImportEntry).where(ImportEntry.id.in_(f.entry_ids or []))) if e.jira_key]
    return next((m for k in keys if (m := find(db, ws_id, k, None))), None) or db.scalar(select(MasterFeature).where(
        MasterFeature.workspace_id == ws_id, MasterFeature.canon == canon_name(f.name or ""), MasterFeature.files_only.is_(True)).limit(1))


def is_topic(db: Session, f: Feature) -> bool:
    """A platform topic, or anything documented without Jira: described as a system, not as one feature."""
    m = db.get(MasterFeature, f.master_id) if f.master_id else None
    return (m is not None and m.category == "other") or bool(db.get(PipelineRun, f.run_id).quick)


def topic_names(db: Session, ws_id: str) -> set[str]:
    return set(db.scalars(select(MasterFeature.canon).where(MasterFeature.workspace_id == ws_id, MasterFeature.category == "other")))


def next_version(db: Session, master_id: str, doc_key: str, at_least: int) -> int:
    """The next version of a document of this feature. Numbers of deleted versions are not used again."""
    m = db.get(MasterFeature, master_id)
    n = max(at_least, (m.counters or {}).get(doc_key, 0) + 1)
    m.counters = {**(m.counters or {}), doc_key: n}
    return n
