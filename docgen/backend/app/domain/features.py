"""Shared queries and helpers for features across steps 3-10."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Feature

RESOLVED = ("resolved", "manual")


def features(db: Session, run_id: str) -> list[Feature]:
    return list(db.scalars(select(Feature).where(Feature.run_id == run_id).order_by(Feature.position)))


def in_scope(db: Session, run_id: str) -> list[Feature]:
    """Features that will be documented: resolved, and Create or Update."""
    return [f for f in features(db, run_id) if f.resolution in RESOLVED and f.action in ("create", "update")]


def label(f: Feature) -> str:
    if f.jira_key and f.name:
        return f"{f.name} ({f.jira_key})"
    return f.name or f.jira_key or f.input_label


def issue_fields(data: dict) -> dict:
    f = data.get("fields", {})
    return {"name": f.get("summary"), "issue_type": (f.get("issuetype") or {}).get("name"),
            "jira_status": (f.get("status") or {}).get("name"),
            "fix_versions": [v.get("name") for v in f.get("fixVersions") or []],
            "parent_key": (f.get("parent") or {}).get("key"), "jira_updated": f.get("updated")}


def feature_out(f: Feature) -> dict:
    return {k: getattr(f, k) for k in (
        "id", "master_id", "position", "entry_ids", "input_label", "resolution", "jira_key", "jira_issues", "name", "issue_type", "jira_status",
        "fix_versions", "parent_key", "jira_updated", "url", "candidates", "notes", "mock", "files_only", "action", "action_ack",
        "existing_docs", "doc_mode", "documents", "recommendations")} | {"label": label(f)}


def preset_for(db, f: "Feature") -> dict | None:
    """Action and document reasons carried over from an update run started in step 19, if any."""
    from app.models import ImportBatch, ImportEntry
    from app.imports.parser import canon_name
    if not f.entry_ids:
        return None
    e = db.get(ImportEntry, f.entry_ids[0])
    b = db.get(ImportBatch, e.batch_id) if e else None
    preset = (b.options or {}).get("preset") if b else None
    if not preset:
        return None
    return preset.get(f.jira_key or "") or preset.get(canon_name(f.name or ""))
