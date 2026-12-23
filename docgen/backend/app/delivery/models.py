"""Tables of Delivery Intelligence. All start with di_ and carry tenant_id; see app/delivery/__init__.py for the rules.

Phase 1: configuration, entitlements, governance (the Decision and Approval Register), orchestration, and the core of the
Project Data Hub (periods, work items, dependencies, worklogs, provenance).
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from uuid import uuid4

from sqlalchemy import JSON, Boolean, Date, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint, false
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base, UTCDateTime


def _uuid() -> str:
    return str(uuid4())


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ============================================================================ configuration

class DiBusinessUnit(Base):
    """A business unit or department of an organisation. It can sit inside another one."""

    __tablename__ = "di_business_units"
    __table_args__ = (UniqueConstraint("tenant_id", "name", name="uq_di_bu_name"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    name: Mapped[str] = mapped_column(String(120))
    parent_id: Mapped[str | None] = mapped_column(ForeignKey("di_business_units.id", ondelete="SET NULL"), nullable=True)
    description: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str] = mapped_column(String(120), default="system")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class DiProjectProfile(Base):
    """How a project is run: operating model, methodology, business unit, and the people with a delivery responsibility."""

    __tablename__ = "di_project_profiles"

    project_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    business_unit_id: Mapped[str | None] = mapped_column(ForeignKey("di_business_units.id", ondelete="SET NULL"), nullable=True)
    operating_model: Mapped[str] = mapped_column(String(20), default="native")     # external | spreadsheet | native | hybrid
    methodology: Mapped[str] = mapped_column(String(20), default="scrum")         # scrum | kanban | waterfall | hybrid | custom
    client: Mapped[str] = mapped_column(String(120), default="")
    vendor: Mapped[str] = mapped_column(String(120), default="")
    starts_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    ends_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    people: Mapped[dict] = mapped_column(JSON, default=dict)        # {"delivery_manager": user, "project_owner": user, ...}
    updated_by: Mapped[str] = mapped_column(String(120), default="system")
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)


class DiConfig(Base):
    """One value of a setting at one level (app/delivery/config.py). No row: the level above decides."""

    __tablename__ = "di_config"
    __table_args__ = (UniqueConstraint("scope_type", "scope_id", "key", name="uq_di_config"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str | None] = mapped_column(String(36), index=True, nullable=True)      # None at the level of the platform
    scope_type: Mapped[str] = mapped_column(String(20))
    scope_id: Mapped[str] = mapped_column(String(80))
    key: Mapped[str] = mapped_column(String(120))
    value: Mapped[object] = mapped_column(JSON(none_as_null=True), nullable=True)
    locked: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())       # lower levels may not change it
    set_by: Mapped[str] = mapped_column(String(120), default="system")
    set_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class DiPlan(Base):
    """A commercial package: which modules it includes. Data, not code: the platform administrator defines them."""

    __tablename__ = "di_plans"

    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    title: Mapped[str] = mapped_column(String(80))
    modules: Mapped[list] = mapped_column(JSON, default=list)
    limits: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class DiEntitlement(Base):
    """What an organisation has bought. No row: every module that is built may be used, as before plans existed."""

    __tablename__ = "di_entitlements"

    tenant_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    plan_key: Mapped[str | None] = mapped_column(ForeignKey("di_plans.key", ondelete="SET NULL"), nullable=True)
    extra_modules: Mapped[list] = mapped_column(JSON, default=list)
    removed_modules: Mapped[list] = mapped_column(JSON, default=list)
    valid_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    set_by: Mapped[str] = mapped_column(String(120), default="system")
    set_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


# ============================================================================ governance

class DiDecision(Base):
    """The Decision and Approval Register: one proposed action, what was decided about it, what was done, and how it turned out."""

    __tablename__ = "di_decisions"
    __table_args__ = (UniqueConstraint("project_id", "number", name="uq_di_decision_number"),
                      Index("ix_di_decisions_status", "project_id", "status"))

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(60))
    title: Mapped[str] = mapped_column(String(300))
    summary: Mapped[str] = mapped_column(Text, default="")
    # recommended (manual-assisted) | proposed | approved | rejected | deferred | executed | failed | auto_executed | withdrawn | done
    status: Mapped[str] = mapped_column(String(20))
    mode: Mapped[str] = mapped_column(String(20))             # manual | approval | auto: the policy when it was proposed
    risk: Mapped[str] = mapped_column(String(20), default="medium")
    payload: Mapped[dict] = mapped_column(JSON, default=dict)                 # as proposed; never changed
    approved_payload: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)      # what was approved, if modified
    fingerprint: Mapped[str] = mapped_column(String(64))      # of what is to be carried out
    options: Mapped[list] = mapped_column(JSON, default=list)
    recommendation: Mapped[dict] = mapped_column(JSON, default=dict)          # {"text", "confidence", "ai_generated", "by"}
    evidence: Mapped[list] = mapped_column(JSON, default=list)                # [{"ref", "text"}]
    impact: Mapped[dict] = mapped_column(JSON, default=dict)
    period_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    origin: Mapped[str] = mapped_column(String(80), default="person")        # person | agent:<key> | workflow:<run id>
    proposed_by: Mapped[str] = mapped_column(String(120))
    proposed_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    decided_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    reason: Mapped[str] = mapped_column(Text, default="")
    executed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    result: Mapped[dict] = mapped_column(JSON, default=dict)
    outcome: Mapped[str | None] = mapped_column(String(20), nullable=True)     # accepted | rejected | modified | deferred | ignored
    outcome_rating: Mapped[str | None] = mapped_column(String(20), nullable=True)      # better | as_expected | worse | unknown: how it turned out
    outcome_note: Mapped[str] = mapped_column(Text, default="")
    outcome_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)


class DiDecisionEvent(Base):
    """Every change of a decision, in order: its version history."""

    __tablename__ = "di_decision_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    decision_id: Mapped[str] = mapped_column(ForeignKey("di_decisions.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    actor: Mapped[str] = mapped_column(String(120))
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


# ============================================================================ orchestration

class DiAgentRun(Base):
    """One execution of an agent, with what it was given and what it returned."""

    __tablename__ = "di_agent_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    agent: Mapped[str] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(20), default="queued")       # queued | running | succeeded | failed | cancelled | timed_out | skipped
    trigger: Mapped[str] = mapped_column(String(20), default="user")        # user | schedule | event | workflow
    requested_by: Mapped[str] = mapped_column(String(120))
    input: Mapped[dict] = mapped_column(JSON, default=dict)
    input_hash: Mapped[str] = mapped_column(String(64))
    output: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    workflow_run_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class DiWorkflowTemplate(Base):
    """Steps of a workflow as data. tenant_id None: offered to every organisation."""

    __tablename__ = "di_workflow_templates"
    __table_args__ = (UniqueConstraint("tenant_id", "key", name="uq_di_workflow_key"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str | None] = mapped_column(String(36), index=True, nullable=True)
    key: Mapped[str] = mapped_column(String(60))
    title: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    module: Mapped[str] = mapped_column(String(40), default="delivery")
    steps: Mapped[list] = mapped_column(JSON, default=list)
    version: Mapped[int] = mapped_column(Integer, default=1)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[str] = mapped_column(String(120), default="system")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class DiWorkflowRun(Base):
    __tablename__ = "di_workflow_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    template_key: Mapped[str] = mapped_column(String(60))
    template_version: Mapped[int] = mapped_column(Integer)
    steps: Mapped[list] = mapped_column(JSON, default=list)          # a copy, so a later change of the template does not change this run
    status: Mapped[str] = mapped_column(String(20), default="running")     # running | waiting | succeeded | failed | cancelled
    step_index: Mapped[int] = mapped_column(Integer, default=0)
    context: Mapped[dict] = mapped_column(JSON, default=dict)
    history: Mapped[list] = mapped_column(JSON, default=list)
    waiting_for: Mapped[str | None] = mapped_column(String(36), nullable=True)      # the decision it waits for
    trigger: Mapped[str] = mapped_column(String(20), default="user")
    started_by: Mapped[str] = mapped_column(String(120))
    started_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


# ============================================================================ Project Data Hub: the common model

class DiPeriod(Base):
    """A quarter, sprint, release, milestone or phase of a project. Sprints can sit in a quarter."""

    __tablename__ = "di_periods"
    __table_args__ = (UniqueConstraint("project_id", "kind", "name", name="uq_di_period"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))         # quarter | sprint | release | milestone | phase
    name: Mapped[str] = mapped_column(String(120))
    parent_id: Mapped[str | None] = mapped_column(ForeignKey("di_periods.id", ondelete="SET NULL"), nullable=True)
    starts_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    ends_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="planned")       # planned | active | closed
    goal: Mapped[str] = mapped_column(Text, default="")
    capacity_hours: Mapped[float | None] = mapped_column(Float, nullable=True)
    source_system: Mapped[str] = mapped_column(String(80), default="native")      # "native", "jira", "sheet:<source id>"
    source_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created_by: Mapped[str] = mapped_column(String(120), default="system")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class DiWorkItem(Base):
    """Epic, story, task, subtask, bug or any kind an organisation adds: one table, whatever system it came from."""

    __tablename__ = "di_work_items"
    __table_args__ = (UniqueConstraint("project_id", "key", name="uq_di_item_key"),
                      Index("ix_di_items_period", "project_id", "period_id"))

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(60))
    kind: Mapped[str] = mapped_column(String(30), default="story")
    title: Mapped[str] = mapped_column(String(500))
    description: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="todo")        # todo | in_progress | in_review | qa | uat | done | blocked | cancelled
    status_raw: Mapped[str] = mapped_column(String(80), default="")      # as the source system calls it
    parent_id: Mapped[str | None] = mapped_column(ForeignKey("di_work_items.id", ondelete="SET NULL"), nullable=True)
    period_id: Mapped[str | None] = mapped_column(ForeignKey("di_periods.id", ondelete="SET NULL"), nullable=True)     # sprint or phase
    quarter_id: Mapped[str | None] = mapped_column(ForeignKey("di_periods.id", ondelete="SET NULL"), nullable=True)
    release_id: Mapped[str | None] = mapped_column(ForeignKey("di_periods.id", ondelete="SET NULL"), nullable=True)
    assignee: Mapped[str] = mapped_column(String(120), default="")
    reporter: Mapped[str] = mapped_column(String(120), default="")
    priority: Mapped[str] = mapped_column(String(20), default="")
    module: Mapped[str] = mapped_column(String(120), default="")
    requirement_type: Mapped[str] = mapped_column(String(60), default="")
    complexity: Mapped[str] = mapped_column(String(20), default="")
    story_points: Mapped[float | None] = mapped_column(Float, nullable=True)
    tshirt_size: Mapped[str] = mapped_column(String(10), default="")
    estimate_hours: Mapped[float | None] = mapped_column(Float, nullable=True)      # current; the history is in di_estimates (phase 3)
    remaining_hours: Mapped[float | None] = mapped_column(Float, nullable=True)
    starts_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    due_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    done_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    unplanned: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())       # added after the period started
    custom: Mapped[dict] = mapped_column(JSON, default=dict)
    source_system: Mapped[str] = mapped_column(String(80), default="native")      # "native", "jira", "sheet:<source id>"
    source_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    archived: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    revision: Mapped[int] = mapped_column(Integer, default=1)
    created_by: Mapped[str] = mapped_column(String(120), default="system")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)


class DiDependency(Base):
    __tablename__ = "di_dependencies"
    __table_args__ = (UniqueConstraint("from_item_id", "to_item_id", "kind", name="uq_di_dependency"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    from_item_id: Mapped[str] = mapped_column(ForeignKey("di_work_items.id", ondelete="CASCADE"), index=True)
    to_item_id: Mapped[str] = mapped_column(ForeignKey("di_work_items.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20), default="blocks")      # blocks | depends_on | relates
    note: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str] = mapped_column(String(120), default="system")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class DiWorklog(Base):
    """Effort spent, in one category. Categories are configurable (estimation.effort_categories)."""

    __tablename__ = "di_worklogs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[str] = mapped_column(ForeignKey("di_work_items.id", ondelete="CASCADE"), index=True)
    person: Mapped[str] = mapped_column(String(120), default="")
    category: Mapped[str] = mapped_column(String(40), default="development")
    hours: Mapped[float] = mapped_column(Float)
    on_date: Mapped[date] = mapped_column(Date)
    note: Mapped[str] = mapped_column(Text, default="")
    source_system: Mapped[str] = mapped_column(String(80), default="native")      # "native", "jira", "sheet:<source id>"
    source_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created_by: Mapped[str] = mapped_column(String(120), default="system")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class DiSourceLink(Base):
    """Where a record of the hub came from: system, record, file, sheet, row, the original and the normalised values."""

    __tablename__ = "di_source_links"
    __table_args__ = (Index("ix_di_source_entity", "entity", "entity_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    entity: Mapped[str] = mapped_column(String(30))           # work_item | worklog | period
    entity_id: Mapped[str] = mapped_column(String(36))
    source_system: Mapped[str] = mapped_column(String(80))
    source_record_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    source_file: Mapped[str | None] = mapped_column(String(300), nullable=True)
    sheet: Mapped[str | None] = mapped_column(String(120), nullable=True)
    row: Mapped[int | None] = mapped_column(Integer, nullable=True)
    original: Mapped[dict] = mapped_column(JSON, default=dict)
    normalised: Mapped[dict] = mapped_column(JSON, default=dict)
    validation: Mapped[str] = mapped_column(String(10), default="ok")        # ok | warning | error
    messages: Mapped[list] = mapped_column(JSON, default=list)
    sync_run_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    imported_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    synced_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


# ============================================================================ phase 2: spreadsheet sources and their runs

class DiSource(Base):
    """A source of records for the hub, such as a spreadsheet that is uploaded again and again. Its mapping is the template
    every new upload uses: which column is which field, which column is the key, what happens to rows that disappear."""

    __tablename__ = "di_sources"
    __table_args__ = (UniqueConstraint("project_id", "name", name="uq_di_source_name"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20), default="spreadsheet")
    name: Mapped[str] = mapped_column(String(120))
    mapping: Mapped[dict] = mapped_column(JSON, default=dict)            # field -> column header
    key_column: Mapped[str] = mapped_column(String(200), default="")
    defaults: Mapped[dict] = mapped_column(JSON, default=dict)           # e.g. {"kind": "story"}
    missing_policy: Mapped[str] = mapped_column(String(20), default="keep")       # keep | mark_missing
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_pulled_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)   # a connector's last pull, for its schedule
    created_by: Mapped[str] = mapped_column(String(120), default="system")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_by: Mapped[str] = mapped_column(String(120), default="system")
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)


class DiSyncRun(Base):
    """One upload of a source: parsed, previewed, proposed, and applied only after the decision."""

    __tablename__ = "di_sync_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    source_id: Mapped[str] = mapped_column(ForeignKey("di_sources.id", ondelete="CASCADE"), index=True)
    file_name: Mapped[str] = mapped_column(String(300))
    sheet: Mapped[str] = mapped_column(String(120), default="")
    sheets: Mapped[list] = mapped_column(JSON, default=list)
    file_hash: Mapped[str] = mapped_column(String(64))
    columns: Mapped[list] = mapped_column(JSON, default=list)
    notes: Mapped[list] = mapped_column(JSON, default=list)              # what the reader noticed (formulas without values, ...)
    status: Mapped[str] = mapped_column(String(20), default="uploaded")  # uploaded | previewed | proposed | applied | rejected | failed | superseded
    counts: Mapped[dict] = mapped_column(JSON, default=dict)
    mapping_used: Mapped[dict] = mapped_column(JSON, default=dict)
    fingerprint: Mapped[str] = mapped_column(String(64), default="")
    decision_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    result: Mapped[dict] = mapped_column(JSON, default=dict)
    created_by: Mapped[str] = mapped_column(String(120), default="system")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    applied_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class DiStagedRecord(Base):
    """One row of an upload, as it was and as it will be stored, with its checks and what applying it would change."""

    __tablename__ = "di_staged_records"
    __table_args__ = (Index("ix_di_staged_run_row", "run_id", "row"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("di_sync_runs.id", ondelete="CASCADE"), index=True)
    row: Mapped[int] = mapped_column(Integer)                            # row number in the sheet (1 = header)
    record_key: Mapped[str] = mapped_column(String(200), default="")
    original: Mapped[dict] = mapped_column(JSON, default=dict)
    normalised: Mapped[dict] = mapped_column(JSON, default=dict)
    errors: Mapped[list] = mapped_column(JSON, default=list)             # [{"field", "message"}]
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    outcome: Mapped[str] = mapped_column(String(20), default="")         # new | changed | unchanged | duplicate | error | missing
    item_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    item_revision: Mapped[int | None] = mapped_column(Integer, nullable=True)
    changes: Mapped[dict] = mapped_column(JSON, default=dict)            # field -> [now, after]


# ============================================================================ phase 3: estimates that keep their history

class DiEstimate(Base):
    """An estimate of a work item. Rows are never changed: the first is the original, each later one a revision that points to
    the one before and says why. The item keeps only the current figures."""

    __tablename__ = "di_estimates"
    __table_args__ = (Index("ix_di_estimate_item", "item_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[str] = mapped_column(ForeignKey("di_work_items.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(20), default="original")    # original | revision
    tshirt_size: Mapped[str] = mapped_column(String(10), default="")
    story_points: Mapped[float | None] = mapped_column(Float, nullable=True)
    estimate_hours: Mapped[float | None] = mapped_column(Float, nullable=True)
    size_hours: Mapped[float | None] = mapped_column(Float, nullable=True)        # what the sizing table said then
    previous_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    reason: Mapped[str] = mapped_column(String(40), default="")
    note: Mapped[str] = mapped_column(Text, default="")
    period_status: Mapped[str] = mapped_column(String(20), default="")  # the sprint's status when it was made: planned, active, closed
    source: Mapped[str] = mapped_column(String(40), default="native")
    created_by: Mapped[str] = mapped_column(String(120), default="system")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class DiVarianceReason(Base):
    """Why the effort of an item differed from its estimate, in the organisation's categories."""

    __tablename__ = "di_variance_reasons"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[str] = mapped_column(ForeignKey("di_work_items.id", ondelete="CASCADE"), index=True)
    category: Mapped[str] = mapped_column(String(40))
    hours: Mapped[float | None] = mapped_column(Float, nullable=True)
    note: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str] = mapped_column(String(120), default="system")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


