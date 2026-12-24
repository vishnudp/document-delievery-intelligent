"""Immutable baselines approved at gates. Later steps read only from an approved baseline, never from live data."""
from __future__ import annotations

import hashlib
import json

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain import catalog, master
from app.domain.expectations import expectations
from app.domain.features import in_scope, label
from app.models import (Baseline, FeatureRepo, MissingSourceAck, PostmanCollection, Repository, Requirement,
                        RequirementSet, Source)


def fingerprint(snapshot: dict) -> str:
    return hashlib.sha256(json.dumps(snapshot, sort_keys=True, default=str).encode()).hexdigest()


def source_snapshot(db: Session, run_id: str) -> dict:
    feats = []
    cat = catalog.for_run(db, run_id)
    for f in in_scope(db, run_id):
        srcs = list(db.scalars(select(Source).where(Source.feature_id == f.id)))
        frs = list(db.scalars(select(FeatureRepo).where(FeatureRepo.feature_id == f.id)))
        pms = list(db.scalars(select(PostmanCollection).where(PostmanCollection.run_id == run_id,
                                                              (PostmanCollection.feature_id == f.id) |
                                                              (PostmanCollection.feature_id.is_(None)))))
        acks = {a.expectation: a.reason for a in db.scalars(select(MissingSourceAck).where(MissingSourceAck.feature_id == f.id))}
        repos = []
        for fr in frs:
            r = db.get(Repository, fr.repo_id)
            repos.append({"repo": r.full_name, "kind": r.kind, "included": fr.included, "branch": fr.selected_branch,
                          "sha": fr.selected_sha, "commit_date": fr.commit_date, "method": fr.selection_method,
                          "rationale": fr.rationale, "mock": r.mock})
        feats.append({
            "feature_id": f.id, "label": label(f), "jira_key": f.jira_key, "name": f.name, "action": f.action,
            **({"jira_issues": f.jira_issues} if f.jira_issues else {}),
            "documents": f.documents, "existing_docs": f.existing_docs,
            "sources": [{"id": s.id, "category": s.category, "doc_type": s.doc_type, "title": s.title, "ref": s.ref,
                         "external_id": s.external_id, "version": s.version, "verification": s.verification,
                         "status": s.status, "origin": s.origin, "mock": s.mock}
                        for s in srcs if s.included],
            "excluded_sources": sum(1 for s in srcs if not s.included),
            "repositories": repos,
            "postman": [{"id": p.id, "name": p.name, "format": p.format, "sha256": p.sha256, "requests": p.request_count, "mock": p.mock}
                        for p in pms if p.included],
            "acknowledged_gaps": acks,
            "expectations": expectations(f, srcs, frs, pms, acks, cat, master.is_topic(db, f)),
        })
    return {"features": feats}


def requirement_snapshot(db: Session, run_id: str) -> dict:
    from app.requirements import clarify
    out = []
    for f in in_scope(db, run_id):
        rs = db.scalar(select(RequirementSet).where(RequirementSet.feature_id == f.id))
        reqs = db.scalars(select(Requirement).where(Requirement.feature_id == f.id).order_by(Requirement.req_id))
        out.append({"feature_id": f.id, "label": label(f),
                    "requirements": [{"req_id": r.req_id, "type": r.type, "statement": r.statement,
                                      "citations": r.citations, "status": r.status, "origin": r.origin,
                                      "acceptance_criteria": r.acceptance_criteria} for r in reqs
                                     if r.status != "rejected"],
                    "rejected": [r.req_id for r in db.scalars(select(Requirement).where(
                        Requirement.feature_id == f.id, Requirement.status == "rejected"))],
                    "conflicts": rs.conflicts if rs else [], "open_questions": rs.open_questions if rs else []})
        # Clarify open questions: answered questions are decisions now; kept only when there are any, so older snapshots stay the same
        if answers := clarify.for_snapshot(db, run_id, f.id):
            asked = {a["question"] for a in answers}
            out[-1]["open_questions"] = [q for q in out[-1]["open_questions"] if q not in asked]
            out[-1]["clarifications"] = answers
    return {"features": out}


def create_draft(db: Session, run_id: str, kind: str, snapshot: dict) -> Baseline:
    version = (db.scalar(select(func.max(Baseline.version)).where(Baseline.run_id == run_id,
                                                                    Baseline.kind == kind)) or 0) + 1
    for old in db.scalars(select(Baseline).where(Baseline.run_id == run_id, Baseline.kind == kind,
                                                 Baseline.status == "draft")):
        old.status = "superseded"
    b = Baseline(run_id=run_id, kind=kind, version=version, snapshot=snapshot, fingerprint=fingerprint(snapshot))
    db.add(b)
    db.flush()
    return b


def approved(db: Session, run_id: str, kind: str) -> Baseline | None:
    return db.scalar(select(Baseline).where(Baseline.run_id == run_id, Baseline.kind == kind,
                                            Baseline.status == "approved").order_by(Baseline.version.desc()))
