"""Persistent model for Stage 1 plus the pipeline backbone used by every later stage.

Later stages add their own tables (features, sources, baselines, documents ...) in their own modules.
"""
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Index, Integer, LargeBinary, String, Text, UniqueConstraint, false
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base, UTCDateTime


def _uuid() -> str:
    return str(uuid4())


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


DEFAULT_TENANT = "default"       # the organisation that was here before there were several. It uses the connections of backend/.env


class Tenant(Base):
    """An organisation: it owns projects, people, connections and limits, and sees nothing of another one (app/tenancy.py)."""

    __tablename__ = "tenants"
    __table_args__ = (Index("uq_tenant_address", "address", unique=True),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    address: Mapped[str | None] = mapped_column(String(60), nullable=True)      # names it in public addresses, when there are several organisations
    logo: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True, nullable=True)     # a small PNG (app/domain/logo.py)
    logo_mark: Mapped[str | None] = mapped_column(String(16), nullable=True)                 # changes with the logo
    status: Mapped[str] = mapped_column(String(20), default="active", server_default="active")      # active | paused
    # True: what it has not connected itself comes from backend/.env. Only for the organisation that runs the server
    uses_server: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    connections: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")      # {"jira": {address, email, at, by}}, without tokens
    secrets: Mapped[str | None] = mapped_column(Text, nullable=True)                        # the tokens, encrypted (app/secret_box.py)
    models: Mapped[list | None] = mapped_column(JSON(none_as_null=True), nullable=True)     # aliases it may use. None: all
    limits: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")           # see tenancy.Limits
    # {role: {"can": [permissions], "title": only for a role of its own}}: what differs from the standard (app/roles.py)
    roles: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")
    deleted_usage: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")    # {"2026-12": tokens} of projects deleted since
    revision: Mapped[int] = mapped_column(Integer, default=1, server_default="1")           # grows with every change of what is above
    created_by: Mapped[str] = mapped_column(String(120), default="system")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class TenantMember(Base):
    """Who belongs to an organisation. `is_admin`: every role in every project of it, and manages its people and connections."""

    __tablename__ = "tenant_members"

    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True)
    user: Mapped[str] = mapped_column(ForeignKey("accounts.user", ondelete="CASCADE"), primary_key=True, index=True)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    roles: Mapped[list] = mapped_column(JSON, default=list, server_default="[]")      # in every project of the organisation
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class AddedModel(Base):
    """A model that was added in the app (app/llm/added.py). `tenant_id` None: the platform offers it to the organisations it chooses."""

    __tablename__ = "added_models"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str | None] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=True)
    alias: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(20))            # ollama | own | openai | anthropic
    model: Mapped[str] = mapped_column(String(200))
    address: Mapped[str] = mapped_column(String(500), default="", server_default="")
    secret: Mapped[str | None] = mapped_column(Text, nullable=True)      # its key, encrypted
    context_window: Mapped[int] = mapped_column(Integer, default=32768, server_default="32768")
    thinks: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())      # reasons before it answers; that is switched off, because it is slow
    by_platform: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    created_by: Mapped[str] = mapped_column(String(120), default="system")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class Workspace(Base):
    """A project, as it is called in the app. It owns its runs, features, repositories, people and settings."""

    __tablename__ = "workspaces"
    __table_args__ = (Index("uq_workspace_name", "tenant_id", "name", unique=True),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), default=DEFAULT_TENANT, server_default=DEFAULT_TENANT, index=True)
    name: Mapped[str] = mapped_column(String(120), index=True)
    platform: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    releases: Mapped[list] = mapped_column(JSON, default=list)
    docs_site_url: Mapped[str] = mapped_column(String(500))
    enabled_integrations: Mapped[list] = mapped_column(JSON, default=list)
    llm_policy: Mapped[dict] = mapped_column(JSON, default=dict)
    # only what differs from the server's defaults (see app/domain/project.py)
    settings: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")
    # {"on": bool, "documents": [document keys], "address": last part of its public address}: what anybody may read (app/domain/public_site.py)
    public_site: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")
    site_versions: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")      # see app/domain/site_versions.py
    # {"on": bool, "space": {"id", "key", "name"}, "parent": {"id", "title", "url"} | None}: may this app write to Confluence, and where
    confluence: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")
    # {"on": bool, "tool": "jira" | "other", "project": {"key", "name"}, "type": {"id", "name"}, "labels": [], "fields": {}}: where people create tickets (app/domain/tickets.py)
    tickets: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")
    roles: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")      # what differs from the roles of the organisation, like Tenant.roles
    menu_off: Mapped[list] = mapped_column(JSON, default=list, server_default="[]")   # items of its menu that are switched off (app/domain/project_menu.py)
    archived: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    created_by: Mapped[str] = mapped_column(String(120), default="local-user")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)

    runs: Mapped[list["PipelineRun"]] = relationship(back_populates="workspace", cascade="all, delete-orphan")


