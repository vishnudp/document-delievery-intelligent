# Delivery Intelligence: plan, status and how to test

State: 20 December 2026 (advanced level of Delivery built). Details of the plan: [00-assessment-and-plan.md](00-assessment-and-plan.md). What phase 1 built: [progress-phase-1.md](progress-phase-1.md).

## Status per phase

| Phase | Contents | Status |
|---|---|---|
| 0. Assessment | Inspection, reuse, gaps, architecture, data model, roadmap, decisions, risks | **Done** |
| 1. Foundation | Module switches, inherited settings, plans, business units, roles, Decision and Approval Register, agents, workflows, audit | **Done** |
| 2. Data hub and project management | Native periods, items, effort, dependencies; spreadsheets; Jira; conflicts; dashboard | **Done (basic level)**: native work, spreadsheet and Jira import, effort import, templates, hub-owned fields and conflicts, team and capacity |
| 3. Estimation and delivery intelligence (flagship) | Sizing models, estimate against actual, quarter closure, calibration, forecasts | **Done (basic level)**: plus sizing versions with restore, baselines with compare, trends across quarters, scope change impact, what-if forecast with its own screen, quarter report, sizing tables per kind of work and per team (20 December) |
| 4. QA and release | Tests, defects, UAT, SonarQube, quality gates, release approval | **Done (basic level)**: test cases and results, JUnit upload, defects, UAT sign-off, SonarQube upload and live pull, deployments (also from GitHub Actions), gates, release approval through the register |
| 5. Collaboration and documents | Meeting notes, Teams, reports through the documentation pipeline, workflow designer, maturity assessment | **Done (basic level)**: meetings with action extraction by rules, Teams transcript upload and webhook notices, reports, workflow designer, maturity assessment, publishing approved reports to Confluence through the register (20 December) |
| 6. Enterprise intelligence | Portfolio, vendors and clients, knowledge questions, copilot, finance, integration marketplace | **Done (basic level)**: portfolio by unit, client and vendor; finance; integration marketplace. Knowledge questions and copilot: done through the one shared assistant (19 December 2026, see `docs/assistant/01-built-and-status.md`) |
| Advanced level, D-A1 to D-A10 | Local model for meetings and report text, Jenkins and GitLab, burndown, what-if per person and item, HR leave, maturity evidence and comparison, Monte Carlo, estimates from similar items, write-back | **Done (20 December 2026)**, see *Advanced level* below |
| Assistant (chatbot), C1 to C6 | One assistant for both verticals | **C1–C5 done (basic level)**, C6 for every existing module: [../assistant/01-built-and-status.md](../assistant/01-built-and-status.md) |

## Done

### Phase 1. Foundation

| Built | Where in the app |
|---|---|
| Delivery switched on and off per installation, plan, organisation, business unit and project, with the reason shown | Delivery → Settings → Modules |
| Settings inherited platform → organisation → unit → project, with origin and locks | Delivery → Settings; Organisation → Delivery; Platform → Delivery plans |
| Plans (basic, professional, enterprise) and what each organisation may use | Platform → Delivery plans |
| Business units and departments | Organisation → Delivery |
| Roles: delivery manager, project manager, team member, QA lead, release manager, with their own permissions | Project Settings → People and roles |
| Decision and Approval Register: propose, approve, change and approve, reject, defer, outcome; policies manual / approval / automatic; no self-approval; stale changes refused | Delivery → Decisions |
| Agents with a fixed contract (evidence, formula, confidence, limitations) | Data health on Overview |
| Workflows with agent, condition and approval steps | Delivery → Workflows |
| Audit of every step | Organisation → Activity |
| Login, logout, roles shown in the account menu | Top right |
| Separate help and architecture for each vertical, one diagram of both | Help; `docs/` |
| Demo project and accounts | `python -m app.delivery.demo` |

### Phase 2, the part that is built

| Built | Where in the app |
|---|---|
| Quarters, sprints, releases, milestones, phases; start; change scope through the register; close through the register | Delivery → Work |
| Work items with key, kind, status, size, points, hours, assignee | Delivery → Work |
| Effort with categories, dependencies without circles | Delivery → Work → an item |
| Data health score with formula and findings; "insufficient data" under 8 items | Delivery → Overview |
| Add, view, edit and delete for every record: periods (edit; delete only when planned and empty), items (delete only without history, otherwise archive and restore; *Show archived*), effort (its owner edits or removes it; not in a closed sprint, not imported effort), variance reasons, dependencies, business units, the organisation's own workflows | Delivery → Work; Organisation → Delivery; Delivery → Workflows |
| Spreadsheets (XLSX, CSV) as a source: upload, column mapping suggested and saved with the source, check of every row and field, preview (new, changed, unchanged, duplicate, error, missing), errors as CSV, apply only through the register (*Apply an uploaded spreadsheet*), provenance (file, sheet, row, original values) on each item, conflicts when the item changed after the preview, policy for rows no longer in the file (keep, mark, archive). Safe reading: no macros, formulas or links run; size and row limits | Delivery → Import |

