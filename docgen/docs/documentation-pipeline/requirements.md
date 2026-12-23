# Requirements

These requirements are derived from the behaviour of the application (code and tests, 17 December 2026). They are not taken from an approved requirement document. **Confirm them with the product owner before you use them as a contract.**

- Code paths are relative to `backend/app/` unless they start with `frontend/`, `deploy/` or `playwright/`.
- Tests are files in `backend/tests/`. "None" means that no automated test was found for it.

## 1. Purpose and scope

**Problem.** Knowledge about a feature is spread over Jira issues, Confluence pages, files and code. Documents are written by hand, become outdated, and do not show where a statement comes from.

**Goal.** Create and maintain a full set of documents for each feature, with a source behind every statement, and with people approving each stage.

| In scope | Not in scope |
|---|---|
| Organisations, projects, people and roles | Changing code or existing Jira issues |
| Collecting and approving sources | Deciding which of two contradicting requirements is valid |
| Requirements, code and API analysis | Proving that a function works (no functional test of the portal) |
| Writing, checking, approving and versioning documents | Updating documents without a person asking for it |
| Comparing requirements with code, and optionally with the running portal | Sign-in with the organisation's SSO (prepared only) |
| Docs site, public site, Confluence pages, pull request | Reading handwriting |

## 2. People

| Role | Value in the code | Main tasks |
|---|---|---|
| Administrator of the platform | `Account.is_platform_admin` | Adds, edits, limits, pauses and deletes organisations; no right in their projects |
| Administrator of the organisation | `TenantMember.is_admin` | Accounts, connections, new projects, usage and cost; every right in every project of the organisation |
| Administrator of a project | `admin` | People of the project, deleting it, and everything below |
| Documentation lead | `documentation_lead` | Settings, all gates, releases, Confluence, signing in to portals |
| Technical reviewer | `technical_reviewer` | Works in the pipeline; approves the analysis and documents |
| Product reviewer | `product_reviewer` | Works in the pipeline; approves requirements and documents |
| Reader | `read_only` | Reads approved documents in the docs site of the project |
| Public | none | Reads the public site, without an account |

These are the standard roles. An organisation, or a project for itself, can change what they may do (except the administrator) and add others.

### Who may approve, unless it was changed

| Gate | Step | Administrator | Documentation lead | Technical reviewer | Product reviewer |
|---|---|---|---|---|---|
| A, sources | 7 | Yes | Yes | | |
| B, requirements | 10 | Yes | Yes | | Yes |
| C, architecture and API | 12 | Yes | Yes | Yes | |
| D, documents | 15 | Yes | Yes | Yes | Yes |
| E, publishing | 17 | Yes | Yes | | |

## 3. Functional requirements

### 3.1 Projects and people

| ID | The application must | Implemented in | Tested in |
|---|---|---|---|
| FR-PRJ-01 | let an administrator create a project with name, platform, quarters, sources and model rules, and check that the sources and models are ready | `api/workspaces.py`, `pipeline/handlers/stage01_workspace.py` | `test_stage1_api` |
| FR-PRJ-02 | keep settings for each project separately: Jira queries, repositories, portals, models, documents, master prompt | `api/projects.py`, `domain/project.py` | `test_projects` |
| FR-PRJ-03 | archive a project, and delete it with everything that belongs to it | `api/projects.py`, `domain/delete_project.py` | `test_projects` |
| FR-PRJ-04 | keep a project invisible to people who do not belong to it | `auth.py` (`guard`) | `test_people` |
| FR-PRJ-05 | manage accounts and the roles of people in a project, and never leave a project without an administrator | `api/auth.py`, `api/members.py` | `test_people` |
| FR-PRJ-06 | let an administrator decide what each role may do and add roles, for the organisation and differently for one project, and check this on the server | `roles.py`, `api/roles.py` | `test_roles` |
| FR-PRJ-07 | give a person roles in every project of the organisation, or in single ones, and never let anybody give more than they have | `api/auth.py`, `api/members.py` | `test_roles` |

### 3.1b Organisations

