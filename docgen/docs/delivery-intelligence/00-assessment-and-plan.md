# Delivery Intelligence: assessment of the existing system, and the plan

State: 18 December 2026. Phase 0 of the master prompt. **No code was changed for this document.**

Nothing below is built yet. It is a proposal for approval. The decisions that are open are collected in [section 10](#10-decisions-needed-before-phase-1).

Contents

1. [What exists today](#1-what-exists-today)
2. [Inventory of functionality](#2-inventory-of-functionality)
3. [What can be reused](#3-what-can-be-reused)
4. [Gap analysis](#4-gap-analysis)
5. [Target architecture](#5-target-architecture)
6. [Data model strategy](#6-data-model-strategy)
7. [Integration strategy](#7-integration-strategy)
8. [Human in the loop and configuration](#8-human-in-the-loop-and-configuration)
9. [Roadmap](#9-roadmap)
10. [Decisions needed before phase 1](#10-decisions-needed-before-phase-1)
11. [Risks](#11-risks)

---

## 1. What exists today

The repository is the **iGOT documentation pipeline**: a 19-step, gate-controlled workflow that turns Jira, Confluence, code, Swagger, Postman and uploaded files into reviewed documents (overview, SRS, HLD, LLD, SDD, API, user manual, context diagrams, GAP analysis) and publishes chosen versions. It is described in [docs/documentation-pipeline](../documentation-pipeline/architecture.md).

| Layer | Technology | Where |
|---|---|---|
| UI | React 18, TypeScript, Vite. No router library, no chart library, no UI kit. Mermaid for diagrams | `frontend/src` |
| API | FastAPI, Pydantic 2, one process | `backend/app/api` (29 routers) |
| Data | SQLAlchemy 2, Alembic (27 migrations), SQLite WAL; PostgreSQL prepared and tested for organisations | `backend/app/models.py`, `backend/migrations` |
| Jobs | In-process asyncio `JobManager`, per-organisation limits, idempotent submit by key | `backend/app/pipeline/jobs.py` |
| Schedules | One loop, every 60 s, checks source changes | `backend/app/scheduler.py` |
| Workflow | Durable state machine of 19 fixed steps, 5 gates, audit events | `backend/app/pipeline/engine.py`, `stages.py` |
| Models | Router with fallback chains; Ollama, OpenAI-compatible, Anthropic, Rovo. Online models need project consent | `backend/app/llm` |
| AI safety | JSON prompt templates, guard: schema, citation ids, UNKNOWN rule, repair loop | `backend/app/prompts` |
| Connectors | `Integration` + typed `Tool` contract, read-only by default, redaction, mock labelling, cache | `backend/app/tools` |
| Tenancy | `Tenant` (organisation), members, encrypted connections, model allow-list, limits, scoped cache and services | `backend/app/tenancy.py` |
| Access | Accounts (scrypt), sessions, SSO base; `guard` before every request; permission (not role) checks; roles editable per organisation and project | `backend/app/auth.py`, `roles.py` |
| Usage | Every model call recorded with tokens; prices; optional Langfuse | `backend/app/llm/usage.py`, `langfuse.py` |
| Deploy | Docker compose (app + nginx for the public site), Caddy/nginx examples | `deploy/` |
| Tests | 45 pytest modules, a fake LLM, no network needed | `backend/tests` |

**Observed facts that matter for the plan**

* The `docgen` folder is **not committed to Git**. `git status` in `ai-projects-repo` shows it as untracked. There is no history to roll back to except `docgen-before-changes.tar.gz`.
* `backend/.env` is empty here: no Jira, Confluence, GitHub or SonarQube credentials are configured on this machine. Real integrations cannot be validated now.
* No spreadsheet library is installed (`openpyxl`, `xlrd`, `pandas` are absent). `numpy` is present indirectly.
* The models are local (Ollama, `qwen2.5:14b-instruct`) and slow without a GPU: about 4 h for 8 large documents on a laptop. The decision of 16 December stands: **local models only**.
* All work happens inside this `docgen` application. The separate `ai-projects-repo/delivery-intelligence` folder is out of scope and is not used.

## 2. Inventory of functionality

| Area | Built | Notes |
|---|---|---|
| Projects (`workspaces`) with quarters (`releases` JSON), settings, menu, archive, delete | Yes | Quarters are plain labels, no dates |
| 19-step pipeline with gates A–E, request changes / reject with return targets | Yes | Fixed steps, not configurable workflows |
| Frozen baselines with fingerprint, pinned commits | Yes | `baselines`, `approvals` |
| Features, master features, document versions, chosen site versions | Yes | |
| Files-only features (no Jira) | Yes | `domain/files_only.py` |
| Bulk import of feature lists (paste, browse Jira, tabular text) | Yes | Deterministic parser, no LLM, never drops input silently |
| GAP analysis, ticket creation to Jira or another tool | Yes | Writes only after a person presses |
| Playwright portal reading | Optional | |
| Organisations, people, roles, permissions per organisation and project | Yes | |
| Platform administration: organisations, limits, pause, models | Yes | |
| Usage and cost | Yes | |
| Public docs site, Confluence writing, PR to docs repo | Yes | |
| Delivery, estimation, QA, release, resource, meeting, knowledge, copilot | **No** | Nothing exists |
| Spreadsheet (XLSX) reading | **No** | CSV text only, for feature lists |
| Generic configuration inheritance, feature toggles, entitlements | **Partly** | Project settings override server defaults; menu hides pages; tenant `limits` and `models`. No BU level, no entitlement plans |
| Generic approval / decision register | **No** | Approvals are tied to pipeline steps |
| Configurable workflow engine | **No** | Only the fixed 19 steps |

## 3. What can be reused

| Existing piece | Reused for | How |
|---|---|---|
| `Tenant`, `TenantMember`, `tenancy.container_of` | Tenant isolation of every new table and service | New tables carry `tenant_id` and `project_id`; services come from the tenant container |
| `Workspace` | **The delivery project** | A delivery project is a workspace. Docgen and delivery share people, roles, organisation and project URL. No second project concept |
| `auth.guard`, `project_of` | Access to every new endpoint | New routes use `ws_id` in the path, so the guard resolves the project and answers "not found" across tenants without extra code |
| `roles.PERMISSIONS`, `require` | Fine-grained rights | Add delivery permissions and standard delivery roles; editable per organisation and project like today |
| `engine.audit` / `AuditEvent` | Audit of every change | Same table, new action names `di.*` |
| `JobManager` | Imports, analytics, syncs | Same idempotent jobs and per-tenant limits |
| `scheduler.monitor_loop` pattern | Scheduled syncs, quarter-end reminders | A second loop with the same shape |
| `Integration` / `Tool` / `ToolRegistry` | Connector framework | A `DataConnector` contract on top: capabilities, extract, normalise, health. Jira tool is extended, not replaced |
| `tools/http.py` | Retry, 429 handling, no retry for writes | As is |
| `secret_box`, tenant `connections` | Credentials of new connectors (SonarQube, timesheets) | Add kinds to `CONNECTIONS` |
| LLM router, prompt runner, guard | Field-mapping suggestions, narratives, copilot | Same guard: every claim needs an evidence id; UNKNOWN when not stated. Local models only |
| `Baseline` idea (frozen copy + fingerprint) | Project baselines, estimate baselines, sizing model versions | Same pattern in new tables |
| Import parser rules (never drop input, merge only on exact identity) | Spreadsheet import | Same rules applied to rows |
| Document generation pipeline | Document Generation Agent | Called through a contract (section 5.4), never changed inside |
| Mermaid CLI rendering | Diagrams embedded as images in reports | As is |
| Fake LLM and test fixtures | Tests of new agents | As is |

## 4. Gap analysis

| Required by the master prompt | Today | Gap | Phase |
|---|---|---|---|
| Configuration inheritance (platform → tenant → BU → project → sprint/release → repo → env → workflow/action) with origin shown | Server → project only | New config resolver with scopes, locks and origin | 1 |
| Feature availability vs entitlement vs tenant config vs permission vs workflow activation | Menu and limits only | Module registry + entitlement plans + toggle checks in jobs | 1 |
| Business units / departments | None | New table, optional link from project | 1 |
| Common project data model with provenance | None | Project Data Hub tables | 1–2 |
| Platform-native work management | None | Work items, sprints, quarters, worklogs, UI | 2 |
| Excel/CSV continuous sync with mapping templates, validation, preview, diff | CSV text for feature lists | Spreadsheet connector, mapping, validation, diff, apply after approval | 2 |
| Jira as delivery source | Jira read tools for documents | Issue search with fields, worklogs, sprints; normalisation | 2 |
| Field-level source of truth, conflicts | None | Ownership rules, conflict table and screen | 2 |
| Estimation intelligence, quarter closure, sizing model versions, calibration | None | New module, the flagship | 3 |
| Delivery forecast, capacity, scope change, what-if | None | New module | 3 |
| Decision & Approval Register, autonomy modes | Step gates only | Generic register and action policies | 1 |
| Workflow engine | Fixed 19 steps | Declarative templates executed by an orchestrator | 1 (basic), 5 (designer) |
| QA, UAT, environments, SonarQube, release gates | None | New modules | 4 |
| Teams / meetings | None | Optional connector; manual notes first | 5 |
| Knowledge Q&A, copilot | Document search on the docs site only | Retrieval over hub records with access control | 6 |
| Several processes, queue | One process | Accept for phases 1–3; queue later (risk R4) | later |

## 5. Target architecture

### 5.1 Principle

Delivery Intelligence is a **new package inside the same backend** (`backend/app/delivery/`), with its own routers (`/api/projects/{ws_id}/delivery/...`), its own tables (prefix `di_`) and its own migrations. It is switched on per installation (`DELIVERY_INTELLIGENCE=on`), per organisation (entitlement) and per project (module toggle). With it off, nothing of it is mounted, scheduled or shown, and the documentation pipeline behaves exactly as today.

**Why not a separate service now.** The existing app is one process with SQLite, by design, and tenancy, roles, sessions and audit are in that process. A second service would need its own copy of all four, or a token exchange, before it delivers any value. The package boundary is kept strict (no imports from `delivery` into `pipeline`, and the docgen side is called only through one adapter), so it can be split out later when the job queue (risk R4) is built.

```mermaid
flowchart TB
  subgraph EXP["Experience layer (React)"]
    DASH["Role dashboards: portfolio, project,<br/>estimation, capacity, QA, release, data health"]
    HUB["Data hub screens: sources, mapping,<br/>validation, conflicts"]
    REG["Decision and approval register"]
    ADM["Configuration: modules, inheritance,<br/>sizing models, policies"]
    DOC["Existing docgen screens, unchanged"]
  end
  subgraph CORE["Backend, one process"]
    API["API with guard, roles, audit (existing)"]
    CFG["Config resolver and entitlements (new)"]
    GOV["Governance: action policies, decisions (new)"]
    ORC["Agent orchestrator and workflow runner (new)"]
    subgraph AG["Agents (new, independent)"]
      A1["Delivery"]
      A2["Estimation"]
      A3["QA and testing"]
      A4["Release and quality"]
      A5["Knowledge"]
      A6["Copilot"]
      A7["Document generation adapter"]
    end
    PDH["Project Data Hub: provenance, validation,<br/>reconciliation, snapshots (new)"]
    CON["Connector framework: Excel/CSV, Jira, native,<br/>timesheet, SonarQube, CI, Teams (new, on existing Tool contract)"]
    PIPE["Documentation pipeline, 19 steps (existing)"]
    LLM["Model router + guard, local models (existing)"]
  end
  DB[("Database: existing tables + di_*")]
  EXT["Jira, spreadsheets, timesheets,<br/>SonarQube, CI, Teams"]

  DASH --> API
  HUB --> API
  REG --> API
  ADM --> API
  DOC --> API
  API --> CFG
  API --> GOV
  API --> ORC
  ORC --> AG
  AG --> PDH
  AG --> GOV
  AG --> LLM
  A7 -->|"DocumentRequest contract"| PIPE
  CON --> PDH
  CON --> EXT
  PDH --> DB
  GOV --> DB
  PIPE --> DB
```

### 5.2 Data flow

Sources → connector (extract, keep the original) → staging record with provenance → validation → **preview and approval** (configurable) → reconciliation by field ownership → common data model → snapshots → agents → findings and proposals → register → dashboards, documents, API.

### 5.3 Agent contract

Every agent is a class with a key, an input schema, an output schema and `async run(ctx, request) -> AgentResult`. The orchestrator stores each execution (`di_agent_runs`: state queued/running/succeeded/failed/cancelled/timed_out, attempt, input hash, output, duration, error).

`AgentResult` always has:

| Field | Meaning |
|---|---|
| `findings` | Statements, each with `evidence` (hub record ids, source refs) |
| `metrics` | Numbers with their formula and inputs, so they can be recomputed |
| `proposals` | Actions it suggests. They go to the register, never executed by the agent |
| `data_quality` | Completeness, sample size, freshness, conflicts, and a grade |
| `confidence` | high / medium / low / insufficient, with the reason |
| `assumptions`, `limitations` | Plain text lists |
| `ai_generated` | Which parts came from a model; labelled in the UI |

Rules: agents read the hub only, never a connector; agents never write to external systems; analytics are deterministic code, a model only phrases text or suggests mappings, and its output passes the existing guard. When data quality is below the configured floor, the agent returns "insufficient data" and **no recommendation**.

### 5.4 Contract with the documentation pipeline

A `DocumentRequest` (project, document kind, period, evidence bundle of hub records rendered as Markdown with ids, requested by, approval needed) goes to an adapter that:

* for **delivery reports** (sprint report, quarter estimation report, release notes, test report, closure report): renders them from templates and data in the delivery module itself, as new document kinds in the existing `document_versions` mechanism, so versions, review, site choice and Confluence publishing work as they do now;
* for **engineering documents** (SRS, HLD, LLD …): starts the existing pipeline the way a person would (files-only feature with the evidence bundle as an uploaded file). Its gates stay in force.

No pipeline handler, step or gate is changed. Regression: the whole existing test suite must pass after every phase.

## 6. Data model strategy

All new tables: `tenant_id` (indexed, not null) and, where it applies, `project_id` (= workspace id). Every query goes through a helper that filters by both; a test asserts that every `di_` table has `tenant_id`.

```mermaid
erDiagram
  WORKSPACE ||--o{ DI_PERIOD : "quarters, sprints, releases, milestones"
  WORKSPACE ||--o{ DI_WORK_ITEM : has
  DI_WORK_ITEM ||--o{ DI_WORK_ITEM : parent
  DI_WORK_ITEM ||--o{ DI_DEPENDENCY : "blocks / depends"
  DI_WORK_ITEM ||--o{ DI_ESTIMATE : "baseline + revisions"
  DI_WORK_ITEM ||--o{ DI_WORKLOG : "effort by category"
  DI_WORK_ITEM ||--o{ DI_VARIANCE_REASON : explains
  DI_WORK_ITEM ||--o{ DI_SOURCE_LINK : "provenance"
  DI_SOURCE ||--o{ DI_SYNC_RUN : runs
  DI_SYNC_RUN ||--o{ DI_STAGED_RECORD : stages
  DI_SOURCE ||--o{ DI_MAPPING : "mapping templates"
  DI_STAGED_RECORD ||--o{ DI_CONFLICT : raises
  DI_SIZING_MODEL ||--|{ DI_SIZE_BAND : defines
  DI_SIZING_MODEL ||--o{ DI_ESTIMATE : "used by"
  DI_PERIOD ||--o| DI_QUARTER_CLOSURE : "closed by"
  DI_QUARTER_CLOSURE ||--o{ DI_CALIBRATION : proposes
  DI_DECISION }o--|| WORKSPACE : "register"
  DI_RESOURCE ||--o{ DI_ALLOCATION : has
  DI_CONFIG ||--|| DI_SCOPE : "value at a level"
```

| Group | Tables (phase) | Notes |
|---|---|---|
| Configuration | `di_business_units` (1), `di_config` (1), `di_plans`, `di_entitlements` (1) | `di_config(scope_type, scope_id, key, value, locked, set_by, at)`; resolver returns value + origin + overridable |
| Governance | `di_action_policies` (1), `di_decisions` (1), `di_decision_events` (1) | Register with options, AI recommendation, evidence, outcome, version history |
| Orchestration | `di_workflow_templates`, `di_workflow_runs`, `di_agent_runs` (1) | |
| Hub | `di_sources`, `di_mappings`, `di_sync_runs`, `di_staged_records`, `di_source_links`, `di_field_ownership`, `di_conflicts`, `di_snapshots` (1–2) | Staged record keeps source system, record id, file, sheet, row, original values, normalised values, validation messages, hash |
| Work | `di_periods` (quarter, sprint, release, milestone; dates; baseline flag), `di_work_items` (epic/story/task/subtask/bug/…, with `custom` JSON for custom fields), `di_dependencies`, `di_worklogs`, `di_resources`, `di_skills`, `di_allocations`, `di_calendars` (2–3) | One `di_work_items` table with a `kind`, instead of a table per kind: Jira, Excel and native all fit, and custom kinds can be added by configuration |
| Estimation | `di_sizing_models`, `di_size_bands`, `di_estimates` (immutable rows; a revision is a new row pointing to the previous one), `di_variance_reasons`, `di_quarter_closures`, `di_calibrations` (3) | Original estimate is never updated |
| Delivery | `di_baselines` (project baseline, frozen JSON + fingerprint), `di_forecasts`, `di_risks`, `di_change_requests` (3) | Baseline, actual and forecast kept apart |
| QA / release | `di_test_cases`, `di_test_runs`, `di_defects`, `di_environments`, `di_quality_analyses`, `di_gate_policies`, `di_gate_evaluations` (4) | |
| Collaboration | `di_meetings`, `di_action_items` (5) | Action items stay "proposed" until confirmed |

Versioning and history: estimates, sizing models, baselines and config are append-only; dashboards read the active row. Period snapshots (`di_snapshots`) freeze the hub state at quarter close, so analysis is reproducible.

Database: works on SQLite now and PostgreSQL later (JSON columns only through SQLAlchemy `JSON`, no SQLite-only SQL), like the existing code.

## 7. Integration strategy

| Connector | Phase | Mode | Validation possible now |
|---|---|---|---|
| Platform-native | 2 | Records are created in the hub directly, provenance `native` | Yes |
| Excel (.xlsx) / CSV | 2 | Upload; re-upload; later scheduled pull from a shared path or Google Sheets | Yes, with real files |
| Jira Cloud | 2 | Read: issues by JQL, fields, sprints, worklogs, changelog. Write only through approved proposals | **No**: no credentials here. Contract + recorded-response tests; real check with `check_access` later |
| Timesheet / legacy REST | 3 | Generic REST connector with field mapping (same mapping engine as Excel) | Contract tests only |
| SonarQube / SonarCloud | 4 | Read: quality gate, measures | Contract tests only, unless a server is provided |
| CI/CD (GitHub Actions first) | 4 | Read: runs, deployments | GitHub token needed |
| Test tools (TestRail, Xray), Playwright reports | 4 | Read; native test management first | JUnit/Playwright report files: yes |
| Microsoft Teams / Graph | 5 | Optional; manual notes first | Needs tenant consent |

`DataConnector` contract (on top of the existing `Integration`): `capabilities()` (entities, incremental, webhook, write), `health()`, `extract(since, cursor) -> pages of raw records`, `describe_fields()`, plus rate limit and retry from `tools/http.py`. The hub, not the connector, does normalisation, validation and reconciliation, so a new connector is only extraction plus a default mapping.

**Spreadsheet security.** `openpyxl` in read-only mode, `keep_vba=False`, never evaluates formulas or follows external links; reads each cell twice (cached value and formula text) to keep formula metadata and warn on missing cached values; size limit, sheet and row limits; MIME and zip checks; formula-injection escaping (`= + - @ \t \r`) on every CSV/XLSX the app **exports** (error reports). `.xls` is not supported in phase 2 (it would need `xlrd`, an old format with a history of parser issues); users are asked to save as .xlsx. Malware scanning: a hook for ClamAV if installed, reported as "not scanned" otherwise.

**Sync rules.** Each run produces new / changed / unchanged / missing / duplicate / conflicting per record, keyed by the mapped ID column (or a configured composite key). Missing records are **never deleted**: the policy per source is `keep` (default), `mark_missing`, or `archive after approval`. A preview is shown before applying; applying a run above the configured size is an approval in the register.

## 8. Human in the loop and configuration

### 8.1 Every consequential action is a proposal

```mermaid
flowchart LR
  A["Agent or person<br/>proposes an action"] --> P{"Action policy<br/>for this action and scope"}
  P -->|"manual-assisted"| M["Shown as a recommendation.<br/>A person does it themselves"]
  P -->|"approval-driven"| R["Decision in the register:<br/>options, evidence, risk"]
  P -->|"controlled automation<br/>(only low-risk, explicitly allowed)"| X["Executed, recorded,<br/>can be reverted"]
  R --> D{"Approver with the permission"}
  D -->|"approve / modify"| X2["Executor applies the<br/>approved version"]
  D -->|"reject / defer"| N["Nothing changes;<br/>reason kept"]
  X2 --> O["Outcome tracked later"]
  X --> O
```

* One executor per action type (apply import, resolve conflict, activate sizing model, change sprint scope, change baseline, allocate resource, create external ticket, release approval …). The executor runs **only** with an approved decision id, re-checks the permission, and checks that the proposal was not changed after approval (fingerprint).
* Action types that are always approval-driven, whatever is configured: baseline changes, sizing model activation, production release, writes to external systems, data deletion. Controlled automation can never be chosen for them.
* "Modify" stores the approved version beside the proposed one; the feedback loop compares them.
* Recommendation feedback (accepted / rejected / modified / deferred / ignored, reason, later outcome) is stored per tenant and used only for reports on recommendation quality. **No model is trained on it.**

### 8.2 Configuration

* Levels: platform → organisation → business unit → project → period (sprint/quarter/release) → repository → environment → workflow/action. Each key declares which levels may set it.
* A value set at a level can be **locked** there; a lower level can override only an unlocked key and only with the `configure` permission at that level.
* The UI shows each setting with its origin ("from organisation", "overridden in this project") and a reset button.
* Separate questions, answered in this order before any job runs: *is the module available on this installation → is it in the organisation's plan → is it switched on for the organisation/project → may this person use it → is the workflow active*. A job for a switched-off module or connector is not scheduled and, if found in the queue, is skipped with an audit event (scenario 5).
* Plans (Basic, Professional, Enterprise …) are rows of data, not code.

## 9. Roadmap

Each phase ends with the full existing test suite green, new tests green, docs updated, and a short report (what was built, files, migrations, APIs, tests, limits, next).

| Phase | Delivers | Acceptance scenarios covered |
|---|---|---|
| **1. Foundation** | Module switch; config resolver with origin; business units; plans and entitlements; delivery permissions and roles; action policies; Decision & Approval Register with executors; agent contract and orchestrator with persisted runs; hub core tables; audit; settings screens and register screen | 5 (toggles), 7 (governance), 9 (isolation tests) |
| **2. Data hub and project management** | Native periods/work items/worklogs/resources with screens; XLSX/CSV connector: mapping wizard, AI-suggested mappings (local model, optional), validation with row/field errors, error report download, preview, diff, apply after approval, mapping templates, re-upload sync; Jira connector (contract + tests); field ownership and conflict screen; data health score; project dashboard | 1 (Excel org, data side), 2 (Jira, contract level), 3 (hybrid), 4 (native) |
| **3. Estimation and delivery intelligence (flagship)** | Sizing models with versions and approval; estimates (immutable baseline, revisions with reason); effort categories; variance reasons; Estimation dashboard with 4 views (estimate vs actual, development vs QA, quarter trends, next-quarter calibration); quarter closure workflow (11 steps, last one an approval); calibration proposals with confidence and sample size; method comparison; delivery forecast with assumptions; capacity; scope change and what-if; baseline vs actual vs forecast; health with Grey for insufficient data; quarter report through the docgen adapter | 1, 6, 7 |
| **4. QA and release** | Test cases/runs/defects native; JUnit/Playwright report import; UAT; environments; SonarQube connector; gate policy engine with missing-data policy; release readiness; production approval | 8 |
| **5. Collaboration and documentation** | Manual meeting notes → proposed action items → confirm; Teams connector (optional); event-triggered reports through the adapter; workflow template designer; maturity assessment | 10 (regression throughout) |
| **6. Enterprise intelligence** | Portfolio, vendor/client, dependency graph, change impact, knowledge Q&A with access-controlled retrieval, copilot (read-only, evidence-based), financial module behind its own permission, integration marketplace screen | — |

**Size, honestly.** Phases 1–3 are the first useful product and the part to show customers. Each phase is several working sessions of implementation. Phases 4–6 are larger than 1–3 together. I propose to build phase 1 and 2 next, then 3, and to review after each.

## 10. Decisions needed before phase 1

| Decision | Proposal |
|---|---|
| D1. Put `docgen` under Git before changing code | Yes: commit the current state as is (without `.env`, databases, storage) so every phase is a reviewable diff |
| D2. Same process and database (package `app/delivery`) rather than a separate service | Yes, for the reasons in 5.1 |
| D3. Delivery project = existing project (workspace) | Yes |
| D4. Models: local only (Ollama) for mapping suggestions, narratives and copilot; analytics deterministic | Yes, following the decision of 16 December |
| D5. New dependency `openpyxl` (XLSX). No `pandas` | Yes; `.xls` unsupported in phase 2 |
| D6. UI: plain SVG/CSS charts in the existing style, no chart library | Yes, keeps the bundle and the look; revisit if dashboards need more |
| D7. Jira and other connectors validated with recorded responses until credentials for a test project are provided | Yes; nothing will be called "validated against Jira" before that |
| D8. Deployment target for now | SaaS-style single installation as today; private cloud later from the same image |
| D9. Data retention | Tenant-owned; keep raw staged records 180 days, normalised data and snapshots until the tenant deletes them (configurable) |

## 11. Risks

| Nr. | Risk | Effect | Mitigation |
|---|---|---|---|
| R1 | No version control of `docgen` | A bad change cannot be undone cleanly | D1 |
| R2 | Breaking the documentation pipeline | Loss of the working product | Strict package boundary; no changes to `pipeline/`; full regression suite each phase; menu and routes of docgen untouched |
| R3 | Scope: the master prompt is a multi-quarter programme | Half-built modules everywhere | Phase gates; nothing marked done without backend, UI, tests and docs |
| R4 | One process, in-memory jobs, SQLite | Large imports and analytics compete with document writing | Imports and analytics as jobs with per-tenant limits; streaming XLSX read; PostgreSQL and a queue when a second process is needed |
| R5 | No real credentials for Jira, SonarQube, Teams | Integrations unproven | D7; `check_access`-style read-only check per connector |
| R6 | Local models are slow and small | AI mapping/narrative slow or weak | AI is optional everywhere; rules first, model as suggestion, guard on every answer |
| R7 | Misleading estimation insights from thin data | Wrong calibration decisions | Minimum sample size and completeness per size band, "insufficient data" state, variance reasons separating scope/dependency/rework from estimation error, approval before any model change |
| R8 | Spreadsheets are hostile input | Injection, zip bombs, macro content | Section 7 controls; tests with crafted files |
| R9 | Roles list grows hard to manage | Wrong rights | Delivery permissions in their own group; standard delivery roles; existing docgen roles get no delivery rights by default except see |
| R10 | Personal performance data (estimation by developer) | Privacy and trust | Per-person views off by default, a separate permission, minimum group size before showing |
