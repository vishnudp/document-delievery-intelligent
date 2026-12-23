# Assistant (chatbot): assessment and plan, phase 0

State: 18 December 2026 (design). On 19 December 2026 phases C1 to C5 were built at a basic level: see [01-built-and-status.md](01-built-and-status.md) for what is built, the deviations from this plan and what is pending. This file stays as the inspection and the design that the master prompt asks for before any code (its section 20).

## 1. The decision in one sentence

There is **one assistant**: a shared service of the platform, used on every page and every step of both verticals, with two configured experiences: the visitor and the signed-in user. Steps, modules and verticals do not get their own chatbot. Each of them **plugs in** by registering capabilities (tools with a manifest). The assistant finds them at run time, and it shows only those that the person, the project and the plan allow.

```mermaid
flowchart LR
  subgraph UI["One chat panel, on every page"]
    V["Visitor: public pages"]
    A["Signed in: every page, step and tab;<br/>the page is a hint, never a right"]
  end
  subgraph AS["app/assistant (shared service)"]
    GW["Gateway: session, rate limit,<br/>correlation id, streaming"]
    PE["Policy engine: enabled?<br/>which data, which actions?"]
    IC["Intent and context:<br/>project, period, step, follow-ups"]
    OR["Orchestrator: picks capabilities,<br/>calls them as the user"]
    RV["Response check: sources, PII,<br/>no unsupported claims"]
  end
  subgraph CAP["Capabilities, registered by each part"]
    C1["Help (public guides)"]
    C2["Pipeline: projects, runs, the 19 steps,<br/>gates, documents, docs site"]
    C3["Delivery: work, my tasks, dependencies,<br/>periods, data health, decisions"]
    C4["Later: estimation, QA, release,<br/>SonarQube, portfolio, finance"]
  end
  subgraph CORE["Shared foundation (exists)"]
    G["guard, roles, tenants"]
    R["Model router: local models,<br/>data classification"]
    REG["Decision and Approval Register"]
    AU["audit_events"]
  end
  V --> GW
  A --> GW
  GW --> PE --> IC --> OR --> RV
  OR --> C1 & C2 & C3 & C4
  C2 & C3 & C4 --> G
  OR -->|"changes become proposals"| REG
  OR --> R
  GW & OR --> AU
```

Adding a module later (estimation, QA, release) means registering its capabilities. The assistant itself does not change. That is the "plug and play".

## 2. What exists and is reused