| ID | The application must | Implemented in | Tested in |
|---|---|---|---|
| FR-ORG-01 | let an administrator of the platform add, edit, limit, pause and delete organisations, and delete only one without projects | `api/organisations.py` | `test_tenants` |
| FR-ORG-02 | answer "not found" for anything of another organisation, also to an administrator of the platform | `auth.py`, `tenancy.py` | `test_tenants` |
| FR-ORG-03 | let each organisation connect its own Jira, Confluence, GitHub, Postman and ticketing tool, and test the connection | `api/organisations.py` | `test_tenants` |
| FR-ORG-04 | never use a connection of the server for another organisation | `tenancy.py` (`settings_of`) | `test_tenants` |
| FR-ORG-05 | let a person belong to several organisations and change between them | `api/auth.py` | `test_tenants` |
| FR-ORG-06 | limit projects, people, tokens in a month and steps at the same time, and say what to do when a limit is reached | `tenancy.py`, `pipeline/jobs.py` | `test_tenants` |
| FR-ORG-07 | show an organisation its own usage, activity and limits only | `domain/metrics.py`, `api/organisations.py` | `test_tenants` |
| FR-ORG-08 | move an installation to PostgreSQL and keep the old data as it is | `copy_database.py` | `test_tenants` |
| FR-ORG-09 | let an administrator of the platform add models in the app, for chosen organisations or one, and an organisation an online service with its own key, and try them before they are saved | `llm/added.py`, `api/added_models.py` | `test_added_models` |
| FR-ORG-10 | show the logo of the organisation in the app, on the docs sites and on the public site, and accept only pictures that it can read and write again | `domain/logo.py`, `api/organisations.py` | `test_organisation_site` |
| FR-ORG-11 | let an administrator of the organisation switch off items of the menu for each project, without changing what people may do | `domain/project_menu.py`, `frontend/src/App.tsx` | `test_organisation_site` |
| FR-ORG-12 | show on every page of the app in which organisation and project somebody is, and offer the menu of that level | `frontend/src/components/TopBar.tsx` | by hand |
| FR-ORG-13 | name the level above each choice at the top: platform, organisation, project, and ask for a project when none is chosen | `frontend/src/components/TopBar.tsx` | by hand |

### 3.2 Features and sources (steps 2 to 7)

| ID | The application must | Implemented in | Tested in |
|---|---|---|---|
| FR-SRC-01 | import features from a pasted list, from CSV, or from Jira, and merge only exact duplicates | `imports/parser.py`, `stage02_import.py` | `test_import_parser`, `test_stage2_api` |
| FR-SRC-02 | say why a line was not used as a feature, and never drop it silently | `imports/parser.py` | `test_import_parser` |
| FR-SRC-03 | find the Jira issue of each feature, and ask a person when there is none or more than one | `stage03_resolve.py` | `test_steps3_10` |
| FR-SRC-04 | allow one feature to have several Jira issues, or none | `domain/issues.py`, `api/library.py` | `test_several_issues`, `test_without_jira` |
| FR-SRC-04b | let a person choose for each feature, or for all, that only uploaded files are used, then read nothing from Jira and Confluence for it, and remember this for the next run | `domain/files_only.py`, `api/features.py` | `test_files_only` |
| FR-SRC-05 | let a person choose create, update or skip for each feature, and the documents to write | `stage04_actions.py`, `stage05_documents.py` | `test_steps3_10`, `test_again` |
| FR-SRC-06 | let a project add document types of its own | `api/features.py`, `domain/catalog.py` | `test_workflow_options`, `test_library` |
| FR-SRC-07 | find Confluence pages, attachments and links of a feature, and let a person add or leave out sources | `stage06_sources.py`, `domain/links.py` | `test_document_links` |
| FR-SRC-08 | accept several repositories and choose or suggest a branch for each | `domain/branches.py`, `api/sources.py` | `test_branches_and_single_types`, `test_repository_links` |
| FR-SRC-09 | read Swagger or OpenAPI files from a link or a file, and Postman collections, and take secrets out | `domain/swagger.py`, `domain/postman.py` | `test_swagger` |
| FR-SRC-10 | name expected sources that are missing, and continue only with a recorded reason | `domain/expectations.py`, `pipeline/proceed.py` | `test_options` |
| FR-SRC-11 | freeze the approved sources as a baseline, with a commit for each repository (Gate A) | `domain/baselines.py`, `stage07_gate_a.py` | `test_steps3_10` |

### 3.3 Requirements and analysis (steps 8 to 12)