class ConfluencePage(Base):
    """A page that this app wrote in Confluence: one for each document of a feature, and one above them ("doc_key" is empty)."""

    __tablename__ = "confluence_pages"
    __table_args__ = (UniqueConstraint("master_id", "doc_key", name="uq_confluence_page"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    master_id: Mapped[str] = mapped_column(String(36), index=True)
    doc_key: Mapped[str] = mapped_column(String(100), default="")
    space_id: Mapped[str] = mapped_column(String(40))
    page_id: Mapped[str] = mapped_column(String(40), index=True)
    url: Mapped[str] = mapped_column(String(1000), default="")
    page_version: Mapped[int] = mapped_column(Integer, default=1)      # of the page in Confluence, as this app left it
    version_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    version: Mapped[int | None] = mapped_column(Integer, nullable=True)      # of the document
    written_by: Mapped[str] = mapped_column(String(120))
    written_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)


class PromptVersion(Base):
    """The project's master prompt, one row per saved change. The newest row is in use."""

    __tablename__ = "prompt_versions"
    __table_args__ = (UniqueConstraint("workspace_id", "version", name="uq_prompt_version"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    text: Mapped[str | None] = mapped_column(Text, nullable=True)       # None: the default text
    documents: Mapped[dict] = mapped_column(JSON, default=dict)         # {doc_key: extra instructions}
    sections: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")   # {doc_key: {section key: what to write}}, only what was changed
    created_by: Mapped[str] = mapped_column(String(120), default="local-user")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class PipelineRun(Base):
    __tablename__ = "pipeline_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    status: Mapped[str] = mapped_column(String(30), default="active")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    # documents created without Jira in one go: {name, documents, repositories, notes, links, started_by}; else None
    quick: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    # documentation: the 19 steps, from requirements and code to SRS, HLD, LLD and the rest. requirements: Requirement Intelligence,
    # BRD, PRD and FRS from Jira, Confluence and files only; steps 11 and 12 (code) are passed over (app/pipeline/engine.py)
    kind: Mapped[str] = mapped_column(String(20), default="documentation", server_default="documentation")

    workspace: Mapped[Workspace] = relationship(back_populates="runs")
    stages: Mapped[list["StageRun"]] = relationship(
        back_populates="run", cascade="all, delete-orphan", order_by="StageRun.stage_no"
    )


class StageRun(Base):
    __tablename__ = "stage_runs"
    __table_args__ = (UniqueConstraint("run_id", "stage_no", name="uq_stage_per_run"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    run_id: Mapped[str] = mapped_column(ForeignKey("pipeline_runs.id"), index=True)
    stage_no: Mapped[int] = mapped_column(Integer)
    stage_key: Mapped[str] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(30))
    attempt: Mapped[int] = mapped_column(Integer, default=0)
    model_override: Mapped[str | None] = mapped_column(String(80), nullable=True)
    inputs: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    progress: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    output: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    run: Mapped[PipelineRun] = relationship(back_populates="stages")


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str | None] = mapped_column(String(36), index=True, nullable=True)      # for what is about an organisation itself
    workspace_id: Mapped[str | None] = mapped_column(String(36), index=True, nullable=True)
    run_id: Mapped[str | None] = mapped_column(String(36), index=True, nullable=True)
    actor: Mapped[str] = mapped_column(String(120), default="system")
    action: Mapped[str] = mapped_column(String(80))
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class LLMCall(Base):
    """One row per model call: which prompt version, which model, cached or not, and whether output passed the guard."""

    __tablename__ = "llm_calls"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), default=DEFAULT_TENANT, server_default=DEFAULT_TENANT, index=True)
    run_id: Mapped[str | None] = mapped_column(String(36), index=True, nullable=True)
    stage_no: Mapped[int | None] = mapped_column(Integer, nullable=True)
    prompt_id: Mapped[str] = mapped_column(String(120))
    prompt_version: Mapped[str] = mapped_column(String(20))
    model_alias: Mapped[str] = mapped_column(String(80))
    provider: Mapped[str] = mapped_column(String(40))
    cache_hit: Mapped[bool] = mapped_column(Boolean, default=False)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    guard_ok: Mapped[bool] = mapped_column(Boolean, default=False)
    guard_report: Mapped[dict] = mapped_column(JSON, default=dict)
    at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, index=True)
    # What it used (app/llm/usage.py). None: not known
    model_id: Mapped[str | None] = mapped_column(String(120), nullable=True)         # the name of the model at its provider
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)         # everything sent, repeated text included
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    repeated_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)      # of the input: the same beginning as the request before
    cached_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)        # of the input: read from the provider's cache, as it says
    tokens_from: Mapped[str | None] = mapped_column(String(12), nullable=True)       # model | log | estimate
    attempt: Mapped[int | None] = mapped_column(Integer, nullable=True)              # 2 and more: the answer before was rejected
    parts: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)   # characters: {instructions, sources, task, corrections}
    # What it was for (StageContext.about)
    feature_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    master_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    doc_code: Mapped[str | None] = mapped_column(String(2), nullable=True)
    doc_key: Mapped[str | None] = mapped_column(String(100), nullable=True)
    section: Mapped[str | None] = mapped_column(String(200), nullable=True)
    document_version_id: Mapped[str | None] = mapped_column(String(36), nullable=True)   # the version it helped to write, once that is saved
    traced_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)     # when it was sent to Langfuse
    correlation_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)   # the request that led to it (app/correlation.py)
    # Which part of the platform asked (app/llm/spend.py): pipeline | delivery | assistant. None: the pipeline, before parts were recorded
    part: Mapped[str | None] = mapped_column(String(20), nullable=True, index=True)
    project_id: Mapped[str | None] = mapped_column(String(36), nullable=True)        # for delivery and the assistant; the pipeline has it through run_id


