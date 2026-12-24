# iGOT documentation pipeline

The app has three verticals on one foundation, and one shared assistant. [All three together, with one diagram](docs/README.md).

| | Requirement Intelligence | Delivery Intelligence | Documentation pipeline |
|---|---|---|---|
| What it does | Meetings, files, Confluence and Jira to an approved requirement baseline (contradictions decided, open questions clarified), then BRD, PRD and FRS and the Delivery backlog | Periods, work, effort, tests, builds, deployments and incidents in one model; estimation, QA, release and production insight; traceability from requirement to production; every change decided in a register | Approved sources to reviewed documents, 19 steps, gates A to E; docs site; continuous documentation |
| How to use | [Guide](frontend/src/guide/agile-cycle.md) (Help, "The complete cycle, step by step") | [Guide](frontend/src/guide/delivery/how-to-use.md) (Help, "Delivery Intelligence") | [Guide](frontend/src/guide/how-to-use.md) (Help, "Documentation pipeline") |
| How it is built | A pipeline run of kind *requirements*: [architecture](docs/documentation-pipeline/architecture.md), `backend/app/requirements` | [Architecture](docs/delivery-intelligence/README.md), with LLD, plan and progress | [Architecture](docs/documentation-pipeline/architecture.md), with requirements, context diagrams, HLD and LLD |

**A pilot project with the whole cycle:** `cd backend && .venv/bin/python -m scripts.seed_learning_portal` adds the project *Learning Portal* (requirements, delivery and documentation) and six accounts, one per role, through the app's own API. It asks no model and uses the built-in mock data of Jira, Confluence and GitHub. Back up the database first; the script stops when the project exists.

**What it can do:** [a short overview](frontend/src/guide/what-it-can-do.md). Delivery Intelligence is on by default for the installation (`DELIVERY_INTELLIGENCE=true`) and off for each project until it is switched on.

A React (Vite + TypeScript) UI and a Python (FastAPI) backend for the 19-step documentation workflow.
All 19 steps are implemented. GAP analysis and Playwright are optional parts beside them. Each feature reads Jira and Confluence, or only files that people upload. From a GAP result, a person can send a ticket to Jira or another tool (Settings, Tickets).

## Run it

```bash
# 1. Local model (once)
ollama serve
ollama pull qwen2.5:14b-instruct        # or edit app/llm/llm_config.yaml to use a model you already have

# 2. Backend
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env                     # add Jira/Confluence/GitHub/Postman credentials when ready
uvicorn app.main:app --reload --reload-include .env --timeout-graceful-shutdown 3 --port 8000   # the timeout lets a reload finish while a browser tab is open
pytest                                   # no network needed

# 3. Frontend
cd frontend
npm install                              # also installs the Mermaid CLI that step 14 uses for diagrams (needs Chrome or Chromium)
npm run dev                              # http://localhost:5173 (proxies /api to :8000)
```

## Features at the same time

The app works on two features at once (`LOCAL_LLM_PARALLEL=2`). Ollama answers one request at a time unless it is told otherwise. On Linux with systemd:

```bash
sudo mkdir -p /etc/systemd/system/ollama.service.d
printf '[Service]\nEnvironment="OLLAMA_NUM_PARALLEL=2"\n' | sudo tee /etc/systemd/system/ollama.service.d/parallel.conf
sudo systemctl daemon-reload && sudo systemctl restart ollama
```

Do this while no step is running. The model then needs more memory (about 3 GB more for qwen2.5:14b). Without a graphics card each feature takes about twice as long, so both finish together, not much sooner.

## Deploy: an app for your team, and a site for everybody

**Step by step for a production server:** [the deployment guide](frontend/src/guide/deployment.md), also in the app for administrators, under Help, Deployment. Below is the short version.

There are two separate sites. They can run on different servers.