| ID | The application must | Implemented in | Tested in |
|---|---|---|---|
| FR-REQ-01 | extract text with headings and page numbers from the approved sources, and warn about what it could not read | `stage08_extract.py`, `domain/extract.py` | `test_steps3_10` |
| FR-REQ-02 | list requirements by rules, as exact quotes, without a model (quick mode, the default) | `domain/requirement_rules.py` | `test_quick_requirements` |
| FR-REQ-03 | list them with a model when the project chooses thorough mode | `stage09_requirements.py` | `test_steps3_10` |
| FR-REQ-04 | sort them into business, functional, non-functional and constraint, each with an ID and its sources | `stage09_requirements.py` | `test_quick_requirements` |
| FR-REQ-05 | report contradictions instead of settling them | `stage09_requirements.py` | `test_quick_requirements`, `test_options` |
| FR-REQ-06 | let a person edit, accept or reject each requirement, and freeze the result (Gate B) | `api/outputs.py`, `stage10_gate_b.py` | `test_quick_requirements` |
| FR-REQ-07 | read scanned pages and images on the own server, mark the result for checking, show the page beside the text, and report every page or line that could not be read | `domain/ocr.py`, `pipeline/scans.py` | `test_ocr` |
| FR-ANA-01 | read endpoints, data models and API calls from the pinned code by fixed patterns, with file and line | `domain/code.py`, `stage11_analysis.py` | `test_analysis_units` |
| FR-ANA-02 | build and validate an OpenAPI file, and report differences between the code and Swagger or Postman | `domain/openapi.py` | `test_swagger`, `test_analysis_units` |
| FR-ANA-03 | have the analysis approved (Gate C), or record that the project does not need this | `stage12_gate_c.py` | `test_steps11_19` |

### 3.4 Documents (steps 13 to 15)

| ID | The application must | Implemented in | Tested in |
|---|---|---|---|
| FR-DOC-01 | write overview, key links, SRS, API documentation, context diagrams, HLD, LLD, SDD and user manual, in the order of their dependencies | `domain/docspecs.py`, `stage13_generate.py` | `test_steps11_19` |
| FR-DOC-02 | give each written statement at least one real source, and mark what no source says | `prompts/guard.py`, `prompts/runner.py` | `test_guard` |
| FR-DOC-03 | reject numbers and paths that the named source does not contain | `prompts/guard.py` | `test_analysis_units` |
| FR-DOC-04 | build tables of requirements, links and APIs from data, without a model | `domain/docbuild.py` | `test_steps11_19` |
| FR-DOC-05 | draw diagrams from named nodes and connections, and show them as pictures | `domain/drawing.py`, `pipeline/render.py` | `test_options` |
| FR-DOC-06 | write a document again only when its inputs changed or a person asks for it; ask first, name what changed, and call a model only then | `stage13_generate.py`, `rewrite.py` | `test_steps11_19`, `test_again` |
| FR-DOC-07 | check that IDs, APIs, services and diagrams agree between documents | `domain/validate_docs.py`, `stage14_validate.py` | `test_steps11_19` |
| FR-DOC-08 | let people approve, ask for changes with a comment, or reject (Gate D) | `api/workflow.py`, `stage15_gate_d.py` | `test_steps11_19` |
| FR-DOC-09 | let a person edit any document at any time, without a model, as a new version | `api/documents.py` | `test_editing` |
| FR-DOC-10 | continue version numbers of a document across runs | `domain/master.py` | `test_library` |
| FR-DOC-11 | let a project change the master prompt and the guidance for sections, with versions | `api/projects.py`, `api/writing.py` | `test_feature_prompts`, `test_projects` |
| FR-DOC-12 | write documents for a topic without a Jira issue in one go, and stop at Gate D | `pipeline/autopilot.py`, `api/library.py` | `test_without_jira` |
| FR-DOC-13 | download documents as HTML, Markdown or a zip file | `api/documents.py`, `api/library.py`, `frontend/` | `test_workflow_options` |
| FR-DOC-14 | let a person choose, without having to, which analysed repositories a document of a feature is written from | `domain/code_choice.py`, `rewrite.py` | `test_again` |

### 3.5 GAP analysis and Playwright (optional, beside the steps)

