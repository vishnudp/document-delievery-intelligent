# High level design

## 1. Overview

The application is one backend process, a browser program, a database file, and folders of files. Models, Jira, Confluence, GitHub and the portal are outside it.

| Part | Technology | Task |
|---|---|---|
| Screens | React 18, TypeScript, Vite | Steps, approvals, documents, settings, docs site |
| API and engine | Python 3.10+, FastAPI, Pydantic, SQLAlchemy | Rules, roles, jobs, all access to other systems |
| Database | SQLite in WAL mode or PostgreSQL, Alembic | Projects, runs, sources, requirements, documents, audit |
| Cache | Memory and a SQLite file, or Redis | Checked answers of models, results of reading tools |
| Model server | Ollama, another server of one's own, or an online service if allowed. More can be added in the app | Writing and comparing |
| Diagrams | Mermaid CLI with Chromium | From Mermaid text to SVG |
| Browser for portals | Playwright MCP (Node.js), optional | Reads the screens of the running portal |
| Public site | Plain files, nginx or any static hosting | Released documents |

## 2. Parts and connections

```mermaid
flowchart TB
  subgraph BR["Browser"]
    UI["Screens of the app"]
    PS["Public docs site"]
  end
  subgraph BE["Backend, one process"]
    API["API with sign-in and roles"]
    ENG["Engine: states of the 19 steps"]
    JOB["Jobs in the background"]
    HAND["One handler for each step"]
    OPT["GAP analysis and Playwright"]
    DOM["Domain rules: sources, requirements,<br/>code, documents, sites"]
    RUN["Prompt runner with guard"]
    TOOL["Tools with fixed schemas"]
    WORK["Process pool for parsing"]
  end
  subgraph ST["Storage"]
    DB[("Database")]
    CA[("Cache")]
    FS[("Files: diagrams, pictures, bundles")]
    PF[("Public files")]
  end
  subgraph EX["Outside"]
    MOD["Ollama or online model"]
    SYS["Jira, Confluence, GitHub, Postman"]
    POR["Running portal"]
  end
  UI -->|"JSON and live events"| API
  API --> ENG
  API --> JOB
  API --> DOM
  JOB --> HAND
  JOB --> OPT
  HAND --> ENG
  HAND --> DOM
  OPT --> DOM
  HAND --> RUN
  OPT --> RUN
  HAND --> TOOL
  OPT --> TOOL
  HAND --> WORK
  ENG --> DB
  DOM --> DB
  DOM --> FS
  DOM --> PF
  RUN --> CA
  RUN --> MOD
  TOOL --> CA
  TOOL --> SYS
  OPT --> POR
  PF --> PS
```

| Part | Responsibility | It does not |
|---|---|---|
| API | Checks who asks and what they may do, validates input, starts jobs | Do long work itself |
| Engine | The only place that changes the state of a step; writes the audit trail | Know what a step does |
| Handlers | The work of one step | Change the state of another step |
| Domain | Rules without web or job code, easy to test | Decide who may do what |
| Prompt runner | Chooses the model, checks the answer, repairs, caches, records | Store documents |
| Tools | Typed access to other systems, reading by default | Return secrets |

## 3. The pipeline

```mermaid
flowchart TB
  P1["Steps 1 to 6: prepare<br/>project, features, documents, sources"] --> A{"7 Gate A<br/>sources"}
  A --> P2["Steps 8 and 9: understand<br/>extract texts, list requirements"] --> B{"10 Gate B<br/>requirements"}
  B --> P3["Step 11: analyse code and APIs"] --> C{"12 Gate C<br/>architecture and API"}
  C --> P4["Steps 13 and 14: write and check"] --> D{"15 Gate D<br/>documents"}
  D --> P5["Step 16: preview"] --> E{"17 Gate E<br/>publish"}
  E --> P6["Steps 18 and 19: maintain"]
  A -.->|"changes"| P1
  B -.->|"changes"| P2
  C -.->|"changes"| P1
  D -.->|"changes"| P4
  E -.->|"changes"| D
  B ==> GAP["GAP analysis<br/>optional"]
  GAP -.-> UM["User Manual/Gap Analysis<br/>with Playwright, optional"]
```

