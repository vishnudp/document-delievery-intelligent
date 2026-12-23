"""The document "User Manual/Gap Analysis with Playwright". A person adds it; no step of the pipeline runs, no model is asked and no other document changes.

It is the newest User manual of the feature, when there is one, with the screens of the running portal put into it. The User
manual itself stays as it is. The last GAP analysis with Playwright is a part of it."""
from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain import catalog, docbuild, ui_check
from app.domain.validate_docs import markdown_issues
from app.models import DocumentVersion, Feature, UiExploration
from app.pipeline.gap_check import baselines, state_of
from app.pipeline.handlers.stage13_generate import fp, refresh_overview, save_version

CODE = catalog.MANUAL_UI
FIRST = ("about", "getting_started", "journey")       # of the User manual, before the screens


def text_of(db: Session, f: Feature) -> DocumentVersion | None:
    """The newest User manual of this feature, also from another run."""
    same = DocumentVersion.master_id == f.master_id if f.master_id else DocumentVersion.feature_id == f.id
    rows = db.scalars(select(DocumentVersion).where(same, DocumentVersion.code == "I", DocumentVersion.run_id == f.run_id, DocumentVersion.is_latest.is_(True))).all() or \
        db.scalars(select(DocumentVersion).where(same, DocumentVersion.code == "I").order_by(DocumentVersion.version.desc()).limit(1)).all()
    return rows[0] if rows else None


def _usable(old: DocumentVersion) -> list[dict]:
    """Its written parts. What it marks as not stated is left out: the screens are here instead."""
    out = []
    for s in old.content.get("sections", []):
        blocks = [b for b in s.get("blocks", []) if b.get("text") != "UNKNOWN"]
        if blocks:
            out.append({**s, "blocks": blocks})
    return out


def _gap(db: Session, run_id: str, fid: str) -> dict:
    src, req = baselines(db, run_id)
    if not src or not req or not any(f["feature_id"] == fid for f in src.snapshot["features"]):
        return ui_check.gap_section([], None)
    st = state_of(db, run_id, fid)
    return ui_check.gap_section(st.items, st.row.ui if st.row else None)


def create(db: Session, run_id: str, fid: str, actor: str, docs_path: str, known: tuple = (set(), set(), set(), False)) -> DocumentVersion:
    """A new draft from the screens that were read last. ValueError when there are none. `known`: what the check of
    the text compares it with (requirements, rejected ones, endpoints, whether there is code)."""
    f, row = db.get(Feature, fid), db.scalar(select(UiExploration).where(UiExploration.run_id == run_id, UiExploration.feature_id == fid))
    if not row or not ui_check.opened(row.pages):
        raise ValueError("No screen of the portal was read yet.")
    cat, old = catalog.for_run(db, run_id), text_of(db, f)
    name = f.name or f.jira_key or "Feature"
    gaps = _gap(db, run_id, fid)
    screens = [*ui_check.manual_sections(row.pages), gaps]
    seen = f"Screens of the running portal, opened with Playwright on {row.read_at:%d %B %Y}."
    feature = {"name": f.name, "jira_key": f.jira_key, "existing_docs": f.existing_docs, "action": f.action}
    content = {"path": docbuild.site_path(feature, CODE, docs_path, cat), "screens_at": row.read_at.isoformat(), "text_from": old and {"id": old.id, "version": old.version}}
    edited = old if old is not None and old.origin == "human" else None
    if old is None or edited:
        content |= {"provenance": seen, "sections": screens, "citation_labels": {}}
    else:
        mine = _usable(old)
        content |= {"provenance": f"{seen} The text comes from version {old.version} of the User manual.",
                    "sections": [*(s for s in mine if s["key"] in FIRST), *screens[:-2], *(s for s in mine if s["key"] not in FIRST), *screens[-2:]],
                    "citation_labels": old.content.get("citation_labels", {})}
    title = cat.document_title(name, CODE)
    v = save_version(db, run_id, fid, CODE, title, content, old.models if old else [], fp(CODE, row.read_at, old.id if old else None, gaps), origin="system", actor=actor)
    drawn = {d["key"]: d for d in (old.diagrams if old else []) or [] if d.get("svg") and old.run_id == run_id}
    v.diagrams = [drawn.get(d["key"], d) for d in v.diagrams]
    files = {d["key"]: f"diagrams/{d['svg']}" for d in v.diagrams if d.get("svg")}
    if edited:      # a person's own wording stays, and the screens follow it
        part = docbuild.render("x", {"sections": screens}).split("\n", 1)[1].strip()
        body = re.sub(r"\A# [^\n]*", lambda _: f"# {title}", edited.markdown)
        cut = re.search(r"^---\n\n\[\^\d+\]:", body, re.M)
        v.markdown = (body[:cut.start()] + part + "\n\n" + body[cut.start():]) if cut else body.rstrip() + "\n\n" + part + "\n"
        v.diagrams = [*(d for d in edited.diagrams or [] if edited.run_id == run_id), *v.diagrams]
    else:
        v.markdown = docbuild.render(title, content, files)
    v.issues = markdown_issues(v.markdown, *known)
    db.flush()
    refresh_overview(db, run_id, fid, docs_path)
    return v
