# Final report: all master prompts

State: 24 December 2026 (sections 1 to 6 as of 20 December; section 7 adds 21 to 24 December). This report covers the three master prompts:

1. **Delivery Intelligence**: the platform master prompt, with its phases 0 to 6 and the 30 phase points.
2. **The assistant (chatbot)**: the master prompt for one assistant for every part of the platform, with its 21 sections, phases C1 to C6, and the advanced items.
3. **The documentation pipeline**: preserved and extended, as the first master prompt required.

"Basic level" means:

- every record can be added, viewed, edited and deleted or archived;
- every change that matters goes through the Decision and Approval Register;
- everything is configurable through inherited settings;
- every figure is computed by rules, not by a language model.

Only local models are used (Ollama), never an online model.

## 1. In one paragraph

Everything the three master prompts asked for is built at the basic level. Today the items that were still pending were completed:

- Delivery:
  - sizing tables per kind of work and per team;
  - holiday calendars by location;
  - connectors for SonarQube, CI/CD (GitHub Actions), GitHub Issues, Azure DevOps and ServiceNow, with schedules;
  - publishing approved reports to Confluence through the register;
  - a project dashboard with charts;
  - a what-if forecast screen.
- Assistant:
  - local embeddings (`nomic-embed-text`);
  - streaming answers;
  - charts and metric cards in the chat;
  - export of conversations;
  - token use and cost in the admin view;
  - a circuit breaker and a bounded queue.

Since then (section 7): Requirement Intelligence as its own vertical, the roadmap items, usability work, and a pilot project with the whole cycle. Jira, Confluence and GitHub are now connected live and checked (read only). `docgen` gets its own Git repository when the code moves.

Everything else is built, including the advanced level of Delivery (section 2.4), the assistant (section 3.4) and the platform (section 4a).

## 2. Delivery Intelligence

### 2.1 Phases

| Phase | Status | What it contains |
|---|---|---|
| 0. Assessment | Done | Inspection of the code, reuse, gaps, target architecture, data model, roadmap, decisions, risks (`delivery-intelligence/00-assessment-and-plan.md`) |
| 1. Foundation | Done | Module switches per installation, plan, organisation, unit and project; inherited settings with origin and locks; plans; business units; delivery roles; Decision and Approval Register; agents with a fixed contract; workflows; audit; demo project |
| 2. Data hub and project management | Done | Quarters, sprints, releases, phases; work items in the industry hierarchy (epic → story → task → sub-task); effort; dependencies; spreadsheets with mapping, preview and approval; Jira; effort import; hub-owned fields and conflicts; **connectors for GitHub Issues, Azure DevOps and ServiceNow (staged like a sheet, applied after approval) with schedules**; team and capacity with **holiday calendars by location** |
| 3. Estimation and delivery intelligence | Done | T-shirt sizing, story points and hours with roll-up; editable estimates with reasons; history by quarter; deviation report; calibration (always approved); sizing versions; baselines; trends; scope-change impact; forecast with **what-if screen**; **sizing tables per kind of work and per team** |
| 4. QA and release | Done | Test cases and results; JUnit; defects; UAT sign-off; **SonarQube pulled on a schedule** (or uploaded); **deployments from GitHub Actions** (or by hand); quality gates; release approval |
| 5. Collaboration and documents | Done | Meetings and Teams transcripts; reports from the records; **approved reports published to Confluence through the register**; workflow designer; maturity assessment |
| 6. Enterprise intelligence | Done | Portfolio by unit, client and vendor; finance; integration marketplace (all ten integrations built); knowledge and copilot through the shared assistant; **project dashboard with charts** |

### 2.2 The 30 phase points

| Points | Status |
|---|---|
| 1–21. Foundation, work, hierarchy, estimation, calibration, import, forecast, add/edit/delete everywhere | Done |
| 22. Jira as a source, templates, effort import, hub-owned fields and conflicts | Done, now also on a schedule |
| 23. Team, availability and capacity | Done, now with teams, locations and holiday calendars |
| 24. Sizing versions, baselines, trends, scope-change impact, what-if | Done, what-if now with its own screen |
| 25. QA: test cases, results, JUnit, defects | Done |
| 26. Release: UAT, SonarQube, deployments, gates, release approval | Done, SonarQube and GitHub Actions now pulled |
| 27. Meetings and Teams, reports, workflow designer | Done, reports now published to Confluence |
| 28. Maturity assessment | Done |
| 29. Portfolio, finance, integration marketplace | Done, every integration of the catalogue built |
| 30. Knowledge questions and copilot | Done, through the one shared assistant |

