# Deployment guide

How to run the documentation pipeline on a server, for the person who looks after it. How to use the app itself is on the page "How to use".

```mermaid
flowchart LR
  T("Team, with accounts") --> H("Web server with https")
  R("Readers, no account") --> H
  H --> A("App, port 8080")
  H --> P("Public docs site, port 8081")
  A --> D("Data folder")
  A --> O("Ollama, local models")
  A --> J("Jira, Confluence, GitHub")
  A -. "writes released pages" .-> P
```

There are two separate sites:

| | App | Public docs site |
|---|---|---|
| For | People with an account | Everybody |
| Contains | Projects, drafts, approvals, database, tokens | Only the approved documents you release, as plain files |
| Address, for example | `docgen-admin.example.com` | `docs.example.com` |
| Who should reach it | Office network or VPN, if you can | The internet |

A link made with ngrok is for a demonstration only. It ends with your computer, and is not a production setup.

## What you need

| | Needed |
|---|---|
| Server | Linux, 64 bit, with Docker and its Compose plugin (`docker compose version` must answer) |
| Names | Two DNS names that lead to the server |
| Ports open to the outside | 80 and 443. Nothing else, apart from your own SSH access |
| Outgoing connections | Your Atlassian site, `api.github.com`, the hosts of your Swagger links, the portals that Playwright opens, and for the installation Docker Hub, npm, PyPI, Debian and Ollama |
| Accounts | A Jira and Confluence API token, and a GitHub token that can read the repositories |
| Disk | Start with 50 GB: the image, the models and the backups. Each further model that is downloaded in the app needs its own space, often 5 to 20 GB |

**The model decides how large the server must be.** Choose one of these:

| Model | Download | What to expect |
|---|---|---|
| `qwen3:4b` ("local-fast") | 2.5 GB | Runs without a graphics card, slowly. On a laptop with 30 GB of memory, 8 documents of one large feature took about 4 hours |
| `qwen3:8b` ("local-balanced") | 5.2 GB | Better text, several times slower without a graphics card |
| `qwen2.5:14b-instruct` ("local-general") | 9.0 GB | Best text of the three. Use a graphics card with more memory than the download size; 16 GB is a sensible start |

For regular use by a team, plan a server with a graphics card. We have not measured the app on one, so try one feature before you promise times.

## Before you start

1. **Use new tokens for the server.** Do not copy the ones from a developer's computer.
2. **Check that no token is in the code.** `backend/.env.example` must have empty values. Only `backend/.env` holds tokens, and it never goes into Git.
3. **Decide who is administrator**, and who may approve and release documents.

## Install

### 1. Install Ollama and the model

```bash
curl -fsSL https://ollama.com/install.sh | sh
ollama pull qwen3:4b            # or the model you chose
```

The app runs in a container, so Ollama must listen for it:

```bash
sudo mkdir -p /etc/systemd/system/ollama.service.d
printf '[Service]\nEnvironment="OLLAMA_HOST=0.0.0.0"\nEnvironment="OLLAMA_NUM_PARALLEL=2"\n' | sudo tee /etc/systemd/system/ollama.service.d/docgen.conf
sudo systemctl daemon-reload && sudo systemctl restart ollama
```

Ollama has no password. **Close port 11434 to the outside.** With `ufw`, allow SSH first, so that you do not lock yourself out:

```bash
sudo ufw allow OpenSSH
sudo ufw allow 80,443/tcp
sudo ufw allow from 172.16.0.0/12 to any port 11434 proto tcp     # the containers on this server
sudo ufw enable
```

### 2. Put the code on the server

Copy the project folder there, for example with Git, to `/opt/docgen`. Leave `backend/.env`, the databases and `node_modules` out.

### 3. Write the settings

```bash
cd /opt/docgen
cp backend/.env.example backend/.env && chmod 600 backend/.env
nano backend/.env
```

Fill in at least these:

```
JIRA_BASE_URL=https://your-site.atlassian.net
JIRA_EMAIL=...
JIRA_API_TOKEN=...
CONFLUENCE_BASE_URL=https://your-site.atlassian.net/wiki
CONFLUENCE_EMAIL=...
CONFLUENCE_API_TOKEN=...
GITHUB_TOKEN=...
SWAGGER_PRIVATE_HOSTS=
PLAYWRIGHT_PRIVATE_HOSTS=
USE_MOCK_INTEGRATIONS=false
```

