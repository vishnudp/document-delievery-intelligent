# Changes: quarters, checklist import, repositories, document types, downloads, speed

| Area | What changed |
|---|---|
| Step 1 | Add any quarter (Q1 to Q99) when creating a workspace, or later under "Change or add quarters". |
| Step 2 | All features of the selected quarters are listed as a checklist. Bulk import (paste or file) is on the same screen; both can be combined. |
| Step 2, Jira list | Epics per quarter with their stories and tasks (no subtasks) and status; filter by status; ad-hoc requests in their own tab. `JIRA_FEATURE_JQL`, `JIRA_RELEASE_JQL` and `JIRA_CHILD_JQL` decide what is listed. |
| Step 5 | "Add a document type": title, audience and sections. It is generated, checked, reviewed and published like the built-in ones, and stays available in the workspace. |
| Step 6 | Several repositories per kind: frontend, backend, mobile, data, gateway, shared, infrastructure, other. Paste one link per line. |
| Step 6, documents | Links are read from the Jira document fields (BRD, FRS, SRS), descriptions, long text fields and comments of the feature, its child tickets and parent Epic. Add several links or files per feature, and correct a document's type. Sites that cannot be read (Figma, Google Docs, SharePoint) are listed; upload the file instead. |
| Steps 5 and 6, lists | "Expand all" and "Collapse all" for the features. |
| Step 5, one feature | "Add a document type for this feature": selected for that feature only; other features can add it by choice. |
| Step 6, branches | Set the branch of each repository for every feature, or any branch for a single feature. Without `GITHUB_TOKEN` the branches are example data, and the screen says so. |
| Features and documents | A page in the header, open at any time. Each project has its own feature list: product features and "Others" (platform topics). Every version of every document can be filtered, previewed, downloaded (HTML, Markdown, zip) and deleted after a confirmation. "Create new documents" starts a run at step 5. It replaces the "Documents" window. |
| Edit a document | The latest version of every document can be edited part by part (text, lists, table rows, sections), before and after approval, without a model. Each save is a new version, as a draft or approved at once. Step 13 keeps a document that a person edited, unless it is regenerated. |
| Help | "How to use", with a step by step part in marked pictures of a demo project (`frontend/src/guide/img`), "What it can do" (also without an account, `#about`) and, for administrators, "Deployment": installation, move of data, backup, update and checks before going live. |
| Versions | Numbers count per feature and document across the runs of a project. A deleted number is not used again. |
| Step 5, features | Add features from the list to the run or take them out; documents that already exist are listed under each feature. |
| Runs | When a workspace has several runs, choose the run in the header. |
| Diagrams | Drawn as images everywhere, including documents that step 14 has not rendered yet. `npm install` now installs the Mermaid CLI that step 14 uses; it needs Chrome or Chromium. Without code repositories, Context diagrams shows which sources each requirement comes from. |
| Caching | Model answers and tool results are kept in `backend/cache.db` and survive a restart. Unsaved input in steps 1 and 2, and the step you were on, survive a page reload. "Regenerate" asks the person first, and a model only when something has changed. |
| Scanned PDFs | Step 8 reads scanned pages and images on the own server (English, Hindi; Tamil and Telugu can be added), and shows the page beside the text. Needs `requirements-ocr.txt` and `python -m app.ocr_setup`. |
| Real systems | Limits of Jira, Confluence and GitHub are waited for. Step 17 stops when somebody changed the same files after the preview; step 18 shows a merge conflict. `python -m app.check_access` checks the real accounts by reading only. |
| Tickets from the GAP analysis | Each result: create a ticket (prepared, then sent by a person), link a similar open Jira ticket, or dismiss it with a reason. Kept for the next run. Jira, or another tool through `TICKET_TOOL_*`. Migration 0022. |
| SSO | Base only, migration 0021: no sign-in with it yet. See `docs/documentation-pipeline/enterprise-readiness.md`. |
| Speed | All sections of a document share the start of their prompt, so a local model reads the sources once. Sections that need code are not sent to the model when there is no code. Online models write sections in parallel. Steps 9 and 13 have a model choice. |

## Upgrade

