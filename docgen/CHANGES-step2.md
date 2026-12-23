# Changes in the step 2 delivery

Replace your stage 1 folder with this one (or copy the files below over it), then:

```bash
cd backend && pip install -r requirements.txt      # adds alembic
uvicorn app.main:app --reload --port 8000           # upgrades your existing docgen.db automatically
cd ../frontend && npm install && npm run dev
```

Your existing workspaces and step 1 results are kept: the stage 1 database is stamped at the baseline
migration and then upgraded.

## New files

| File | Purpose |
|---|---|
| `backend/app/imports/parser.py` | Paste parser: lists, CSV/TSV with headers, Jira keys and links, merging, similar-name check |
| `backend/app/pipeline/handlers/stage02_import.py` | Step 2 handler with progress for each phase |
| `backend/app/api/imports.py` | Preview, Jira browse, save import, saved imports, include/exclude entries |
| `backend/app/pipeline/progress.py` | Progress reporter (activity log and current bar) |
| `backend/app/migrate.py`, `backend/alembic.ini`, `backend/migrations/` | Alembic migrations 0001 (stage 1 baseline) and 0002 (step 2 and progress) |
| `backend/tests/test_import_parser.py`, `test_stage2_api.py`, `test_migrations_streaming.py` | 16 new tests |
| `frontend/src/stages/Stage02Import.tsx` | Step 2 screen: paste, file, reuse, Jira picker, live preview, results |
| `frontend/src/components/ProgressPanel.tsx` | Progress bar, current activity, elapsed time, activity log |
| `frontend/src/components/EntriesTable.tsx` | Filterable entries table with include checkboxes |
| `frontend/src/useRunStream.ts` | Live updates over Server-Sent Events (replaces `useRun.ts`) |

## Changed files

| File | Change |
|---|---|
| `backend/app/models.py` | `ImportBatch`, `ImportEntry`, `StageEvent`; `StageRun.inputs` and `.progress`; all times stored as UTC |
| `backend/app/db.py` | `UTCDateTime` type, so the browser no longer shows times shifted by the IST offset |
| `backend/app/container.py` | Runs migrations instead of `create_all` |
| `backend/app/pipeline/engine.py` | Step inputs, `reopen()` (later finished steps become stale), clearer "finish step N first" message |
| `backend/app/pipeline/executor.py`, `context.py` | Start, finish and failure events; `ctx.progress()`, `ctx.token_meter()`; LLM calls appear in the log |
| `backend/app/pipeline/handlers/stage01_workspace.py` | Progress for each source and model check |
| `backend/app/llm/providers/*.py`, `router.py`, `prompts/runner.py` | Optional `on_tokens` callback; Ollama streams its reply so token counts show live |
| `backend/app/api/runs.py`, `schemas.py` | SSE endpoint `/runs/{id}/events`, reopen endpoint, step inputs |
| `backend/app/tools/mock.py` | Jira search mock returns sample features with MOCK keys |
| `backend/app/config.py`, `.env.example` | `JIRA_FEATURE_JQL`, `JIRA_RELEASE_JQL` |
| `frontend/src/App.tsx`, `api.ts`, `types.ts`, `styles.css` | Step 2 wiring, live connection indicator, progress styles |
| `frontend/src/components/Stepper.tsx` | Shows the percentage of a running step |
| `frontend/src/stages/Stage01Workspace.tsx` | Uses the live progress panel instead of a spinner |

## API added

| Method | Path | |
|---|---|---|
| GET | `/api/runs/{run_id}/events` | Server-Sent Events: `run` snapshots and `stage_event` log lines |
| POST | `/api/runs/{run_id}/stages/{no}/reopen` | Make a finished step editable again |
| POST | `/api/runs/{run_id}/imports/preview` | Parse without saving (live preview) |
| GET | `/api/runs/{run_id}/imports/browse?q=&release=` | Search Jira for features |
| POST | `/api/runs/{run_id}/imports` | Save an import and start step 2 |
| GET | `/api/workspaces/{id}/imports` | Saved imports, for reuse |
| GET | `/api/imports/{batch_id}` | Import with its entries |
| PATCH | `/api/imports/{batch_id}/entries` | Include or exclude entries |
