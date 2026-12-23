"""Meetings as a source of requirements.

Meetings are recorded in Delivery (app/delivery/meetings.py). Their requirement lines and open questions are found by the rules of
app/requirements/meeting_rules.py. In step 6 of a run (mainly a requirements run) meetings of the same project can be chosen as sources,
for one feature or for every feature of the run. A chosen meeting is a Source of category "meeting" and doc_type "meeting"
(external_id "meeting:<id>", version = the first 12 characters of the SHA-256 of its notes). Step 8 reads its notes into one section per
line, with the heading "<title> <date>, line N (speaker)", so that a citation points at the line. Step 9 turns its requirement lines into
requirements of high confidence that cite these lines (requirement_rules.from_meeting), adds its open questions, and reports
contradictions with Jira and Confluence as conflicts for Gate B.
"""
from __future__ import annotations

import hashlib

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.delivery.meetings import with_requirements
from app.delivery.models import DiMeeting
from app.domain.features import in_scope, label
from app.models import Source
from app.requirements import meeting_rules

CATEGORY = DOC_TYPE = "meeting"


def version_of(m: DiMeeting) -> str:
    return hashlib.sha256((m.notes or "").encode()).hexdigest()[:12]


def title_of(m: DiMeeting) -> str:
    return f"Meeting {m.title} {m.held_on.isoformat()}"[:500]


def sections_of(m: DiMeeting) -> list[dict]:
    """One section per line that has text. `line` is its number in the notes."""
    out = []
    for n, line in enumerate((m.notes or "").splitlines(), start=1):
        if not line.strip():
            continue
        who, _ = meeting_rules._split_speaker(line)
        out.append({"heading": f"{title_of(m)}, line {n}" + (f" ({who})" if who else ""), "text": line.strip(), "page": None, "line": n})
    return out


def read_meeting(db: Session, s: dict) -> tuple[dict, str | None, bool]:
    """Step 8: (extraction result, current version, mock) of a meeting source."""
    m = db.get(DiMeeting, str(s["external_id"]).removeprefix("meeting:"))
    if m is None:
        return {"status": "failed", "extractor": "none", "sections": [], "warnings": [f"{s['title']} was deleted in Delivery."]}, None, False
    secs = sections_of(m)
    if not secs:
        return {"status": "failed", "extractor": "none", "sections": [], "warnings": [f"{s['title']} has no notes."]}, version_of(m), False
    return {"status": "extracted", "extractor": "meeting-notes", "sections": secs, "warnings": []}, version_of(m), False


def _meeting_view(m: DiMeeting) -> dict:
    ex = with_requirements(m)
    return {"id": m.id, "title": m.title, "kind": m.kind, "held_on": m.held_on.isoformat(), "attendees": m.attendees or [], "source": m.source,
            "requirements": len(ex.get("requirements") or []), "questions": len(ex.get("questions") or [])}


def run_sources(db: Session, project_id: str, run_id: str) -> dict:
    """The meetings of the project and, for each, the features of the run it is a source of."""
    feats = list(in_scope(db, run_id))
    fids = {f.id for f in feats}
    chosen: dict[str, list[str]] = {}
    for s in db.scalars(select(Source).where(Source.run_id == run_id, Source.category == CATEGORY)):
        if s.feature_id in fids and s.included:
            chosen.setdefault(s.external_id.removeprefix("meeting:"), []).append(s.feature_id)
    rows = []
    for m in db.scalars(select(DiMeeting).where(DiMeeting.project_id == project_id).order_by(DiMeeting.held_on.desc(), DiMeeting.created_at.desc())):
        mine = sorted(set(chosen.get(m.id, [])))
        rows.append({**_meeting_view(m), "feature_ids": mine, "all_features": bool(fids) and set(mine) == fids, "chosen": bool(mine)})
    return {"features": [{"id": f.id, "label": label(f)} for f in feats], "meetings": rows}


def choose(db: Session, project_id: str, run_id: str, meeting_ids: list[str], feature_id: str | None, actor: str) -> dict:
    """The chosen meetings become the meeting sources of one feature (feature_id) or of every feature of the run; meeting sources
    not in the list are removed there. Returns what changed."""
    feats = list(in_scope(db, run_id))
    if feature_id is not None:
        feats = [f for f in feats if f.id == feature_id]
        if not feats:
            raise HTTPException(404, "That feature is not in this run, or it is set to Skip.")
    if not feats:
        raise HTTPException(409, "The run has no features to give sources to.")
    wanted = list(dict.fromkeys(meeting_ids))
    meetings = {m.id: m for m in db.scalars(select(DiMeeting).where(DiMeeting.project_id == project_id, DiMeeting.id.in_(wanted or [""])))}
    if missing := [i for i in wanted if i not in meetings]:
        raise HTTPException(404, f"Meeting(s) not found in this project: {', '.join(missing[:5])}.")
    added, removed = 0, 0
    for f in feats:
        have = {s.external_id.removeprefix("meeting:"): s for s in db.scalars(select(Source).where(Source.feature_id == f.id, Source.category == CATEGORY))}
        for mid, s in have.items():
            if mid not in meetings:
                db.delete(s)
                removed += 1
        for mid in wanted:
            m = meetings[mid]
            if mid in have:
                s = have[mid]
                s.included, s.status, s.title, s.version = True, "available", title_of(m), version_of(m)
                continue
            db.add(Source(run_id=run_id, feature_id=f.id, category=CATEGORY, doc_type=DOC_TYPE, title=title_of(m), ref=f"meeting:{m.id}",
                          external_id=f"meeting:{m.id}", version=version_of(m), mime="text/plain", size=len(m.notes or ""), verification="verified",
                          relation=f"Meeting chosen by {actor}", status="available", included=True, origin="manual", mock=False,
                          meta={"meeting_id": m.id, "held_on": m.held_on.isoformat(), "kind": m.kind}))
            added += 1
    db.flush()
    return {"added": added, "removed": removed, "features": [f.id for f in feats]}


def project_meetings(db: Session, project_id: str, limit: int = 200) -> dict:
    """Meetings of the project, newest first, with their requirement lines and open questions."""
    out = []
    total_r = total_q = 0
    for m in db.scalars(select(DiMeeting).where(DiMeeting.project_id == project_id).order_by(DiMeeting.held_on.desc(), DiMeeting.created_at.desc())
                        .limit(max(1, min(limit, 1000)))):
        ex = with_requirements(m)
        reqs, qs = ex.get("requirements") or [], ex.get("questions") or []
        total_r += len(reqs)
        total_q += len(qs)
        out.append({**_meeting_view(m), "requirement_lines": reqs, "question_lines": qs})
    return {"meetings": out, "counts": {"meetings": len(out), "requirements": total_r, "questions": total_q}}