# ============================================================================ phase 3: sizing versions and baselines

class DiSizingVersion(Base):
    """One version of a project's sizing table (T-shirt size to hours). Versions are never changed; a new one is added."""

    __tablename__ = "di_sizing_versions"
    __table_args__ = (UniqueConstraint("project_id", "version", name="uq_di_sizing_version"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    table: Mapped[dict] = mapped_column(JSON, default=dict)
    reason: Mapped[str] = mapped_column(Text, default="")
    origin: Mapped[str] = mapped_column(String(40), default="setting")        # setting | calibration | restore | first
    decision_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_by: Mapped[str] = mapped_column(String(120), default="system")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class DiBaseline(Base):
    """What a quarter, sprint or release committed to, frozen when it was approved. Compared later with what was delivered."""

    __tablename__ = "di_baselines"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    period_id: Mapped[str] = mapped_column(ForeignKey("di_periods.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(160))
    items: Mapped[list] = mapped_column(JSON, default=list)
    totals: Mapped[dict] = mapped_column(JSON, default=dict)
    sizing_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    decision_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_by: Mapped[str] = mapped_column(String(120), default="system")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


# ============================================================================ phase 2: people and capacity

class DiPerson(Base):
    """Somebody who works on the project, with the hours they give it. Capacity of a sprint is computed from these."""

    __tablename__ = "di_people"
    __table_args__ = (UniqueConstraint("project_id", "person", name="uq_di_person"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    person: Mapped[str] = mapped_column(String(120))
    display_name: Mapped[str] = mapped_column(String(160), default="")
    role: Mapped[str] = mapped_column(String(60), default="")
    hours_per_day: Mapped[float] = mapped_column(Float, default=8)
    allocation: Mapped[float] = mapped_column(Float, default=1)               # share of their time on this project
    skills: Mapped[list] = mapped_column(JSON, default=list)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    team: Mapped[str] = mapped_column(String(60), default="", server_default="")          # its own sizing table, if the team has one
    location: Mapped[str] = mapped_column(String(60), default="", server_default="")      # which holiday calendar applies
    created_by: Mapped[str] = mapped_column(String(120), default="system")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class DiAvailability(Base):
    """Days a person is away in a period (leave, training, holidays)."""

    __tablename__ = "di_availability"
    __table_args__ = (UniqueConstraint("person_id", "period_id", name="uq_di_availability"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    person_id: Mapped[str] = mapped_column(ForeignKey("di_people.id", ondelete="CASCADE"), index=True)
    period_id: Mapped[str] = mapped_column(ForeignKey("di_periods.id", ondelete="CASCADE"), index=True)
    days_off: Mapped[float] = mapped_column(Float, default=0)
    note: Mapped[str] = mapped_column(Text, default="")


class DiHoliday(Base):
    """A public holiday of a location. project_id None: for every project of the organisation. location "": every location."""

    __tablename__ = "di_holidays"
    __table_args__ = (UniqueConstraint("tenant_id", "project_id", "location", "on_date", name="uq_di_holiday"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str | None] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=True, index=True)
    location: Mapped[str] = mapped_column(String(60), default="")
    on_date: Mapped[date] = mapped_column(Date, index=True)
    name: Mapped[str] = mapped_column(String(160), default="")
    created_by: Mapped[str] = mapped_column(String(120), default="system")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


# ============================================================================ phase 4: QA, UAT, quality, releases

class DiLeave(Base):
    """Leave of a person: typed in, uploaded as CSV, or pulled from an HR system. Capacity counts its working days in each sprint."""

    __tablename__ = "di_leave"
    __table_args__ = (UniqueConstraint("project_id", "source", "source_id", name="uq_di_leave_source"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    person_id: Mapped[str] = mapped_column(ForeignKey("di_people.id", ondelete="CASCADE"), index=True)
    starts_on: Mapped[date] = mapped_column(Date)
    ends_on: Mapped[date] = mapped_column(Date)
    days: Mapped[float | None] = mapped_column(Float, nullable=True)       # as the HR system says (half days); none: its working days
    kind: Mapped[str] = mapped_column(String(40), default="leave")
    source: Mapped[str] = mapped_column(String(20), default="manual")      # manual | csv | hr
    source_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    note: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str] = mapped_column(String(120), default="system")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class DiTestCase(Base):
    __tablename__ = "di_test_cases"
    __table_args__ = (UniqueConstraint("project_id", "key", name="uq_di_test_case_key"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(60))
    title: Mapped[str] = mapped_column(String(500))
    item_id: Mapped[str | None] = mapped_column(ForeignKey("di_work_items.id", ondelete="SET NULL"), nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String(20), default="manual")           # manual | automated
    priority: Mapped[str] = mapped_column(String(20), default="medium")
    steps: Mapped[str] = mapped_column(Text, default="")
    expected: Mapped[str] = mapped_column(Text, default="")
    automation_ref: Mapped[str] = mapped_column(String(300), default="")       # e.g. tests/login.spec.ts > signs in
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[str] = mapped_column(String(120), default="system")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class DiTestRun(Base):
    """One execution of a test case, by a person or by an automation tool."""

    __tablename__ = "di_test_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    case_id: Mapped[str] = mapped_column(ForeignKey("di_test_cases.id", ondelete="CASCADE"), index=True)
    release_id: Mapped[str | None] = mapped_column(ForeignKey("di_periods.id", ondelete="SET NULL"), nullable=True, index=True)
    environment: Mapped[str] = mapped_column(String(40), default="qa")
    result: Mapped[str] = mapped_column(String(20))                           # passed | failed | blocked | skipped
    defect_id: Mapped[str | None] = mapped_column(ForeignKey("di_work_items.id", ondelete="SET NULL"), nullable=True)
    executed_by: Mapped[str] = mapped_column(String(120), default="system")
    executed_on: Mapped[date] = mapped_column(Date)
    source: Mapped[str] = mapped_column(String(60), default="manual")         # manual | playwright | selenium | cypress | newman | junit | browserstack
    note: Mapped[str] = mapped_column(Text, default="")
    duration_ms: Mapped[float | None] = mapped_column(Float, nullable=True)   # of an automated run
    run_ref: Mapped[str | None] = mapped_column(String(300), nullable=True)   # the automated run (report file, build) it came from
    evidence: Mapped[dict | None] = mapped_column(JSON, nullable=True)        # error, stack excerpt, screenshot/trace/video links, browser, build
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class DiUatSignoff(Base):
    __tablename__ = "di_uat_signoffs"
    __table_args__ = (UniqueConstraint("release_id", "stakeholder", name="uq_di_uat_signoff"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    release_id: Mapped[str] = mapped_column(ForeignKey("di_periods.id", ondelete="CASCADE"), index=True)
    stakeholder: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(20), default="pending")        # pending | approved | rejected
    note: Mapped[str] = mapped_column(Text, default="")
    decided_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class DiQualityMeasure(Base):
    """A code-quality figure (SonarQube or entered by hand) for a release or the project."""

    __tablename__ = "di_quality_measures"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    release_id: Mapped[str | None] = mapped_column(ForeignKey("di_periods.id", ondelete="SET NULL"), nullable=True, index=True)
    metric: Mapped[str] = mapped_column(String(60))                           # coverage, bugs, vulnerabilities, code_smells, duplicated_lines_density, quality_gate
    value: Mapped[float] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(60), default="manual")
    measured_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    created_by: Mapped[str] = mapped_column(String(120), default="system")


class DiDeployment(Base):
    __tablename__ = "di_deployments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    release_id: Mapped[str | None] = mapped_column(ForeignKey("di_periods.id", ondelete="SET NULL"), nullable=True, index=True)
    environment: Mapped[str] = mapped_column(String(40))
    version: Mapped[str] = mapped_column(String(80), default="")
    status: Mapped[str] = mapped_column(String(20), default="succeeded")       # succeeded | failed | rolled_back
    build_ref: Mapped[str] = mapped_column(String(300), default="")
    source: Mapped[str] = mapped_column(String(60), default="manual")
    deployed_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    created_by: Mapped[str] = mapped_column(String(120), default="system")
    # DevOps and release (migration 0040); all optional, so earlier deployments stay as they were
    service: Mapped[str | None] = mapped_column(String(120), nullable=True)        # the microservice; empty: the whole application
    commit_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    artifact: Mapped[str | None] = mapped_column(String(300), nullable=True)       # image or package deployed, e.g. registry/app:1.4.2
    approval_id: Mapped[str | None] = mapped_column(String(36), nullable=True)     # di_deployment_approvals.id it was allowed by
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    rollback_of: Mapped[str | None] = mapped_column(String(36), nullable=True)     # the deployment this one rolled back
    duration_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    url: Mapped[str | None] = mapped_column(String(500), nullable=True)


# ============================================================================ phase 5: meetings, reports, maturity

class DiMeeting(Base):
    __tablename__ = "di_meetings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(300))
    kind: Mapped[str] = mapped_column(String(40), default="meeting")           # standup, planning, review, retrospective, steering, client
    held_on: Mapped[date] = mapped_column(Date)
    period_id: Mapped[str | None] = mapped_column(ForeignKey("di_periods.id", ondelete="SET NULL"), nullable=True)
    attendees: Mapped[list] = mapped_column(JSON, default=list)
    notes: Mapped[str] = mapped_column(Text, default="")
    extracted: Mapped[dict] = mapped_column(JSON, default=dict)               # actions, decisions, risks, with the line they came from
    source: Mapped[str] = mapped_column(String(60), default="manual")         # manual | teams
    created_by: Mapped[str] = mapped_column(String(120), default="system")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class DiReport(Base):
    """A delivery report (quarter, sprint, release), kept as written, in Markdown."""

    __tablename__ = "di_reports"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(40))
    period_id: Mapped[str | None] = mapped_column(ForeignKey("di_periods.id", ondelete="SET NULL"), nullable=True)
    title: Mapped[str] = mapped_column(String(300))
    markdown: Mapped[str] = mapped_column(Text, default="")
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="draft")           # draft | approved
    decision_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    published: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")     # where it was published: Confluence page, link, version
    created_by: Mapped[str] = mapped_column(String(120), default="system")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class DiMaturityAssessment(Base):
    __tablename__ = "di_maturity_assessments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    model_version: Mapped[int] = mapped_column(Integer, default=1)
    answers: Mapped[dict] = mapped_column(JSON, default=dict)
    evidence: Mapped[dict] = mapped_column(JSON, default=dict)                 # measured from the hub, per question
    scores: Mapped[dict] = mapped_column(JSON, default=dict)
    overall: Mapped[float | None] = mapped_column(Float, nullable=True)
    note: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str] = mapped_column(String(120), default="system")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


# ============================================================================ phase 6: finance

class DiRate(Base):
    """Cost per hour of a role or a person, from a date. Organisation-wide; a project can have its own."""

    __tablename__ = "di_rates"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str | None] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=True, index=True)
    role: Mapped[str] = mapped_column(String(60), default="")
    person: Mapped[str] = mapped_column(String(120), default="")
    rate: Mapped[float] = mapped_column(Float)
    bill_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    valid_from: Mapped[date] = mapped_column(Date)
    created_by: Mapped[str] = mapped_column(String(120), default="system")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


# ============================================================================ engineering and operations (phase 7)
# Records the engineering and operations insights read (app/delivery/insights.py and app/delivery/intel/). They come from connectors
# (GitHub, GitLab, Jenkins, scanners, ServiceNow, Sentry), from uploads and from the API; each keeps where it came from (source, source_id).

class DiCodeChange(Base):
    """A pull request, a commit or a branch, with the work items it names (DDMD-12 in its title, branch or message)."""

    __tablename__ = "di_code_changes"
    __table_args__ = (UniqueConstraint("project_id", "kind", "repo", "ref", name="uq_di_code_change"),
                      Index("ix_di_code_changes_kind", "project_id", "kind", "status"))

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))                              # pull_request | commit | branch
    repo: Mapped[str] = mapped_column(String(200), default="")
    ref: Mapped[str] = mapped_column(String(200))                              # PR number, commit sha or branch name
    title: Mapped[str] = mapped_column(String(500), default="")
    author: Mapped[str] = mapped_column(String(120), default="")
    branch: Mapped[str] = mapped_column(String(200), default="")
    base_branch: Mapped[str] = mapped_column(String(200), default="")
    status: Mapped[str] = mapped_column(String(20), default="open")            # open | draft | merged | closed | pushed
    item_keys: Mapped[list] = mapped_column(JSON, default=list)                # work item keys it names
    services: Mapped[list] = mapped_column(JSON, default=list)                 # services or modules it touches
    reviewers: Mapped[list] = mapped_column(JSON, default=list)
    approvals: Mapped[int] = mapped_column(Integer, default=0)
    changes_requested: Mapped[int] = mapped_column(Integer, default=0)
    comments: Mapped[int] = mapped_column(Integer, default=0)
    additions: Mapped[int] = mapped_column(Integer, default=0)
    deletions: Mapped[int] = mapped_column(Integer, default=0)
    files_changed: Mapped[int] = mapped_column(Integer, default=0)
    checks: Mapped[str] = mapped_column(String(20), default="")               # passed | failed | pending | ""
    mergeable: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    opened_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    first_review_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    merged_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    url: Mapped[str] = mapped_column(String(500), default="")
    paths: Mapped[list | None] = mapped_column(JSON, nullable=True, default=list)    # files it changes (at most 300), when the host says
    quality: Mapped[dict | None] = mapped_column(JSON, nullable=True)         # SonarQube analysis of the pull request: gate, bugs, smells…
    source: Mapped[str] = mapped_column(String(60), default="manual")         # manual | github | gitlab | bitbucket | upload
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)


class DiBuild(Base):
    """One run of a CI pipeline (build, test or deploy job), whatever its outcome."""

    __tablename__ = "di_builds"
    __table_args__ = (UniqueConstraint("project_id", "source", "source_id", name="uq_di_build_source"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    pipeline: Mapped[str] = mapped_column(String(200))
    repo: Mapped[str] = mapped_column(String(200), default="")
    branch: Mapped[str] = mapped_column(String(200), default="")
    commit_sha: Mapped[str] = mapped_column(String(64), default="")
    status: Mapped[str] = mapped_column(String(20))                           # succeeded | failed | cancelled | running
    failed_stage: Mapped[str] = mapped_column(String(200), default="")
    trigger: Mapped[str] = mapped_column(String(40), default="")              # push | pull_request | schedule | manual
    started_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    duration_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    url: Mapped[str] = mapped_column(String(500), default="")
    source: Mapped[str] = mapped_column(String(60), default="manual")         # manual | github_actions | jenkins | gitlab
    source_id: Mapped[str] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class DiSecurityFinding(Base):
    """A vulnerability, a vulnerable dependency, a leaked secret or a misconfiguration found by a scanner or a person."""

    __tablename__ = "di_security_findings"
    __table_args__ = (UniqueConstraint("project_id", "tool", "identifier", "package", "component", name="uq_di_security_finding"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    release_id: Mapped[str | None] = mapped_column(ForeignKey("di_periods.id", ondelete="SET NULL"), nullable=True, index=True)
    tool: Mapped[str] = mapped_column(String(60), default="manual")            # dependabot | trivy | dependency-check | npm-audit | sarif | sonarqube | manual
    category: Mapped[str] = mapped_column(String(20), default="dependency")    # dependency | code | container | secret | configuration
    severity: Mapped[str] = mapped_column(String(20), default="medium")        # critical | high | medium | low
    identifier: Mapped[str] = mapped_column(String(200), default="")           # CVE, GHSA or rule id
    title: Mapped[str] = mapped_column(String(500), default="")
    package: Mapped[str] = mapped_column(String(200), default="")
    version: Mapped[str] = mapped_column(String(80), default="")
    fixed_in: Mapped[str] = mapped_column(String(80), default="")
    component: Mapped[str] = mapped_column(String(200), default="")            # service, image or repository
    status: Mapped[str] = mapped_column(String(20), default="open")            # open | fixed | accepted | false_positive
    found_on: Mapped[date] = mapped_column(Date)
    fixed_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    item_id: Mapped[str | None] = mapped_column(ForeignKey("di_work_items.id", ondelete="SET NULL"), nullable=True)
    note: Mapped[str] = mapped_column(Text, default="")
    url: Mapped[str] = mapped_column(String(500), default="")
    created_by: Mapped[str] = mapped_column(String(120), default="system")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)


class DiEnvironment(Base):
    """An environment of the project (development, QA, UAT, staging, production), with its state and who holds it."""

    __tablename__ = "di_environments"
    __table_args__ = (UniqueConstraint("project_id", "name", name="uq_di_environment"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(40))                             # as deployments name it (qa.environments)
    kind: Mapped[str] = mapped_column(String(20), default="other")            # dev | qa | uat | staging | production | other
    position: Mapped[int] = mapped_column(Integer, default=0)                 # order of promotion
    url: Mapped[str] = mapped_column(String(500), default="")
    owner: Mapped[str] = mapped_column(String(120), default="")
    status: Mapped[str] = mapped_column(String(20), default="available")      # available | degraded | down | maintenance
    reserved_by: Mapped[str] = mapped_column(String(120), default="")
    reserved_until: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    reserved_for: Mapped[str] = mapped_column(String(300), default="")
    note: Mapped[str] = mapped_column(Text, default="")
    checked_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_by: Mapped[str] = mapped_column(String(120), default="system")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)


class DiIncident(Base):
    """A production incident or error group, with what caused it once that is known."""

    __tablename__ = "di_incidents"
    __table_args__ = (UniqueConstraint("project_id", "key", name="uq_di_incident_key"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(60))
    title: Mapped[str] = mapped_column(String(500))
    kind: Mapped[str] = mapped_column(String(20), default="incident")         # incident | error | performance
    severity: Mapped[str] = mapped_column(String(10), default="sev3")         # sev1 | sev2 | sev3 | sev4
    status: Mapped[str] = mapped_column(String(20), default="open")           # open | investigating | resolved | closed
    environment: Mapped[str] = mapped_column(String(40), default="production")
    service: Mapped[str] = mapped_column(String(200), default="")
    version: Mapped[str] = mapped_column(String(80), default="")
    release_id: Mapped[str | None] = mapped_column(ForeignKey("di_periods.id", ondelete="SET NULL"), nullable=True, index=True)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    occurrences: Mapped[int] = mapped_column(Integer, default=1)
    users_affected: Mapped[int | None] = mapped_column(Integer, nullable=True)
    item_keys: Mapped[list] = mapped_column(JSON, default=list)               # work items it names or was linked to
    cause: Mapped[dict] = mapped_column(JSON, default=dict)                   # confirmed root cause: {kind, ref, title, by, at, note}
    bug_id: Mapped[str | None] = mapped_column(ForeignKey("di_work_items.id", ondelete="SET NULL"), nullable=True)
    description: Mapped[str] = mapped_column(Text, default="")
    url: Mapped[str] = mapped_column(String(500), default="")
    source: Mapped[str] = mapped_column(String(60), default="manual")         # manual | servicenow | sentry | pagerduty | datadog | alerts | api
    created_by: Mapped[str] = mapped_column(String(120), default="system")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)
    # Production and incident intelligence (migration 0041); all optional
    acknowledged_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    external: Mapped[dict | None] = mapped_column(JSON, nullable=True)       # ids and links elsewhere: pagerduty, servicenow, jira, sentry
    correlation: Mapped[dict | None] = mapped_column(JSON, nullable=True)    # what it was linked to when worked out: release, deployment, version,
                                                                             # artifact, commits, pull requests, stories, service (with the rule)


class DiServiceMeasure(Base):
    """A production figure of a service at a time: error rate, response time (p95), availability or throughput."""

    __tablename__ = "di_service_measures"
    __table_args__ = (Index("ix_di_service_measures", "project_id", "service", "metric", "measured_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    service: Mapped[str] = mapped_column(String(200))
    environment: Mapped[str] = mapped_column(String(40), default="production")
    metric: Mapped[str] = mapped_column(String(40))                           # error_rate | p95_ms | availability | throughput
    value: Mapped[float] = mapped_column(Float)
    measured_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    source: Mapped[str] = mapped_column(String(60), default="api")


class DiTestSuite(Base):
    """An automated test suite that can be started from here: a GitHub Actions workflow, a Jenkins job or a GitLab pipeline."""

    __tablename__ = "di_test_suites"
    __table_args__ = (UniqueConstraint("project_id", "name", name="uq_di_test_suite"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    tool: Mapped[str] = mapped_column(String(20))                             # github_actions | jenkins | gitlab
    target: Mapped[str] = mapped_column(String(300))                          # owner/repo:workflow.yml | job/path | group/project
    ref: Mapped[str] = mapped_column(String(200), default="main")
    environment: Mapped[str] = mapped_column(String(40), default="qa")
    kind: Mapped[str] = mapped_column(String(20), default="regression")       # smoke | regression | api | ui | performance | security
    after_deploy: Mapped[bool] = mapped_column(Boolean, default=False)        # start it when a deployment to its environment succeeds
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[str] = mapped_column(String(120), default="system")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class DiTestJob(Base):
    """One start of a test suite and what came of it."""

    __tablename__ = "di_test_jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    suite_id: Mapped[str] = mapped_column(ForeignKey("di_test_suites.id", ondelete="CASCADE"), index=True)
    trigger: Mapped[str] = mapped_column(String(20), default="manual")        # manual | after_deploy | api
    status: Mapped[str] = mapped_column(String(20), default="requested")      # requested | running | passed | failed | error
    environment: Mapped[str] = mapped_column(String(40), default="qa")
    version: Mapped[str] = mapped_column(String(80), default="")
    release_id: Mapped[str | None] = mapped_column(ForeignKey("di_periods.id", ondelete="SET NULL"), nullable=True)
    totals: Mapped[dict] = mapped_column(JSON, default=dict)                  # passed, failed, skipped, total
    url: Mapped[str] = mapped_column(String(500), default="")
    external_id: Mapped[str] = mapped_column(String(200), default="")
    mock: Mapped[bool] = mapped_column(Boolean, default=False)
    note: Mapped[str] = mapped_column(Text, default="")
    requested_by: Mapped[str] = mapped_column(String(120), default="system")
    requested_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class DiLoadResult(Base):
    """One transaction (label) of a load or performance test run: JMeter, k6 or Gatling, read from its results file."""

    __tablename__ = "di_load_results"
    __table_args__ = (Index("ix_di_load_results_run", "project_id", "run_ref"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    release_id: Mapped[str | None] = mapped_column(ForeignKey("di_periods.id", ondelete="SET NULL"), nullable=True, index=True)
    run_ref: Mapped[str] = mapped_column(String(300))                          # the run: file name and time it was recorded
    tool: Mapped[str] = mapped_column(String(30), default="jmeter")            # jmeter | k6 | gatling
    environment: Mapped[str] = mapped_column(String(40), default="qa")
    label: Mapped[str] = mapped_column(String(300))                            # the transaction or request
    samples: Mapped[int] = mapped_column(Integer, default=0)
    errors: Mapped[int] = mapped_column(Integer, default=0)
    mean_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    p50_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    p90_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    p95_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    p99_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    throughput: Mapped[float | None] = mapped_column(Float, nullable=True)     # requests a second
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_by: Mapped[str] = mapped_column(String(120), default="system")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


# ============================================================================ DevOps and release (migration 0040)

class DiBuildArtifact(Base):
    """What a build produced: a container image, a package or a binary, with the commit it was built from."""

    __tablename__ = "di_build_artifacts"
    __table_args__ = (UniqueConstraint("project_id", "source", "source_id", name="uq_di_build_artifact"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    build_id: Mapped[str | None] = mapped_column(ForeignKey("di_builds.id", ondelete="SET NULL"), nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String(20), default="image")            # image | package | binary | other
    name: Mapped[str] = mapped_column(String(300))                            # e.g. registry.example.com/learning/api
    version: Mapped[str] = mapped_column(String(120), default="")             # tag or version
    digest: Mapped[str] = mapped_column(String(100), default="")              # sha256:…
    size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    service: Mapped[str] = mapped_column(String(120), default="")
    repo: Mapped[str] = mapped_column(String(200), default="")
    commit_sha: Mapped[str] = mapped_column(String(64), default="")
    url: Mapped[str] = mapped_column(String(500), default="")
    source: Mapped[str] = mapped_column(String(60), default="manual")         # docker_registry | github_actions | jenkins | gitlab | manual
    source_id: Mapped[str] = mapped_column(String(300))
    built_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class DiServiceVersion(Base):
    """What is actually running: the version of one service in one environment, as Kubernetes or Argo CD reported it."""

    __tablename__ = "di_service_versions"
    __table_args__ = (UniqueConstraint("project_id", "environment", "service", "source", name="uq_di_service_version"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    environment: Mapped[str] = mapped_column(String(40))
    service: Mapped[str] = mapped_column(String(120))
    version: Mapped[str] = mapped_column(String(120), default="")
    image: Mapped[str] = mapped_column(String(300), default="")
    revision: Mapped[str] = mapped_column(String(64), default="")             # Git commit (Argo CD) when known
    replicas_ready: Mapped[int | None] = mapped_column(Integer, nullable=True)
    replicas_desired: Mapped[int | None] = mapped_column(Integer, nullable=True)
    health: Mapped[str] = mapped_column(String(20), default="")               # healthy | progressing | degraded | missing | unknown
    sync_status: Mapped[str] = mapped_column(String(20), default="")          # synced | out_of_sync (Argo CD)
    source: Mapped[str] = mapped_column(String(30), default="manual")         # kubernetes | argocd | manual
    observed_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class DiFeatureFlag(Base):
    """A feature flag in one environment, as LaunchDarkly (or a person) reports it."""

    __tablename__ = "di_feature_flags"
    __table_args__ = (UniqueConstraint("project_id", "key", "environment", name="uq_di_feature_flag"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(200))
    name: Mapped[str] = mapped_column(String(300), default="")
    environment: Mapped[str] = mapped_column(String(40))
    on: Mapped[bool] = mapped_column(Boolean, default=False)
    rollout: Mapped[float | None] = mapped_column(Float, nullable=True)       # share of users served the new variation, 0–1
    temporary: Mapped[bool] = mapped_column(Boolean, default=True)
    item_keys: Mapped[list] = mapped_column(JSON, default=list)               # stories named in its key, name, description or tags
    tags: Mapped[list] = mapped_column(JSON, default=list)
    changed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at_source: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    source: Mapped[str] = mapped_column(String(30), default="manual")         # launchdarkly | manual
    observed_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class DiDeploymentApproval(Base):
    """A request to deploy a version of a service to an environment, decided by a person before the pipeline deploys it.
    The pipeline asks whether it may (GET …/deployments/approval); the platform itself never deploys."""

    __tablename__ = "di_deployment_approvals"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    release_id: Mapped[str | None] = mapped_column(ForeignKey("di_periods.id", ondelete="SET NULL"), nullable=True, index=True)
    environment: Mapped[str] = mapped_column(String(40))
    service: Mapped[str] = mapped_column(String(120), default="")
    version: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(20), default="requested")      # requested | approved | rejected | used | expired
    decision_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    checks: Mapped[dict] = mapped_column(JSON, default=dict)                  # the readiness checks when it was asked, kept as evidence
    note: Mapped[str] = mapped_column(Text, default="")
    requested_by: Mapped[str] = mapped_column(String(120), default="system")
    requested_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    decided_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    valid_until: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    deployment_id: Mapped[str | None] = mapped_column(String(36), nullable=True)


# ============================================================================ production and incident intelligence (migration 0041)

class DiAlert(Base):
    """An alert or a monitor that fired in a monitoring tool (Datadog, Prometheus Alertmanager, Grafana, Sentry, PagerDuty), and the
    incident it became part of, if any."""

    __tablename__ = "di_alerts"
    __table_args__ = (UniqueConstraint("project_id", "source", "external_id", name="uq_di_alert"),
                      Index("ix_di_alerts_firing", "project_id", "status", "started_at"))

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    source: Mapped[str] = mapped_column(String(30))                            # datadog | prometheus | grafana | sentry | pagerduty | api
    external_id: Mapped[str] = mapped_column(String(300))                      # the tool's id or fingerprint
    title: Mapped[str] = mapped_column(String(500))
    service: Mapped[str] = mapped_column(String(200), default="")
    environment: Mapped[str] = mapped_column(String(40), default="production")
    severity: Mapped[str] = mapped_column(String(20), default="warning")       # critical | error | warning | info
    status: Mapped[str] = mapped_column(String(20), default="firing")          # firing | resolved
    metric: Mapped[str] = mapped_column(String(200), default="")
    value: Mapped[float | None] = mapped_column(Float, nullable=True)
    labels: Mapped[dict] = mapped_column(JSON, default=dict)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    url: Mapped[str] = mapped_column(String(500), default="")
    incident_id: Mapped[str | None] = mapped_column(ForeignKey("di_incidents.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)


class DiChangeRequest(Base):
    """A change request of a change management tool (ServiceNow change_request): what was planned to change, when, and its outcome."""

    __tablename__ = "di_change_requests"
    __table_args__ = (UniqueConstraint("project_id", "source", "number", name="uq_di_change_request"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    source: Mapped[str] = mapped_column(String(30), default="servicenow")
    number: Mapped[str] = mapped_column(String(60))                            # CHG0012345
    title: Mapped[str] = mapped_column(String(500), default="")
    service: Mapped[str] = mapped_column(String(200), default="")
    environment: Mapped[str] = mapped_column(String(40), default="production")
    state: Mapped[str] = mapped_column(String(30), default="")                 # new | assess | authorize | scheduled | implement | review | closed | cancelled
    risk: Mapped[str] = mapped_column(String(20), default="")
    outcome: Mapped[str] = mapped_column(String(30), default="")               # successful | unsuccessful | successful_with_issues | ""
    version: Mapped[str] = mapped_column(String(80), default="")
    item_keys: Mapped[list] = mapped_column(JSON, default=list)
    planned_start: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    planned_end: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    actual_start: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    actual_end: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    url: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)
