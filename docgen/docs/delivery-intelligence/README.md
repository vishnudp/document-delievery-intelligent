# Delivery Intelligence: architecture

State: 19 December 2026. Phases 1 to 6 built at a basic level; knowledge questions and the copilot come with the shared assistant.

Delivery Intelligence is the second vertical of the platform. It keeps a project's delivery data (periods, work items, effort, dependencies) in one model. Agents analyse that data. Every change that matters is proposed in a register and carried out only after a person decides.

The first vertical, the documentation pipeline, is described in [../documentation-pipeline/](../documentation-pipeline/architecture.md). The diagram of both verticals together is in [../README.md](../README.md).

| File | Contents | Read it when you want to know |
|---|---|---|
| [00-assessment-and-plan.md](00-assessment-and-plan.md) | Phase 0: what existed, what is reused, gaps, target architecture, data model, roadmap of six phases, decisions and risks | Why it is built this way, and what comes next |
| This file | Parts, the five checks before anything runs, main flows, the human in the loop, settings, security | How it is built, in general |
| [lld.md](lld.md) | Modules, tables, API, settings keys, actions, the agent contract, workflows | How to change it |
| [plan-and-status.md](plan-and-status.md) | Every phase: done and pending, and how to test | Where it stands |
| [progress-phase-1.md](progress-phase-1.md) | What phase 1 built, the files, database changes, APIs, tests and results, limits, next steps | What is done |
| [progress-phases-2-to-6.md](progress-phases-2-to-6.md) | What phases 2 to 6 built, files, tables, tests, limits, the advanced level | What is done since |
| [How to use, in the app](../../frontend/src/guide/delivery/how-to-use.md) | The help for people who use it (Help, "Delivery Intelligence") | How to use it |

## Parts

```mermaid
flowchart LR
  subgraph UI["frontend/src/delivery"]
    PG["Project: Overview, Plan, Work, Team, Import,<br/>Quality, Meetings, Reports, Finance,<br/>Decisions, Workflows, Settings"]
    OA["Organisation: units, portfolio, workflow designer,<br/>integrations, rates, settings"]
    PA["Platform: plans, entitlements,<br/>settings"]
  end
  subgraph API["app/delivery/api.py, api_more.py"]
    R1["/api/projects/{id}/delivery"]
    R2["/api/organisation/delivery"]
    R3["/api/platform/delivery"]
  end
  subgraph CORE["app/delivery"]
    MOD["modules.py<br/>catalogue and the checks"]
    CFG["config.py<br/>inherited settings"]
    ENT["entitlements.py<br/>plans"]
    WK["work.py<br/>Project Data Hub"]
    GOV["governance.py<br/>Decision and Approval Register"]
    ORC["orchestrator.py<br/>agent runs"]
    AG["agents/<br/>data_health, plan_check, delivery_review,<br/>estimation_review, delivery_forecast,<br/>release_readiness"]
    WF["workflows.py<br/>steps as data"]
    PH["imports, sizing, capacity, qa,<br/>meetings, reports, maturity,<br/>finance, portfolio"]
  end
  subgraph SHARED["Shared with the pipeline"]
    G["guard, roles, tenants"]
    AU["audit_events"]
    DB[("SQLite or PostgreSQL<br/>di_ tables")]
  end
  PG --> R1
  OA --> R2
  PA --> R3
  R1 & R2 & R3 --> G
  R1 --> WK & GOV & ORC & WF & CFG & PH
  PH --> GOV
  GOV -->|"approved actions"| PH
  PH --> DB
  R2 --> CFG & WF
  R3 --> ENT & CFG
  ORC --> AG --> GOV
  WF --> ORC & GOV
  GOV -->|"approved actions"| WK
  MOD --> CFG & ENT
  WK & GOV & ORC & WF & CFG & ENT --> DB
  GOV & ORC & WF & WK --> AU
```

The code lives in `backend/app/delivery` and `frontend/src/delivery`. The pipeline (`app/pipeline`) never imports it; a test checks this. Delivery uses only the shared parts: tenants, the guard, roles, audit, jobs and the database.