| ID | The application must | Implemented in | Tested in |
|---|---|---|---|
| FR-GAP-01 | compare each approved requirement with the code, after Gate B, only when a person starts it | `domain/gap.py`, `pipeline/gap_check.py` | `test_gap_check` |
| FR-GAP-02 | give one of the results implemented, partial, not found, cannot verify, or unchecked | `domain/gap.py` | `test_gap_check` |
| FR-GAP-03 | count "implemented" and "partial" only with a quote that is really in the code | `domain/gap.py` | `test_gap_check` |
| FR-GAP-04 | let a person choose repositories, branches, search words and how many requirements the model checks | `api/gap.py` | `test_gap_check` |
| FR-GAP-05 | stop and continue without losing results, and let a person change a result with a reason | `pipeline/gap_check.py`, `api/gap.py` | `test_gap_check` |
| FR-GAP-06 | put the results into a new draft of the SDD, and never change the approved one | `pipeline/gap_sdd.py` | `test_gap_check` |
| FR-GAP-07 | ask each time whether to include the running portal, and keep that result in a separate column | `api/gap.py`, `domain/ui_check.py` | `test_playwright` |
| FR-GAP-08 | prepare a ticket for a result, with title, acceptance criteria, and code and screen evidence, and create it only when a person sends it | `domain/tickets.py`, `api/gap_actions.py` | `test_gap_tickets` |
| FR-GAP-09 | let each project choose where tickets go: a Jira project and type, or another tool that the server knows | `api/gap_actions.py`, `tools/ticket_tool.py` | `test_gap_tickets` |
| FR-GAP-10 | find similar Jira tickets, open ones first of all, and link one without changing it | `domain/tickets.py` (`similar`) | `test_gap_tickets` |
| FR-GAP-11 | dismiss a result with a reason, and show tickets and reasons again in the next run | `domain/tickets.py` (`attach`) | `test_gap_tickets` |
| FR-UI-01 | open a portal as a visitor or signed in, read its screens and take pictures, only for features where a person switched it on | `pipeline/ui_run.py`, `domain/portals.py` | `test_playwright` |
| FR-UI-02 | press or fill in only what a person wrote down as a step | `domain/ui_check.py`, `pipeline/ui_run.py` | `test_playwright` |
| FR-UI-03 | let an administrator or lead sign in to the portal inside the app, or in a window on the server's own screen, and keep only the session | `pipeline/ui_sign_in.py`, `api/ui_sign_in.py` | `test_playwright` |
| FR-UI-04 | add the document "User Manual/Gap Analysis with Playwright" without running a step or changing another document | `pipeline/ui_manual.py` | `test_playwright` |
| FR-UI-05 | report pages that do not open, failed requests, and API calls that are not in the code | `domain/ui_check.py` | `test_playwright` |

### 3.6 Publishing and upkeep (steps 16 to 19, and the sites)

| ID | The application must | Implemented in | Tested in |
|---|---|---|---|
| FR-PUB-01 | show the docs site of a project with search, for people of the project | `api/site.py`, `frontend/src/DocsSite.tsx` | `test_projects`, `test_menu` |
| FR-PUB-01b | open the docs site in a window of its own, so that the page somebody works on stays open | `frontend/src/components/DocsLink.tsx` | by hand |
| FR-PUB-02 | show the version a person chose; a newer version changes nothing by itself, unless the project follows the newest | `domain/site_versions.py` | `test_people` |
| FR-PUB-03 | never show a draft to readers or to the public | `domain/site_versions.py`, `auth.py` | `test_people` |
| FR-PUB-04 | write a public site as plain files, only with released document types and approved versions, and only when a person asks | `domain/public_site.py` | `test_people` |
| FR-PUB-05 | take out of the public site what is for the team: sources, Jira facts and columns, GAP results, open questions, internal links | `domain/public_site.py` (`clean`) | `test_people` |
| FR-PUB-05b | name the organisation and the project in a public address when there are several organisations, and lead earlier addresses to the present one | `domain/public_site.py` (`paths`, `arrange`) | `test_organisation_site`, `test_people` |
| FR-PUB-06 | write one chosen version to Confluence, marked as a draft when it is not approved, only after the project allowed it, and never overwrite somebody's change there without asking | `domain/confluence_pages.py` | `test_confluence` |
| FR-PUB-07 | publish to a docs repository with a pull request after Gate E, or finish without it | `stage16_preview.py`, `stage17_publish.py` | `test_steps11_19`, `test_options` |
| FR-PUB-08 | publish nothing when somebody changed one of the files in the docs repository after the preview, and show a merge conflict of the pull request | `domain/publication.py`, `stage17_publish.py`, `stage18_complete.py` | `test_steps11_19`, `test_real_systems` |
| FR-MNT-01 | find changes in Jira, Confluence and code since approval, and name the documents they affect | `domain/monitor.py`, `stage19_monitor.py`, `scheduler.py` | `test_steps11_19` |
| FR-MNT-02 | open a finished step for changes, mark later steps as outdated, and put it back when nothing was changed | `pipeline/engine.py` | `test_again` |
| FR-MNT-03 | write down who did and approved what, and when | `pipeline/engine.py` (`audit`), `models.py` (`Approval`) | `test_steps3_10` |
| FR-MNT-04 | show administrators how many tokens each feature, document and section used, and what that would cost | `domain/metrics.py`, `llm/usage.py` | `test_usage` |

## 4. Non-functional requirements

