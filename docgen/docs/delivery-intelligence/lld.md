# Delivery Intelligence: low-level design

State: 18 December 2026, phase 1. The overview is in [README.md](README.md).

## Modules of the code

| File | Responsibility |
|---|---|
| `app/delivery/models.py` | The `di_` tables (SQLAlchemy). Imported at the end of `app/models.py` so Alembic sees them |
| `app/delivery/modules.py` | Catalogue of modules with status (available or planned), phase and dependencies; `state()` gives the reason a module is off |
| `app/delivery/config.py` | Registry of setting keys (`Key`), resolution along the chain of levels, locks, type checks, `describe()` with origin |
| `app/delivery/entitlements.py` | Plans and the plan of each organisation; starter plans basic, professional, enterprise |
| `app/delivery/governance.py` | Action registry, `propose`, `decide`, `withdraw`, `record_outcome`; carries out approved actions in a savepoint |
| `app/delivery/work.py` | Periods, work items, effort, dependencies; actions `work.scope_change`, `period.close`, `advice` |
| `app/delivery/agents/base.py` | The agent contract |
| `app/delivery/hierarchy.py` | The industry hierarchy: which period lies in which (quarter → sprint, release, phase → milestone) and which item belongs to which (epic → story, requirement, spike, support, bug → task → sub-task); `place_item` checks and fills in quarter and release; `follow` moves open tasks with their parent; `plan()` builds the trees with the estimate roll-up, capacity, effort (development and QA) and flags |
| `app/delivery/agents/data_health.py` | The data health agent |
| `app/delivery/agents/planning.py` | `plan_check` (before a sprint or quarter: estimated share, committed against capacity) and `delivery_review` (after: done against committed, spill-over, unplanned, effort against estimate, QA share) |
| `app/delivery/agents/estimation.py` | `estimation_review` (median effort per T-shirt size against the sizing table; proposes `estimation.calibrate`) and the action `estimation.calibrate` |
| `app/delivery/orchestrator.py` | Runs agents: module check, timeout, retries, persisted runs, proposals without duplicates; recovers runs interrupted by a restart |
| `app/delivery/workflows.py` | Workflow templates (built-in, organisation's own) and runs; agent, condition, approval and action steps; period placeholders |
| `app/delivery/api.py` | Three routers: project, organisation, platform |
| `app/delivery/api_more.py` | Routes of phases 2 to 6 on the same routers (imported at the end of `api.py`) |
| `app/delivery/sheets.py`, `imports.py`, `jira_source.py` | Safe reading of XLSX and CSV; sources, mapping, staging, preview, apply (`import.apply`), effort import (`import.effort`), templates, hub-owned fields; Jira as a source through the `jira.search` tool |
| `app/delivery/estimates.py` | Estimate history (original and revisions) and variance reasons |
| `app/delivery/estimation_report.py` | The editable estimate sheet, the history of estimates by quarter (first, now, re-estimates and reasons) and the deviation report (effort against estimate by quarter, size and item, tolerance, variance reasons, CSV) |
| `app/delivery/sizing.py` | Versions of the sizing table (`ensure`, `sizing.restore`); baselines (`baseline.freeze`, `compare`) |
| `app/delivery/capacity.py` | People (team, location), days off, holiday calendars (organisation and project; CSV import), leave (by hand, CSV, HR; `apply_hr` adds, changes and removes HR rows), capacity of a period (working days less location holidays and leave, focus factor, load per person) |
| `app/delivery/qa.py` | Test cases and results, JUnit import, UAT sign-off, quality measures and SonarQube import, deployments, gates, `release.approve`, the `release_readiness` agent |
| `app/delivery/meetings.py` | Meetings, rule-based extraction, VTT, `meeting.actions`, Teams webhook notice; `suggest()` asks the local model and keeps only suggestions whose quote is in the notes, whose owner is an attendee or in the team and whose date is after the meeting (stored in `extracted.suggested`) |
| `app/delivery/reports.py` | Trends across quarters; reports written from the records; `report.approve`; `report.publish` and `publish_queued` (Confluence create or update by title, after the decision, outside the database transaction); `summarise()` adds *Summary in words* by the local model, refused when it has a number that is not in the report |
| `app/delivery/maturity.py` | Questions (model version 2: 15 questions), evidence from the records (estimates, capacity, baselines, calibration, gates, automation, deployments), scores; `compare()` across the projects a user may see |
| `app/delivery/finance.py` | Rates and the finance of a project |
| `app/delivery/portfolio.py` | Portfolio across projects; catalogue of integrations |
| `app/delivery/agents/forecast.py` | `delivery_forecast` with what-if parameters: hours, capacity, items taken out (`without`), people (`people`: change % and hours per day); Monte Carlo `simulate()` seeded from the inputs (`forecast.simulations` runs), metrics `forecast.monte_carlo` and `forecast.on_time_probability` (the what-if screen runs it with `propose: false`) |
| `app/delivery/sizes.py` | Sizing tables per kind and per team: `Sizer.hours(size, kind, assignee)` gives the hours and the table used (team → kind → project) |
| `app/delivery/connectors.py` | Connectors as `DiSource` of kind `sonarqube`, `cicd`, `jenkins`, `gitlab`, `github_issues`, `azure_devops`, `servicenow`, `hr_leave`: `save`, `pull` (measures, deployments once by run URL, or a staged run with the Jira columns), `schedule`, `due`, the loop started in `app/main.py` (every 60 s) |
| `app/tools/delivery_connectors.py` | Integrations and tools: `sonar.measures`, `cicd.list_runs`, `jenkins.builds`, `gitlab.deployments`, `github_issues.list`, `azdo.query`, `servicenow.records`, `hr.time_off` (read); `azdo.update_item` (write, JSON patch, only with `allow_write`); live with credentials, labelled mocks with demonstration data otherwise. `jira.update_issue` (write) is in `app/tools/jira.py` |
| `app/delivery/dashboard.py` | Figures and series of the Overview dashboard, by fixed rules |
| `app/delivery/ai.py` | The local model for Delivery (advanced level): settings `ai.enabled`, `ai.model`; `ask_json` calls only a local alias (through the router with `allow_online=False`, the assistant's breaker and queue) and returns JSON checked against a schema; `new_numbers` finds numbers and percentages that are not in the sources |
| `app/delivery/burndown.py` | `sprint()`: per working day the ideal, remaining, done, scope and effort of one sprint; unplanned items count from the day they were created; *done on*, else the last change (noted) |
| `app/delivery/similar.py` | Estimate from similar finished items: TF-IDF cosine over title (twice) and description, +0.05 for the same kind, at least 0.15, top 5; median effort, nearest size, confidence |
| `app/delivery/writeback.py` | Two-way sync: `pending()` compares items with the last pulled values (`di_source_links.normalised`); action `sync.write_back`; `send_queued()` writes through `jira.update_issue` and `azdo.update_item` after the decision and records a write-back link |

Shared with the assistant and the pipeline (since 20 December, decision D2):

| Module | Purpose |
|---|---|
| `app/core/settings.py`, `app/core/register.py` | Inherited settings and the governance register (were `app/delivery/config.py` and `governance.py`; the old paths still import) |
| `app/core/checks.py` | `new_numbers` and `new_claims`: refuse model text with numbers or claims that are not in the sources |
| `app/core/load.py` | Breaker and queue for model calls |
| `app/core/monitor.py` | Request metrics, `/api/health/ready`, `/metrics` (Prometheus, with `METRICS_TOKEN`) |
| `app/correlation.py` | `X-Request-ID` per request, in logs, audit, model and tool calls |
| `app/worker.py` | `python -m app.worker`: runs the schedules (connector pulls, Langfuse, monitor) when the web processes have `RUN_LOOPS=false` |
| `app/delivery/connectors.py` `test()` | `POST /connectors/{id}/test`: mode, reachable, records read; brings nothing in |

Migrations 0034 (correlation ids) and 0035 (`source_system` 80 characters, for PostgreSQL).

## Tables

All have `id`, `created_at` and `updated_at` unless noted. Migrations: `0028_delivery_foundation`, `0029` (import, estimates), `0030_delivery_phases_3_to_6`, `0032_pending_phases`, `0033_advanced_delivery`.

| Table | Main columns | Notes |
|---|---|---|
| `di_business_units` | tenant_id, name, parent_id, description | Units and departments; cycles refused |
| `di_project_profiles` | project_id (key), tenant_id, business_unit_id, operating_model, methodology, client, vendor, starts_on, ends_on, people | One per project; the project itself is the pipeline's `workspaces` row |
| `di_config` | tenant_id, scope_type, scope_id, key, value, locked, set_by | Unique per scope and key. Platform rows have no tenant |
| `di_plans` | key, title, modules, limits | Not per organisation, so no tenant_id |
| `di_entitlements` | tenant_id (key), plan_key, extra_modules, removed_modules, valid_until | No row: no restriction |
| `di_decisions` | tenant_id, project_id, number, action, title, summary, status, mode, risk, payload, approved_payload, fingerprint, options, recommendation (text, confidence, ai_generated, by), evidence, impact, period_id, origin, proposed_by, decided_by, reason, executed_at, result, outcome, outcome_rating, outcome_note, version | Status: recommended (manual), proposed, approved, rejected, deferred, executed, auto_executed, failed, withdrawn, done. Number is unique per project |
| `di_decision_events` | decision_id, kind, actor, detail, at | History of each decision |
| `di_agent_runs` | tenant_id, project_id, agent, status, trigger, requested_by, input, input_hash, output, error, attempts, workflow_run_id | Status: queued, running, succeeded, failed, cancelled, timed_out, skipped |
| `di_workflow_templates` | tenant_id (empty for built-in), key, title, module, steps, version, active | |
| `di_workflow_runs` | tenant_id, project_id, template_key, template_version, steps, status, step_index, context, history, waiting_for | Status: running, waiting, succeeded, failed, cancelled. Steps are copied, so a changed template does not change a running workflow |
| `di_periods` | tenant_id, project_id, kind, name, parent_id, starts_on, ends_on, status, goal, capacity_hours, source_system | Kind: quarter, sprint, release, milestone, phase. Status: planned, active, closed |
| `di_work_items` | tenant_id, project_id, key, kind, title, status, status_raw, parent_id, period_id, quarter_id, release_id, assignee, priority, story_points, tshirt_size, estimate_hours, remaining_hours, unplanned, custom, source_system, archived, revision | `period_id` is the sprint or phase. `revision` grows with each change |
| `di_dependencies` | from_item_id, to_item_id, kind (blocks, depends_on, relates), note | Cycles refused |
| `di_worklogs` | item_id, person, category, hours, on_date, note, source_system | Category from `estimation.effort_categories`; no future days |
| `di_source_links` | entity, entity_id, source_system, source_record_id, source_file, sheet, row, original, normalised, validation, messages, sync_run_id | Provenance of imported rows, used from phase 2 |
| `di_sources`, `di_sync_runs`, `di_staged_records` | kind (sheet, jira), mapping, defaults, missing policy; one run per upload or pull; one staged row with its verdict | Migration 0029 |
| `di_estimates` | item_id, kind (original, revision), hours, points, size, reason, by | Never changed after it is written. Migration 0029 |
| `di_variance_reasons` | item_id, reason, note, by | Migration 0029 |
| `di_sizing_versions` | project_id, number, table, origin, decision_id | A new version whenever the table changes. Migration 0030 |
| `di_baselines` | period_id, name, snapshot (items with estimates), decision_id | Frozen through the register |
| `di_people`, `di_availability` | user, name, role, hours_per_day, allocation, skills, active; person, period, days_off | |
| `di_test_cases`, `di_test_runs` | key, title, item_id, priority, automated, archived; case, result, by, defect_id, source | The latest run of a case counts for the gates |
| `di_uat_signoffs` | release_id, stakeholder, status, note, by | |
| `di_quality_measures`, `di_deployments` | metric, value, release_id, source; environment, version, status, release_id, build | |
| `di_meetings` | kind, title, held_on, attendees, notes, extracted, proposed | |
| `di_reports` | kind, period_id, markdown, fingerprint, status, decision_id | |
| `di_maturity_assessments` | answers, scores, overall, by | |
| `di_rates` | scope (organisation or project), person, role, cost_rate, bill_rate, currency, valid_from | |
| `di_holidays` | tenant, project (empty: the organisation's), location (empty: everybody), on_date, name | Unique per tenant, project, location and day. Migration 0032 |
| `di_leave` | tenant, project, person_id (di_people), starts_on, ends_on, days (empty: every working day), kind, source (manual, csv, hr), source_id | Unique per project, source and source id. Migration 0033 |
| Added in 0032 | `di_people.team`, `di_people.location`; `di_reports.published` (state, space, page, link, version, error); `di_sources.last_pulled_at`; `as_messages.tokens_in`, `tokens_out` | |

## API

Project routes need the project's permission; organisation routes `organisation_admin`; platform routes `platform_admin`.

| Method and path (under `/api/projects/{ws_id}/delivery`) | Permission | What it does |
|---|---|---|
| `GET ""` | see | Overview: modules with reasons, profile, counts, open decisions, permissions of the caller |
| `PUT /profile` | delivery_configure | Operating model, methodology, unit, client, vendor, dates, people |
| `GET /config`, `PUT /config/{key}` | see / delivery_configure | Settings with origin; set, inherit or lock at project, period, repository, environment or workflow level |
| `GET/POST /periods`, `PATCH /periods/{id}` | see / delivery_work | Periods; closing only through `period.close` |
| `GET/POST /items`, `GET/PATCH /items/{id}` | see / delivery_work | Items; filters status, kind, period, `free_of`, search. PATCH needs the current `revision` |
| `POST /items/{id}/worklogs`, `POST /items/{id}/dependencies`, `DELETE /dependencies/{id}` | delivery_work | Effort and dependencies |
| `GET /actions` | see | Registered actions with their policy here |
| `GET/POST /decisions`, `GET /decisions/{id}` | see / permission of the action | Register; status `open`, `all` or one status |
| `POST /decisions/{id}/decide` | permission of the action | approve, modify, reject, defer, apply, dismiss; resumes a waiting workflow |
| `POST /decisions/{id}/withdraw`, `POST /decisions/{id}/outcome` | delivery_work (withdraw: only the proposer) | |
| `GET /plan` | see | The plan: quarters with their sprints, releases and epics; each sprint's item trees and totals; epics with their trees; the sizing table, tolerance and QA categories |
| `GET /agents`, `POST /agents/{key}/runs`, `GET /agent-runs`, `GET /agent-runs/{id}` | see / delivery_work | |
| `GET /workflows`, `POST /workflows/runs`, `POST /workflows/runs/{id}/cancel` | see / delivery_work | Start takes `workflow` and, for a workflow that asks for one, `period_id` |

Organisation (`/api/organisation/delivery`): `GET ""`, `POST/PUT /units`, `GET/PUT /config`, `GET/PUT /workflows`. Platform (`/api/platform/delivery`): `GET ""`, `PUT /plans/{key}`, `PUT /entitlements/{tenant_id}`, `PUT /config/{key}`.

Routes added for phases 2 to 6 (project, unless noted). Each checks the module as well as the permission:

| Area | Routes | Permission |
|---|---|---|
| Import | `/imports/sources`, `/imports/upload`, `/imports/runs/{id}`, `/imports/jira-sources`, `/imports/sources/{id}/pull`, `/imports/template`, `/imports/effort`, `/imports/effort/propose`, `/imports/conflicts` | delivery_import |
| Sizing and baselines | `GET /sizing/versions`, `POST /sizing/restore`, `GET/POST /baselines`, `GET /baselines/{id}/compare`, `GET /trends` | see / estimation_approve / delivery_work |
| Estimation | `GET /estimation/sheet`, `GET /estimation/history`, `GET /estimation/deviation`, `GET /estimation/deviation.csv` (changes go through `PATCH /items/{id}` and `POST /items/{id}/variance`) | see (module estimation) |
| Team | `/people` (CRUD), `PUT /people/{id}/away`, `GET /periods/{id}/capacity` | delivery_work |
| QA and release | `GET /qa`, `/qa/cases` (CRUD), `/qa/cases/{id}/runs`, `DELETE /qa/runs/{id}`, `POST /qa/reports`, `GET /releases/{id}/readiness`, `POST /releases/{id}/uat`, `PUT/DELETE /uat/{id}`, `/quality`, `POST /quality/sonar`, `/deployments` | qa_work; UAT: the stakeholder or release_approve |
| Meetings | `/meetings` (CRUD), `POST /meetings/{id}/propose` | delivery_work |
| Reports | `/reports` (CRUD), `GET /reports/{id}/markdown`, `POST /reports/{id}/rewrite`, `POST /reports/{id}/propose` | delivery_work |
| Maturity | `GET/POST /maturity` | see / delivery_configure |
| Holidays | `/holidays` (GET, POST), `POST /holidays/import`, `DELETE /holidays/{id}`; the same under `/api/organisation/delivery/holidays` | delivery_work; organisation_admin |
| Connectors | `/connectors` (GET, POST), `PUT /connectors/{id}`, `PUT /connectors/{id}/schedule`, `DELETE /connectors/{id}`, `POST /connectors/{id}/pull` | delivery_import (module sonarqube, cicd or ticketing) |
| Publish | `POST /reports/{id}/publish` (proposes `report.publish`), `POST /reports/{id}/publish/retry` | delivery_work; delivery_approve |
| Dashboard | `GET /dashboard` | see |
| Finance | `GET /finance`, `/rates` (CRUD) | finance_view / finance_manage |
| Organisation | `GET /portfolio`, `GET /integrations`, `/rates` (CRUD) | organisation_admin (portfolio: projects the user may see) |
| Advanced: local model | `POST /meetings/{id}/suggest`; `POST /meetings/{id}/propose` takes `suggested`; `POST /reports/{id}/summary` | delivery_work |
| Advanced: leave | `GET/POST /leave`, `POST /leave/import`, `DELETE /leave/{id}` (HR rows: 409) | see / delivery_work |
| Advanced: burndown | `GET /periods/{id}/burndown` (422 for a period that is not a sprint with dates) | see |
| Advanced: similar items | `POST /estimation/suggest` (title, description, kind, module, item_id, scope project or organisation) | see (module estimation) |
| Advanced: write-back | `GET /sync/changes`, `POST /sync/write-back` (proposes `sync.write_back`; 409 when `sync.write_back` is off), `POST /sync/write-back/retry` | delivery_import; delivery_approve |
| Advanced: maturity | `GET /api/organisation/delivery/maturity` | organisation_admin |

## Settings keys

| Key | Type, default | Levels |
|---|---|---|
| `module.<key>.enabled` | bool, false | platform to project |
| `governance.default_mode` | manual, approval, auto; approval | organisation, unit, project, workflow |
| `governance.self_approval` | bool, false | |
| `autonomy.<action>` | manual, approval, auto (only where the action allows it); empty means the default | organisation, unit, project, workflow |
| `data_quality.min_completeness` | 0 to 1, 0.7 | |
| `data_quality.min_sample` | int, 8 | |
| `data_quality.stale_days` | int, 14 | |
| `work.statuses`, `work.kinds`, `work.tshirt_sizes` | lists | sizes also per period |
| `work.scope_changes_need_decision` | bool, true | |
| `work.key_prefix` | text; empty means the project's initials | |
| `estimation.effort_categories`, `estimation.qa_categories` | lists | |
| `estimation.tshirt_hours` | map size → hours; XS 4, S 8, M 16, L 40, XL 80, XXL 160 | platform to project, and period |
| `estimation.size_tolerance` | 0 to 5, 0.25 | platform to project |
| `estimation.calibration_min_sample` | int, 3 | platform to project |
| `workflows.disabled` | list, empty | platform to project |
| `people.insights_min_group` | int, 3 | platform, organisation |
| `estimation.revision_reasons`, `estimation.variance_reasons` | lists | |
| `forecast.velocity_sprints`, `forecast.amber_margin` | int; fraction | |
| `sync.hub_owned_fields`, `import.max_rows` | list of fields; int | |
| `capacity.focus_factor` | 0 to 1, 0.8 | |
| `qa.environments`; `qa.gate_min_pass_rate`, `qa.gate_max_open_critical`, `qa.gate_min_scope_done`, `qa.gate_min_coverage`, `qa.gate_require_uat`, `qa.gate_require_staging` | list; gates | platform to project |
| `meetings.kinds`, `meetings.action_kind`, `notify.teams_webhook` | list; kind of item made from actions; https URL | |
| `maturity.dimensions` | list | |
| `finance.budget` (project), `finance.currency`, `finance.amber_burn` | number; text; fraction | |
| `integrations.disabled` | list | organisation |
| `estimation.tshirt_hours_by_kind`, `estimation.tshirt_hours_by_team` | tables: name → (size → hours); at most 30 names, 1 to 50 sizes, 0 to 100,000 h | platform to project |
| `reports.confluence_space`, `reports.confluence_parent` | text | organisation, unit, project |
| `ai.enabled`, `ai.model` | bool, true; alias of a local model, `local-fast` (an online or unknown alias is refused) | platform to project |
| `forecast.simulations` | int, 2000 (0: no simulation) | platform to project |
| `sync.write_back`, `sync.write_back_fields`, `sync.jira_points_field` | bool, false; list (title, status, estimate_hours, story_points); text, `customfield_10016` | platform to project |
| A connector's schedule | `defaults.schedule_minutes` of its source: 0, or 15 to 10,080 | per connector |

## Actions

| Key | Permission | Payload | Carried out |
|---|---|---|---|
| `work.scope_change` | delivery_approve | period, items to add, items to remove, where removed items go, revisions | Sets `period_id`, `quarter_id` or `release_id` by the kind of period; marks items added to an active period as unplanned; fails if an item changed since |
| `period.close` | delivery_approve | period, where open items go | Moves open items, closes, stores a snapshot |
| `advice` | delivery_work | free | Not carried out by the app; accepted or dismissed |
| `workflow.continue` | delivery_approve | run | Always needs approval; continues or stops the workflow |
| `estimation.calibrate` | estimation_approve | new sizing table, the table when proposed, basis | Always needs approval. Sets `estimation.tshirt_hours` for the project; fails as stale if the table changed since the proposal |
| `import.apply`, `import.effort` | delivery_import | sync run; effort rows | Creates or changes items, or adds worklogs, with provenance; stale if the items changed since the preview |
| `sizing.restore` | estimation_approve | version | Always needs approval; the old table becomes current, as a new version |
| `baseline.freeze` | delivery_approve | period, name | Stores a snapshot of the committed scope |
| `release.approve` | release_approve | release, gate fingerprint | Critical; always needs approval; stale if the gates changed; closes the release |
| `meeting.actions` | delivery_work | meeting, actions | Creates the items (kind `meetings.action_kind`) |
| `report.approve` | delivery_approve | report, fingerprint | Marks the report approved; stale if its text changed |
| `report.publish` | delivery_approve | report, fingerprint, space key, parent page | Always needs approval. Queues the page; right after the decision the page is created or updated in Confluence (`confluence.create_page` / `update_page` with `allow_write`); the result is kept in `di_reports.published` |
| `sync.write_back` | delivery_approve | items with the fields and the revision when proposed | High risk; always needs approval. Queues the items whose revision did not change; right after the decision the fields are written to Jira or Azure DevOps (`allow_write`), each write recorded as a source link |

An action is registered with `governance.register(Action(key, title, module, permission, payload_model, execute, risk, always_approval, allow_auto))`. Registering also registers its `autonomy.<key>` setting.

## Agent contract

`Agent.run(ctx: AgentContext) -> AgentResult`, where the result holds:

- `findings`: title, severity, evidence (entity, id, field, value).
- `metrics`: name, value, unit, formula.
- `proposals`: an action and its payload; the orchestrator sends them to the register and skips one that is already open.
- `data_quality`: completeness, sample, freshness, `sufficient`.
- `confidence`, `assumptions`, `limitations`, `ai_generated`.

Register an agent with `@register` in `agents/` and import it in `agents/__init__.py`.

## Workflows

A template is a list of steps:

- `agent`: run an agent and keep its result in the context.
- `condition`: compare a value of the context with a threshold. A missing value never passes; on failure the run stops or asks a person.
- `approval`: propose `workflow.continue` and wait.
- `action`: propose a registered action (for example `period.close`) with a payload and wait; approved, it is carried out and the run goes on.

A value `$sprint`, `$quarter`, `$release` or `$period` in a step's params or payload makes the workflow ask for that period at start; the run's copy of the steps has the period's id in its place. One workflow asks for one period at most.

Built-in templates (updated in place when a new version of the app ships a changed one; runs keep their own copy):

| Key | Asks for | Steps |
|---|---|---|
| `data_health_review` | – | data_health; score >= 0.7 or ask; approval |
| `quarter_planning` | quarter | data_health of the project; score >= 0.6 or ask; plan_check; epics sized >= 0.8 or ask; load <= 1 or ask; approval *Commit the quarter plan* |
| `sprint_planning` | sprint | plan_check; estimated >= 0.9 or ask; load <= 1 or ask; approval *Commit the sprint backlog* |
| `sprint_review` | sprint | delivery_review; done without effort <= 0 or ask; completion >= 0.8 or ask; action `period.close` |
| `quarter_closure` (module estimation) | quarter | delivery_review; estimation_review; sample >= 8 or ask; approval; action `period.close` |
| `estimation_review` (module estimation) | – | estimation_review; accuracy exists or stop; approval |

Organisations can save their own templates; the steps are checked when saved.

## Hierarchy rules

| Rule | Refused with |
|---|---|
| A sprint or release lies in a quarter; a phase in a quarter or release; a milestone in a quarter, release or phase; dates within the parent | 422 |
| An epic is never in a sprint (it spans sprints) | 422 |
| A story, requirement, spike or support item belongs to an epic; a bug to an epic, story or requirement; a task to a story, requirement, bug, spike or support item; a sub-task to a task, story or bug | 422 |
| No circles of parents | 422 |
| A task or sub-task is in its parent's sprint, quarter and release; it moves with its parent when that moves (finished ones stay) | 422 when set otherwise |
| The quarter of an item in a sprint is the sprint's quarter | 422 when different |
| A scope change of a sprint moves stories, not epics or tasks with a parent; it updates the quarter when the sprint is in another quarter | 422 |