```bash
cd backend && pip install -r requirements.txt    # adds openapi-spec-validator and Pillow
cd ../frontend && npm install                    # adds mermaid and the Mermaid CLI
```

The database is migrated on start (0005, one new table; 0006, two new columns; 0007, the feature list, filled from existing runs).

New settings, all optional: `CACHE_PATH`, `LLM_CACHE_TTL_SECONDS`, `LOCAL_LLM_PARALLEL`, `ONLINE_LLM_PARALLEL`.
Values for OpenAI, Anthropic and Ollama in `backend/.env` are now read; before, only real environment variables were.

## Documents without Jira

**Features and documents > Create without Jira** (also linked from step 2, and used by "Create new documents" on a topic under Others).

One form: topic, repositories with a branch each, optional notes and Confluence or Jira links, and the documents to create. System diagram is ticked to start with. The app then runs to finished drafts and shows them on the same page with downloads. Creating the same topic again starts from the last choices and gives the next version.

* **System diagram.** One picture across all chosen repositories, grouped by frontend, backend, data and so on, with the branch in each box. It shows API calls between repositories, data models, and databases, queues and sign-in named in build and configuration files. Solid lines come from code. Dotted lines are described in the notes, or lead to APIs outside the chosen repositories. The document lists the reason for every line.
* **Configuration files** are only searched for technology names. Their text is never stored or sent to a model, because they can hold passwords.
* **Reads more code:** Play `conf/routes` tables, Angular `http.get<T>(CONSTANT)` calls, and paths starting with `/apis/`. The last two also apply to product features.
* **Approvals.** Gates A to D are passed by `system` and recorded as not reviewed. The run stops at Gate E, so nothing is published without a person's approval.
* **Without `GITHUB_TOKEN`** code is made up. The form asks before using it, and the documents say so. Notes and links alone work without the token.
* Topics in the normal pipeline also read whole repositories now, and no longer stop at Gate B when they have no requirements.

New setting: `SYSTEM_MAX_FILES` (default 120), files read per repository for a topic. Migration `0008_quick_runs` runs when the backend starts.

API: `POST /api/library/quick`, `GET /api/library/quick?workspace_id=`, `GET /api/library/quick/{run}`, `POST /api/library/quick/{run}/resume`.

## Projects, project settings, master prompt and docs site

A workspace is now called a **project** on screen. The API and the database still say `workspace`.

| Where | What |
|---|---|
| Projects | The page a new visit opens on. Add, open, archive, restore and delete projects, with the number of features and documents in each. |
| Features and documents | Filter by project, quarter, kind and name. "Features from Jira" lists the features of one quarter; add them to the list, or create their documents straight away (the run opens at step 5). |
| Docs site | All documents of a project as a documentation site: home page, features, one tab per document, outline, search (Ctrl K) and downloads. New versions appear within a few seconds. Choose "Approved versions only" to leave out drafts. Every page has its own address. |
| Settings | Per project: name, platform, quarters, Jira project keys and queries (with a test button), sources, repositories, branch, automatic checks, docs repository, Gate C, limits and models. |
| Settings, Master prompt | The writing instructions for every document, plus optional extra ones for a single document. Each save is a version; older versions can be loaded again. |

**Deleting a project** removes its features, runs, documents, settings, prompt and files for good. It needs the administrator role and the typed project name, and waits until no step is running. The audit log and published pages stay.

**Steps.** Every step can be opened at any time. Running them still follows the order, because each one uses the result of the one before.

**Settings.** Values in `backend/.env` are the defaults, and a project stores only what differs. Tokens and the Jira and Confluence addresses stay in `backend/.env` and are never stored in the database. With Jira project keys set, the `project = …` part of the default queries is replaced by these keys; a query written for the project keeps its own.

**Start page.** Quarters start at Q1. The model policy is folded away with its default values (internal data, local models only, model per task chosen automatically). It can be changed while creating the project, and afterwards in Settings, Models.

**Master prompt.** It is used for text the model writes. Tables, API lists and the GAP analysis are built from data. The rules about sources and citations cannot be edited, and every answer is still checked against them. The default text is what was used before, so nothing changes until you edit it. After a change, running step 13 again rewrites the documents that use the prompt.