| | App | Public docs site |
|---|---|---|
| For | People with an account | Everybody |
| Shows | Projects, pipeline, approvals, drafts, settings, depending on the role | Approved documents of the types you released |
| Is | The backend with the screens | A folder of plain files |
| Contains | Database, tokens | No database, no token, no drafts, no way to the app |

Without `AUTH_MODE=password` the app has no sign-in: anybody who can open it can do everything. Never put it on a server like that.

### With Docker

```bash
cd deploy
mkdir -p data public
export DOCGEN_UID=$(id -u) DOCGEN_GID=$(id -g)      # who owns the two folders
# To take your present data along, stop the backend, then: cp ../backend/docgen.db data/ && cp -r ../backend/storage data/
docker compose up -d --build                         # reads the tokens from ../backend/.env
docker compose exec app python -m app.create_admin NAME
```

The app is then at http://localhost:8080 and the public site at http://localhost:8081. Both answer on this computer only. Put https in front of them; [deploy/Caddyfile](deploy/Caddyfile) is an example with one address for each. Let the app be reached only from your office network or VPN if you can.

* The sign-in is sent over https only. To try it over http from another computer, start with `COOKIE_SECURE=false`.
* Ollama on the same server must listen for the container: start it with `OLLAMA_HOST=0.0.0.0`, and close port 11434 to the outside.
* Rovo needs its tool in the image: `WITH_ROVO=true docker compose up -d --build` downloads it from Atlassian.
* Back up `deploy/data`. It holds the database and the diagrams.

### Without Docker

```bash
cd frontend && npm install && npm run build && npm run build:docs
cd ../backend                                        # with the .venv from "Run it"
# add to backend/.env:  AUTH_MODE=password   COOKIE_SECURE=true   FRONTEND_DIR=../frontend/dist
python -m app.create_admin NAME
uvicorn app.main:app --host 127.0.0.1 --port 8000    # one process, because the steps run inside it
```

Put a web server with https in front of port 8000. Point a second address at the folder `backend/public_site/current`, for example with [deploy/nginx.conf](deploy/nginx.conf).

### People, roles and permissions

1. The first administrator comes from `create_admin`. This person is administrator of the platform and of the first organisation.
2. Under **Organisation**, **People**, create an account for each person. Press **Roles** beside the name to give the person roles, in every project or in single ones.
3. Under **Organisation**, **General**, set the name, the logo and the address of the organisation. Under **Menu**, switch off what a project does not need (`app/domain/project_menu.py`). This hides pages; it is no protection.
4. Under **Organisation**, **Roles and permissions**, change what a role may do or add your own. A project can differ, under its **Settings**, **People and roles**.

The standard roles:

| Role | May |
|---|---|
| Reader | Read approved documents in the docs site of the project |
| Technical reviewer, Product reviewer | Work in the pipeline, write documents, approve in their own steps |
| Documentation lead | The same, approve everything, change settings, release documents to the public site, publish |
| Administrator of the project | Everything in the project, with its people |
| Administrator of the organisation | Everything in every project of the organisation, its accounts, connections, usage, new projects |
| Administrator of the platform | Adds, edits, limits, pauses and deletes organisations. Opens no project of an organisation they do not belong to |

The backend checks each request against these tables (`app/roles.py`), so hiding a button is not the protection. Somebody who is not in a project does not learn that it exists.

### Several organisations

One installation serves several organisations, each with its own projects, people, connections, cache, models and limits (`app/tenancy.py`). Everything from before belongs to the first one, which alone uses the tokens of `backend/.env`. The others enter theirs under **Organisation**, **Connections**; they are kept encrypted, with the key in `backend/secrets.key`. Models can be added in the app too, under **Platform**, **Models** (Ollama, a server of your own, an online service), and an online service with its own key under **Organisation**, **Limits and models** (`app/llm/added.py`); those of `app/llm/llm_config.yaml` stay. **Back up that file apart from the database.** How to add organisations, and how to move to PostgreSQL, is in the app under **Help**, **Deployment**.

### The public site