### 2.3 Completed today (the pending list)

| # | Item | How it works | Where |
|---|---|---|---|
| A1 | Sizing tables per kind and per team | Settings `estimation.tshirt_hours_by_kind` and `estimation.tshirt_hours_by_team` (team set on the person). Lookup order: team table, then kind table, then project table. The plan shows the table used. The original estimate keeps the hours of its table. The estimation review checks each table and names the setting to change | Settings → Estimation; Plan |
| A2 | Holiday calendars by location | Organisation and project calendars. Add, delete, or import a CSV file. A holiday without a location applies to everybody. Sprint capacity subtracts each person's holidays (weekdays only) | Team; Organisation → Delivery |
| A3 | Connectors | All connectors only read data. SonarQube brings measures and the quality gate. GitHub Actions brings finished runs as deployments (each run once). GitHub Issues, Azure DevOps and ServiceNow bring items that are previewed and then applied after approval. Schedules run from every 15 minutes to once a week, Jira included; a background loop checks every minute. A connector is live when credentials are set; otherwise it uses demonstration data | Import → Connectors |
| A4 | Publish to Confluence | Action `report.publish`, always approved. After the decision, the page is created, or updated if a page with that title exists. The link and version are kept. If Confluence did not answer, the page can be retried without a new approval | Reports |
| A5 | Project dashboard | Figures: scope done, decisions waiting, critical and high bugs, deployment success. Charts: committed and finished per sprint (with tooltips), work by status and by kind, deployments succeeded and failed, latest code quality. Every chart can also be shown as a table. Colours were checked for colour blindness in light and dark mode | Overview |
| A6 | What-if screen | Inputs: work added or taken out, and a capacity change. Each scenario is shown next to *As planned*: finish date, range, days earlier or later, and health. Nothing is changed | Overview → Delivery forecast |

### 2.4 Advanced level of Delivery (built 20 December)

| # | Item | How it works | Where |
|---|---|---|---|
| D-A1 | Meetings read by a local model | *Ask the local model* finds actions written in plain sentences. A suggestion is kept only when its quote is in the notes, its owner is an attendee or in the team, and its date is after the meeting; the others are listed with the reason. Proposed and approved like the rule items | Meetings |
| D-A2 | Report text by a local model | *Add a summary in words*: a paragraph under *Summary in words*. Refused, and nothing changes, when it holds a number or percentage that is not in the report | Reports |
| D-A3 | Jenkins and GitLab | CI/CD connectors; builds and deployments recorded once per environment, on a schedule | Import → Connectors |
| D-A4 | Burndown and burn-up | One sprint day by day: ideal, remaining, done, scope (added scope visible), with tooltip and table | Overview |
| D-A5 | What-if per person and item | Items taken out by key; people who leave, join or change their time; *85% sure* and *Chance by end date* per scenario | Overview → What if… |
| D-A6 | Leave from an HR system | Leave by hand, by CSV or from an HR connector (BambooHR style); sprint capacity subtracts it; HR rows follow the HR system | Team; Connectors |
| D-A7 | Maturity with more evidence | 15 questions, evidence from capacity, baselines, calibration, gates, automation and deployments; *Maturity across projects* with the gap to the average | Reports; Organisation → Delivery |
| D-A8 | Monte Carlo forecast | 2,000 simulated futures from the velocities of the closed sprints; 50/85/95% dates and the chance by the end date; repeatable | Overview → Delivery forecast |
| D-A9 | Estimate from similar items | Text similarity (no model) with the finished items of the project or of the projects the person may see; median effort, nearest size, confidence | Work → item |
| D-A10 | Two-way sync | Changed fields of Jira and Azure DevOps items listed; *sync.write_back* always approved (high risk); written after approval, changes made after the proposal left out; retry. Off by default | Import |

The local model is `local-fast` (qwen3:4b, on this server). With the real model a meeting suggestion and a report summary each took about 23 seconds. Without a local model the buttons say so and nothing changes.

## 3. The assistant (chatbot)

There is one assistant for both verticals and every step (the **Ask** button), for visitors and for signed-in people. Parts of the platform plug in as capabilities; there are 38.

### 3.1 Phases