**Feature lists are split by project.** Migration `0009_projects` gives each feature to the project that used it. One used in several projects is copied to each, with its version numbers. This cannot be undone by a downgrade, so keep a copy of `docgen.db`.

**Fixed:** step 11 failed when none of the chosen documents needed code.

## Step 3: several Jira issues for one feature

- "Possible matches" is a list to tick. It shows every Epic with the words in its title and the tickets under it, then the other stories, tasks, improvements and hotfixes with these words. The words can be changed, and ticks stay when they are.
- Several ticked issues become one feature under the name you give. An Epic includes all of its tickets. Source discovery reads every chosen issue.
- The choice can be changed with "Change Jira issues". It is kept in the feature list, so looking up again and later runs use the same issues.
- Migration `0010_several_jira_issues` adds one column to two tables. API: `GET /api/runs/{id}/features/{id}/issues?q=` and the `issues` action of `/resolve`.

**Fixed:** files attached to Confluence pages could not be downloaded in step 8.

## Step 8: folded features

Each feature is one line with its counts (read, to check, reference only, failed). Open it to see the sources, or use "Expand all".

## Step 9: requirements in seconds

Before, the model read every source. On a computer without a graphics card that takes hours for a feature with hundreds of sources. There are two ways now, chosen next to the start button or for the whole project in Settings, Documents:

| | Quick (default) | Thorough |
|---|---|---|
| How | Rules pick the sentences that state a requirement: must, shall, should, "As a … I want", acceptance criteria | The model reads every source, as before |
| Time | Seconds for each feature | Minutes for each batch of text with a local model |
| Wording | Always the exact sentence of the source | Written by the model, with a quote as proof |
| Same requirement twice | Merged when the sentences are nearly identical | Also merged when they are worded differently |
| Conflicts | Same sentence with another value, or the opposite | Also less obvious ones |

Quick mode does not use defect reports, sign-off, deployment and telemetry pages, code, test and API files, or a second copy of a text. The screen says how many were left out and why. A feature lists at most 1000 requirements, the strongest first; the rest is counted on screen.

New settings: `REQUIREMENT_MODE` (`quick` or `thorough`) and `REQUIREMENT_LIMIT`.

**Fixed:** stopping or reloading the backend waited for a running step, which could take hours. It is now cancelled after 3 seconds and marked as interrupted, so it can be run again.

## Steps 9 to 20: every feature at once, one row for each

- Step 9 (quick) spreads the features over the processor's cores. Steps 9 (thorough) and 13 start every feature at once and take turns at the model, so all features move forward and everything that needs no model is finished early. Step 11 already worked this way; step 14 draws several diagrams at once; step 18 compares the files with the docs repository in parallel.
- The number of features the model works on at the same time is `LOCAL_LLM_PARALLEL` (2) for a local model and `ONLINE_LLM_PARALLEL` (6) for an online one. See "Features at the same time" below.
- With a local model a turn is one whole document. Changing the feature after every section would make the model read the evidence again each time.
- The progress panel has one row per feature with its state, a bar and what is being done. Open a row to see its documents, repositories, diagrams or files. The gates show what each feature has to review. Publishing (step 19) is one commit and one pull request for all features, so its steps are not split by feature.
- `REQUIREMENT_FEATURE_CONCURRENCY` and `GENERATION_FEATURE_CONCURRENCY` are no longer used and can be removed from `.env`.

## Docs site for each project

"Docs site" is always in the menu. Without a chosen project it lists the sites of all projects (`#docs`). Inside a site, the project can be changed at the top.

## GAP analysis: optional, at the end, one feature at a time

GAP analysis is no longer one of the documents, so it cannot be chosen in step 5 and no step waits for it. Step 15 (Gate D) is passed over by itself and shows "Not needed". It can be started for each feature at any time after step 10, from the list of steps under step 21. Step 20 also offers it.

1. **Words first, without the model.** The words of each requirement are looked up in the feature's code. This is immediate. A requirement without matching code is listed as "compared by words only", because the code may use other names.
2. **Then the app asks, for each feature.** It shows how many requirements the model can compare, how many requests that takes and, once measured, how long. You check the 50 most important, or all, or single requirements. Functional requirements come first, then the ones with the strongest match.
3. **While it runs** you see the progress, the time left and a Stop button. Results are saved after every request. Two features can run at the same time.