| ID | Area | Requirement | How it is met |
|---|---|---|---|
| NFR-SEC-01 | Access | On a server, every API request needs a sign-in, except health and the sign-in itself | `AUTH_MODE=password`; `guard` runs before every route |
| NFR-SEC-02 | Access | Rights are checked on the server, not only in the screens | `roles.py` (`require`) in the endpoints |
| NFR-SEC-03 | Passwords | Only a salted hash is stored; five wrong tries for a name in ten minutes block it | scrypt; `auth.py` |
| NFR-SEC-04 | Sessions | A session ends after 12 hours; only a hash of its token is stored | `SESSION_HOURS`; HttpOnly and SameSite=Lax cookie, `Secure` behind https |
| NFR-SEC-05 | Secrets | Tokens come from the environment, or are encrypted in the database with a key outside it, and are never shown in the app | `config.py`; `secret_box.py`; `security.py` redacts tool results |
| NFR-SEC-06 | Network | Links that people type must not open hosts inside the network, unless an administrator names them | `SWAGGER_PRIVATE_HOSTS`, `PLAYWRIGHT_PRIVATE_HOSTS` |
| NFR-PRI-01 | Data | A project can keep all text on its own server | `allow_online` off; restricted data never goes to an online model |
| NFR-PRI-04 | Data | For a feature that uses uploaded files only, nothing is looked up in Jira and Confluence in steps 3 and 6 | `domain/files_only.py`; `test_files_only` |
| NFR-PRI-02 | Data | A person's typed portal password is not stored or logged | `pipeline/ui_sign_in.py` |
| NFR-PRI-03 | Data | Records sent to Langfuse hold names and numbers, not the text of prompts or sources | `langfuse.py` |
| NFR-REL-01 | Recovery | A restart loses no finished work; the interrupted step can be run again | Every change is committed; `recover_interrupted` at the start |
| NFR-REL-02 | Isolation | A problem with one feature does not stop the others, where the work is separate | `map_isolated` in `workers.py` |
| NFR-REL-03 | Models | When a model does not answer, the next allowed one takes over | Routes in `llm_config.yaml` |
| NFR-REL-04 | Other systems | A limit of Jira, Confluence or GitHub is waited for; a write without an answer is never repeated | `tools/http.py`; `test_real_systems` |
| NFR-PER-01 | Speed | Steps run in the background; the screen shows progress within about a second | `jobs.py`; server-sent events, checked every 0.5 s |
| NFR-PER-02 | Speed | A validated answer is used again for the same input | Cache, 30 days |
| NFR-AUD-01 | Evidence | Each request to a model is recorded with model, tokens, result of the check and purpose | Table `llm_calls` |
| NFR-MNT-01 | Upgrade | The database is brought up to date at the start, with its data | Alembic, 27 migrations |
| NFR-POR-01 | Operation | It runs on one server, with or without Docker | `deploy/` |

No target numbers for response time, number of users or availability were found. Measured so far, on a laptop without a graphics card and with a small local model: about four hours for the eight documents of one large feature.

## 5. Constraints

| ID | Constraint | Reason |
|---|---|---|
| CON-01 | One server process | Jobs, browser sign-ins and the count of wrong passwords are kept in the memory of the process |
| CON-02 | The 19 steps run one after the other; work is parallel only inside a step | Each step needs the approved result of the one before |
| CON-03 | Local models need Ollama; speed depends on the graphics card | Models run on the server of the organisation |
| CON-04 | Diagrams need the Mermaid CLI and Chrome or Chromium; Playwright needs Node.js 20 or newer and a browser | They draw and read pages in a browser |
| CON-05 | Code analysis knows Express, NestJS, Spring, FastAPI, Flask, Django, SQLAlchemy, Pydantic, Mongoose, JPA and SQL, and some Play and Angular patterns | Fixed patterns; what is not recognised is not listed |
| CON-06 | Scanned PDF files and images are read only when OCR is installed; printed text only, and a person has to compare it with the page | OCR can be wrong without noticing |

## 6. Known limits and open points

| Point | State |
|---|---|
| Confirmation of these requirements by a product owner | Open |
| Targets for users, response time, availability, backup and retention | Not defined. They belong to the [approval of the pilot](enterprise-readiness.md#checklist-for-the-approval) |
| SSO of the organisation | Rules and table are built, the sign-in itself is not: [enterprise readiness](enterprise-readiness.md) |
| Screens of the iGOT portal behind its sign-in, with Playwright | Built and tested on a sample portal, not yet on the real one |
| Writing to Confluence, pull requests in GitHub, Rovo and other online models | Built and tested with stand-ins, not yet used with a real account |
| Quality of the GAP analysis with a small local model | Not reliable enough to act on without checking the code |