Open **Settings**, **Docs site**, choose the document types and press the button. It also has the guide, "How to use". Run `npm run build:docs` in `frontend` again after an update of the app. Nothing is released by itself: after you choose another version of a document, press **Update the public site**. Lists of sources, Jira facts and columns, the gap analysis, related epics, observations, open questions and links to Jira, Confluence and GitHub are taken out. A Jira key inside a sentence stays. Read the pages once before you release technical documents.

**Versions in the docs site.** The docs site shows the version of each document that a documentation lead or administrator chose. Writing or approving a newer version changes nothing there (`app/domain/site_versions.py`). Migration 0018 writes down what each project showed before, so an update changes nothing by itself. A project or feature can follow the newest version instead.

**Confluence.** Off until it is allowed in **Settings**, **Confluence**, where the space and an optional parent page are chosen. A person then writes one chosen version of a document at a time (`app/domain/confluence_pages.py`). The account in `CONFLUENCE_EMAIL` needs permission to add pages and attachments in that space. A classic API token has the rights of its account; a token with scopes also needs the scopes to write pages and attachments. Diagrams are attached as PNG files, drawn with the Mermaid CLI of the frontend. Pages written by the app are never used as sources in step 6.

Each project has its own public address, for example `https://docs.example.com/igot/`, which you set on the same page. It shows only that project, and nothing there names another one. The page above, `https://docs.example.com/`, leads to the project when there is only one, and otherwise asks for the full link. As soon as there is a second organisation, the address names both: `https://docs.example.com/<organisation>/<project>/`. Addresses that were used before lead to the present one (`public_site/moved.json`). The logo of the organisation is shown at the top after the next update of the site. With Docker, set `PUBLIC_SITE_URL=https://docs.example.com` when you start it, so that the settings show the right links.

A project can also have its own domain: let the web server show the folder `current/<project>` there, or `current/<organisation>/<project>` when there are several organisations. Or use **Download the site (.zip)** for any static hosting such as GitHub Pages or S3.

## Playwright

Optional. Playwright MCP (`playwright/`, pinned) opens the running portal and reads its screens. Nothing else depends on it.

```bash
cd playwright && npm ci        # Node.js 20 or newer, and Chrome or Chromium
```

- **Three levels.** Feature (on or off), purpose (User Manual, GAP analysis, screen check, pictures, API calls), and portal and role. The first two are on the page **User Manual and Gap Analysis with Playwright** of a run, the portals in **Settings**, **Portals**. Everything is off at first.
- **User Manual/Gap Analysis with Playwright** is a document of its own with the manual, the screens and the last GAP analysis with Playwright, added with a button. No step runs, no model is asked.
- **GAP analysis** asks each time whether to use it. The results from the code do not change; the screens are a separate column.
- **What it may do.** It follows links about the feature on the same site. It presses or fills in only what a person wrote as a step. Hosts in private networks need `PLAYWRIGHT_PRIVATE_HOSTS`.
- **Sign-ins.** A lead presses **Sign in** beside a role and uses the portal's own sign-in page inside the app, or in a window on the computer where the app runs. The password goes to the portal and is not kept. The session is saved in `backend/playwright-sign-ins/`, readable only by the user of the server. The file works like a password and is ignored by Git.

Code: `app/tools/playwright_mcp.py` (client), `app/domain/ui_check.py` (rules), `app/pipeline/ui_run.py` (job), `app/pipeline/ui_manual.py` (document), `app/pipeline/ui_sign_in.py` (sign-ins), `app/api/ui.py`, `app/api/ui_sign_in.py`.

## Writing with Rovo

Rovo (Atlassian) is the default for every task that uses a model: the documents, requirements in thorough mode, connections for diagrams, and the GAP analysis. In the project settings, under Models, you choose another model for every task or for single document types. Until Rovo is set up, or when it does not answer, your own model does the work.

**Rovo Chat, without any installation.** Open a feature under "Features and documents" and choose "Rovo Chat" next to a document. Copy the request, which names the Jira keys, paste it into Rovo Chat in Jira or Confluence, and paste the answer back. It is saved as a draft version.