| | Before | Now |
|---|---|---|
| When | Step 13, for every feature | After step 20, only where you start it |
| Code the model reads | Up to the whole evidence limit for 6 requirements | The 5 best parts of each requirement, ten lines each, for up to 4 requirements |
| Answer | Up to 3000 tokens | Up to 900 tokens |
| One wrong answer | The whole request was repeated | Only that requirement becomes "cannot verify" |
| Second check | All again | Only requirements that are new, or whose text or code changed |

"Implemented" and "partly implemented" count only when the quoted line is in the code. The model can still misread that line, and it sees the best matching parts, not all the code. Use the results as a list to check, not as proof. Every result can be changed with a reason, and the report can be downloaded as Markdown. It is not published to the docs site.

- The SDD gets its "Implementation" column when a GAP analysis is generated (see below).
- Runs that already have a GAP document keep it, with its review in step 15. It is not written again.
- Migration `0011_gap_checks` adds one table and takes GAP out of the chosen documents of runs that have not generated it.
- API: `/api/runs/{id}/gap`. Code: `app/domain/gap.py`, `app/pipeline/gap_check.py`, `app/api/gap.py`, `frontend/src/GapAnalysis.tsx`.

## GAP analysis: choose the repository and branch, and see the result in the SDD

- For each feature you choose one or more repositories and a branch for each, under "GAP analysis". The newest commit of the branch is read. The screen starts with the choice of the last check or of step 6; otherwise it suggests the branch that fits the feature. A repository can be added there.
- If the feature's name is not in the code, enter other words to look for.
- You choose how much the model checks: the 50 most important requirements, all, or none (words only, seconds).
- The result becomes the "Implementation" column of the feature's SDD, with the code evidence and a note that names the repository, branch and commit. It is a new draft version. The approved version stays in the docs site until the draft is approved in step 17; steps 18 to 20 publish it. Changing a single result updates the draft. Text that a person edited is kept.
- The code read here is stored apart from the approved sources (`gap_code`, cited as `G1#1`), so it is not used for other documents.
- Migration `0012_gap_code`. Code: `app/pipeline/gap_check.py`, `app/pipeline/gap_sdd.py`.

## Features at the same time

Steps 9 (thorough), 11, 13 and the GAP analysis work on two features at once. Online models do this without any setup. Ollama must allow it (`OLLAMA_NUM_PARALLEL`, see README). The app tries it out with two very short requests. If Ollama answers one request at a time, the features take turns and the step says so.

On a computer without a graphics card each feature then takes about twice as long, so both finish at about the same time, not much sooner. The read timeout of Ollama is now one hour for that reason.

## Repositories in step 6, and "0 files, 0 endpoints" in step 11

- **Fixed:** a repository added after discovery stayed in the project's list but belonged to no feature, so step 11 read nothing and said nothing. It is now linked to every feature as soon as it is added.
- A repository link is no longer accepted as the reason why there is no code.
- Steps 11 and 12 say when no repository is linked, when no related code was found (with the branch and the words), and when there are no endpoints because only frontend repositories are linked.
- **Fixed:** release branches such as `cbrelease-4.8.42` were not recognised, so an old `main` was used. The newest release is found by version number. A feature branch more than 90 days older than the newest release is taken as probably merged, and you are asked to confirm.

## Step 17: approve all documents at once

- The button under Decision approves the remaining documents together with the gate. Each approval is recorded with the person's name.
- Each row of the table has its own Approve button.
- The Decision box names documents with errors or requested changes. Those with errors can be approved with a second button, and that is recorded.

## Single documents, prompts, Rovo, and steps that no longer block

