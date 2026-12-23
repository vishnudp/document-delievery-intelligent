# Changes in the steps 3-10 delivery

Replace your folder with this one, then:

```bash
cd backend && pip install -r requirements.txt   # adds pypdf and python-docx
uvicorn app.main:app --reload --port 8000        # migration 0003 runs automatically; existing data is kept
cd ../frontend && npm install && npm run dev
```

Optional: install `tesseract` (OCR for images in Confluence and Jira) and `Pillow` (only used to build the mock
diagram image). New `.env` settings: `DOCS_REPO`, `DOCS_FEATURES_PATH`, `ANALYSIS_BRANCH_POLICY`,
`REQUIREMENT_CHUNK_CHARS`, `REQUIREMENT_FEATURE_CONCURRENCY`.

## What each step does

| Step | What happens | What you do |
|---|---|---|
| 3 Parse and resolve | Each imported entry is looked up in Jira in parallel. Keys are fetched; names are searched (one exact title resolves it). Entries pointing to the same issue are merged. | Pick a match, enter a key, keep by name, or exclude. |
| 4 Action per feature | Looks for existing docs in the docs-site repository and proposes Update or Create. | Change actions, confirm or correct the docs location. Update without verified docs, or Create over existing docs, needs explicit acknowledgement. |
| 5 Document selection | Create: all 10. Update: recommended documents, each with a reason. Document dependencies are checked. | All, Recommended, or choose. "Add the required documents" fixes dependency gaps. |
| 6 Source discovery | Jira issue, stories, linked issues, attachments; Confluence pages linked from Jira (Verified) or matching by title (Suggested) and their attachments; latest relevant branch and commit per repository. | Add repositories and Postman collections, include or exclude sources, choose branches when asked, acknowledge missing sources with a reason. |
| 7 Gate A | Freezes everything into a source baseline with a fingerprint and commit SHAs. | Documentation lead approves, requests changes (back to 6) or rejects (back to 3). |
| 8 Extract and normalize | Reads Jira, Confluence HTML, PDF, Word, images (OCR) and Postman into citable sections such as `D3#2`. Changes since Gate A are flagged. | Check items marked "Check it". |
| 9 Requirement consolidation | LLM map-reduce per feature, in parallel. | Pick a model, retry failed features. |
| 10 Gate B | Requirement baseline for review. | Product reviewer accepts, rejects, edits wording, decides every conflict, approves. |

## Protection against invented content

* Every requirement must cite snippet ids that were actually supplied, and must quote its evidence word for word.
  The guard checks the quote against the cited snippet and sends the model its errors to correct; a batch that
  still fails is dropped and reported, never stored.
* The merge step can only group candidates and report conflicts. A merged requirement keeps the exact wording of
  one of its own candidates, so the model cannot introduce new text at that stage.
* Conflicting values (for example 5 vs 15 minutes) are kept side by side until a reviewer decides.
* Reviewer edits keep the model's original wording on record.

## Live progress

On top of the progress bar, live token count and activity log from step 2, long steps now show an item board:
one row per feature or source with Waiting, Working, Done, Needs attention or Failed, and what it is doing
("reading sources, batch 2 of 5"). Continue starts the next automatic step straight away (except step 6, where
you add repositories first).

## Roles

Members and roles per workspace: administrator, documentation lead, technical reviewer, product reviewer,
read only. The workspace creator gets every role. Gate A needs a documentation lead or administrator; Gate B
also accepts a product reviewer. Every decision is recorded with the person, role, comment and baseline.

## New files

Backend: `app/domain/` (documents, docsite, branches, postman, extract, expectations, baselines, features),
`app/pipeline/handlers/stage03`–`stage10`, `app/pipeline/validators.py`, `app/roles.py`,
`app/api/{features,sources,outputs,workflow,members}.py`, `app/tools/mock_data.py`,
`app/prompts/templates/requirements.{extract,consolidate}.json`, `migrations/versions/0003_steps3_to_10.py`,
`tests/fake_llm.py`, `tests/test_steps3_10.py`.

Frontend: `components/{StageShell,GatePanel,SnippetPeek,People}.tsx`, `stages/Stage03Resolve.tsx` to
`Stage10GateB.tsx`, `stages/RequirementsView.tsx`, `stages/useFeatures.ts`.

Changed: `models.py`, `engine.py` (waiting-for-input state, confirm, gate return paths), `stages.py`, `guard.py`
(quote check), tools for Jira, Confluence and GitHub, `ProgressPanel.tsx` (item board), `App.tsx`, `api.ts`,
`types.ts`, `styles.css`.