| No. | Step | What happens | Goes on |
|---|---|---|---|
| 1 | Start | Project, quarters, sources, models; check that they are ready | By itself |
| 2 | Bulk import | Paste features or choose them in Jira; choose which of them use uploaded files only | By itself, when the list is saved |
| 3 | Parse and resolve | Find the Jira issue of each feature, except those that use uploaded files only; upload files | After a person confirms |
| 4 | Action per feature | Create, update or skip | After a person confirms |
| 5 | Document selection | Choose the documents | After a person confirms |
| 6 | Source discovery | Find pages, files, branches, Swagger, Postman. Jira and Confluence are left out for features that use uploaded files only | After a person confirms |
| 7 | Gate A | Approve the sources, pin the commits | After approval |
| 8 | Extract and normalize | Text with headings and pages | By itself |
| 9 | Requirement consolidation | Requirements, contradictions, open questions | By itself |
| 10 | Gate B | Approve the requirements | After approval |
| 11 | Code and API analysis | Endpoints, data models, OpenAPI, comparison | By itself |
| 12 | Gate C | Approve the analysis | After approval, can be switched off |
| 13 | Generation engine | Write the documents | By itself |
| 14 | Cross-document validation | Draw diagrams, check that documents agree | By itself |
| 15 | Gate D | Approve the documents | After approval |
| 16 | Publication preview | The files as they will be in the docs repository | By itself |
| 17 | Gate E | Approve publishing; a pull request is made | After approval |
| 18 | Complete and maintain | Report | By itself |
| 19 | Monitor source changes | Look for changes since approval | After a person confirms |

