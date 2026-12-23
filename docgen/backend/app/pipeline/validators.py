"""What must be true before a waiting step can be confirmed. Returns plain-language problems."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain import catalog, master
from app.domain.documents import missing_dependencies
from app.domain.expectations import blocking, expectations
from app.domain.features import features, in_scope, label
from app.models import FeatureRepo, MissingSourceAck, PostmanCollection, Source


def step3(db: Session, run_id: str) -> list[str]:
    fs = features(db, run_id)
    open_ = [label(f) for f in fs if f.resolution in ("ambiguous", "unmatched", "error")]
    probs = [f"Decide {len(open_)} feature(s): {', '.join(open_[:5])}{'…' if len(open_) > 5 else ''}."] if open_ else []
    if not any(f.resolution in ("resolved", "manual") for f in fs):
        probs.append("Keep at least one feature.")
    return probs


def step4(db: Session, run_id: str) -> list[str]:
    probs = []
    fs = [f for f in features(db, run_id) if f.resolution in ("resolved", "manual")]
    for f in fs:
        st = (f.existing_docs or {}).get("status")
        if f.action == "update" and not (st == "found" and f.existing_docs.get("confirmed")) and not f.action_ack:
            probs.append(f"{label(f)}: Update was chosen but its existing documentation is not confirmed. Confirm the "
                         "match, choose Create, or acknowledge.")
        if f.action == "create" and st == "found" and not f.action_ack:
            probs.append(f"{label(f)}: documentation already exists. Choose Update, or acknowledge creating a "
                         "separate new set.")
    if fs and all(f.action == "skip" for f in fs):
        probs.append("Every feature is skipped. Choose Create or Update for at least one.")
    return probs


def step5(db: Session, run_id: str) -> list[str]:
    probs = []
    cat = catalog.for_run(db, run_id)
    for f in in_scope(db, run_id):
        if not f.documents:
            probs.append(f"{label(f)}: select at least one document.")
            continue
        existing = {c for c in (f.existing_docs or {}).get("documents", {}) if c in cat.by_code} if f.action == "update" else set()
        for code, miss in missing_dependencies(f.documents, existing, cat.by_code).items():
            probs.append(f"{label(f)}: {cat.title(code)} needs "
                         f"{', '.join(cat.title(m) for m in miss)}; add it or remove {cat.title(code)}.")
    return probs


def feature_expectations(db: Session, run_id: str, f) -> list[dict]:
    srcs = list(db.scalars(select(Source).where(Source.feature_id == f.id)))
    frs = list(db.scalars(select(FeatureRepo).where(FeatureRepo.feature_id == f.id)))
    pms = list(db.scalars(select(PostmanCollection).where(PostmanCollection.run_id == run_id,
                                                          (PostmanCollection.feature_id == f.id) |
                                                          (PostmanCollection.feature_id.is_(None)))))
    acks = {a.expectation: a.reason for a in db.scalars(select(MissingSourceAck).where(MissingSourceAck.feature_id == f.id))}
    return expectations(f, srcs, frs, pms, acks, catalog.for_run(db, run_id), master.is_topic(db, f))


def step6(db: Session, run_id: str) -> list[str]:
    probs = []
    for f in in_scope(db, run_id):
        for e in blocking(feature_expectations(db, run_id, f)):
            probs.append(f"{label(f)}: {e['label']}: {e['detail']} {e['action'] or ''}".strip())
    return probs


VALIDATORS = {3: step3, 4: step4, 5: step5, 6: step6}
