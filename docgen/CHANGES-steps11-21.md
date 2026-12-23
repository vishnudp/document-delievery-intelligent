# Changes for steps 11 to 21

## New backend files
- `app/domain/`: `code.py` (endpoint/model/call extraction for Express, Nest, FastAPI, Flask, Spring), `openapi.py`, `diagrams.py`, `evidence.py`, `docspecs.py`, `docbuild.py`, `storage.py`, `validate_docs.py`, `publication.py`, `monitor.py`
- `app/pipeline/handlers/stage11_analysis.py` … `stage21_monitor.py` (registered in `handlers/__init__.py`)
- `app/api/documents.py`, `app/api/publication.py`, `app/scheduler.py`
- `app/prompts/templates/documents.section.json`, `gap.classify.json`
- `app/tools/mock_code.py` (mock repositories and docs repo); GitHub write tools in `app/tools/github.py`
- `migrations/versions/0004_steps11_to_21.py`: analyses, document versions, publications, source change events
- Tests: `tests/test_steps11_21.py`, `tests/test_analysis_units.py`, `tests/flow.py` (44 tests in total)

## Changed backend files
- `app/models.py`, `app/config.py`, `.env.example` (new settings below)
- `app/db.py`: SQLite WAL mode and a 30 s lock timeout
- `app/prompts/guard.py`, `registry.py`: numbers and URL paths in a statement must appear in its cited sources
- `app/pipeline/stages.py`: modes, gates, roles and send-back targets for steps 11 to 21
- `app/api/workflow.py`: Gate F approval starts publishing; approval blockers listed
- `app/main.py`: new routers, optional monitor scheduler
- Step 4/5 handlers: reuse presets from earlier update runs

## Frontend
- New screens `src/stages/Stage11Analysis.tsx` … `Stage21Monitor.tsx`, plus `AnalysisView.tsx`, `components/Documents.tsx`, `MarkdownView.tsx`, `useLoad.ts`
- `StagePlaceholder.tsx` removed; `App.tsx`, `api.ts`, `types.ts`, `styles.css` updated
- New dependencies: `marked` 15.0.4, `dompurify` 3.2.3

## Progress on screen
- Per-item board for every long step (feature, document, diagram, file) showing waiting / working / done / needs attention, with the current sub-step ("section 2 of 3: Who uses it")
- Live token count while the local model writes, bar percentage, elapsed time, activity log, and a "still working" hint after 20 s of silence

## New settings
`ANALYSIS_MAX_FILES`, `ARCHITECTURE_REVIEW_REQUIRED`, `DOCUMENT_SOURCE_CHARS`, `GENERATION_FEATURE_CONCURRENCY`, `STORAGE_DIR`, `MERMAID_CLI`, `MERMAID_PUPPETEER_CONFIG`, `RENDER_CONCURRENCY`, `DOCS_REPO`, `DOCS_BASE_BRANCH`, `MONITOR_INTERVAL_MINUTES`

## Upgrade
Restart the backend: migration 0004 is applied on startup. Run `npm install` in `frontend` for the two new packages.
