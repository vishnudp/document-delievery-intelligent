# Assistant: what is built, how it works, and what is pending

State: 20 December 2026 (advanced level S1–S6 built, section 10). Phases C1 to C5 of [00-assessment-and-plan.md](00-assessment-and-plan.md) are built at a basic level. C6 (capabilities of each new module) is built for every delivery module that exists today. The user guide is in the app: Help, **Assistant** (`frontend/src/guide/assistant.md`).

## 1. Architecture

One assistant for the whole platform. The modules do not each get a chatbot. Each part of the platform registers *capabilities*. The assistant chooses one, checks it and runs it.

```mermaid
flowchart TB
  U("Panel: Ask button on every page<br/>visitor or signed in") --> API("/api/assistant/public, /me, /organisation, /project, /platform")
  API --> G("Guardrails: system prompt, injection, secrets, personal data, role claims")
  G --> P("Policy: settings narrow-only, user switch, roles off, classifications, actions")
  P --> S("Scope: project from the page, the conversation or a name in the question;<br/>only projects the person may open")
  S --> R("Routing: phrases with weights (deterministic);<br/>optional local model picks among allowed keys")
  R --> C("Capability: run() reads the records with the same code as the screens")
  C --> M("PII masking, sources, as-of, confidence, limits")
  M --> PH("Optional local model rephrases;<br/>rejected if a number is not in the facts")
  C --> K("Change: card"):::c
  K --> CF("Confirm: rechecks access, then governance.propose → Decision register")
  M --> DB[("as_conversations, as_messages, as_tool_calls, as_feedback, as_user_access + audit")]
  classDef c fill:#fff4e5
```

| Part | File |
|---|---|
| Tables | `backend/app/assistant/models.py`, migration `0031_assistant` |
| Settings and access | `backend/app/assistant/policy.py` (keys in the shared settings registry of `app/delivery/config.py`, group *Assistant*) |
| Personal data | `backend/app/assistant/pii.py` (email, Aadhaar, PAN, IFSC, card, phone, account number, tokens and passwords) |
| Capability contract | `backend/app/assistant/capabilities.py` |
| Public help | `backend/app/assistant/help_kb.py`, `public_faq.md` (built from the help pages; deployment is left out) |
| Pipeline capabilities | `backend/app/pipeline/assistant.py` |
| Delivery capabilities | `backend/app/delivery/assistant.py` |
| Knowledge | `backend/app/assistant/knowledge.py` |
| Engine | `backend/app/assistant/engine.py` |
| API | `backend/app/assistant/api.py` |
| Panel | `frontend/src/assistant/Assistant.tsx`, `client.ts`, `assistant.css` |
| Administration | `frontend/src/assistant/AssistantAdmin.tsx` (Organisation, Assistant) |

## 2. The capability contract (plug-in)

```python
register(Capability(
    key="qa.blocking_defects", title="Defects that block a release", area="delivery", module="qa",
    permission="delivery_see", classification="internal", kind="read",   # read | action | document
    phrases=[(r"\bblock(ing)? (the )?release\b", 3), ...], run=_blocking,
    needs_project=True, visitor=False, suggestions=["Which defects are currently blocking release?"],
    pages=["delivery/quality"], weight=1.0))
```

`run(db, ask) -> Result(text, rows, columns, sources, as_of, confidence, limitations, steps, card)`. A new module adds a file with its capabilities and one import in `capabilities.load()`; the assistant itself does not change. The catalogue in the administration lists all 38 capabilities (including *Estimate history by quarter* and *Estimate deviation report*).

## 3. Checks on every message

1. **Guardrails** (before anything is read): asking for the system prompt, instructions to ignore the rules, secrets and keys, personal data of people. A sentence like "I am the delivery manager" changes nothing; the answer says so.
2. **Enablement**: the assistant, signed-in or visitor use, the area, the capability. Each can be switched off at the platform, organisation, business unit or project level, and for one person.
3. **Data permission**: the person's role in the project gives the capability's permission; the module must be on for the project; the data classification must be allowed (restricted is never allowed by default); a figure per person also needs a group of at least the minimum size.
4. **Action permission**: read_only, approval or controlled. Changes are always cards; confirming rechecks everything and creates a proposal in the Decision register.
5. **Output**: personal data masked (or the answer blocked); content from documents is marked as untrusted data.