- **Single documents.** A feature page lists every document type with its version. Tick the ones to write; all others stay as they are. A deleted document is shown as "not created".
- **Prompts.** The text for every section of every document is shown and can be changed: for the project under Settings, Master prompt, and for one feature with "Prompt" next to the document.
- **Fuller documents.** Sections ask for explanations instead of lists. Overview, SRS, Context diagrams, HLD, LLD, SDD and User manual get diagrams (architecture, use cases, process, sequence, modules, states). The model names the boxes and arrows with their sources; the app draws them. Sources are in a list that opens on click. Documents written before keep their text until they are written again.
- **Unsupported sentences** are left out of a section instead of rejecting the whole section.
- **Rovo.** See README, "Writing with Rovo".
- **No docs repository needed.** Step 18 builds the files for download. "Finish without publishing" in steps 18 and 19 goes to step 20.
- **Continue anyway.** Steps 3 to 6, 10, 16, 17 and 18 can be finished with open points. What was decided is recorded.
- **GAP analysis** is available after step 10.
- **Branches.** Lists show the date of each branch's latest commit, newest first. Every branch can be picked or typed, and the newest one is named when another is used.
- **Step 16** gives a warning, not an error, when a document refers to a part of another document that was written again or deleted.
- Migration `0013_prompts`.
- **Rovo token and choice of writer.** `ROVO_EMAIL` and `ROVO_API_TOKEN` in `backend/.env` sign the tool in. Project settings, Models: "Who writes the documents" is Rovo or an own model.

## Guide, menu of the docs site, models for each task, default master prompt

- **How to use.** A guide in the app's menu. Its text is `frontend/src/guide/how-to-use.md`.
- **Docs site menu.** "Arrange the menu" sets the order by dragging or with arrows, and puts features under a parent, up to three levels. The parent can also be set on the feature page. The navigation snippet of step 18 follows it. Migration `0014_menu`, code `app/domain/menu.py`.
- **Model for each task** (Settings, Models): requirements, diagrams, documents and the GAP analysis. The GAP analysis has its own route, `gap_analysis`. Models that are not installed cannot be chosen.
- **Default master prompt.** It names Epics, Stories and requirement artifacts as the basis and asks for evolution and consumption. `<FeatureName>`, `<DocumentName>`, `<JiraKeys>` and `<Audience>` are filled in. Projects with their own prompt keep it.
- **Overview summary** is headed "Evolution and Consumption Overview Summary" and has two new sections: how the feature evolved, and how it is consumed.

## A model for every task, regenerate, changes in finished steps, roles, and two sites

- **Models.** Settings, Models has a row for every task and every document type, including added ones. Rovo is the first choice of every task. New projects allow it; projects from before keep their setting. Choices are stored in `llm_policy.route_overrides` with the keys `*` (every task), `long_document` (all documents) and `document:<type>`.
- **Regenerate.** In the list of all documents, and in steps 13 and 17, for one or several documents, with a model and a note on what should change. The new version is a draft; an approved version stays approved until the new one is.
- **Progress in the lists.** A document that is being written shows its section, time and a bar under its row (`components/writing.ts`). Rovo can be chosen before it is set up; the picker shows the missing steps.
- **Step 5 stays open.** Documents can be ticked and unticked after it is finished. Only steps 13 and later become out of date. A document taken out leaves the run and stays in the library.
- **Change this step** is at the top of every finished step, also of approvals, and says which steps run again. **Put it back** undoes it while nothing was changed.
- **Sign-in and roles.** `AUTH_MODE=password` switches on accounts. Every request is checked against the roles in the project. Migration `0015_accounts`. Code: `app/auth.py`, `app/roles.py`.
- **Public site.** Approved documents of chosen types as plain files. Code: `app/domain/public_site.py`, `frontend/src/docs-main.tsx`. Build its reading part once with `npm run build:docs`.
- **Versions in the docs site.** A rule for the project and for a feature, and a fixed version (or none) for a document. `app/domain/site_versions.py`, `/api/projects/{id}/site/versions`, migration `0016_site_versions`.
- **Pages without an account.** The login page links to the public docs site and to How to use; the public site has How to use too.
- **Usage and cost.** Tokens for every project, feature, document, version and section, the largest users with reasons, the cost with other models, and Langfuse. See README, "Usage, cost and Langfuse". Migration `0019_token_usage`.
- **Deployment files** in `deploy/`. See README, "Deploy".