## Five checks before a module runs

A module (delivery core, estimation, QA, and so on) runs only if all five say yes. Each refusal says which check failed.

| Check | Set by | Where |
|---|---|---|
| 1. Installation | Whoever runs the server: `DELIVERY_INTELLIGENCE=true` in `backend/.env` (default true). When false, the routes do not exist | `app/config.py`, `app/main.py` |
| 2. Entitlement | Platform administrator: the organisation's plan (basic, professional, enterprise or their own). No plan means no restriction | `entitlements.py` |
| 3. Feature toggle | Setting `module.<key>.enabled`, inherited platform → organisation → business unit → project. Off by default | `config.py` |
| 4. Permission | The role of the person in the project, for example `delivery_work` or `delivery_approve` | `app/roles.py` |
| 5. Workflow | For a workflow: not listed in `workflows.disabled` | `workflows.py` |

Entitlement, toggle and permission are separate on purpose: a plan says what an organisation may use, a toggle says what it does use, and a permission says who may do it. A module that is not built yet (status "planned") cannot be switched on.

## The human in the loop

```mermaid
sequenceDiagram
  participant A as Agent or person
  participant R as Register
  participant P as Approver
  participant X as Action
  A->>R: propose (payload, evidence, confidence, recommendation)
  R->>R: policy of the action: manual, approval or automatic
  alt automatic and allowed
    R->>X: carry out
  else approval
    R-->>P: waits in Decisions
    P->>R: approve, change and approve, reject or defer
    R->>R: fingerprint and revisions still the same?
    R->>X: carry out the approved version
  else manual
    R-->>P: advice only; people act themselves
  end
  X-->>R: result, or "could not be carried out"
  P->>R: outcome later: better, as expected, worse
```

- Nothing changes project data except an approved action or a person editing it directly where the settings allow.
- Policies are settings (`autonomy.<action>`, default from `governance.default_mode`), so an organisation, unit, project or workflow can choose `manual`, `approval` or `auto`. Actions marked `always_approval` (for example `workflow.continue`) always need approval. Advice can never be `auto`.
- The person who proposes cannot approve, unless `governance.self_approval` is on.
- If the items changed after the proposal, the approval fails as stale instead of overwriting newer work.
- Every step is a row in `di_decision_events` and an `audit_events` entry starting with `di.`.
- Outcomes are recorded for later calibration. Nothing is trained automatically on decisions.

## Settings that inherit

Settings are resolved along platform → organisation → business unit (and its parents) → project → period → repository → environment → workflow. Each value carries where it comes from. A level can lock a value, and lower levels then cannot change it. The screens show the origin and the lock next to each setting.

## Agents

The plan follows the usual industry hierarchy (app/delivery/hierarchy.py). Time: a quarter holds sprints and releases. Work: an epic, sized with a T-shirt size, holds stories, and a story holds tasks. Epics span sprints, and tasks follow their story. Estimates roll up from tasks to stories to epics and are compared with the capacity of sprints and quarters. The standard workflows (quarter planning, sprint planning, sprint review and closing, quarter closure with estimation review) run the agents below and stop where a person must decide. Changing the sizing table (`estimation.calibrate`) always needs approval by someone with `estimation_approve`.

Agents are deterministic first: data health computes a score from completeness, actuals, freshness, duplicates and dependencies with stated weights. With too few records it says "insufficient data" instead of guessing. Every agent returns findings with evidence, metrics with their formula, assumptions, limitations, a confidence and proposals. When language models are used in later phases, they go through the existing model router and use only local models.

## Security and isolation

- Every `di_` table that holds project data has `tenant_id` and `project_id`. The guard answers 404 for another organisation's project, exactly as in the pipeline.
- The delivery roles (delivery manager, project manager, team member, QA lead, release manager) get only "see" and delivery permissions. The documentation roles get no delivery permissions by themselves.
- People figures (phase 3 onwards) are shown only for groups of at least `people.insights_min_group` persons and need `people_insights`.