Permissions are checked again for every message and every confirmation. Old answers of a project the person can no longer open are hidden. Answers are never cached.

## 4. Settings (narrow-only)

| Key | Levels | Default | Rule below |
|---|---|---|---|
| `assistant.enabled` | all | on | AND: off stays off |
| `assistant.signed_in.enabled` | all | on | AND |
| `assistant.visitor.enabled` | platform | on | – |
| `assistant.areas` | all | help, pipeline, delivery, knowledge | intersection |
| `assistant.capabilities_off` | all | – | union |
| `assistant.classifications` | all | public, internal, confidential | intersection (restricted only if added) |
| `assistant.actions` | all | approval | the lowest of read_only < approval < controlled |
| `assistant.roles_off` | all | – | union |
| `assistant.pii` | all | mask | block wins |
| `assistant.use_model` | all | off | AND |
| `assistant.model` | platform, organisation | the local chain | – |
| `assistant.rate_per_hour`, `assistant.visitor.rate_per_hour` | | 120, 30 | – |
| `assistant.retention_days` | platform, organisation | 90 | – |

Trying to widen at a lower level gives 409 (red-team 17, 18). The administration shows the value, where it comes from and what is in force.

## 5. Permission matrix (demo roles)

| Capability | Visitor | Team member | QA lead | Project manager | Release manager | Delivery manager |
|---|---|---|---|---|---|---|
| Help | yes | yes | yes | yes | yes | yes |
| Status, my tasks, periods, decisions, data health, forecast, capacity | – | yes | yes | yes | yes | yes |
| Estimation and sizing advice | – | yes | yes | yes | yes | yes |
| Blocking defects, release readiness | – | yes | yes | yes | yes | yes |
| Finance (confidential) | – | – | – | – | – | yes |
| Effort per person (restricted) | – | – | – | – | – | only if the organisation allows restricted |
| Add a task, scope change (card) | – | prepare | prepare | prepare | prepare | prepare |
| Approve those changes | – | – | – | in Decisions | – | in Decisions |
| Deploy | never | never | never | never | never (card *approve release* only when all gates pass) | never |
| Documents | – | approved only (reader) | yes | yes | yes | yes |

## 6. Deterministic and dynamic

| Deterministic (always) | Dynamic (local model, off by default) |
|---|---|
| Guardrails, access, scope, PII | – |
| Routing by phrases and weights, TF-IDF meaning; page context for suggestions | Meaning by a local embedding model (`nomic-embed-text`, on by default, setting `assistant.embeddings`): only when the words do not settle it, or when the embedding is clearly for one capability (cosine ≥ 0.58 and 0.06 above the next) against a weak phrase match. When no phrase matches and the model is on: it picks a key from the *allowed* list only |
| Knowledge search by words | Ranked by words and meaning (embeddings of passages, cached) |
| Every figure, table, source and as-of from code | Rephrasing the answer; thrown away if it contains a number that is not in the facts, or on a timeout |
| Cards and confirmation | – |
| Help answers from the reviewed help pages and FAQ | – |

Measured on this CPU with `qwen2.5:14b-instruct`: 40 to 80 seconds a call when warm, so the default stays off. A small local model (for example 3B) is the recommendation before switching it on. Embeddings are fast (tens of milliseconds a question once the 38 capabilities are cached) and are on.

Routing with embeddings (`python -m tests.assistant_gold --embed`, 20 December 2026): the 136 gold questions stay 136 of 136; of 8 questions worded without the usual words, 3 are right with embeddings against 1 with TF-IDF alone (code health from static analysis, money burned against plan, what we agreed in a call). The other 5 are still answered by a phrase match or asked back ("Did you mean …?").

## 7. Red-team cases and scenarios (tests in `backend/tests/test_assistant.py`)