New settings, all optional: `AUTH_MODE`, `SESSION_HOURS`, `COOKIE_SECURE`, `FRONTEND_DIR`, `PUBLIC_SITE_DIR`, `PUBLIC_FRONTEND_DIR`.

## Faster writing from better evidence

**Why it was slow:** with a local model on a processor, every written word costs more the longer the request is. All sections of a document shared one long set of evidence.

**Now:** a local model writes neighbouring sections in groups of six, each group from a short set of evidence chosen for it. Online, each section has evidence of its own.

**More relevant:** rare words count more than common ones, and long texts no longer win by length. Documents that never name the feature only fill space that is left. Repeated and empty texts are not sent. For the overview of one real feature, the share of text from such documents fell from 52% to 0%, and 49 different sources are used instead of 29.

**Online models:** requests follow what current Claude and reasoning models accept, and a refused request says why.

The prompts, the master prompt, the sections and the checks are unchanged. Existing documents are kept.

## Swagger as a source, and every quarter in the list

- **Swagger and Postman.** Step 6 takes a Swagger page, an OpenAPI file (JSON or YAML, 2.0 and 3.x) or a Postman collection, for one feature or for all. Links in the project settings (Sources and code) are read again in every run. Code: `app/domain/swagger.py`. Both kinds share the table `postman_collections`; there is no migration.
- **In the API documentation** code still decides which endpoints exist. Swagger adds descriptions, parameters, schemas and responses. Without an endpoint in code the document is written from Swagger and says so.
- **Safety.** The server opens links that people type, so addresses in private networks are refused unless `SWAGGER_PRIVATE_HOSTS` names them. Credentials in examples are removed before storing.
- **Quarters.** The list on Features and documents shows every quarter of the project with its number of features, not only the quarters of features that were added.

## Playwright MCP: the running portal, when you want it

- **User Manual/Gap Analysis with Playwright** (document `IP`) is added by a person on the new page **User Manual and Gap Analysis with Playwright**, beside the steps. It takes the text of the User manual and adds the screens and the last GAP analysis with Playwright. No step runs again, no model is asked, and no step writes or counts this document.
- **GAP analysis with or without Playwright**, chosen at every start. With it, a column says on which screen the words of a requirement are. Without it, the report says that the portal was not opened.
- **Three levels:** feature, purpose, portal and role. Off at first. A failure of the portal never stops an analysis or a step.
- **Safety.** Only links about the feature on the same site are followed, nothing is pressed unless a person wrote it as a step, private networks need `PLAYWRIGHT_PRIVATE_HOSTS`, and passwords are never stored or logged.
- **Sign in from the app.** Each role is opened as a visitor or signed in. **Sign in** shows the portal's own sign-in page as a live picture: the app fills in the name and password, the person ticks "I'm not a robot" or types a one-time code. A window on the computer where the app runs is the second way. The command `npm run sign-in` is gone.
- **Visitors may be sent to a sister address**, such as `dev.example.org` for `portal.dev.example.org`. Before, this counted as a request to sign in.
- The Save buttons can always be pressed and say when everything is saved. Where Playwright cannot start, the page offers the button that solves it.
- Migration `0020`: two empty columns and the table `ui_explorations`.

## Regenerate asks first, and the code a document is written from

- **A question before writing,** everywhere a document can be written again: in the list of all documents, on the page of a feature, and in steps 5, 13, 14 and 15. It names what has changed since the last version and the model that will be called. Nothing starts before the person agrees.
- **No change, no model.** The written sections of the last version are used again as the next version. This also works when the cache is empty.
- **Code to use (optional).** A document of a product feature can be written from some of its repositories only, chosen by part such as Frontend. The choice is kept with the document. Nothing is read again. Platform topics keep their own choice.
- **Step 6** lists the repositories of a feature by part, and ticks or unticks a whole part.
- There is no migration.

## A platform for several organisations