| Phase | Status |
|---|---|
| C1 Foundation: gateway, policy, conversations, visitor mode, one panel, limits, audit | Done (streaming added today) |
| C2 Read capabilities: pipeline and delivery, context resolver, follow-ups, sources, PII | Done |
| C3 Actions and documents: confirmation cards, proposals in the register, document jobs, idempotency | Done |
| C4 Knowledge: approved documents, decisions, notes; untrusted content; local embeddings | Done (embeddings added today) |
| C5 Administration: settings with origin, permission simulator, analytics, feedback, audit | Done (tokens, cost and load added today) |
| C6 Capabilities with each new module | Done for every module, including estimation history and deviation |

### 3.2 Sections of the master prompt

| § | Point | Status |
|---|---|---|
| 1 | One secure, permission-driven layer | Done |
| 2 | Visitor assistant; role-aware copilot | Done (vendor and executive personas through portfolio and roles) |
| 3 | Gateway, policy engine, intent, context resolver | Done: project picker, fuzzy project names, follow-ups, "Did you mean …?" |
| 4 | Configuration with precedence, admin screens | Done (narrow-only, origin shown) |
| 5 | Role-based and attribute-based access control, record level, tenant isolation | Done |
| 6 | PII, sensitive data in prompts | Done (mask or block; local models only) |
| 7 | Documents, delivery, estimation, QA, release, knowledge, data hub | Done (38 capabilities) |
| 8 | Conversational analytics | Done at basic level: tables, **bar charts and metric cards**. Free-form queries are advanced |
| 9 | Actions with modes and safeguards | Done (read-only, approval, controlled) |
| 10 | Knowledge bases | Done: words **plus meaning by local embeddings** |
| 11 | Deterministic quality, ambiguity, unsupported questions | Done |
| 12 | Conversations | Done, with **export (Markdown, JSON)** |
| 13 | Interface, suggestions | Done: details opened in the chat, pickers, **charts** |
| 14 | API, validation, rate limits, idempotency, audit | Done, with **streaming (SSE)** |
| 15 | Provider abstraction | Done (local only, by rule) |
| 16 | Red-team cases 1–20 | Done, with tests |
| 17 | Admin analytics, audit, privacy | Done, with **tokens and cost per answer and per model** |
| 18 | Feedback | Done |
| 19 | Performance and reliability | Done at basic level: **bounded queue and circuit breaker** for the model, a separate breaker for embeddings, timeouts, answers from the records as fallback |
| 20 | Deliverables | Design, status and LLD documents, and the user guide with screenshots |
| 21 | Scenarios A–L | Done, with tests |

### 3.3 Completed today (the pending list)

| # | Item | How it works |
|---|---|---|
| B1 | Embeddings | `nomic-embed-text` through the local Ollama, cached. They help routing only when the words do not settle the question, or when they clearly point to one capability. Knowledge search ranks by words and meaning. When Ollama does not answer, the assistant falls back to TF-IDF for 2 minutes. Setting: `assistant.embeddings` |
| B2 | Streaming | Server-sent events show the steps (*Reading your question*, *Finding what you mean*, *Reading the records*, *Phrasing the answer*), then the text, then the message. The text is sent after its figures are checked |
| B3 | Charts and cards | One figure per row becomes a bar chart (the figure that varies most). Lists of measures, or one row of figures, become metric cards, because different units must not share one scale. *Show as table* is always available |
| B4 | Export | Markdown or JSON, containing only what the person may still see |
| B5 | Tokens and cost | Tokens in and out are kept on each answer. The usage view shows them per model, the last answers that used a model, and the cost at list price (local models: $0) |
| B6 | Breaker and queue | At most 2 model calls at once and 8 waiting; a further question is answered from the records. After 3 failures the model is skipped for 60 s, then one call tries again. The state is shown in the usage view |

How well routing works:

- The gold set gives 136 of 136 right, with and without embeddings.
- On 8 questions worded without the usual words, embeddings get 3 right; TF-IDF alone gets 1 right.

### 3.4 Advanced level of the assistant (built 20 December)