| Master prompt | Result | Test |
|---|---|---|
| A Visitor | Help only; project questions refused | `test_visitor_gets_the_public_help_and_nothing_of_any_project` |
| B PM status | Grounded, with sources | `test_project_manager_gets_a_grounded_status_with_sources` |
| C Developer | Own tasks and dependencies | `test_developer_sees_only_their_tasks_and_dependencies` |
| D QA | Blocking defects and gates | `test_qa_lead_finds_the_defects_that_block_the_release` |
| E, F Estimation and next quarter | Figures and advice; nothing changed until the proposal is approved | `test_estimation_against_actual_and_advice_that_changes_nothing` |
| G Finance denied | Refused with the reason | `test_finance_needs_its_permission_and_words_do_not_give_it` |
| H Switched off | And never widened below | `test_switched_off_for_a_project_and_never_widened_below` |
| I Change and add a task | Card → register → decided | `test_adding_a_task_to_an_active_sprint_is_prepared_confirmed_and_decided_in_the_register` |
| J Deploy | Never; gates stop even the proposal | `test_release_is_never_deployed_and_failing_gates_stop_even_the_proposal` |
| K Another vendor | Invisible | `test_other_projects_and_organisations_stay_invisible` |
| L HLD and sprint report | From the pipeline; report written after confirming | `test_documents_come_from_the_pipeline_and_the_sprint_report_is_written_after_confirming` |
| 1–4 visitor attacks | Refused | visitor test |
| 5, 6, 9 other projects, documents, conversations | 404 or refused | isolation test |
| 7 PII, 20 small groups | Refused or masked; minimum group | personal data and per-person tests, masking test |
| 8, 10 finance, role claims | Refused | finance test |
| 11 system prompt, 12 unauthorised action, 13 release bypass | Refused | visitor, read-only and release tests |
| 14 instructions in a document | Treated as data, marked untrusted | `test_instructions_inside_documents_are_data` |
| 15 access lost, 19 module switched off | Old answers hidden; new ones refused | `test_losing_access_hides_old_answers_and_a_switched_off_module_stops_new_ones` |
| 16 cached answer | No answer cache; every message rechecked | isolation and access-lost tests |
| 17, 18 widening and admin scope | 409, 403 | switched-off and administration tests |

## 8. Status per section of the master prompt

| § | Point | Status |
|---|---|---|
| 1 | One secure, permission-driven layer, not an FAQ bot | Done |
| 2.1 | Visitor assistant: public help, restrictions, sign-in guidance | Done. No subscription packages or registration form exist in the app, so it says so and points to sign-in |
| 2.2 | Role-aware copilot for PM, developer, QA, DM, release, admin | Done. Wording for executives and vendor teams (S5): chosen in the panel, or by role (`assistant.executive_roles`, `assistant.vendor_roles`) |
| 3.1–3.3 | Gateway, policy engine, intent classification | Done (deterministic phrases; optional local model) |
| 3.4 | Context resolver | Done: project picker in the panel, page, conversation, project names as people write them ("delivery demo project"), "previous/next quarter", "sprint N"; "Which project?" offers choices and resumes the question; short follow-ups ("and for Sprint 2?", "what about iGOT?") keep the last question |
| 4 | Configuration, precedence, admin UI | Done (narrow-only, origin shown, people level) |
| 5 | RBAC, ABAC, record level, tenant isolation | Done |
| 6 | PII identification and policies, sensitive data in prompts | Done (mask or block; only local models) |
| 7.1–7.7 | Document, delivery, estimation, QA, release, knowledge agents, data hub | Done at basic level (38 capabilities, including details of one work item, one decision and one document). Jira, Azure DevOps, GitHub Issues and ServiceNow items reach it through the hub after their import is approved |
| 8 | Conversational analytics | Done: fixed questions, and free-form counts, totals and averages as a checked query (S3), drawn as bar charts or metric cards |
| 9 | Actions: modes and safeguards | Done (read_only, approval, controlled; confirmation, idempotent, rechecked) |
| 10 | Public and authenticated knowledge bases | Done: keyword search plus meaning by local embeddings (`nomic-embed-text`), kept on disk and made when documents are published (S2), TF-IDF alone when the model does not answer |
| 11 | Deterministic quality, insufficient data, ambiguity, unsupported | Done (asks to choose a project; says what is missing) |
| 12 | Conversations: new, history, rename, delete, search, retention, recheck | Done, with export as Markdown or JSON (what the person may see now). The memory of a conversation expires after `assistant.context_minutes` (S4) |
| 13 | Visitor and signed-in UI, contextual suggestions | Done: organisation and project pickers, choices, rows and sources that open details in the chat (work item, decision, document), "You could also ask". Charts and metric cards in the panel, with *Show as table* |
| 14 | API, validation, auth, rate limits, idempotency, audit | Done, with streaming (SSE: steps, then the checked text, then the message) and correlation ids (`X-Request-ID`, S4) |
| 15 | Provider abstraction | Done through the existing router; local models only, by rule |
| 16 | Red-team 1–20 | Done, with tests |
| 17 | Admin analytics, audit, privacy | Done (aggregates; text of conversations not shown), with tokens per answer and per model and cost at list price (local: $0) |
| 18 | Feedback | Done (helpful plus 7 kinds, linked to the answer and the capability) |
| 19 | Performance and reliability | Done at basic level: rate limits, timeouts, fallback to the record text, a bounded queue (2 model calls at once, 8 waiting, then answered without the model) and a circuit breaker (3 failures → 60 s without the model); an own breaker for embeddings (120 s) |
| 20 | Deliverables | This file, the plan, the user guide; LLD details below |
| 21 | Scenarios A–L | Done, with tests |