### Phase 3, the part that is built

| Built | Where in the app |
|---|---|
| Industry hierarchy: quarter → sprint and release; epic → story → task → sub-task; epics span sprints, tasks follow their story | Delivery → Work (Parent), Delivery → Plan |
| Estimate roll-up: epic size in hours (sizing table), story points and hours, task hours, sum of parts; flags for missing estimates, parts above or below the size, overruns | Delivery → Plan |
| Capacity: sprint and quarter committed against capacity; development and QA effort | Delivery → Plan |
| Plan screen with three views (by quarter and sprint, by epic, estimation) and filters (quarter, sprint, epic, status, kind, assignee, flagged, search) | Delivery → Plan |
| Estimation view: **Edit estimates** (size, points and hours changed in place for every item, with the reason asked when the item is committed), **History by quarter** (first estimate against estimate now, re-estimates while committed, up and down, reasons, every change), **Deviation report** (effort against estimate by quarter, T-shirt size and item; within or outside the tolerance; unexplained items; *Add a reason*; CSV download), and by T-shirt size with the estimation review | Delivery → Plan → Estimation |
| Agents: plan check, sprint or quarter review, estimation review | Delivery → Workflows; Plan → Estimation |
| Standard workflows: quarter planning, sprint planning, sprint review and closing, quarter closure with estimation review, estimation review | Delivery → Workflows |
| Calibration of the sizing table: proposed from finished work, always needs a person with *Approve sizing models and calibration*, refused as stale if the table changed | Delivery → Decisions |
| Estimate history: the first estimate is kept as the original, every change as a revision that cannot be changed; a reason from the list is needed when the item is in an active or closed sprint | Delivery → Work → an item → Estimate history |
| Variance reasons (why effort differed), from a configurable list | Delivery → Work → an item |
| Delivery forecast: velocity from the last closed sprints, likely, earliest and latest finish, green, amber, red against the end of a quarter or release, **grey** when there is not enough data; advice in the register when red | Delivery → Overview → Delivery forecast |

### Phases 2 and 3, added on 19 December

| Built | Where in the app |
|---|---|
| Templates (items, effort) to download; effort (worklogs) import with preview and approval | Delivery → Import |
| Jira as a source: JQL, paging, fields mapped, same preview and approval as a sheet | Delivery → Import → Jira sources |
| Fields owned by the hub (`sync.hub_owned_fields`) are not overwritten; skipped changes listed as conflicts | Delivery → Import → Conflicts |
| Team: people, hours per day, share, skills; days off per sprint; capacity with focus factor; load per person | Delivery → Team |
| Versions of the sizing table, kept on every change and calibration; restore through the register | Delivery → Reports |
| Baselines frozen through the register; compare (added, removed, re-estimated, say/do) | Delivery → Reports |
| Trends across quarters: committed, delivered, effort against estimate, say/do, velocity | Delivery → Reports |
| Impact of a scope change shown in the decision (hours, load after) | Delivery → Decisions |
| What-if in the forecast (extra hours, velocity factor) | Delivery forecast (API parameters); a screen since 20 December |

### Pending phases, completed on 20 December

| Built | Where in the app |
|---|---|
| Sizing tables per kind of work (`estimation.tshirt_hours_by_kind`) and per team (`estimation.tshirt_hours_by_team`, team set on the person); team table, then kind table, then the project table; the plan shows the table used; the estimation review checks each table and names the setting | Settings → Estimation; Delivery → Plan |
| Holiday calendars by location: the organisation's and the project's own; add, delete, CSV import; capacity subtracts each person's holidays (weekdays only) | Delivery → Team; Organisation → Delivery |
| Connectors (read only): SonarQube (measures and quality gate), CI/CD from GitHub Actions (finished runs → deployments, each once), GitHub Issues, Azure DevOps Boards and ServiceNow (work items staged like a spreadsheet and applied after approval); schedules from 15 minutes to a week, also for Jira sources; live with credentials, labelled demonstration data without | Delivery → Import → Connectors |
| Approved reports published to Confluence through the register (*report.publish*, always approved): page created or updated by title, link and version kept, retry when Confluence did not answer | Delivery → Reports |
| Project dashboard: four figures, sprints committed and finished (chart with tooltips), work by status and kind, deployments per environment (succeeded and failed), latest code quality; every chart also as a table | Delivery → Overview |
| What-if screen: work added or taken out and a capacity change, scenarios side by side with *As planned* (finish, range, days later or earlier, health); nothing changes, nothing goes to the register | Delivery → Overview → Delivery forecast → What if… |

