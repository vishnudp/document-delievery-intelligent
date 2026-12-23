# Context diagrams

## 1. System context

Who uses the application, and which systems it is connected to. Dashed lines are optional.

```mermaid
flowchart LR
  ADM["Administrator"]
  LEAD["Documentation lead"]
  REV["Technical and product reviewers"]
  RD["Reader with an account"]
  PUB["Public, without an account"]

  APP["iGOT documentation pipeline<br/>collects sources, writes and checks documents,<br/>keeps versions and approvals"]
  SITE["Public docs site<br/>plain files"]

  ADM --> APP
  LEAD --> APP
  REV --> APP
  RD -->|"approved documents"| APP
  APP -->|"released documents"| SITE
  PUB --> SITE

  APP -->|"reads issues"| JIRA["Jira"]
  APP -->|"reads pages, writes when asked"| CONF["Confluence"]
  APP -->|"reads code, opens a pull request"| GH["GitHub"]
  APP -->|"reads API files"| SWG["Swagger links and Postman"]
  APP -->|"asks for text"| OLL["Ollama, local models"]
  APP -.->|"asks for text, if allowed"| ONL["Online models and Rovo"]
  APP -.->|"reads screens"| POR["The running portal"]
  APP -.->|"names and numbers"| LF["Langfuse"]

  classDef main fill:#e0ecff,stroke:#3b6fd4,color:#10203d
  classDef ext fill:#f3f4f6,stroke:#8a94a3,color:#1f2937
  class APP,SITE main
  class JIRA,CONF,GH,SWG,OLL,ONL,POR,LF ext
```

### The neighbours

| System | What the app does there | How it signs in | Needed? |
|---|---|---|---|
| Jira | Reads issues, search results, links, attachments. Creates a ticket only when a person sends it | `JIRA_EMAIL`, `JIRA_API_TOKEN` | For features from Jira. Not read for features that use uploaded files only |
| Confluence | Reads pages and attachments. Writes a page only when a project allowed it and a person asks | `CONFLUENCE_EMAIL`, `CONFLUENCE_API_TOKEN` | No |
| GitHub | Reads branches, commits and files. Creates a branch and a pull request in the docs repository after Gate E | `GITHUB_TOKEN` | For code and for publishing |
| Swagger or OpenAPI | Reads the file behind a link | None | No |
| Postman | Reads collections | `POSTMAN_API_KEY`, or an uploaded file | No |
| Ollama | Sends prompts with evidence, receives answers. Asks it to download a model when an administrator of the platform wants one | None, own network | Yes, unless an online model is allowed |
| Another model server of one's own | The same | A key if it asks for one, entered in the app | No |
| OpenAI-compatible service, Anthropic | The same | `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, or a key entered in the app by the platform or by an organisation | No |
| Rovo | The same, through Atlassian's command line tool | `ROVO_EMAIL`, `ROVO_API_TOKEN` | No |
| The running portal | Opens pages in a browser on the server, reads them, takes pictures | A visitor, or a session that a person created by signing in | No |
| Langfuse | Sends a record of each model request, without texts | `LANGFUSE_PROJECT_ID`, `LANGFUSE_SECRET_KEY` | No |

The names in the column "How it signs in" are settings of the organisation that runs the server. Other organisations enter theirs in the app.

## 2. What each person does with it

```mermaid
flowchart LR
  PLA["Administrator of the platform"] --> A0["Organisations, their limits,<br/>adding and releasing models"]
  ADM["Administrator of the organisation"] --> A1["Name and logo, menu of each project,<br/>connections, accounts, projects, people, roles,<br/>online models with an own key, usage and cost"]
  LEAD["Documentation lead"] --> L1["Settings, models, portals, master prompt"]
  LEAD --> L2["Gates A to E"]
  LEAD --> L3["Versions on the docs site, public site, Confluence"]
  TECH["Technical reviewer"] --> T1["Steps, uploading files, GAP analysis, Playwright"]
  TECH --> T2["Gates C and D"]
  PROD["Product reviewer"] --> T1
  PROD --> P2["Gates B and D"]
  RD["Reader"] --> R1["Approved documents in the docs site"]
  PUB["Public"] --> R2["Released documents on the public site"]