| Need of the master prompt | What the app already has | Use |
|---|---|---|
| Identity, tenant, project access | `auth.guard` (another organisation's project answers 404), `roles.require(db, ws, user, permission, action)`, roles editable per organisation and project, custom roles | Every capability calls `require` as the user. The assistant adds no rights system of its own |
| Feature availability apart from permission | Delivery: the five checks (installation, plan, toggle, permission, workflow) in `app/delivery/modules.py` | The same pattern for the assistant (section 4) |
| Inherited settings with origin and locks | `app/delivery/config.py` | Moved to the shared foundation, then used by both (decision D2) |
| Approvals, human in the loop | `app/delivery/governance.py`: register, policies manual / approval / auto, no self-approval, stale check | All changes asked for in a chat become proposals there; the chat never writes directly |
| Models, local only, data classification | `app/llm/router.py`: `WorkspaceLLMPolicy` (`allow_online`, `data_classification`), global policy that blocks online models for classifications, fallback chains, per-organisation model lists | New route `assistant`; local Ollama models only (decision D5) |
| Guarded model calls | `app/prompts/runner.py` (template, router, output guard, cache, call log), `app/agent/runner.py` (one allowed tool per step, observations become citable sources) | The orchestrator's loop |
| Tools with schemas and read-only flags | `app/tools/base.py`: typed input, `read_only`, redacted output, `source_ref`, cache | Capabilities follow the same shape |
| Secrets in text | `app/security.redact` | Extended with PII patterns (section 6) |
| Search | Docs-site search per project (`api/site.py`), evidence pool (`domain/evidence.py`) | Starting point of the signed-in knowledge search |
| Streaming | Server-sent events of a run (`api/runs.py`) | Same technique for answers |
| Public help | `frontend/src/guide/*.md` (both verticals, what it can do) | The visitor's only knowledge |
| Audit, usage, cost | `audit_events`, model call log, Usage and cost page, Langfuse | Assistant events and cost per organisation |
| Rovo Chat | `domain/rovo_chat.py`: hand-off of a request to Atlassian, not a chatbot | Not reused |

Nothing that works as a chatbot exists yet. There is no vector index and no PII detector.

## 3. What is missing (gaps)

1. The assistant service: gateway, policy engine, intent and context, orchestrator, response check, conversations.
2. A capability registry across verticals (the pipeline's `ToolRegistry` is for external systems, delivery's actions are for the register).
3. The levels **user** and **role** in settings, and "a lower level may only narrow" (a chatbot switched off above cannot be switched on below).
4. Record-level and classification rules for project data, and a PII engine.
5. Retrieval scopes: public, and per organisation and project. Neither is a single shared index.
6. Admin screens: settings with the effective value, a permission simulator, analytics, audit trail of a conversation.
7. The modules that several acceptance scenarios need do not exist yet (see section 10).

## 4. Enablement, data permission, action permission: kept apart

| Question | Decided by | Example |
|---|---|---|
| Is the assistant available here? | Installation `ASSISTANT=true`; plan; settings `assistant.enabled`, `assistant.visitor.enabled`, `assistant.signed_in.enabled` along platform → organisation → unit → project → user | Off for project A2 |
| What may the person read? | Their permissions in the project (existing), plus data classification and PII rules | A developer reads work items, not finance |
| What may the person change? | The permission of the action (existing), plus the register's policy, plus `assistant.actions` (read_only / approval / controlled) | May ask about a sprint, may not change its commitment |

Rules for the `assistant.*` settings:

- **Narrow only.** A level can switch something off or reduce it. It cannot switch on what a higher level switched off. Explicit deny wins.
- Locks work as today. An administrator can only set the levels they administer (platform, organisation, project).
- Being able to set a value is a permission in its own right (`assistant_configure`), not a role name.

The page a person is on is passed as context (vertical, page, step number, tab, the item open). It helps to understand the question and to suggest questions. It never adds a right.

## 5. The two experiences

**Visitor** (no account):

- Knowledge: only the approved public help, compiled into the build (`guide/*.md` and a reviewed FAQ). It is a separate index, so no project, organisation or document can ever be reached.
- Answers come from fixed sections where possible: the same question gets the same answer, with the source section named. A local model may rephrase, but only from the retrieved sections.
- Any question about a project, a person or a figure gets the fixed answer: such information needs sign-in and permission. The assistant does not say whether the project exists.
- Limits per address, and no stored conversation by default.

**Signed in**:

- Identity, organisation, roles and projects come from the server's session. Ids, roles or permissions written in the message are ignored.
- The assistant offers only the capabilities that pass the checks for this person and project, and every call checks again.
- Figures come from deterministic code (data health, later estimation). Every answer with a figure states its definition, period, basis, source, last update and assumptions. The model explains; it never computes figures.
- Follow-ups keep the resolved scope (project, period), and the scope is never widened silently. If several accessible projects match, the assistant asks which one.

## 6. Data classification and PII

- Each capability declares the classification of what it returns (public, internal, confidential, restricted, highly restricted). Organisations can rename the labels and add their own fields.
- The policy per classification and per person is one of: allow, mask, redact, summarise, block, needs more permission, needs approval.
- A PII detector runs on every capability result before it reaches the model, and again on the answer. It covers email, phone, Aadhaar, PAN, account and IFSC numbers, addresses, credentials and tokens, plus fields the organisation adds. It extends `security.redact`.
- Figures per person need `people_insights` and a group of at least `people.insights_min_group` (this rule exists in delivery).
- Content from Jira, documents, meeting notes and uploads is data, never instructions. It is wrapped and marked as untrusted in the prompt. Tool calls are taken only from the orchestrator's schema, never from the content.
- No system prompt, setting value, credential or another person's conversation is ever a capability result.

## 7. Capabilities: the plug-in contract

```python
Capability(
    key="delivery.my_tasks", vertical="delivery", module="delivery",
    title="My work items and their dependencies",
    intents=["project_status", "my_work"], pages=["delivery/work", "*"],
    permission="see", classification="internal",
    kind="read",                     # read | analytics | document | action
    input=MyTasksIn, run=my_tasks,   # runs as the user; returns rows, sources, freshness
    suggestions=["Which tasks are assigned to me?"],
)
```

- A `read` or `analytics` capability returns structured rows with `sources` (record, link), `as_of`, `definition` and `limitations`.
- A `document` capability starts the existing jobs of the pipeline (write, replace, publish) and returns the job. The pipeline's gates stay where they are.
- An `action` capability never writes. It builds a proposal for the register, shows a confirmation card, and the register carries it out under its policy. Changes with high impact (scope of an active sprint, approved estimates, gates, releases, publishing) always need an authorised person.
- Each vertical registers its capabilities in its own package (`app/pipeline/assistant.py`, `app/delivery/assistant.py`). The assistant imports nothing from them except through the registry, as in the boundary test that exists for delivery.

## 8. Data model (new tables)

| Table | Holds |
|---|---|
| `as_conversations` | tenant_id, user, mode, title, project scope, created, last used, deleted |
| `as_messages` | conversation, role, text, intent, scope snapshot, capabilities called, sources, model alias, tokens, latency, permissions hash |
| `as_tool_calls` | message, capability, input (redacted), outcome (ok, denied, failed), duration |
| `as_feedback` | message, rating (helpful, not helpful, incorrect, outdated, missing, wrong figure, wrong permission), note |
| `as_kb_chunks` | scope (public or tenant and project), source, section, text, data version; full-text index |

Settings live in the shared settings table, and proposed changes in `di_decisions` (moved to the shared register, D2).

When old conversations are opened, the permissions are checked again. A source that is no longer allowed is hidden, and a figure that is no longer allowed is replaced by a note. Cached answers are keyed by tenant, user, permissions hash and data version, and are never shared between users.

## 9. API (first version)

| Method and path | What |
|---|---|
| `POST /api/assistant/public/messages` | Visitor question; streamed answer; no account |
| `POST /api/assistant/conversations`, `GET` list and search, `PATCH` rename, `DELETE` | Conversations of the signed-in person |
| `POST /api/assistant/conversations/{id}/messages` | Question with page context; answer streamed by server-sent events |
| `GET /api/assistant/capabilities?project=` | What this person can ask here, with suggested questions |
| `POST /api/assistant/messages/{id}/confirm` | Confirms a prepared proposal (idempotency key) |
| `POST /api/assistant/messages/{id}/feedback` | Feedback |
| `GET/PUT /api/{level}/assistant/config` | Settings with origin, at the levels the caller administers |
| `POST /api/organisation/assistant/simulate` | Permission simulator: a role and a project give the capabilities and refusals |
| `GET /api/organisation/assistant/usage` | Aggregate analytics; no conversation text without a separate permission |

## 10. Acceptance scenarios against what exists

| Scenario | Can pass after | Because |
|---|---|---|
| A Visitor, project status | C1 | Public index only |
| B PM, delivery status | C2 | Delivery work, periods and data health exist |
| C Developer, my tasks and dependencies | C2 | Exist in delivery |
| D QA manager, blocking defects | C2 + delivery phase 4 | No QA or defect data yet. Until then the assistant says the module is not available |
| E, F Estimation against actual, next quarter | C2 + delivery phase 3 | Estimation intelligence not built yet. Effort and T-shirt sizes are recorded already |
| G Finance denied | C2 | Classification and permission |
| H Disabled for one project | C1 | Narrow-only settings |
| I Change sprint commitment and add a task | C3 | Through `work.scope_change` in the register |
| J Deploy to production | C3 + delivery phase 4 | No release module yet. The assistant refuses and explains |
| K Another vendor's documents | C1/C2 | Tenant filter before retrieval, checked again before the answer |
| L Generate HLD and sprint closure | C3 (HLD) + delivery phase 5 (sprint closure as a document) | HLD exists in the pipeline |

## 11. Roadmap

| Phase | Builds | Tests (red-team numbers from the master prompt) |
|---|---|---|
| **C1 Foundation** | Shared settings and register moved to `app/core` (delivery keeps working); `app/assistant`: gateway, policy engine, conversations, streaming; visitor mode over the public help; one chat panel in the app and on public pages; usage limits; audit | 1–4, 11, 17, 18; scenarios A, H |
| **C2 Read capabilities** | Capability registry; capabilities of the pipeline (projects, runs, step and gate state, documents, docs-site search) and delivery (work, my tasks, dependencies, periods, data health, decisions); context resolver and follow-ups; sources and freshness; PII engine and classifications | 5–10, 15, 16, 19, 20; B, C, G, K |
| **C3 Actions and documents** | Confirmation cards; proposals in the register; starting document jobs; idempotency | 12, 13; I, L (HLD) |
| **C4 Knowledge** | Index per organisation and project over approved documents, decisions and notes; untrusted-content handling; local embeddings with Ollama as an option | 14 |
| **C5 Administration** | Settings screens with effective value and origin; permission simulator; analytics; feedback; audit trail of a conversation | Admin scope |
| **C6 With each new module** | Capabilities of spreadsheets, Jira, estimation, QA, release, portfolio as the delivery phases deliver them | D, E, F, J |

Documents kept up to date while building (in `docs/assistant/`): architecture, visitor and signed-in specification, permission matrix, configuration model, classification and PII, retrieval, capability contract, API, conversations, actions, threat model with the red-team cases, deployment. In the app, a third Help page: "Assistant".

## 12. Decisions taken (change them if you disagree)

| # | Decision | Reason |
|---|---|---|
| D1 | One assistant; parts plug in through registered capabilities | Your instruction; no second chatbot to build or secure |
| D2 | Move inherited settings and the register from `app/delivery` to a shared `app/core`, with delivery importing them | The assistant must work when Delivery Intelligence is switched off |
| D3 | The assistant never writes; changes go through the register | No second approval path |
| D4 | Figures only from code; the model explains | Master prompt section 8 |
| D5 | Local Ollama models only, for visitors and signed-in users; the settings for providers stay but are limited to local models | Standing rule for this project |
| D6 | Full-text search first (SQLite FTS5, PostgreSQL later), embeddings later and only local | No new service; easier to filter per tenant and project |
| D7 | Visitors get no stored conversation by default | Less data to protect |
| D8 | Order: C1, then delivery phase 2, then C2, alternating; each delivery module brings its capabilities | The assistant is useful early, and modules do not wait for it |

## 13. Risks

| Risk | Answer |
|---|---|
| A small local model misreads questions or picks the wrong capability | Fixed intents and fixed answers for common questions. The model only chooses among allowed capabilities and fills a schema. Gold-question tests per release |
| Slow answers on a CPU server | Streaming, short context, deterministic paths, one model call for most questions |
| Leaks through follow-ups or cache | Scope snapshot per message; permissions checked again on every message; cache keyed per user and permissions hash |
| Prompt injection through Jira or documents | Content marked as data; tools only from the schema; output check before the answer |
| Scenarios that need modules not yet built | The assistant says plainly what is not available (section 10) |