These connections belong to the first organisation, the one that runs the server. Others enter their own in the app, see "Several organisations". You can also leave the tokens empty here and enter them in the app.

`SWAGGER_PRIVATE_HOSTS` names the hosts inside your own network whose Swagger links the app may open, separated by commas, for example `api.internal.example.com`. Leave it empty when there are none. `PLAYWRIGHT_PRIVATE_HOSTS` does the same for the portals that Playwright may open.

Then write `deploy/.env`. Compose reads it at every start, so the values are not lost after a restart:

```bash
cd deploy && mkdir -p data public
cat > .env <<EOF
DOCGEN_UID=$(id -u)
DOCGEN_GID=$(id -g)
PUBLIC_SITE_URL=https://docs.example.com
EOF
```

The sign-in, secure cookies and the places of the data are set in `deploy/compose.yaml`. You do not need to set them.

### 4. Start it

```bash
docker compose up -d --build
docker compose ps                                        # "app" becomes "healthy"
docker compose exec app python -m app.create_admin NAME  # asks for a password, 10 characters or more
```

The database is created by itself.

### 5. Put https in front

Both sites listen on the server itself only. Install [Caddy](https://caddyserver.com/docs/install), write your two names into `/etc/caddy/Caddyfile`, and reload it. Caddy gets the certificates by itself.

```
docs.example.com {
	reverse_proxy 127.0.0.1:8081
}

docgen-admin.example.com {
	reverse_proxy 127.0.0.1:8080
}
```

```bash
sudo systemctl reload caddy
```

If you use nginx for this instead, the app needs these lines. Without the first one, every save is refused as "This request comes from another site".

```
proxy_set_header Host $host;
proxy_read_timeout 1h;          # live progress of long steps
client_max_body_size 25m;       # files up to 20 MB can be uploaded
```

### 6. Set up the app

1. Open the app and log in.
2. Create a project, or open yours.
3. Under **Platform**, **Models**, you can add or download more models at any time. In the project, **Settings**, **Models**: choose your model for every task. For local models only, untick **Allow Rovo and other online models**. Nothing is then sent to an online model.
4. **Organisation**, **People**: create an account for each person, and press **Roles** to give them one. What each role may do is under **Roles and permissions**.
5. **Settings**, **Docs site**: set the public address of the project, choose the document types, and release them.

## Playwright, if you want it

Playwright opens your portal for the User Manual and the GAP analysis with Playwright. The container has everything it needs. Nothing else in the app depends on it.

1. In the app, add the portal in **Settings**, **Portals**.
2. For screens behind a sign-in, press **Sign in** beside the role and sign in with a **test account**. The portal's page appears inside the app. The window on the computer itself is offered only where the app runs on a computer with a screen, so not in the container.

The session is saved in `data/playwright-sign-ins`. **Such a file opens the portal without a password.** Protect it like one, and never put it into Git. It is not part of the backup below. When the session has ended, sign in again in the app.

Each visit starts one browser, which needs several hundred MB of memory. Only one runs at a time.

## Take your present data along

Do this before step 4 of the installation, while no step and no GAP analysis is running. Stop the old backend first.

```bash
# on the old computer, in the backend folder
python -c "import sqlite3; s=sqlite3.connect('docgen.db'); d=sqlite3.connect('docgen-move.db'); s.backup(d); d.close()"
tar -czf docgen-move.tgz docgen-move.db storage

# on the server, in /opt/docgen/deploy
tar -xzf docgen-move.tgz -C data && mv data/docgen-move.db data/docgen.db
```

Is there a file `secrets.key` in the old `backend` folder? Copy it to `data/secrets.key` too. Without it, tokens that were entered in the app have to be entered again.

This brings all projects, documents, versions and accounts, so you can leave out `create_admin`. Let everybody choose a new password if they used a simple one. Then open **Settings**, **Docs site** and press **Update the public site** to write the public pages on the server.

## Check before you go live

Go on only when all of these are true:

- Both addresses open with https, and http leads to https
- The app asks for an account in a private browser window
- `https://docgen-admin.example.com/api/stages` answers "Sign in first."
- From another network, port 11434, 8080 and 8081 do not answer
- Step 1 of a test project finds Jira, Confluence, GitHub and the model, and nothing is marked as mock
- One small document can be written, edited, approved and shown in the docs site
- The public site shows only what you released. Read its pages once
- A backup was made **and** restored once for a test
- The server was restarted once, and everything came back by itself

For a pilot, use the checklist for the approval in `docs/documentation-pipeline/enterprise-readiness.md` as well. It also lists what has to be built before the whole organisation uses the app.

## Back up

Three things matter: `deploy/data`, with the database and the diagrams, the two `.env` files, and `deploy/data/secrets.key`. That key opens the tokens that organisations entered. Keep a copy of it **apart from** the copies of the database: with both, somebody could read the tokens, and without the key they are lost and have to be entered again. It is made when the first token is saved, and does not change afterwards. The database is in use all the time, so copy it like this and not with `cp`:

```bash
cd /opt/docgen/deploy && mkdir -p data/backup
docker compose exec -T app python -c "import sqlite3,time; s=sqlite3.connect('/data/docgen.db'); d=sqlite3.connect(time.strftime('/data/backup/docgen-%Y%m%d.db')); s.backup(d); d.close()"
tar -czf ~/docgen-$(date +%Y%m%d).tgz data/backup/docgen-$(date +%Y%m%d).db data/storage
```

Save these lines as a script and let `cron` run it every night. Keep the copies on another computer. They contain drafts and accounts, so protect them like the server. Delete old files in `data/backup`.

**To restore:** stop the app, put the copy back as `data/docgen.db`, delete `data/docgen.db-wal` and `data/docgen.db-shm` if they are there, put `data/storage` back, and start the app.

## Update to a new version

1. Check that nothing is running. **A restart stops a running step or GAP analysis.** Results so far are kept, but the step has to be started again.
2. Make a backup.
3. Get the new code, then:

```bash
cd /opt/docgen/deploy
docker compose up -d --build
docker compose logs -f app
```

The database is brought up to date when the app starts. Afterwards press **Update the public site** in **Settings**, **Docs site**, so that the public pages use the new version too.

**To go back,** use the old code **and** the backup from step 2. The old code may not work with a database that was already updated.

After a change in `backend/.env`, run `docker compose up -d --force-recreate app`.

## Without Docker

You need Python 3.10 or newer, Node.js 22 or newer, and Chrome or Chromium for the diagrams.

```bash
cd /opt/docgen/frontend && npm ci && npm run build && npm run build:docs
cd ../backend && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cd ../playwright && npm ci        # only for Playwright
```

Add to `backend/.env`:

```
AUTH_MODE=password
COOKIE_SECURE=true
FRONTEND_DIR=../frontend/dist
PUBLIC_SITE_URL=https://docs.example.com
```

**`AUTH_MODE=password` is essential.** Without it there is no sign-in, and everybody who can open the app can do everything.

Create the administrator with `.venv/bin/python -m app.create_admin NAME`. Then write `/etc/systemd/system/docgen.service`, with the user who owns the folder:

```
[Unit]
Description=Documentation pipeline
After=network-online.target ollama.service
Wants=network-online.target

[Service]
User=docgen
WorkingDirectory=/opt/docgen/backend
ExecStart=/opt/docgen/backend/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --timeout-graceful-shutdown 3
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload && sudo systemctl enable --now docgen
```

Put https in front of port 8000. For the public site, let the web server show the folder `backend/public_site/current`, as in `deploy/nginx.conf`. Do not use `--reload` on a server, and start one process only, without `--workers`: the steps run inside it.

## Scanned PDF files

The app can read scanned PDFs and photos of pages (OCR). It does this on your server; no page leaves it.

**With Docker** nothing is to do: the image contains it, with English and Hindi. To leave it out, build with `docker compose build --build-arg WITH_OCR=false`.

**Without Docker,** once, in the `backend` folder:

```bash
.venv/bin/pip install -r requirements-ocr.txt      # about 500 MB
.venv/bin/python -m app.ocr_setup                  # fetches the languages and tries each one
```

Then restart the app. Step 6 says which languages can be read.

| Setting in `backend/.env` | Default | Effect |
|---|---|---|
| `OCR` | `true` | `false` switches it off |
| `OCR_LANGUAGES` | `en,hi` | `en` English, `hi` Hindi and others in Devanagari, `ta` Tamil, `te` Telugu. The most usual first. Run `app.ocr_setup` again after a change |
| `OCR_MAX_PAGES` | 300 | Scanned pages read for one document |

For other languages with Docker, change `OCR_LANGUAGES` in `deploy/Dockerfile` and build again.

## Several organisations

One installation serves as many organisations as you like. What is there already belongs to the first one, called "My organisation" until its administrator renames it under **Organisation**.

1. Open **Platform**, **Organisations**, and press **Add organisation**. Enter the name, a logo if you have one, its first administrator, limits, and the models it may use. **Add another model** offers more than the models that came with the app.
2. That person signs in, and connects Jira, Confluence and GitHub under **Organisation**, **Connections**.
3. They add people and projects. You do not see their projects or documents.

| What | How it is kept apart |
|---|---|
| Projects, documents, people, usage | Every request is checked for the organisation. Something of another one is "not found", also for you |
| Tokens | Encrypted in the database, with a key that is outside it. Only the first organisation uses the tokens of `backend/.env` |
| Models | You choose which ones each may use. One that an organisation adds with its own key is its own |
| Addresses that people type | Other organisations can open only addresses on the internet, never hosts in your network |
| Public documentation | One public site for all. Each project has its own address there, `/organisation/project/` |

**Public links change with the second organisation.** A project that was at `https://docs.example.com/project/` moves to `https://docs.example.com/organisation/project/` as soon as you add it. The old address leads to the new one. The address of an organisation is set under **Platform**, **Organisations**, **Edit**. If a project has its own domain, let the web server show the folder `current/<organisation>/<project>` from then on.

They all share the server, the models on it, and one database. You, as the person who runs the server, could read that database. Tell your customers so. An organisation that must not share gets an installation of its own.

| Setting in `backend/.env` | Default | Effect |
|---|---|---|
| `JOBS_AT_ONCE` | 0 | How many steps run at the same time on the server. Others wait, and organisations take turns. 0 is no limit |
| `SECRETS_KEY_FILE` | `./secrets.key`, with Docker `/data/secrets.key` | Where the key is kept |
| `SECRETS_KEYS` | empty | The key itself instead of the file, for example from a vault. Several with commas: the first encrypts, all can decrypt |

With one graphics card, start with `JOBS_AT_ONCE=2` and raise it when the server has room.

### PostgreSQL instead of SQLite

SQLite allows one writer at a time. For one team that is enough. When several organisations work at the same time, move to PostgreSQL 16. The tests for organisations, the move itself and (on 20 December) the Delivery and assistant tests were run with it; it has not been in use yet.

1. Make an empty database, and an account for the app that owns it.
2. Stop the app and make a backup.
3. In the `backend` folder:

```bash
.venv/bin/pip install -r requirements-postgres.txt
.venv/bin/python -m app.copy_database postgresql+psycopg://USER:PASSWORD@HOST/docgen
```

4. Set `DATABASE_URL` in `backend/.env` to that address and start the app.

With Docker, build with `WITH_POSTGRES=true`, copy with `docker compose run --rm app python -m app.copy_database …`, and then put the address as `DATABASE_URL` into `deploy/.env`. The old database is only read, so you can go back. From then on, back up with `pg_dump`, not with the lines above.

### Several web processes, one worker

One process is enough for a team. For more people, run several web processes behind the proxy and **one** worker for the work that runs on a schedule (projects to check, delivery connectors, Langfuse):

```bash
RUN_LOOPS=false .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 4    # the web processes
.venv/bin/python -m app.worker                                                             # exactly one worker
```

Without `RUN_LOOPS=false` every web process runs the schedules itself, which is right for a single process and wrong for several (connectors would be pulled more than once). The worker uses the same `backend/.env` and database; with SQLite all processes must be on the same server, so use PostgreSQL for more than one server. The worker stops cleanly on Ctrl+C or SIGTERM, so it can run as a systemd service or a second Docker container with `command: python -m app.worker`. A pipeline step that a person starts still runs in the web process that received the request.

### Readiness and metrics

- `/api/health`: the process answers (for a liveness check).
- `/api/health/ready`: the database answers and its schema is at the newest migration; otherwise 503, so a load balancer sends no requests to it. It also says whether the model breaker is open, how many model calls run and wait, how many jobs run, and whether the embedding model answers. Only counts and yes/no: nothing about organisations, projects or people.
- `/metrics`: the same, and the requests by method and status with their duration, in the Prometheus format. It is off until you set `METRICS_TOKEN` in `backend/.env`; Prometheus then sends `Authorization: Bearer <METRICS_TOKEN>`.

Every answer carries `X-Request-ID`, and every log line shows it in brackets. When somebody reports a problem with the reference shown in the assistant, search the log for it; the audit (`Organisation`, `Activity`) has it as `request_id`.

## Tickets from the GAP analysis

**Jira** needs no new setting. The account of `JIRA_EMAIL` needs the permission "Create issues" in the chosen project, and "Create attachments" for pictures. An API token with limited scopes also needs `write:jira-work`. Each project is switched on in its settings, under Tickets.

**Another tool,** such as NetOps or ServiceNow, needs an address that creates a ticket from JSON. Enter it under **Organisation**, **Connections**. The organisation that runs the server can also set it in `backend/.env`, and then restart:

| Setting | Meaning | Example for ServiceNow |
|---|---|---|
| `TICKET_TOOL_NAME` | The name people see | `ServiceNow` |
| `TICKET_TOOL_URL` | A POST to this address creates a ticket | `https://your-site.service-now.com/api/now/table/incident` |
| `TICKET_TOOL_HEADER`, `TICKET_TOOL_TOKEN` | The header for the sign-in, and its whole value | `Authorization`, `Bearer …` |
| `TICKET_TOOL_BODY` | The JSON to send. `{title}` and `{description}` are replaced | `{"short_description": "{title}", "description": "{description}"}` |
| `TICKET_TOOL_KEY` | Where the answer has the number | `result.number` |
| `TICKET_TOOL_LINK` | Where the answer has the address, or an address with `{key}` | `https://your-site.service-now.com/incident.do?sysparm_query=number={key}` |

Put the JSON in single quotes. The values for ServiceNow follow its usual interface; they have not been tried with a real account. Send one ticket to a test system first. The search for similar tickets and the status work with Jira only.

## Check the real systems

Before the first real project, check the tokens. This only reads, and never prints a token:

```bash
python -m app.check_access --issue ABC-123 --page 123456 --space KEY --repo owner/name --tickets PROJECT
```

With Docker, put `docker compose exec app` in front. What has to be tested by writing is listed in `docs/documentation-pipeline/enterprise-readiness.md`.

For Delivery connectors (SonarQube, CI/CD, GitHub Issues, Azure DevOps, ServiceNow, HR) use **Test** beside each connector on Delivery → Import → Connectors. It shows whether the server has the credentials (*live*) or uses demonstration data (*mock*), whether the system answered, and how many records it could read. It brings nothing in.

## Keep it safe

- Let the app be reached only from your network or VPN. Only the public docs site needs the internet.
- Give every person an account of their own, with the smallest role that is enough. Switch off accounts of people who leave.
- After 5 wrong passwords, a name has to wait 10 minutes.
- Give the GitHub token read access only, unless the app should open pull requests (step 17). The Confluence account needs write access only if you want to write pages there, and the Jira account only if people create tickets from the GAP analysis.
- Replace the tokens regularly, and at once if one was shown to somebody.
- The check `app.check_access` below "Check the real systems" tests the tokens of `backend/.env`. Organisations test theirs with **Test** beside each connection.
- Install security updates of the server, and rebuild with `docker compose build --pull` from time to time.

## When something does not work

Look here first: `docker compose logs --tail 100 app`

| What you see | What to do |
|---|---|
| You log in and are asked to log in again | The sign-in is sent over https only. Open the https address |
| "This request comes from another site" | The web server in front does not pass the host name on. See step 5 |
| The model cannot be reached | Check `OLLAMA_HOST`, and the firewall rule for the containers. `docker network inspect deploy_default` shows their addresses |
| A model is "not installed" | Open **Platform**, **Models**, and press **Download** beside it, or run `ollama pull` with the name |
| "Mock data" | A connection is missing under **Organisation**, **Connections**, or in `backend/.env`. After a change in that file the app must be recreated |
| A connection says that its token cannot be read | `secrets.key` is missing or is another one. Put it back from the backup and restart, or enter the token again |
| "Permission denied" in the log | `deploy/data` and `deploy/public` must belong to `DOCGEN_UID` and `DOCGEN_GID` |
| The public address shows no documents | Nothing has been released yet: **Settings**, **Docs site** |
| Diagrams stay as code | Without Docker: install Chrome or Chromium, and run `npm ci` in `frontend` |
| A step says it was interrupted | The app was restarted. Start the step again |

## Limits to know

- One server and one process. Several copies of the app at the same time are not supported.
- The database is SQLite, a file in the data folder, or PostgreSQL after the move above.
- A name of an account exists once in the whole installation, also when the organisations differ.
- People sign in with a name and a password. Sign-in with the organisation's account (SSO) is prepared, but cannot be used yet. The public site needs no account.