- Steps run one after the other. Inside a step, features, repositories and documents are worked on at the same time.
- A step is one of three kinds: it runs by itself, it waits for a person's input, or it is a gate.
- A rejection goes back further than a request for changes. The exact targets are in [lld.md](lld.md#22-gates).
- Step 12 can be switched off for a project. Step 17 is passed over when the project has no docs repository.
- GAP analysis and Playwright are not steps. Nothing waits for them. Playwright does not need the GAP analysis; the document only shows the last one when it exists.
- **Files instead of Jira** is a choice for each feature, or for all at once, in steps 2, 3 and 6. The feature keeps it for later runs, and goes through the same steps and gates.
- **A topic without Jira** runs steps 7 to 14 in one go and stops at Gate D. The gates on the way are recorded as passed without a review, not as approved by a person.

## 4. How a statement gets into a document

```mermaid
flowchart LR
  A["Approved baselines"] --> B["Choose evidence<br/>for a few sections"]
  B --> C["Prompt: rules, master prompt,<br/>task, evidence with IDs"]
  C --> D["Model"]
  D --> E{"Guard:<br/>JSON, schema, sources,<br/>numbers and paths"}
  E -->|"good"| F["Store with sources, cache it"]
  E -->|"faults"| G["Send the faults back,<br/>limited number of tries"]
  G --> D
  E -->|"still some faults"| H["Leave out what has no proof,<br/>or mark as not stated"]
  H --> F
```

Tables of requirements, links and APIs do not come from a model. They are built from approved data. A diagram is drawn by fixed code from the nodes and connections that the model names with a source.

**What this does not do.** The guard proves that the named source exists and contains the numbers and paths. It cannot prove that a sentence reads the source correctly. That is why Gate D exists.

## 5. GAP analysis and Playwright

```mermaid
flowchart LR
  REQ["Approved requirements"] --> W["Compare words<br/>with the code, no model"]
  CODE["Code of the chosen branches"] --> W
  W --> M["Model checks the most<br/>important requirements"]
  M --> Q{"Is the quoted code<br/>really there?"}
  Q -->|"Yes"| R1["Implemented or partial"]
  Q -->|"No"| R2["Cannot verify"]
  POR["Screens of the portal,<br/>if chosen"] --> SC["Compare words<br/>with the screens"]
  REQ --> SC
  R1 --> OUT["New SDD draft and report"]
  R2 --> OUT
  SC --> COL["Separate column On screen"]
  COL --> OUT
```

The result from the code is the same with and without Playwright. The browser opens as a visitor or with a session that a person created by signing in. It follows links about the feature on the same site and presses only what a person wrote down.

## 6. Publishing

```mermaid
flowchart LR
  V["Versions of a document"] --> CH["A person chooses<br/>the version to show"]
  CH --> T["Docs site for the team:<br/>may show a draft"]
  CH --> RD["Docs site for readers:<br/>approved only"]
  RD --> REL["A person presses<br/>Update the public site"]
  REL --> CL["Take out what is for the team"]
  CL --> PUB["New folder, switched<br/>in one go"]
  V --> CF["Confluence: one version,<br/>when asked"]
  V --> PR["Docs repository:<br/>pull request after Gate E"]
```

Writing or approving a newer version changes nothing for readers, unless the project or feature was set to follow the newest.

## 7. Data

```mermaid
erDiagram
  WORKSPACE ||--o{ PIPELINE_RUN : has
  WORKSPACE ||--o{ MASTER_FEATURE : owns
  WORKSPACE ||--o{ REPOSITORY : lists
  PIPELINE_RUN ||--|{ STAGE_RUN : "has 19"
  PIPELINE_RUN ||--o{ FEATURE : documents
  PIPELINE_RUN ||--o{ BASELINE : freezes
  MASTER_FEATURE ||--o{ FEATURE : "appears in runs as"
  FEATURE ||--o{ SOURCE : uses
  FEATURE ||--o{ REQUIREMENT : has
  FEATURE ||--o{ DOCUMENT_VERSION : has
  FEATURE ||--o| GAP_CHECK : "may have"
  BASELINE ||--o{ APPROVAL : "decided by"
```

- A **project** is called `workspace` in the API and the database.
- A **master feature** is the feature itself. A **feature** is the same one inside one run. Document numbers continue on the master feature.
- A **baseline** holds a full copy of what was approved, with a fingerprint.

| Kept where | What | Back it up? |
|---|---|---|
| Database | Everything except the files below | Yes |
| Storage folder | Diagrams, pictures of screens, uploads, bundles | Yes |
| Public folder | The current and the previous public site | Can be written again |
| Cache file | Checked answers | No, but losing it makes the next run slower |
| Portal sessions | Cookies of test accounts; as secret as a password | No, sign in again |

## 8. Deployment

```mermaid
flowchart TB
  U["Team"] -->|"https"| CAD["Web server, for example Caddy"]
  R["Public"] -->|"https"| CAD
  subgraph HOST["One server"]
    CAD -->|"127.0.0.1:8080"| APP["Container app<br/>uvicorn, one process"]
    CAD -->|"127.0.0.1:8081"| DOC["Container docs<br/>nginx"]
    APP --- V1[("deploy/data")]
    APP --- V2[("deploy/public")]
    V2 -->|"read only"| DOC
    APP -->|"port 11434"| OLL["Ollama on the host"]
    APP -.-> LF["Langfuse, optional"]
  end
```

- The two containers have no common network. `docs` sees the public folder only.
- The app also runs without Docker: one `uvicorn` process that serves the API and the built screens.
- Migrations of the database run when the app starts.
- The steps for a server are in the [deployment guide](../../frontend/src/guide/deployment.md).

### Growing

When this is done is in [enterprise readiness](enterprise-readiness.md#after-the-approval): after the pilot is approved.

| Limit | Today | To go further |
|---|---|---|
| Server processes | One | A job queue such as Celery in place of `pipeline/jobs.py`, and a shared store for sign-ins to portals and wrong passwords |
| Database | SQLite, one writer at a time | PostgreSQL: `python -m app.copy_database` moves the data. The tests for organisations run with it; it has not been in use yet |
| Cache | File on the server | `REDIS_URL` |
| Features at the same time at a local model | 2 | A graphics card, then raise `LOCAL_LLM_PARALLEL` and `OLLAMA_NUM_PARALLEL` together |
| Browsers for Playwright | One visit at a time, up to three open sign-ins | More memory; each browser needs several hundred MB |

## 9. Security

| Subject | Design |
|---|---|
| Sign-in | Own accounts with scrypt hashes. `AUTH_MODE=local` has no protection and is for one person on their own computer |
| Session | Random token in an HttpOnly cookie, SameSite=Lax, 12 hours. The database has only its SHA-256 hash |
| Rights | One check runs before every request, so a new endpoint is protected without doing anything. Endpoints then check a permission for what they do. Which role has it is set in the app, for the organisation or for one project |
| Other projects and organisations | Answered with "not found", so that nobody learns they exist |
| Changes from other sites | Refused, by comparing the origin of the request |
| Organisations | Each request works with the services, connections and cache of one organisation. All share one database and one process, so the person who runs the server can read everything |
| Tokens | In `backend/.env` for the organisation that runs the server. Others, and the keys of models that were added in the app, are encrypted in the database, with the key outside it. No token is sent to a browser. Results of tools are redacted before they are stored or sent to a model |
| Links typed by people | Addresses inside the network are refused unless listed. For organisations that do not run the server they are always refused |
| Models | Online models need consent of the project; restricted data never goes there. A server counts as local only when none of its addresses is on the internet. Organisations can add only online services, never an address in the network |
| Instructions hidden in sources | Sources are passed as evidence; models get no writing tools in the steps; every answer is checked |
| Logos | Only PNG, JPG and WebP, up to 3 MB. The picture is read and written again, so nothing else in the file is kept. Shown only to people of the organisation, and on the public site when it is updated |
| Menu of a project | Hides pages. It is no protection; rights come from roles |
| Public site | Files only, strict content security policy, GET only |
| Traces | Audit events for changes of steps, settings and releases; a record of each model request |

## 10. Failures

| What fails | What happens |
|---|---|
| Server stops during a step | The step is marked as failed at the next start and can be run again. Finished sections come from the cache |
| A model does not answer | Tried again, then the next allowed model. If none is left, the step fails with the reason |
| An answer is wrong in form or has no source | Sent back with the faults, then reduced to what is proven, or marked as not stated |
| Jira, Confluence or GitHub limits the requests | The app waits as long as it is asked, up to a minute, then says when to try again |
| A scanned page cannot be read well enough | Nothing from it is used, and step 8 names the page |
| Somebody changed the same files in the docs repository | Nothing is published; a new preview is needed |
| One source cannot be read | A warning that names it; the others go on |
| Portal does not open, or asks for a sign-in | The GAP analysis goes on without it and says so |
| Writing the public site fails | The old site stays, because the switch is the last action |
| Langfuse is down | Steps go on; records are sent later |

## 11. Main decisions

| Decision | Why | Price |
|---|---|---|
| Steps strictly one after the other | Each step rests on approved results; easy to understand | Waiting at gates |
| Frozen baselines and pinned commits | A document can be traced and repeated | A change needs a new baseline |
| Checks by code after each answer, not trust in the model | Small local models invent things | More requests, some sections stay open |
| Requirements by rules as the default | Seconds instead of hours, exact quotes | Implied requirements are not found |
| Code analysis by patterns, not by a model | Same result each time, with file and line | Unknown frameworks are not seen |
| One process and SQLite | Simple to run and back up | No second server without changes |
| The menu follows the level: platform, organisation, project | People see where they are, and only what belongs there | Going from one project to the settings of the organisation takes two clicks |
| Public addresses get the organisation only when there are several | Links of an installation with one organisation stay short and do not change | Addresses move once, when the second one is added; earlier ones lead on |
| Public site as files | Nothing to break into, works on any hosting | Must be updated by a person |
| Permissions are checked, not roles | Organisations and projects can change roles without a change of the code | A role can be given too little; the administrator role is therefore fixed |
| Models added in the app come after those of the file | Nothing that worked before changes by itself | To be used first, a project must choose it |
| Files or Jira is kept on the feature, not only in the run | A later run starts the same way, with the same files | It has to be changed there when Jira is used again |
| GAP analysis and Playwright outside the steps | They are slow and optional | Their results do not block an approval |