### Phase 4. QA and release

| Built | Where in the app |
|---|---|
| Test cases with add, edit, archive; results with history; a failure can raise a defect under the covered story | Delivery → Quality and release |
| JUnit XML upload (Playwright, Selenium, Cypress, pytest, Newman); safe parsing | Delivery → Quality and release |
| UAT sign-off by stakeholders; a rejection needs a note | Delivery → Quality and release |
| Code quality by hand or SonarQube export; deployments per environment | Delivery → Quality and release |
| Quality gates as settings (`qa.gate_*`); release readiness; release approval always by a person, stale if the results change | Delivery → Quality and release; Decisions |

### Phase 5. Collaboration and documents

| Built | Where in the app |
|---|---|
| Meetings with notes or a Teams transcript (VTT); actions, decisions and risks found by rules; actions proposed as tasks | Delivery → Meetings |
| Teams webhook notice when a decision waits | Settings → `notify.teams_webhook` |
| Reports for sprint, quarter, release, project: written from the records, download, rewrite, approval | Delivery → Reports |
| Workflow designer: copy a standard workflow, add, reorder and delete steps | Organisation → Delivery |
| Maturity assessment: 11 questions in 6 dimensions, suggestions from the records, history | Delivery → Reports |

### Phase 6. Enterprise intelligence

| Built | Where in the app |
|---|---|
| Portfolio by business unit, client and vendor with data health and forecast | Organisation → Delivery |
| Finance: rates (person, role, default; project before organisation), cost, revenue, margin, budget, burn, estimate at completion | Delivery → Finance; Organisation → Delivery |
| Integration marketplace: built and planned integrations, allowed per organisation | Organisation → Delivery |

## Pending

Nothing of the master prompt's 30 points is pending at the basic level since 20 December 2026, and the ten advanced items of Delivery are built (below). What remains is connecting the real systems (credentials).

### Advanced level, built on 20 December

| # | Basic level | Advanced level, built | Where in the app |
|---|---|---|---|
| D-A1 | Meeting items found by rules | **Ask the local model** reads plain sentences (*Ben will add tests by 8 January*). Each suggestion is checked: quote in the notes, owner an attendee or in the team, due date after the meeting; failures listed. Proposed like the rule items, approved in Decisions | Delivery → Meetings |
| D-A2 | Reports written from templates | **Add a summary in words**: a paragraph by the local model under *Summary in words*; refused when it has a number that is not in the report; marked *summary by model* | Delivery → Reports |
| D-A3 | CI/CD from GitHub Actions | **Jenkins** (job) and **GitLab** (project) connectors; builds and deployments recorded once per environment | Delivery → Import → Connectors |
| D-A4 | Sprints chart only | **Sprint burndown and burn-up**: per working day the ideal, remaining, done and scope; added scope visible; tooltip and table | Delivery → Overview |
| D-A5 | What-if with hours and capacity | Items taken out by key; people who leave, join or change their time (share of velocity by hours × allocation); *85% sure* and *Chance by end date* per scenario | Delivery → Overview → What if… |
| D-A6 | Holiday calendars | **Leave** per person (by hand, CSV, or the **HR system** connector, BambooHR style); capacity subtracts working days of leave; HR rows are changed in the HR system only | Delivery → Team; Import → Connectors |
| D-A7 | Maturity from a few figures | Model version 2: 15 questions with evidence (capacity, baselines, calibration, gates, automation, deployments); **Maturity across projects** with the gap to the average | Delivery → Reports; Organisation → Delivery |
| D-A8 | Forecast with a range from velocity | **Monte Carlo**: 2,000 simulated futures (`forecast.simulations`), 50/85/95% dates and the chance by the end date; the same data gives the same result | Delivery → Overview → Delivery forecast |
| D-A9 | Estimates by size table | **Suggest from similar finished items** (TF-IDF, no model): median effort, nearest size, confidence, in the project or across the organisation | Work → item editor |
| D-A10 | Connectors only read | **Write back to Jira and Azure DevOps**: changed fields listed, proposed as *sync.write_back* (always approved, high risk), written after approval; changes after the proposal left out; retry. Off by default (`sync.write_back`) | Delivery → Import |