**Automatic.** Atlassian offers no web address that an app can send a request to. The only way is its command line tool, on the computer that runs the backend:

```bash
curl -LO "https://acli.atlassian.com/linux/latest/acli_linux_amd64/acli"
chmod +x acli && mkdir -p ~/.local/bin && mv acli ~/.local/bin/
```

Put the email of your Atlassian account and a [Rovo Dev API token](https://id.atlassian.com/manage-profile/security/api-tokens?autofillToken&expiryDays=max&appId=rovodev&selectedScopes=all) in `backend/.env`. The app signs the tool in with them:

```
ROVO_EMAIL=you@example.com
ROVO_API_TOKEN=...
```

Then open the project settings, Models, and tick "Allow Rovo and other online models". It is ticked in new projects. "Check connection" there asks Rovo one tiny question. A task for which you choose an own model sends nothing to Rovo.

* An administrator of your Atlassian organisation must have switched Rovo Dev on. If not, the app says "Rovo Dev is switched off for this Atlassian organisation", and your own model writes. The credits of the site in `JIRA_BASE_URL` are used; for another site, set `ROVO_SITE_URL` in `backend/.env`. Each request uses Rovo credits. The GAP analysis sends many requests; choose an own model for it to save credits.
* Jira and Confluence texts and parts of the code are sent to Atlassian.
* The token stays in `backend/.env`. The app never shows or stores it elsewhere; the tool keeps its own sign-in on this computer.
* If the tool has another name on your computer, set `ROVO_COMMAND` in `backend/.env`.
* This was tested with a stand-in for the tool, not with a real Rovo account.

## Writing faster

An overview has 30 sections that a model writes, a feature with all documents about 74.

* **An online model** writes 6 sections at once (`ONLINE_LLM_PARALLEL`), so an overview takes minutes. Set `OPENAI_API_KEY` and `OPENAI_MODEL`, or `ANTHROPIC_API_KEY` and `ANTHROPIC_MODEL`, in `backend/.env`, restart the backend and choose the model when you start step 13. Gemini works through `OPENAI_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai`. The approved sources are then sent to that service.
* **A local model without a graphics card** takes longer the longer the request is, for reading and for every word it writes. Sections are therefore written in groups of six from short evidence of their own (half of `DOCUMENT_SOURCE_CHARS`). Two settings of the computer help as well:
  * Flash attention slows writing down on some processors. In our test, writing went from 3.5 to 4.6 tokens a second without it:
    ```bash
    sudo mkdir -p /etc/systemd/system/ollama.service.d
    printf '[Service]\nEnvironment="OLLAMA_FLASH_ATTENTION=0"\n' | sudo tee /etc/systemd/system/ollama.service.d/flash.conf
    sudo systemctl daemon-reload && sudo systemctl restart ollama
    ```
  * A laptop may limit the processor to a low power for long work. `cat /sys/class/powercap/intel-rapl-mmio/intel-rapl-mmio:0/constraint_0_power_limit_uw` shows the limit in millionths of a watt. Choose the performance mode of the computer, in its BIOS too if it has one, and use the charger that came with it.

## Usage, cost and Langfuse

Every request to a model is recorded in `llm_calls` with its tokens, what it was for (feature, document, section) and the version it helped to write. The page "Usage and cost" (`#usage`) reads only these records. With `AUTH_MODE=password` it is for administrators of the organisation and shows that organisation only.

* **Counting** (`app/llm/usage.py`): the numbers that Ollama, OpenAI-compatible services and Anthropic return. Rovo returns none, so its requests are estimated at 4 characters a token and marked.
* **Requests from before migration `0019_token_usage`** have no count. `python -m app.usage_backfill` in `backend/` reads the exact numbers from Ollama's log (Linux, Ollama as a service). It can run more than once and guesses nothing.
* **Prices** are in `app/llm/prices.yaml`, with the date they were checked and their sources. Change them there.
* **Langfuse**: `deploy/langfuse/start.sh` runs it on this computer. It needs Docker with its compose part and about 6 GB of memory. The script says which three lines go into `backend/.env`; saving that file restarts the backend, so do it while no step is running. Records are sent by a background task (`app/langfuse.py`), also those from before. If Langfuse is down, steps go on and the records are sent later. The text of prompts, sources and documents is never sent. With an address on the internet, the names of projects, features and sections leave this computer.

## What step 1 does

1. You create a project (a "workspace" in the API and the database): name, platform, releases (quarters; more can be added on screen), docs site URL, sources to connect, and model policy.
2. The backend creates a pipeline run with 19 persisted steps. Only step 1 is startable.
3. The readiness check runs automatically:
   * health-checks each enabled source (live adapter, or a mock clearly labelled as mock),
   * probes each allowed model with a fixed fixture: valid JSON, correct citation, and UNKNOWN for a question
     the source cannot answer. Models that guess fail the probe,
   * resolves which model each task route will use.
4. Pass: step 2 unlocks. Fail: the reason is shown and step 1 can be retried; nothing else is lost.

## Where the cross-cutting pieces live

| Concern | Location | Notes |
|---|---|---|
| Models added in the app | `app/llm/added.py`, `app/api/added_models.py` | For the platform or one organisation. Put behind the routes of the file; keys encrypted. |
| Uploaded files instead of Jira | `app/domain/files_only.py` | For each feature or all, in steps 2, 3 and 6. Kept on the feature for later runs. |
| Logo, menu of a project | `app/domain/logo.py`, `app/domain/project_menu.py` | An uploaded picture is read and written again as PNG. The menu decides what is shown, never what is allowed. |
| Roles and permissions | `app/roles.py`, `app/api/roles.py` | Endpoints ask for a permission, never for a role. |
| Model routing (local + online on demand) | `app/llm/llm_config.yaml`, `app/llm/router.py` | Routes are fallback chains. `model_override` picks a model per run. Online models require workspace consent and a non-restricted data classification. |
| Providers | `app/llm/providers/` | Ollama, any OpenAI-compatible endpoint, Anthropic. |
| JSON prompts | `app/prompts/templates/*.json` | Versioned. `_base_guardrails.json` is prepended to every prompt. |
| Hallucination guard | `app/prompts/guard.py`, `app/prompts/runner.py` | Schema validation, citation-id checks, uncited-claim rejection, UNKNOWN rules, repair loop. Nothing unverified is stored or cached. |
| Caching | `app/cache.py` | Memory plus a local file (`CACHE_PATH`) that survives restarts, or Redis via `REDIS_URL`. Caches validated LLM outputs and read-only tool calls. |
| Multiprocessing | `app/workers.py` | Process pool for CPU work; bounded asyncio for IO; `map_isolated` keeps one feature's failure from stopping others. |
| Agentic tools | `app/tools/`, `app/agent/runner.py` | Jira, Confluence, GitHub, Postman. Typed schemas, read-only by default, per-step allow-lists, redaction, mock labelling. |
| Durable steps | `app/pipeline/engine.py` | Every transition committed; interrupted steps become retryable on restart. |

## Known limits of this delivery

* The database is brought up to date by Alembic migrations when the app starts (the newest is `0043_clarifications`). Make a backup of it before an update.
* Jobs run in-process. For several API replicas, swap `app/pipeline/jobs.py` for Celery/RQ/Arq; the engine already persists state.
* Accounts have a user name and a password. Sign-in with the organisation's SSO is prepared, but cannot be used yet.
* The app is ready for a pilot. The checklist for its approval, and the work for enterprise use after it, are in [enterprise readiness](docs/documentation-pipeline/enterprise-readiness.md).
* Scanned PDF files and images are read when OCR is installed: `pip install -r requirements-ocr.txt && python -m app.ocr_setup` in `backend` (part of the Docker image).