```

An administrator of a project may do everything that a documentation lead may do. A documentation lead may do everything that a reviewer may do. These are the standard roles; an organisation or a project can change them and add others.

## 3. Trust boundaries

Everything inside "Your server" is operated by the organisation that runs the platform. Other organisations are apart from each other inside the app, not on separate servers. The public side has no connection into the app.

```mermaid
flowchart TB
  subgraph NET["Internet"]
    PUB["Public reader"]
    EXT["Jira, Confluence, GitHub, Postman,<br/>the portal"]
    ONL["Online models, if allowed"]
  end
  subgraph OFF["Office network or VPN"]
    TEAM["People with an account"]
  end
  subgraph SRV["Your server"]
    PROXY["Web server with https"]
    subgraph Z1["Zone of the app"]
      APP["App: API and screens"]
      DATA[("Database, files, portal sessions")]
      ENV["backend/.env and secrets.key"]
      OLL["Ollama"]
    end
    subgraph Z2["Zone of the public site"]
      DOCS["nginx, files only"]
    end
    FILES[("Folder of released files")]
  end
  TEAM -->|"https, sign-in"| PROXY
  PUB -->|"https, no sign-in"| PROXY
  PROXY --> APP
  PROXY --> DOCS
  APP --> DATA
  ENV --> APP
  APP --> OLL
  APP -->|"writes"| FILES
  FILES -->|"read only"| DOCS
  APP --> EXT
  APP -.-> ONL
```

| Boundary | What protects it |
|---|---|
| Browser to app | https, an account, a session cookie, a check of the role for each request, and a check that a change comes from the same site |
| Public to public site | Files only: no database, no token, no login, no link into the app |
| App to outside systems | Tokens on the server only, reading by default, writing only in named cases |
| Text typed by people to server | Links to hosts inside the network are refused unless an administrator listed them |
| Sources to model | Source texts are evidence, not instructions. Each answer is checked against them |

## 4. What data leaves the server

```mermaid
flowchart LR
  Q{"Does the project allow online models?"}
  Q -->|"No, or the data is restricted"| L["Prompts and evidence stay with Ollama"]
  Q -->|"Yes"| C{"Was a local model chosen for this task?"}
  C -->|"Yes"| L
  C -->|"No"| O["Prompts and evidence may go to the online model or Rovo"]
```

| To | What | When |
|---|---|---|
| Jira, Confluence, GitHub, Postman | Search words, keys, names of branches and files | Steps 3, 4, 6, 8, 11, 19 and the GAP analysis. Nothing is asked of Jira and Confluence in steps 3 and 6 for a feature that uses uploaded files only |
| Online model, when it is added | One short question without any content of a project | When somebody adds it |
| Library of Ollama | The name of a model | When an administrator of the platform downloads it |
| Online model or Rovo | Source texts, parts of the code, requirements | Only if the project allows it, its data is not restricted, and no local model was chosen for the task |
| Confluence, as an author | One document version with its diagrams | When a person presses the button |
| Jira or the other ticketing tool, as an author | Title, description, acceptance criteria, evidence with file names and quoted code, and the picture of a screen if chosen | When a person sends a ticket |
| GitHub, as an author | The approved documents, in a branch with a pull request | After Gate E |
| The portal | What a visitor or the test account sends by opening pages, and the steps a person wrote down | When Playwright is started |
| Langfuse | Names of projects, features and sections, times and numbers of tokens. No texts | When it is set up |
| Public site | Approved versions of released document types, cleaned of team content | When a person presses "Update the public site" |

## 5. The life of a document

```mermaid
flowchart TB
  A["Sources"] -->|"Gate A"| B["Source baseline"]
  B --> C["Requirements"]
  C -->|"Gate B"| D["Requirement baseline"]
  B --> E["Code and API analysis"]
  D --> E
  E -->|"Gate C"| F["Analysis baseline"]
  D --> G["Draft document"]
  F --> G
  G -->|"Gate D"| H["Approved version"]
  H -->|"a person chooses it"| I["Docs site"]
  I -->|"a person releases it"| J["Public site"]
  H -->|"a person asks"| K["Confluence"]
  H -->|"Gate E"| L["Pull request"]
```

Confluence is the only place that can also receive a draft, because a person chooses the version. The page then says "draft, not approved".