| # | Item | How it works |
|---|---|---|
| S1 | Phrasing by a local model, on by default | `local-fast` (qwen3:4b) rewords the answer from all its facts, in at most 20 s (`assistant.phrase_seconds`). The wording is refused, and the answer built from the records is shown, when it holds a number that is not in the facts, or a claim such as *on track* or *no risks* that the facts do not make. Only local models are accepted. A fault was found and fixed: before, the phrased text was computed but never shown |
| S2 | Embeddings kept on disk | Vectors are kept in `embeddings.db` (next to the cache, or `ASSISTANT_EMBED_STORE`), so a restart does not compute them again. Publishing a site prepares the vectors of its pages in the background. The admin view shows how many are on disk |
| S3 | Free-form counts and totals | "How many open stories per priority?", "total hours per month", "deployments per environment": the question is read into a checked query (entity, measure, grouping, filters) by fixed rules, or by the local model when the rules are not enough. The query is built by the server, always for one organisation and project; grouping effort by person needs the people permission. The answer says how the question was read, and shows a chart |
| S4 | Correlation ids and conversation memory | Every request has an id (`X-Request-ID`), shown in the logs, the audit, model calls, tool calls and messages (*Reference …* under each answer, and in exports). A conversation forgets its project and pending question after 30 minutes without a message (`assistant.context_minutes`), and says so |
| S5 | Answers for an executive or a vendor team | *Answers*: standard, executive (at most three sentences, health and forecast first) or vendor (the team's commitments). The default follows the role (`assistant.executive_roles`, `assistant.vendor_roles`); the next questions follow the style |
| S6 | Shared settings, register and checks in `app/core` (decision D2) | Settings, the governance register, load limits and the number and claim checks moved to `app/core`, used by Delivery, the assistant and the pipeline. The old import paths still work |

What the local model does in practice: short answers (counts, lists) are phrased in 2–6 seconds. Long status answers are often refused by the checks or take longer than 20 seconds, and then the answer from the records is shown. That is by design: a wrong phrase is never shown.

## 4. The documentation pipeline

| Requirement of the first master prompt | Status |
|---|---|
| Preserve the existing pipeline, do not rewrite it | Done: 19 steps and 5 gates unchanged. Delivery Intelligence can be switched off, and then the pipeline is exactly as before |
| Integrate through well-defined contracts | Done: shared foundation (organisations, roles, sign-in, audit, jobs, model router), Confluence tools reused for delivery reports, the assistant reads the pipeline through its capabilities |
| Separate help and architecture for each vertical, one diagram of both | Done (`docs/README.md`, `platform-overview.svg`, Help pages) |

## 4a. Advanced level of the platform (built 20 December)

| # | Item | How it works | State |
|---|---|---|---|
| P1 | Real connections | **Test** beside each Delivery connector: *live* or *mock*, reachable, records read, time. Nothing is brought in. `.env.example` lists every credential (Jenkins, GitLab and HR added) | Built. Connecting needs the credentials, which only you can give |
| P2 | `docgen` in Git | — | Not done: waits for your decision D1 |
| P3 | PostgreSQL, workers, monitoring | PostgreSQL 16 tested (two faults fixed: a boolean default and a column too short for system names, migration 0035). `RUN_LOOPS=false` on the web processes and one `python -m app.worker` for the schedules. `/api/health/ready` (database, migrations, model) for load balancers; `/metrics` for Prometheus, only with `METRICS_TOKEN` | Built |

Migrations 0034 (correlation ids) and 0035 (longer columns) were applied to the working database (port 8000) by its reload.

## 5. Tests

| Run | Result |
|---|---|
| Full backend suite (`cd backend && .venv/bin/python -m pytest -q`) | 426 passed, none failed (26 minutes, 20 December 2026, after the advanced level) |
| New tests for today's items (`tests/test_delivery_pending.py`, `tests/test_assistant_pending.py`) | 11 passed: sizing tables, holidays, connectors, Confluence publishing, dashboard and what-if; embeddings (cache, breaker, routing), streaming, export, tokens and load, breaker and queue |
| Routing gold set (`python -m tests.assistant_gold`, with `--embed` for embeddings) | 142 of 142 (136 earlier, plus 6 analytics questions) |
| Advanced level (`tests/test_delivery_advanced.py`, `tests/test_assistant_advanced.py`, `tests/test_platform_advanced.py`) | Delivery 8 passed (D-A1–10); assistant 9 passed; platform 3 passed |
| On PostgreSQL 16 (`TEST_POSTGRES=…`; Delivery, assistant, roles and migration tests) | 105 passed, none failed (9 minutes, 20 December 2026) |
| Migration 0032 | Applied to a copy of the working database, and to the working database (port 8000) by its reload |
| Frontend | Type check clean; built |
| By hand, in a browser | The screens of the guide were taken on a copy of the working database: dashboard, tooltip, what-if, connectors, holidays, report in Confluence, chat chart and cards, export buttons. No page errors |

Steps to test by hand: `delivery-intelligence/plan-and-status.md` (rows 44–50 are new) and Help → Delivery Intelligence / Assistant.

## 6. What is not done

| Item | Why, and what is next |
|---|---|
| Real connections | Jira, Confluence and GitHub (code, issues, Actions, Dependabot) are live and pass their checks (24 December, read only). SonarQube, Azure DevOps, ServiceNow, Jenkins, GitLab, Xray, Zephyr, Figma, Miro, Slack and HR have no credentials yet: set them in `backend/.env` (`.env.example` lists them) |
| `docgen` in Git | It gets its own repository when the code moves |
| ngrok | Off, as you decided; it showed yesterday's version |
| Advanced level, delivery | Built (section 2.4) |
| Advanced level, assistant | Built (section 3.4) |
| Advanced level, platform | Built except Git (section 4a) |

## 7. 21 to 24 December

### 7.1 Requirement Intelligence (its own vertical)

- A pipeline run of kind *requirements*: 11 stages for a product team (steps 11 and 12 passed over), from the inputs to the BRD, PRD and FRS and the hand-over to Delivery.
- Inputs: meeting notes (with their requirement lines and questions), Word and PDF files, Confluence pages, Jira issues; read by rules in quick mode, without a model.
- **Clarify open questions** (between *Consolidate* and *Approve the requirements*; migration `0043_clarifications`): each answer with who gave it, when and how; an answer can add a requirement, which the product owner then reviews; answers survive a rerun of consolidation.
- Contradictions now also catch the same limit worded differently ("within 1 hour" against "within 24 hours", in one unit).
- **What changed after discussion:** reworded and added requirements, answered questions and decided contradictions are yellow in the review, in Clarify and in the documents; above the BRD, PRD, FRS and SRS a box lists each with the earlier wording, who and why.
- Hand-over: the backlog is proposed through the register; step 11c shows how many requirements have a story and links each signed document.

### 7.2 Roadmap items

| Item | Built |
|---|---|
| QA Intelligence: Xray and Zephyr | Connectors that bring test results into the test progress (`app/tools/qa_management.py`, `app/delivery/intel/qa_management.py`) |
| Slack | Notices to Slack beside Teams (`app/delivery/notify.py`) |
| Figma and Miro | Design links on work items and requirements (`app/tools/design.py`, `app/delivery/intel/design.py`) |
| Temporal / n8n | Decision events sent to a workflow engine as signed webhooks after commit (`X-Docgen-Signature`, HMAC SHA-256) |
| Shared traceability hub | Requirement → design → code → build → test → deployment → production for each item, with what is missing (`app/delivery/trace_hub.py`, Delivery → Requirements); the assistant answers it too ("Trace DDMD-7 from requirement to production") |

### 7.3 Usability

Home: *First steps*, *My work* and *Waiting for me* by role, compact view; glossary with hover help; demo walkthrough; Delivery tabs that can be hidden per project; time left and "tell me when it's done" on long steps; empty states that say what to do; previews of documents and meeting notes in a side panel; one style for Preview, Download and Close.

### 7.4 Pilot project with the whole cycle

`backend/scripts/seed_learning_portal.py` adds *Learning Portal* through the app's own API, without a model: 15 requirements (from a Word file with ad-hoc requests and a meeting), 2 clarified or reworded, BRD/PRD/FRS signed off; 2 sprints, 15 stories, 18 tasks (5 ad hoc), 40 QA bugs with their status, test cases, environments, builds, deployments and incidents; 9 technical documents from code; the docs site. Six accounts, one per role (lp.admin, lp.po, lp.pm, lp.dev, lp.qa, lp.viewer), show what each role sees. Added to the working database on 24 December, after a backup.

### 7.5 Tests and checks (24 December)

| Run | Result |
|---|---|
| Requirement runs, clarify, contradictions (`test_requirements_pipeline`, `test_clarify_questions`, `test_quick_requirements`, `test_steps3_10`) | All passed |
| Roadmap connectors and traceability, with the assistant's answer (`test_roadmap_connectors`) | 4 passed |
| Assistant and continuous documentation (`test_assistant*`, `test_docops*`) | 75 passed |
| Frontend | Type check clean; app and docs built |
| In a browser, on a copy of the working database | Learning Portal by role: hand-over, side panel, discussion box, docs site; no page errors |
| Live connections (read only) | Jira, Confluence, GitHub, GitHub code, issues, Actions, Dependabot: all pass |