class StageEvent(Base):
    """Append-only progress log. The UI streams these over SSE so users see work happening, not a spinner."""

    __tablename__ = "stage_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(36), index=True)
    stage_no: Mapped[int] = mapped_column(Integer)
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    level: Mapped[str] = mapped_column(String(10), default="info")  # info | success | warning | error
    message: Mapped[str] = mapped_column(Text)
    pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class ImportBatch(Base):
    """Step 2. A saved, reusable list of pasted or browsed features. One batch is active per run."""

    __tablename__ = "import_batches"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("pipeline_runs.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    raw_text: Mapped[str] = mapped_column(Text, default="")
    browse_items: Mapped[list] = mapped_column(JSON, default=list)
    options: Mapped[dict] = mapped_column(JSON, default=dict)
    text_sha256: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20), default="processing")  # processing | saved | failed | superseded
    stats: Mapped[dict] = mapped_column(JSON, default=dict)
    created_by: Mapped[str] = mapped_column(String(120), default="local-user")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)

    entries: Mapped[list["ImportEntry"]] = relationship(
        back_populates="batch", cascade="all, delete-orphan", order_by="ImportEntry.position"
    )


class ImportEntry(Base):
    __tablename__ = "import_entries"
    __table_args__ = (UniqueConstraint("batch_id", "position", name="uq_entry_position"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    batch_id: Mapped[str] = mapped_column(ForeignKey("import_batches.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(20))       # jira_key | jira_url | name | name_and_key | unsupported_url | invalid
    status: Mapped[str] = mapped_column(String(20))     # ready | needs_review | not_a_feature
    name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    aliases: Mapped[list] = mapped_column(JSON, default=list)
    jira_key: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    raw_values: Mapped[list] = mapped_column(JSON, default=list)
    lines: Mapped[list] = mapped_column(JSON, default=list)
    sources: Mapped[list] = mapped_column(JSON, default=list)   # paste | browse | file
    merged_count: Mapped[int] = mapped_column(Integer, default=0)
    notes: Mapped[list] = mapped_column(JSON, default=list)
    possible_duplicate_of: Mapped[list] = mapped_column(JSON, default=list)
    included: Mapped[bool] = mapped_column(Boolean, default=True)
    files_only: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())      # uploaded files instead of Jira and Confluence, see app/domain/files_only.py

    batch: Mapped[ImportBatch] = relationship(back_populates="entries")


# ============================================================================ steps 3-10

class Account(Base):
    """A person who can sign in (AUTH_MODE=password). Which organisations they belong to: TenantMember. `is_platform_admin`: manages the
    organisations, which alone gives no access to the projects in them."""

    __tablename__ = "accounts"

    user: Mapped[str] = mapped_column(String(120), primary_key=True)
    display_name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(300))
    is_platform_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class AccountIdentity(Base):
    """Which person of a sign-in service (provider and its permanent number for them) owns an account. Base for SSO, see app/sso.py."""

    __tablename__ = "account_identities"

    provider: Mapped[str] = mapped_column(String(60), primary_key=True)
    subject: Mapped[str] = mapped_column(String(255), primary_key=True)
    user: Mapped[str] = mapped_column(ForeignKey("accounts.user", ondelete="CASCADE"), index=True)
    email: Mapped[str] = mapped_column(String(320), default="")      # as it was then, for administrators; nobody is recognised by it
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    seen_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class SignIn(Base):
    """An open session. The token itself is only in the browser."""

    __tablename__ = "sign_ins"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user: Mapped[str] = mapped_column(ForeignKey("accounts.user", ondelete="CASCADE"), index=True)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
    tenant_id: Mapped[str | None] = mapped_column(String(36), nullable=True)      # the organisation they are looking at


class WorkspaceMember(Base):
    """Who may act in a workspace and in which role (app/roles.py). Who somebody is: app/auth.py."""

    __tablename__ = "workspace_members"
    __table_args__ = (UniqueConstraint("workspace_id", "user", name="uq_member"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    user: Mapped[str] = mapped_column(String(120))
    display_name: Mapped[str] = mapped_column(String(120))
    roles: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class CustomDocumentType(Base):
    """A document type added by the workspace's users (see app/domain/catalog.py)."""

    __tablename__ = "custom_document_types"
    __table_args__ = (UniqueConstraint("workspace_id", "code", name="uq_custom_doc_code"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    code: Mapped[str] = mapped_column(String(2))
    title: Mapped[str] = mapped_column(String(80))
    file_name: Mapped[str] = mapped_column(String(120))
    audience: Mapped[str] = mapped_column(String(200))
    sections: Mapped[list] = mapped_column(JSON, default=list)   # [{title, guidance}]
    needs_code: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    optional: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())  # for single features
    created_by: Mapped[str] = mapped_column(String(120), default="local-user")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class MasterFeature(Base):
    """A project's feature or platform topic that outlives runs (see app/domain/master.py)."""

    __tablename__ = "master_features"
    __table_args__ = (UniqueConstraint("workspace_id", "jira_key", name="uq_master_jira_key"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    workspace_id: Mapped[str] = mapped_column(String(36), index=True)
    name: Mapped[str] = mapped_column(String(300))
    canon: Mapped[str] = mapped_column(String(300), index=True)   # name for comparison
    category: Mapped[str] = mapped_column(String(20), default="product")   # product | other
    jira_key: Mapped[str | None] = mapped_column(String(40), nullable=True)
    jira_issues: Mapped[list] = mapped_column(JSON, default=list, server_default="[]")   # several issues chosen in step 3; jira_key is then empty
    releases: Mapped[list] = mapped_column(JSON, default=list, server_default="[]")   # quarters it belongs to
    counters: Mapped[dict] = mapped_column(JSON, default=dict)    # {doc_key: highest version ever used}
    parent_id: Mapped[str | None] = mapped_column(String(36), nullable=True)     # docs site menu, see app/domain/menu.py
    position: Mapped[int | None] = mapped_column(Integer, nullable=True)
    site_versions: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")      # see app/domain/site_versions.py
    prompts: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")   # {doc_key: {"extra": text, "sections": {section key: what to write}}}
    playwright: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")      # FeatureConfig in app/domain/portals.py; empty: off
    files_only: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())      # uploaded files instead of Jira and Confluence, see app/domain/files_only.py
    created_by: Mapped[str] = mapped_column(String(120), default="system")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class Feature(Base):
    """Step 3 onward: one resolved feature in a run, with its action (step 4) and documents (step 5)."""

    __tablename__ = "features"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    run_id: Mapped[str] = mapped_column(ForeignKey("pipeline_runs.id"), index=True)
    master_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    position: Mapped[int] = mapped_column(Integer)
    entry_ids: Mapped[list] = mapped_column(JSON, default=list)
    input_label: Mapped[str] = mapped_column(String(300))
    resolution: Mapped[str] = mapped_column(String(20))  # resolved | ambiguous | unmatched | manual | excluded | error
    jira_key: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    # several issues documented as one feature: [{key, summary, type, status, url}]. jira_key is then empty and the
    # feature is known by its name.
    jira_issues: Mapped[list] = mapped_column(JSON, default=list, server_default="[]")
    name: Mapped[str | None] = mapped_column(String(300), nullable=True)
    issue_type: Mapped[str | None] = mapped_column(String(60), nullable=True)
    jira_status: Mapped[str | None] = mapped_column(String(60), nullable=True)
    fix_versions: Mapped[list] = mapped_column(JSON, default=list)
    parent_key: Mapped[str | None] = mapped_column(String(40), nullable=True)
    jira_updated: Mapped[str | None] = mapped_column(String(40), nullable=True)
    url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    candidates: Mapped[list] = mapped_column(JSON, default=list)
    notes: Mapped[list] = mapped_column(JSON, default=list)
    mock: Mapped[bool] = mapped_column(Boolean, default=False)
    files_only: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())      # uploaded files instead of Jira and Confluence, see app/domain/files_only.py
    # step 4
    action: Mapped[str | None] = mapped_column(String(10), nullable=True)  # create | update | skip
    action_ack: Mapped[bool] = mapped_column(Boolean, default=False)
    existing_docs: Mapped[dict] = mapped_column(JSON, default=dict)
    # step 5
    doc_mode: Mapped[str | None] = mapped_column(String(20), nullable=True)  # all | recommended | custom
    documents: Mapped[list] = mapped_column(JSON, default=list)
    recommendations: Mapped[list] = mapped_column(JSON, default=list)


class Repository(Base):
    """Workspace-level repository catalog. Features map to these in step 6."""

    __tablename__ = "repositories"
    __table_args__ = (UniqueConstraint("workspace_id", "full_name", name="uq_repo"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    full_name: Mapped[str] = mapped_column(String(200))  # owner/name
    kind: Mapped[str] = mapped_column(String(20))        # see RepoKind in app/api/sources.py
    default_branch: Mapped[str | None] = mapped_column(String(200), nullable=True)
    branch: Mapped[str | None] = mapped_column(String(200), nullable=True)  # set by a user; None: chosen per feature
    status: Mapped[str] = mapped_column(String(20), default="unchecked")  # unchecked | ok | access_denied | not_found
    detail: Mapped[str] = mapped_column(Text, default="")
    mock: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class FeatureRepo(Base):
    __tablename__ = "feature_repos"
    __table_args__ = (UniqueConstraint("feature_id", "repo_id", name="uq_feature_repo"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    feature_id: Mapped[str] = mapped_column(ForeignKey("features.id", ondelete="CASCADE"), index=True)
    repo_id: Mapped[str] = mapped_column(ForeignKey("repositories.id", ondelete="CASCADE"), index=True)
    included: Mapped[bool] = mapped_column(Boolean, default=True)
    mapping: Mapped[str] = mapped_column(String(20), default="suggested")  # suggested | confirmed
    mapping_reason: Mapped[str] = mapped_column(Text, default="")
    candidates: Mapped[list] = mapped_column(JSON, default=list)
    selected_branch: Mapped[str | None] = mapped_column(String(200), nullable=True)
    selected_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    commit_date: Mapped[str | None] = mapped_column(String(40), nullable=True)
    selection_method: Mapped[str | None] = mapped_column(String(20), nullable=True)  # automatic | repository | manual
    rationale: Mapped[str] = mapped_column(Text, default="")
    needs_choice: Mapped[bool] = mapped_column(Boolean, default=False)


class Source(Base):
    """Step 6: one discovered or manually added source for a feature."""

    __tablename__ = "sources"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    run_id: Mapped[str] = mapped_column(ForeignKey("pipeline_runs.id"), index=True)
    feature_id: Mapped[str] = mapped_column(ForeignKey("features.id", ondelete="CASCADE"), index=True)
    category: Mapped[str] = mapped_column(String(30))   # jira_issue | confluence_page | attachment | postman
    doc_type: Mapped[str] = mapped_column(String(20))   # epic | story | linked | prd | brd | frs | srs | hld | lld | sdd | api_spec | test | design | other
    title: Mapped[str] = mapped_column(String(500))
    ref: Mapped[str] = mapped_column(String(1000))      # URL or key
    external_id: Mapped[str] = mapped_column(String(200))
    version: Mapped[str | None] = mapped_column(String(100), nullable=True)
    mime: Mapped[str | None] = mapped_column(String(120), nullable=True)
    size: Mapped[int | None] = mapped_column(Integer, nullable=True)
    verification: Mapped[str] = mapped_column(String(20))  # verified | suggested
    relation: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(30), default="available")
    included: Mapped[bool] = mapped_column(Boolean, default=True)
    origin: Mapped[str] = mapped_column(String(20), default="discovered")  # discovered | manual
    mock: Mapped[bool] = mapped_column(Boolean, default=False)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)


class MissingSourceAck(Base):
    """A person's decision to continue without an expected source, with the reason."""

    __tablename__ = "missing_source_acks"
    __table_args__ = (UniqueConstraint("feature_id", "expectation", name="uq_missing_ack"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    feature_id: Mapped[str] = mapped_column(ForeignKey("features.id", ondelete="CASCADE"), index=True)
    expectation: Mapped[str] = mapped_column(String(40))
    reason: Mapped[str] = mapped_column(Text)
    actor: Mapped[str] = mapped_column(String(120))
    at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class PostmanCollection(Base):
    """A Postman collection or a Swagger (OpenAPI) file: `content` says which."""

    __tablename__ = "postman_collections"

    @property
    def format(self) -> str:
        return "swagger" if "paths" in (self.content or {}) else "postman"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    run_id: Mapped[str] = mapped_column(ForeignKey("pipeline_runs.id"), index=True)
    feature_id: Mapped[str | None] = mapped_column(ForeignKey("features.id", ondelete="CASCADE"), nullable=True)
    name: Mapped[str] = mapped_column(String(300))
    origin: Mapped[str] = mapped_column(String(10))   # url | upload | project (a link in the project settings)
    source_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    uid: Mapped[str | None] = mapped_column(String(200), nullable=True)
    content: Mapped[dict] = mapped_column(JSON, default=dict)   # without its secrets
    sha256: Mapped[str] = mapped_column(String(64))
    request_count: Mapped[int] = mapped_column(Integer, default=0)
    folders: Mapped[list] = mapped_column(JSON, default=list)
    included: Mapped[bool] = mapped_column(Boolean, default=True)
    redactions: Mapped[int] = mapped_column(Integer, default=0)
    mock: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class Baseline(Base):
    """Immutable snapshot approved at a gate: kind 'source' (Gate A) or 'requirement' (Gate B)."""

    __tablename__ = "baselines"
    __table_args__ = (UniqueConstraint("run_id", "kind", "version", name="uq_baseline_version"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    run_id: Mapped[str] = mapped_column(ForeignKey("pipeline_runs.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft | approved | rejected | superseded
    snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    fingerprint: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    decided_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class Approval(Base):
    __tablename__ = "approvals"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    run_id: Mapped[str] = mapped_column(ForeignKey("pipeline_runs.id"), index=True)
    stage_no: Mapped[int] = mapped_column(Integer)
    baseline_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    decision: Mapped[str] = mapped_column(String(20))   # approve | request_changes | reject
    actor: Mapped[str] = mapped_column(String(120))
    roles: Mapped[list] = mapped_column(JSON, default=list)
    comment: Mapped[str] = mapped_column(Text, default="")
    return_to: Mapped[int | None] = mapped_column(Integer, nullable=True)
    at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class SourceDocument(Base):
    """Step 8: normalized text of one source, split into citable sections (snippets)."""

    __tablename__ = "source_documents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    run_id: Mapped[str] = mapped_column(ForeignKey("pipeline_runs.id"), index=True)
    baseline_id: Mapped[str] = mapped_column(String(36), index=True)
    feature_id: Mapped[str] = mapped_column(ForeignKey("features.id", ondelete="CASCADE"), index=True)
    source_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    postman_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    code: Mapped[str] = mapped_column(String(20))       # citation prefix, e.g. D7
    title: Mapped[str] = mapped_column(String(500))
    kind: Mapped[str] = mapped_column(String(30))
    doc_type: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20))     # extracted | needs_review | unsupported | failed
    extractor: Mapped[str] = mapped_column(String(40))
    sections: Mapped[list] = mapped_column(JSON, default=list)  # [{id, heading, text, page}]
    text_chars: Mapped[int] = mapped_column(Integer, default=0)
    content_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    mock: Mapped[bool] = mapped_column(Boolean, default=False)


class RequirementSet(Base):
    """Step 9 result for one feature: status, conflicts and open questions. Requirements are rows below."""

    __tablename__ = "requirement_sets"
    __table_args__ = (UniqueConstraint("run_id", "feature_id", name="uq_reqset"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    run_id: Mapped[str] = mapped_column(ForeignKey("pipeline_runs.id"), index=True)
    feature_id: Mapped[str] = mapped_column(ForeignKey("features.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(20))     # done | failed | no_sources | not_needed
    conflicts: Mapped[list] = mapped_column(JSON, default=list)
    open_questions: Mapped[list] = mapped_column(JSON, default=list)
    stats: Mapped[dict] = mapped_column(JSON, default=dict)
    models: Mapped[list] = mapped_column(JSON, default=list)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    baseline_id: Mapped[str] = mapped_column(String(36))


class Requirement(Base):
    __tablename__ = "requirements"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    run_id: Mapped[str] = mapped_column(ForeignKey("pipeline_runs.id"), index=True)
    feature_id: Mapped[str] = mapped_column(ForeignKey("features.id", ondelete="CASCADE"), index=True)
    req_id: Mapped[str] = mapped_column(String(60))
    type: Mapped[str] = mapped_column(String(20))        # business | functional | non_functional | constraint
    statement: Mapped[str] = mapped_column(Text)
    acceptance_criteria: Mapped[list] = mapped_column(JSON, default=list)
    citations: Mapped[list] = mapped_column(JSON, default=list)
    evidence: Mapped[list] = mapped_column(JSON, default=list)   # [{snippet, quote}]
    confidence: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(20), default="proposed")  # proposed | accepted | rejected
    origin: Mapped[str] = mapped_column(String(10), default="model")     # model | human
    original: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    edited_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    review_note: Mapped[str] = mapped_column(Text, default="")


class Clarification(Base):
    """Requirement runs, between steps 9 and 10: the answer to one open question of a feature, who gave it, when and how.
    An answer can add a requirement (origin human); a question can also be marked as not needed. The answers stay when
    step 9 runs again: the requirements they added are added again (app/requirements/clarify.py)."""

    __tablename__ = "clarifications"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    run_id: Mapped[str] = mapped_column(ForeignKey("pipeline_runs.id", ondelete="CASCADE"), index=True)
    feature_id: Mapped[str] = mapped_column(ForeignKey("features.id", ondelete="CASCADE"), index=True)
    question: Mapped[str] = mapped_column(Text)
    outcome: Mapped[str] = mapped_column(String(20))               # answered | not_needed
    answer: Mapped[str] = mapped_column(Text, default="")
    answered_by: Mapped[str] = mapped_column(String(200), default="")  # the stakeholder who answered
    channel: Mapped[str] = mapped_column(String(20), default="")       # meeting | email | call | chat | document | other
    answered_on: Mapped[str] = mapped_column(String(10), default="")   # YYYY-MM-DD
    statement: Mapped[str | None] = mapped_column(Text, nullable=True)  # the requirement the answer adds
    req_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    req_id: Mapped[str | None] = mapped_column(String(60), nullable=True)
    recorded_by: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


# ============================================================================ steps 11-19

class Analysis(Base):
    """Step 11 result for one feature: code evidence, endpoints, data models, OpenAPI, reconciliation, diagrams."""

    __tablename__ = "analyses"
    __table_args__ = (UniqueConstraint("run_id", "feature_id", name="uq_analysis"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    run_id: Mapped[str] = mapped_column(ForeignKey("pipeline_runs.id"), index=True)
    feature_id: Mapped[str] = mapped_column(ForeignKey("features.id", ondelete="CASCADE"), index=True)
    baseline_id: Mapped[str] = mapped_column(String(36))
    status: Mapped[str] = mapped_column(String(20))   # done | partial | failed
    repos: Mapped[list] = mapped_column(JSON, default=list)        # [{repo, kind, sha, files_scanned, files_used}]
    files: Mapped[list] = mapped_column(JSON, default=list)        # [{code, repo, path, sha, why}]
    endpoints: Mapped[list] = mapped_column(JSON, default=list)    # [{method, path, repo, file, line, handler, code_ref}]
    data_models: Mapped[list] = mapped_column(JSON, default=list)
    client_calls: Mapped[list] = mapped_column(JSON, default=list)
    openapi: Mapped[dict] = mapped_column(JSON, default=dict)
    openapi_valid: Mapped[bool] = mapped_column(Boolean, default=False)
    openapi_errors: Mapped[list] = mapped_column(JSON, default=list)
    reconciliation: Mapped[dict] = mapped_column(JSON, default=dict)
    diagrams: Mapped[list] = mapped_column(JSON, default=list)     # [{key, title, mermaid, basis}]
    change_impact: Mapped[dict] = mapped_column(JSON, default=dict)
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    stats: Mapped[dict] = mapped_column(JSON, default=dict)


class GapCheck(Base):
    """The optional GAP analysis of one feature. Only what the model found and what people changed is stored; the rest is
    worked out from the requirements and the code whenever it is shown."""

    __tablename__ = "gap_checks"
    __table_args__ = (UniqueConstraint("run_id", "feature_id", name="uq_gap_check"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    run_id: Mapped[str] = mapped_column(ForeignKey("pipeline_runs.id"), index=True)
    feature_id: Mapped[str] = mapped_column(ForeignKey("features.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="none")     # none | running | done | stopped | failed
    items: Mapped[dict] = mapped_column(JSON, default=dict)             # requirement id -> {result, basis, model, at, override}
    progress: Mapped[dict] = mapped_column(JSON, default=dict)
    # {repositories: [{id, repo, kind, branch, sha, date, files, mock}], words}; empty: the code of step 11 is used
    code: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")
    # {used, at, screens, results: {requirement id: what was on screen}, error}; empty or used = false: without Playwright
    ui: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_by: Mapped[str] = mapped_column(String(120), default="system")
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)


class GapAction(Base):
    """What a person did about a result of the GAP analysis: a ticket created or linked, or the result dismissed. It belongs to the feature and
    the wording of the requirement, not to a run, so the next run shows it too (app/domain/tickets.py)."""

    __tablename__ = "gap_actions"
    __table_args__ = (UniqueConstraint("workspace_id", "feature_key", "text_key", "kind", "key", name="uq_gap_action"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    feature_key: Mapped[str] = mapped_column(String(36), index=True)    # the feature of the project; without one, the feature of the run
    text_key: Mapped[str] = mapped_column(String(64))                   # of the wording of the requirement
    run_of: Mapped[str] = mapped_column(String(36))                     # the run it was done in. Not a key: the run may be deleted
    requirement: Mapped[str] = mapped_column(String(60))                # its number in that run
    text: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(20))                       # ticket | dismissed
    found: Mapped[str] = mapped_column(String(20))                      # the result at that time
    # ticket. An empty key: it is being created right now
    origin: Mapped[str] = mapped_column(String(20), default="")         # created | linked
    tool: Mapped[str] = mapped_column(String(120), default="")          # jira, or the name of the other tool
    key: Mapped[str] = mapped_column(String(120), default="")
    title: Mapped[str] = mapped_column(String(500), default="")
    url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    status: Mapped[str | None] = mapped_column(String(120), nullable=True)
    closed: Mapped[bool] = mapped_column(Boolean, default=False)
    mock: Mapped[bool] = mapped_column(Boolean, default=False)
    # dismissed
    why: Mapped[str] = mapped_column(String(20), default="")            # false_positive | not_needed
    reason: Mapped[str] = mapped_column(Text, default="")
    by: Mapped[str] = mapped_column(String(120))
    at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class UiExploration(Base):
    """What the running portal showed for one feature, read with Playwright MCP (app/domain/ui_check.py). Only when a person starts it."""

    __tablename__ = "ui_explorations"
    __table_args__ = (UniqueConstraint("run_id", "feature_id", name="uq_ui_exploration"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    run_id: Mapped[str] = mapped_column(ForeignKey("pipeline_runs.id"), index=True)
    feature_id: Mapped[str] = mapped_column(ForeignKey("features.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="none")     # none | running | done | stopped | failed
    config: Mapped[dict] = mapped_column(JSON, default=dict)            # as it was when it ran
    pages: Mapped[list] = mapped_column(JSON, default=list)             # in the order they were opened
    progress: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_by: Mapped[str] = mapped_column(String(120), default="system")
    read_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)      # when `pages` were read
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)


class GapCode(Base):
    """A file read for the GAP analysis from a repository and branch chosen there. Cited as G<number>#<section>. Kept apart
    from the approved sources, so it never becomes evidence for other documents."""

    __tablename__ = "gap_code"
    __table_args__ = (UniqueConstraint("run_id", "number", name="uq_gap_code"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    run_id: Mapped[str] = mapped_column(ForeignKey("pipeline_runs.id"), index=True)
    feature_id: Mapped[str] = mapped_column(ForeignKey("features.id", ondelete="CASCADE"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    repo: Mapped[str] = mapped_column(String(200))
    path: Mapped[str] = mapped_column(String(1000))
    sha: Mapped[str] = mapped_column(String(64))
    sections: Mapped[list] = mapped_column(JSON, default=list)
    mock: Mapped[bool] = mapped_column(Boolean, default=False)

    @property
    def title(self) -> str:
        return f"{self.repo} {self.path} @ {self.sha[:10]}"


class DocumentVersion(Base):
    """Step 13 onward: one version of one document (A-J) for one feature."""

    __tablename__ = "document_versions"
    __table_args__ = (UniqueConstraint("run_id", "feature_id", "code", "version", name="uq_doc_version"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    run_id: Mapped[str] = mapped_column(ForeignKey("pipeline_runs.id"), index=True)
    feature_id: Mapped[str] = mapped_column(ForeignKey("features.id", ondelete="CASCADE"), index=True)
    master_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    code: Mapped[str] = mapped_column(String(2))
    doc_key: Mapped[str | None] = mapped_column(String(100), nullable=True)   # document type across workspaces
    version: Mapped[int] = mapped_column(Integer)                  # counts per master feature and doc_key
    is_latest: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    status: Mapped[str] = mapped_column(String(20))  # draft | approved | changes_requested | superseded | published
    origin: Mapped[str] = mapped_column(String(10))  # model | system | human
    title: Mapped[str] = mapped_column(String(300))
    content: Mapped[dict] = mapped_column(JSON, default=dict)      # structured sections with citations
    markdown: Mapped[str] = mapped_column(Text, default="")
    diagrams: Mapped[list] = mapped_column(JSON, default=list)     # [{key, title, mermaid, svg, status, error}]
    citations: Mapped[list] = mapped_column(JSON, default=list)    # every source id cited
    unknowns: Mapped[int] = mapped_column(Integer, default=0)
    open_questions: Mapped[list] = mapped_column(JSON, default=list)
    models: Mapped[list] = mapped_column(JSON, default=list)
    inputs_fingerprint: Mapped[str] = mapped_column(String(64))
    issues: Mapped[list] = mapped_column(JSON, default=list)       # step 14 findings for this version
    review_comment: Mapped[str] = mapped_column(Text, default="")
    reviewed_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    stale: Mapped[bool] = mapped_column(Boolean, default=False)
    stale_reasons: Mapped[list] = mapped_column(JSON, default=list)
    created_by: Mapped[str] = mapped_column(String(120), default="system")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class Publication(Base):
    """Steps 16-17: the planned site change and, once approved, the pull request that carries it."""

    __tablename__ = "publications"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    run_id: Mapped[str] = mapped_column(ForeignKey("pipeline_runs.id"), index=True)
    status: Mapped[str] = mapped_column(String(20))   # planned | publishing | published | failed | superseded
    repo: Mapped[str] = mapped_column(String(200))
    base_branch: Mapped[str] = mapped_column(String(200))
    base_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    branch: Mapped[str] = mapped_column(String(200))
    files: Mapped[list] = mapped_column(JSON, default=list)        # [{path, action, sha256, bytes, doc_version_id}]
    bundle_path: Mapped[str] = mapped_column(String(500))
    link_report: Mapped[dict] = mapped_column(JSON, default=dict)
    commit_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    pr_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pr_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    pr_state: Mapped[str | None] = mapped_column(String(20), nullable=True)
    rollback: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    mock: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class SourceChangeEvent(Base):
    """Step 19: a detected change in a source of an approved baseline, with its relevance verdict."""

    __tablename__ = "source_change_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    workspace_id: Mapped[str] = mapped_column(String(36), index=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("pipeline_runs.id"), index=True)
    feature_id: Mapped[str] = mapped_column(String(36), index=True)
    check_id: Mapped[str] = mapped_column(String(36), index=True)
    source_kind: Mapped[str] = mapped_column(String(20))   # jira | confluence | code | postman | branch
    ref: Mapped[str] = mapped_column(String(500))
    title: Mapped[str] = mapped_column(String(500))
    old_fingerprint: Mapped[str | None] = mapped_column(String(200), nullable=True)
    new_fingerprint: Mapped[str | None] = mapped_column(String(200), nullable=True)
    verdict: Mapped[str] = mapped_column(String(20))       # relevant | not_relevant | missing | decision
    detail: Mapped[str] = mapped_column(Text)
    evidence: Mapped[dict] = mapped_column(JSON, default=dict)
    affected_docs: Mapped[list] = mapped_column(JSON, default=list)   # [{code, title, reason}]
    status: Mapped[str] = mapped_column(String(20), default="open")   # open | dismissed | queued
    update_run_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    detected_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


# Delivery Intelligence keeps its tables in its own package (app/delivery/models.py); they are registered here with the rest.
from app.delivery import models as _delivery_models  # noqa: E402,F401
from app.assistant import models as _assistant_models  # noqa: E402,F401
from app.docops import models as _docops_models  # noqa: E402,F401  (continuous documentation: proposals and checks)