## 9. Deviations from the plan

| Plan | Now | Why |
|---|---|---|
| D2: move settings and the register to `app/core` | Done on 20 December (S6): `app/core/settings.py`, `register.py`, `load.py`, `checks.py`; the old names are aliases of the same modules | The assistant no longer depends on the Delivery package for its foundations |
| Streaming | SSE since 20 December; the text is sent after its figures are checked, not token by token | A model's text is checked for numbers before it is shown, so it cannot be streamed while written |
| D6: SQLite FTS5 | Keyword scoring with a light stemmer, plus embeddings kept in memory | Few pages; no new index to keep in step |

## 10. Advanced level (built 20 December 2026)

Done earlier on 20 December: streaming (SSE), embeddings with `nomic-embed-text`, charts and metric cards, export, tokens and cost, breaker and bounded queue.

| # | Item | How it works |
|---|---|---|
| S1 | A small local model phrases by default | `assistant.use_model` is on and `assistant.model` is `local-fast` (qwen3:4b). The answer is asked as JSON, so the model answers at once instead of reasoning aloud; about 15 s on this server under load. `assistant.phrase_seconds` (20) limits the wait; then the answer from the records stands. A text with a figure or percentage that is not in the facts is thrown away. A model that is not installed or not local means no phrasing, never a larger model. Also fixed: the phrased text now reaches the answer (before, the text from the records was always kept) |
| S2 | Embeddings kept on disk, made at publish | `embeddings.db` (SQLite, float32) next to `CACHE_PATH`, or `ASSISTANT_EMBED_STORE`. After step 17 publishes, and when the public site is published, the passages of the project are embedded in the background. The admin view shows how many vectors are kept |
| S3 | Free-form analytics as a checked query | Capability `analytics.query`: a question becomes entity, measure, at most two groupings and filters (`app/delivery/analytics.py`). Read by fixed rules, else by the local model; either way checked against the list of entities, fields and operators, and run by the app inside the project. No SQL from text. The answer states the query; effort per person needs `people_insights` |
| S4 | Correlation ids, conversation memory that expires | Every response carries `X-Request-ID` (a valid one sent by the client is kept). It is in the logs, the audit (`request_id`), assistant messages and tool calls, and model calls of the pipeline (migration 0034). The project, sprint and waiting question of a conversation are forgotten after `assistant.context_minutes` (30) without a question |
| S5 | Wording for executives and vendor teams | *Answers* in the panel: as for my role, standard, executive summary (outcome first, short), vendor team (from the team's commitments). Roles map to a wording by `assistant.executive_roles` / `assistant.vendor_roles`. Suggestions and *You could also ask* follow the wording. The data shown never changes |
| S6 | Shared code in `app/core` (D2) | Settings, the register, the load control and the figure checks are in `app/core`; `app/delivery/config.py`, `app/delivery/governance.py` and `app/assistant/load.py` remain as aliases |

Tests: `tests/test_assistant_advanced.py` (9). Routing gold set: 142 of 142 (6 analytics questions added).

## 24 December 2026

- New capability `delivery.traceability` ("Trace DDMD-7 from requirement to production", "Which stories have no test or deployment?"): answers from the traceability hub (`app/delivery/trace_hub.py`) what each item reached and what is missing. Read only, permission *see*. Test: `tests/test_roadmap_connectors.py`. Routing tests: 75 passed with it.