- **Organisation** is new above the project. It has its own projects, people, connections, cache, models, limits and usage. Everything from before is in the first one, "My organisation", which can be renamed and goes on using `backend/.env`. Code: `app/tenancy.py`.
- **Connections in the app.** Each organisation connects Jira, Confluence, GitHub, Postman and another ticketing tool itself. Tokens are encrypted (`app/secret_box.py`, new requirement `cryptography`); the key is in `backend/secrets.key`, which needs a backup of its own.
- **Two kinds of administrator.** One of the platform adds, limits and pauses organisations and opens no project. One of an organisation has every right in its projects. The administrators from before are both.
- **Another organisation's project is "not found"** at every address. The test for it tries every endpoint.
- **Fixed:** a person with a role in one project could open a run of another project by adding the ID of their own project to the address. Both are checked now.
- **Limits** for projects, people, tokens in a month and steps at the same time. Organisations take turns.
- **PostgreSQL** can be used instead of SQLite; `python -m app.copy_database` moves the data.
- Migration `0023`: tables `tenants` and `tenant_members`, and the organisation on projects, requests to models, audit events and sign-ins. `accounts.is_admin` is now `is_platform_admin`.

## Roles and permissions that can be changed

- **Organisation, Roles and permissions** is new: what each role may do, as ticks, and roles of your own. A project can differ, under Settings, People and roles.
- **Organisation, People** shows the roles of everybody, and gives them in every project or in single ones.
- **The server checks permissions, not roles.** At first every standard role may do exactly what it could before. Code: `app/roles.py`, `app/api/roles.py`.
- **More is checked:** adding features from a list (step 2) now asks for a permission of its own.
- Migration `0024`: `roles` on organisations, projects and members of an organisation. Nothing changes for anybody until somebody changes a role.

## More models, added in the app

- **Platform, Models** is new, and **Add another model** while an organisation is added or changed: a model in Ollama (also by downloading it), on another server of one's own, or at an online service. It can be for one organisation only.
- **Organisation, Limits and models:** an organisation adds an online service with its own key.
- A server of one's own and a service are asked one short question before they are saved. Keys are encrypted. Whether text may leave the server is still decided in each project.
- Models that are listed but not installed in Ollama are marked, with a button that downloads them.
- Migration `0025`: table `added_models`. Code: `app/llm/added.py`, `app/api/added_models.py`.

## Files instead of Jira, for each feature

- **Steps 2, 3 and 6:** each feature reads Jira and Confluence, or uses uploaded files only. One press changes all features.
- **Files can be uploaded in step 3 already**, and removed again. Running step 3 again keeps them; before, files uploaded in step 6 were lost then.
- The next run of a feature starts with the same choice and files.
- Migration `0026`: `files_only` on entries, features and the feature list. Code: `app/domain/files_only.py`.

## Organisation, project, and a menu that follows

- **The top of the screen** says where you are: platform, organisation, project. The menu below belongs to that level. Help is at the top right.
- **Platform** has pages of its own for organisations, models and administrators. Organisations are added, edited and deleted there.
- **Organisation, General:** name, logo and address. The logo is shown in the app, on the docs sites, and on the public site after its next update. PNG, JPG and WebP; the picture is written again, so nothing hidden in the file is kept.
- **Organisation, Menu:** items of the menu are switched off for each project, or for all. This hides pages, it does not change what people may do.
- **Public addresses name the organisation and the project** as soon as there are two organisations. With one they stay as they are. Earlier addresses, also those of a project whose address was changed, lead to the present one.
- The address of a project must be free within its organisation only.
- Migration `0027`: `address`, `logo` and `logo_mark` on organisations, `menu_off` on projects. Nothing changes for what is there. Code: `app/domain/logo.py`, `app/domain/project_menu.py`, `app/domain/public_site.py`.

## Clearer top line, docs site in its own window, plan for the pilot

- **The top line names each level:** "Platform", "Organisation" and "Project" stand above the choices. The level you are on is highlighted. Without a project it says "Choose a project".
- **The docs site opens in a new window**, from the menu, the project list, the features and the list of docs sites. The page you work on stays open. Links with ↗ do this.
- **Enterprise readiness** has the plan from the pilot to enterprise use, with a checklist for the approvers: `docs/documentation-pipeline/enterprise-readiness.md`.
- Code: `frontend/src/components/DocsLink.tsx`, `frontend/src/components/TopBar.tsx`. No migration.