The local model is the one on this server (setting `ai.model`, default *local-fast*, switch `ai.enabled`). Online models are never used; without a local model the buttons say so and nothing changes.

### Open items outside the phases

| Item | Status |
|---|---|
| `docgen` is not in Git | Proposed (decision D1); nothing committed yet |
| Credentials for Jira, Confluence, GitHub, SonarQube, Azure DevOps, ServiceNow, Jenkins, GitLab, HR | None in `backend/.env`; connectors are tested with demonstration data and recorded answers |
| ngrok address | Shows yesterday's version (port 8100) until you decide to show the new one |

## How to test

### 1. Automated tests

```
cd backend && .venv/bin/python -m pytest -q
```

Last run: see `docs/final-report.md` (20 December 2026). Only the assistant: `.venv/bin/python -m pytest -q tests/test_assistant.py` (about 3 minutes). Only the Delivery tests: `.venv/bin/python -m pytest -q tests/test_delivery_*.py tests/test_roles.py` (under a minute).

### 2. By hand, with the demo project

Open the app locally (http://localhost:5173). The demo accounts all have the password `Demo-pass-2026`. Open the project **Delivery demo (mock data)** and its **Delivery** menu. Log out between accounts (top right).

| # | Sign in as | Do | Expect |
|---|---|---|---|
| 1 | `demo.pm` | Press your name at the top right | Organisation: Member; This project: Project manager; Log out |
| 2 | `demo.pm` | Plan → open *How the plan and estimation work* | The structure, the estimation flow and the sizing table XS 4 … XXL 160 |
| 3 | `demo.pm` | Plan → By quarter and sprint | Q4 2026 with 4 sized epics (360 h), Sprints 1 and 2 closed, Sprint 3 active with 86 of 120 h; Q1 2027 with Sprints 4 to 6 |
| 4 | `demo.pm` | Plan → filter Sprint 3, then *Only flagged* | Only *Search services* (No estimate) is left |
| 5 | `demo.pm` | Plan → By epic → DDMD-1 | XL = 80 h; stories add up to 58 h, *Parts below size*; tasks of *Sign in with OTP* below it with 18 Σ |
| 6 | `demo.pm` | Plan → Estimation → By T-shirt size and review | M: finished items against the table |
| 6a | `demo.dm` | Plan → Estimation → Edit estimates → change the hours of *Receipt PDF* (Sprint 3) → Save | Refused without a reason; with *scope change* it is saved and shown under Show and in History by quarter |
| 6b | `demo.dm` | Plan → Estimation → History by quarter | Q3 2026 (closed): 112 h first estimated, 140 h now (+25%), 3 re-estimates while committed, with their reasons |
| 6c | `demo.dm` | Plan → Estimation → Deviation report → *Outside, not explained* → Add a reason | The item leaves the list; the reason shows per quarter and in the CSV |
| 7 | `demo.dev` | Work → kind task → Parent: a story in Sprint 3 → Add | The task is in Sprint 3 without choosing it; the Parent column shows the story |
| 8 | `demo.dev` | Work → kind epic → choose a sprint | No sprint field for an epic (refused by the server as well) |
| 9 | `demo.dev` | Open an item → record 2 hours with a future date | Refused: no future dates |
| 10 | `demo.dev` | Sprint 3 → Change scope | Epics and tasks are not offered; only stories, bugs and the like |
| 11 | `demo.pm` | Decisions → #5 (take the timeout bug in, move audit log export to Sprint 4) → Approve | Carried out (demo.dev proposed it, so demo.pm may approve); the bug is in Sprint 3, audit log export in Sprint 4 and Q1 2027 |
| 12 | `demo.pm` | Decisions → #9 *Calibrate the T-shirt sizes* → Approve | Refused: a project manager may not change the sizing model |
| 13 | `demo.dm` | Decisions → #9 → Approve | Carried out: "Sizing table set: … M 16 → 22 h"; Plan → *How the plan …* shows M = 22 |
| 14 | `demo.dm` | Workflows → Quarter planning (Q1 2027) → Open the decision it waits for → Reject with a reason | The run stops: an epic has no size |
| 15 | `demo.pm` | Workflows → Sprint planning → choose Sprint 4 → Start | Runs the plan check; waits for *Commit the sprint backlog* |
| 16 | `demo.pm` | Workflows → Sprint review and closing → Sprint 3 → Start | Stops to ask "Go on although review.completion is 0?": nothing of Sprint 3 is done yet. Approving goes on to the proposal to close the sprint; rejecting stops it |
| 17 | `demo.dm` | Settings → Hours per T-shirt size → Change → `XS=4, S=8, M=20, …` → Save | Comes from: Project; Plan figures change |
| 18 | `demo.qa` | Decisions → try Approve on a scope change | Not allowed: QA lead has no approval right |
| 19 | `demo.admin` | Organisation → Delivery → lock a setting for the organisation | In the project it shows *Locked by Organisation* and cannot be changed |
| 20 | `demo.dm` | Settings → Modules → try to switch on Knowledge | Refused: shown as planned, because knowledge questions and the copilot are answered by the one shared assistant (Ask, bottom right) |
| 21 | `demo.pm` | Import → choose a CSV with ID, Summary, Issue Type, Status, Sprint → Upload and preview | Columns are mapped by themselves; rows show New, Duplicate, Error with the reasons; nothing is in Work yet |
| 22 | `demo.pm` | Import → Download errors and warnings → Propose applying | A CSV with the problems; a decision *Apply …* waits in Decisions |
| 23 | `demo.dm` | Decisions → the import → Approve; then Work | The items are there; an item shows *Imported from file, row n* |
| 24 | `demo.pm` | Import → upload the same file again with one status changed | One row *Changed* with the old and new value; the rest *Unchanged* |
| 25 | `demo.dev` | Work → an item in Sprint 3 → change its hours | Asked for a reason (Sprint 3 is active); Estimate history shows the original and the revision with the reason |
| 26 | `demo.dev` | Work → an item with effort → Delete | Refused: archive it instead; Archive → *Show archived* → Restore |
| 27 | `demo.pm` | Work → a planned sprint without items → Delete; Sprint 4 → Edit → capacity | Deleted; capacity saved |
| 28 | `demo.pm` | Overview → Delivery forecast → Q1 2027 → Forecast | A date with a range and a colour, or Grey with the reason |
| 29 | `demo.dm` | Team → choose Sprint 3 → enter 2 days off for demo.dev | Capacity of demo.dev drops by 2 × 8 × 0.8 h; **Use X h** sets it on the sprint |
| 30 | `demo.qa` | Quality and release → a case → record *failed* with *raise a defect* | The result is in its history; a bug appears under Defects |
| 31 | `demo.qa` | Quality and release → Upload JUnit XML | Each test becomes an automated case with its result |
| 32 | `demo.dm` | Quality and release → Release readiness → Release 1.0 | NOT READY with each gate and why; *Check and propose* proposes nothing while a gate fails |
| 33 | `demo.pm` | Quality and release → UAT → Reject without a note | Refused: a note is needed. Approve works |
| 34 | `demo.pm` | Meetings → View the demo meeting → tick the actions → Propose | A decision waits; after approval the tasks are in Work |
| 35 | `demo.pm` | Meetings → Upload a `.vtt` transcript | A meeting with the spoken lines and the items found |
| 36 | `demo.pm` | Reports → Write a sprint report for Sprint 2 → View → Download | Markdown with the figures; the file downloads |
| 37 | `demo.dm` | Reports → Baselines → Compare the Q1 baseline | Added, removed and re-estimated items and say/do |
| 38 | `demo.dm` | Settings → change Hours per T-shirt size; Reports → Versions → Restore the older one | A new version is kept; restore waits in Decisions for estimation approval |
| 39 | `demo.dm` | Reports → Delivery maturity → answer every question → Save | Scores per dimension and overall; the assessment is in the history |
| 40 | `demo.dm` | Finance | Cost of INR 255,700 of a budget of 900,000, margin, GREEN; add a rate and the cost changes |
| 41 | `demo.pm` | Look for the Finance tab | Not shown: no *finance_view* |
| 42 | `demo.pm` | Import → Templates → Effort; fill it; Effort upload → Propose | Rows new, duplicate or error; after approval the effort is on the items |
| 43 | `demo.admin` | Organisation → Delivery → Portfolio, Workflow designer → Copy and change, Integrations, Rates | Projects grouped by unit, client, vendor; your own copy of a workflow with steps to edit; an integration can be forbidden |
| 44 | `demo.dm` | Settings → `estimation.tshirt_hours_by_kind` → `bug: S=4, M=10`; Team → set demo.dev's team *Payments*; Settings → `estimation.tshirt_hours_by_team` → `Payments: M=20` | Plan: a bug of size S shows 4 h (*kind bug*), a story of demo.dev of size M shows 20 h (*team Payments*) |
| 45 | `demo.dm` | Team → demo.dev location *Bengaluru*; Holiday calendar → add a weekday in Sprint 4 for *Bengaluru*; capacity of Sprint 4 | demo.dev has 1 holiday and 8 × 0.8 h less; the others are unchanged |
| 46 | `demo.dm` | Import → Connectors → Add a connector → SonarQube, component `learn-app` → Pull now; then CI/CD, repository `org/learn-app` → Pull now twice | Measures recorded (mock); deployments in dev, qa, staging, uat (one failed), production; the second pull records none |
| 47 | `demo.dm` | Import → Connectors → ServiceNow, table `incident` → Pull now | A preview of three incidents as bugs; nothing in Work until it is proposed and approved |
| 48 | `demo.dm` | Overview | Figures, sprints chart (point at a sprint for its figures), work by status and kind, deployments, code quality; *Table* on each chart |
| 49 | `demo.dm` | Overview → Delivery forecast → What if… → +40 h, +20 % → Compare; then −20 % | Rows next to *As planned* with the finish moved |
| 50 | `demo.dm` | Reports → an approved report → Publish to Confluence → space `MOCK`; Decisions → approve (another person, or with self-approval on) | Reports shows *in Confluence (demo)* with a link; Publish again updates the same page (version 2) |
| 51 | `demo.pm` | Overview → Sprint burndown → Sprint 3; then Burn-up; then Table | Remaining against the ideal; done against scope; the same figures as a table |
| 52 | `demo.dm` | Overview → Delivery forecast → Q4 2026 → Forecast | *Range of 2,000 simulated futures* with the 50, 85 and 95% dates and the chance by the end date; again gives the same dates |
| 53 | `demo.dm` | What if… → Items taken out `DDMD-18`; People: demo.dev *leaves* → Compare | A row with less work, a lower velocity and a later finish, *85% sure* and *Chance by end date* |
| 54 | `demo.pm` | Meetings → a meeting with "X will do Y by <date>" in the notes → Ask the local model | Suggestions marked *model* with owner and date; a suggestion whose quote is not in the notes is listed as left out (needs the local model running) |
| 55 | `demo.pm` | Reports → a report → Add a summary in words | *Summary in words* in the report and *summary by model*; every number in it is in the report |
| 56 | `demo.dm` | Team → Leave → Add leave for demo.dev in Sprint 3; capacity of Sprint 3 | *Leave* shows the days; the capacity of demo.dev drops |
| 57 | `demo.dm` | Import → Connectors → HR system (leave) → Pull now; then Jenkins, job `learn/deploy` → Pull now | Leave *From where: HR system* for the matched people, unknown people reported; deployments recorded |
| 58 | `demo.dev` | Work → an item → Edit → Suggest from similar finished items | Hours, size and confidence with the similar items; *Use it in the form* fills the form, nothing saved |
| 59 | `demo.dm` | Settings → `sync.write_back` on; Import → Azure Boards connector → Pull now and apply; change the title of AB-501 → Write back → Propose; approve in Decisions | The change listed from → to; after approval *Last write* is set (mock: the write is recorded, not sent) |
| 60 | `demo.admin` | Organisation → Delivery → Maturity across projects | Each project with its levels and the gap to the average |

Everything that happened is listed in **Organisation → Activity** with actions starting with `di.`.

A demo project from before 19 December gets the new data with `cd backend && .venv/bin/python -m app.delivery.demo --extend`. To start again with fresh data, delete the demo project in **Projects** and run `cd backend && .venv/bin/python -m app.delivery.demo` while the backend runs.

## 21 to 24 December 2026

| Item | Status |
|---|---|
| Xray and Zephyr test results (QA Intelligence) | Built; mock data until credentials are set |
| Slack notices beside Teams; signed webhooks to n8n or Temporal after each decision event | Built |
| Figma and Miro design links | Built |
| Traceability hub (Delivery → Requirements), and the assistant's answer | Built |
| Delivery tabs hidden per project (Organisation → Menu → Delivery tabs) | Built |
| Pilot project *Learning Portal* with the whole cycle (`backend/scripts/seed_learning_portal.py`) | Added to the working database |
| Live Jira, Confluence and GitHub (code, issues, Actions, Dependabot) | Connected and checked, read only |
