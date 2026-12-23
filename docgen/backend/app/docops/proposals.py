"""Documentation update proposals: created automatically, decided by a person, carried out by the pipeline.

Flow: a change is detected (a merged pull request, a drifting architecture, a broken API contract, …) → its impact is analysed
(app/docops/impact.py) → a proposal lists the affected documents and why → a person with the right to handle source changes
approves or rejects it → approving records the change for step 19 and starts an update run, which regenerates only the affected
documents; they are reviewed and approved at step 15 and published at step 17 like any other version. Nothing is regenerated
or published without these approvals.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.docops.models import DocCheck, DocProposal
from app.models import DocumentVersion, PipelineRun, SourceChangeEvent, StageRun
from app.pipeline import engine

OPEN = ("proposed",)
TRIGGERS = {"pull_request": "Merged pull request", "api_contract": "API contract", "architecture_drift": "Architecture drift",
            "tech_debt": "Technical debt", "manual": "Asked for", "source_change": "Source change"}


def fingerprint(*parts) -> str:
    return hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()[:40]


def propose(db: Session, workspace_id: str, run_id: str, trigger: str, title: str, detail: str, documents: list[dict],
            impact: dict | None = None, evidence: dict | None = None, source_ref: str = "", severity: str = "medium",
            key: str | None = None, actor: str = "system") -> DocProposal | None:
    """Records a proposal unless the same change was already proposed (open or decided). None when nothing is affected or it is
    a repeat. Does not commit."""
    if not documents:
        return None
    fp = fingerprint(workspace_id, run_id, trigger, key or source_ref or title)
    if db.scalar(select(DocProposal.id).where(DocProposal.workspace_id == workspace_id, DocProposal.fingerprint == fp)):
        return None
    p = DocProposal(workspace_id=workspace_id, run_id=run_id, trigger=trigger, source_ref=source_ref[:500], title=title[:500],
                    detail=detail, severity=severity, evidence=evidence or {}, impact=impact or {},
                    documents=[{k: d.get(k) for k in ("feature_id", "feature", "code", "title", "reason", "sections")} for d in documents],
                    fingerprint=fp, created_by=actor)
    db.add(p)
    engine.audit(db, "docops.proposed", workspace_id=workspace_id, run_id=run_id, actor=actor, trigger=trigger, title=title[:200],
                 documents=len(documents))
    return p


def from_check(db: Session, check: DocCheck, trigger: str, title: str, actor: str = "system") -> DocProposal | None:
    """A proposal for the documents the findings of a check affect (findings: [{severity, title, documents: [...]}])."""
    res = check.result or {}
    docs: dict[tuple, dict] = {}
    worst = "low"
    for f in res.get("findings", []):
        for d in f.get("documents", []):
            k = (d["feature_id"], d["code"])
            cur = docs.setdefault(k, {**d, "reason": d.get("reason") or f["title"], "sections": list(d.get("sections") or [])})
            if f["title"] not in cur["reason"] and len(cur["reason"]) < 400:
                cur["reason"] += f"; {f['title']}"
        if f.get("documents") and _rank(f.get("severity", "low")) > _rank(worst):
            worst = f["severity"]
    if not docs or not check.run_id:
        return None
    key = fingerprint(*sorted(f"{f.get('kind')}:{f.get('title')}" for f in res.get("findings", []) if f.get("documents")))
    p = propose(db, check.workspace_id, check.run_id, trigger, title, check.summary, list(docs.values()),
                impact={"findings": [f for f in res.get("findings", []) if f.get("documents")]}, evidence={"check_id": check.id},
                source_ref=check.target, severity=worst, key=key, actor=actor)
    if p:
        db.flush()
        check.proposal_id = p.id
    return p


def _rank(s: str) -> int:
    return {"low": 0, "medium": 1, "high": 2, "critical": 3}.get(s, 0)


def decide(db: Session, container, p: DocProposal, decision: str, actor: str, note: str = "",
           codes: list[str] | None = None) -> dict:
    """approve: records the change for step 19 and starts an update run for the chosen documents (all by default).
    reject: closes it with the reason. Commits."""
    if p.status not in OPEN:
        raise HTTPException(409, f"This proposal is already {p.status}.")
    now = datetime.now(timezone.utc)
    if decision == "reject":
        if len(note.strip()) < 5:
            raise HTTPException(422, "Say why the documents need no update (at least 5 characters).")
        p.status, p.decided_by, p.decided_at, p.decision_note = "rejected", actor, now, note.strip()
        engine.audit(db, "docops.rejected", workspace_id=p.workspace_id, run_id=p.run_id, actor=actor, proposal=p.id, note=note[:300])
        db.commit()
        return {"status": p.status}
    docs = [d for d in p.documents if not codes or d["code"] in codes]
    if not docs:
        raise HTTPException(422, "Choose at least one of the proposed documents.")
    run = db.get(PipelineRun, p.run_id)
    if run is None:
        raise HTTPException(409, "The run this proposal is based on no longer exists.")
    evs = []
    by_feature: dict[str, list[dict]] = {}
    for d in docs:
        by_feature.setdefault(d["feature_id"], []).append(d)
    kind = "code" if p.trigger in ("pull_request", "architecture_drift", "tech_debt") else "postman" if p.trigger == "api_contract" else "branch"
    for fid, ds in by_feature.items():
        e = SourceChangeEvent(workspace_id=p.workspace_id, run_id=p.run_id, feature_id=fid, check_id=p.id, source_kind=kind,
                              ref=(p.source_ref or p.trigger)[:500], title=p.title[:500], new_fingerprint=p.fingerprint[:200],
                              verdict="relevant", detail=f"{TRIGGERS.get(p.trigger, p.trigger)}: {p.detail}"[:4000],
                              evidence={"proposal_id": p.id}, affected_docs=[{"code": d["code"], "title": d["title"], "reason": d["reason"]} for d in ds])
        db.add(e)
        evs.append(e)
        for d in ds:
            v = db.scalar(select(DocumentVersion).where(DocumentVersion.run_id == p.run_id, DocumentVersion.feature_id == fid,
                                                        DocumentVersion.code == d["code"], DocumentVersion.is_latest.is_(True)))
            if v is not None and not v.stale:
                v.stale = True
                v.stale_reasons = [*v.stale_reasons, {"ref": p.source_ref or p.trigger, "detail": p.title[:300], "check_id": p.id}]
    db.flush()
    p.status, p.decided_by, p.decided_at, p.decision_note = "approved", actor, now, note.strip()
    p.documents = [{**d, "chosen": d in docs} for d in p.documents]
    engine.audit(db, "docops.approved", workspace_id=p.workspace_id, run_id=p.run_id, actor=actor, proposal=p.id,
                 documents=[f"{d['feature']}: {d['code']}" for d in docs])
    from app.api.publication import start_update_run
    started = start_update_run(db, container, p.run_id, evs, actor, name=f"Documentation update: {p.title}"[:200])
    p.update_run_id = started["run_id"]
    db.commit()
    return {"status": p.status, **started}


STEP_NAMES = {2: "importing", 13: "regenerating", 14: "validating", 15: "waiting for document approval",
              17: "waiting for publication approval", 18: "published"}


def progress(db: Session, p: DocProposal) -> dict | None:
    """Where the update run of an approved proposal is: the step it waits at, and whether it is published."""
    if not p.update_run_id:
        return None
    stages = {s.stage_no: s for s in db.scalars(select(StageRun).where(StageRun.run_id == p.update_run_id))}
    if not stages:
        return {"run_id": p.update_run_id, "step": None, "label": "not found", "published": False}
    published = stages.get(17) is not None and stages[17].status == "completed"
    cur = next((n for n in sorted(stages) if stages[n].status != "completed"), max(stages))
    label = "published" if published else STEP_NAMES.get(cur, f"at step {cur}")
    return {"run_id": p.update_run_id, "step": cur, "status": stages[cur].status, "label": label, "published": published}


def view(db: Session, p: DocProposal, full: bool = False) -> dict:
    out = {"id": p.id, "run_id": p.run_id, "trigger": p.trigger, "trigger_label": TRIGGERS.get(p.trigger, p.trigger),
           "source_ref": p.source_ref, "title": p.title, "detail": p.detail, "severity": p.severity, "status": p.status,
           "documents": p.documents, "decided_by": p.decided_by, "decided_at": p.decided_at.isoformat() if p.decided_at else None,
           "decision_note": p.decision_note, "created_by": p.created_by, "created_at": p.created_at.isoformat() if p.created_at else None,
           "update": progress(db, p),
           "counts": {k: len((p.impact or {}).get(k, [])) for k in ("requirements", "apis", "diagrams", "tests", "components", "findings")}}
    if full:
        out["impact"], out["evidence"] = p.impact, p.evidence
    return out
