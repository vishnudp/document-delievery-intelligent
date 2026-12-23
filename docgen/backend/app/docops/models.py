"""Tables of continuous documentation (app/docops): update proposals and the checks that found them.

A proposal says which documents a change affects and why. Nothing is regenerated until a person with the right to handle
source changes (permission `publish`) approves it; approving starts the same update run as step 19, so the documents go through
generation, review, approval (step 15) and publication (step 17) again before anything is published.
"""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import JSON, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base, UTCDateTime


def _uuid() -> str:
    return str(uuid4())


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class DocProposal(Base):
    """A documentation update proposal: what changed, what it affects, and the decision on it."""

    __tablename__ = "doc_proposals"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    run_id: Mapped[str] = mapped_column(String(36), index=True)          # the run whose approved documents it would update
    trigger: Mapped[str] = mapped_column(String(30))                     # pull_request | api_contract | architecture_drift | tech_debt | manual
    source_ref: Mapped[str] = mapped_column(String(500), default="")     # e.g. org/repo#42
    title: Mapped[str] = mapped_column(String(500))
    detail: Mapped[str] = mapped_column(Text, default="")
    severity: Mapped[str] = mapped_column(String(10), default="medium")  # high | medium | low
    evidence: Mapped[dict] = mapped_column(JSON, default=dict)           # files, commits, author, url, findings
    impact: Mapped[dict] = mapped_column(JSON, default=dict)             # app/docops/impact.py: components, requirements, apis, diagrams, tests, documents
    documents: Mapped[list] = mapped_column(JSON, default=list)          # [{feature_id, feature, code, title, reason, sections}]
    fingerprint: Mapped[str] = mapped_column(String(200), index=True)    # the same change is proposed once
    status: Mapped[str] = mapped_column(String(20), default="proposed")  # proposed | approved | rejected | superseded
    decided_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    decision_note: Mapped[str] = mapped_column(Text, default="")
    update_run_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_by: Mapped[str] = mapped_column(String(120), default="system")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class DocCheck(Base):
    """One run of a check: architecture drift, API contract, technical debt or a change impact analysis."""

    __tablename__ = "doc_checks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    run_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String(20), index=True)            # drift | contract | debt | impact
    target: Mapped[str] = mapped_column(String(500), default="")         # what was checked: a repository, an address, a pull request
    status: Mapped[str] = mapped_column(String(20), default="ok")        # ok | findings | failed
    summary: Mapped[str] = mapped_column(Text, default="")
    result: Mapped[dict] = mapped_column(JSON, default=dict)
    proposal_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_by: Mapped[str] = mapped_column(String(120), default="system")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
