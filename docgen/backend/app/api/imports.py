"""Step 2 endpoints: live preview, Jira browse, saving a batch (starts the step), reviewing entries."""
from __future__ import annotations

import hashlib

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_actor, get_container, get_db
from app.api.schemas import EntryToggleIn, ImportCreateIn, ImportPreviewIn
from app.cache import make_key
from app.container import Container
from app.domain import master
from app.domain.jira_lists import (MAX_PER_RELEASE, issue_row as _issue, is_adhoc, kind_of, read, release_jql,  # noqa: F401
                                   safe_words, ticket_row as _row)
from app.domain.project import container_for
from app.imports.parser import MAX_LINES, parse_and_merge
from app.models import ImportBatch, ImportEntry, PipelineRun, Workspace
from app.pipeline import engine
from app.pipeline.executor import execute_stage
from app.pipeline.handlers.stage02_import import jira_hosts
from app.roles import require

router = APIRouter(prefix="/api", tags=["step 2: import"])
STAGE = 2


def _run(db: Session, run_id: str) -> PipelineRun:
    run = db.get(PipelineRun, run_id)
    if run is None:
        raise HTTPException(404, "Run not found.")
    return run


def _check_size(body: ImportPreviewIn) -> None:
    n = sum(1 for ln in body.text.splitlines() if ln.strip())
    if n > MAX_LINES:
        raise HTTPException(422, f"The list has {n} lines. Split it into imports of at most {MAX_LINES} lines.")


def _batch_out(b: ImportBatch, with_entries: bool = False) -> dict:
    out = {"id": b.id, "name": b.name, "status": b.status, "stats": b.stats, "created_at": b.created_at,
           "options": b.options, "browse_count": len(b.browse_items or [])}
    if with_entries:
        out["raw_text"] = b.raw_text
        out["browse_items"] = b.browse_items
        out["entries"] = [{
            "id": e.id, "position": e.position, "kind": e.kind, "status": e.status, "name": e.name,
            "aliases": e.aliases, "jira_key": e.jira_key, "url": e.url, "raw_values": e.raw_values,
            "lines": e.lines, "sources": e.sources, "merged_count": e.merged_count, "notes": e.notes,
            "possible_duplicate_of": e.possible_duplicate_of, "included": e.included, "files_only": e.files_only,
        } for e in b.entries]
    return out


@router.post("/runs/{run_id}/imports/preview")
async def preview(run_id: str, body: ImportPreviewIn, db: Session = Depends(get_db),
                  c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Stateless, fast parse for the live preview while the user types. Cached by input hash."""
    _run(db, run_id)
    require(db, run_id, actor, "work", "add features")
    _check_size(body)
    browse = [b.model_dump() for b in body.browse_items]
    key = make_key("import-preview", text=body.text, browse=browse, split=body.split_commas,
                   hosts=jira_hosts(c.settings), limit=c.settings.preview_similarity_limit)
    hit = c.cache.get(key)
    if hit is not None:
        return hit
    result = await c.workers.run_cpu(parse_and_merge, body.text, body.split_commas, browse,
                                     jira_hosts(c.settings), c.settings.preview_similarity_limit)
    c.cache.set(key, result, 600)
    return result


@router.get("/runs/{run_id}/imports/browse")
async def browse(run_id: str, q: str = "", release: str | None = None, limit: int = 50,
                 db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Searches Jira for features to import in Bulk import (step 2). Query: `q` (words in the summary), `release` (one of the project's quarters)
    and `limit` (1 to 100, default 50). Read only; needs Jira switched on for the project. Returns the `jql` used, `mock`, `cached` and `items`
    (the matching issues).
    """
    run = _run(db, run_id)
    ws = db.get(Workspace, run.workspace_id)
    c = container_for(c, ws)
    if "jira" not in ws.enabled_integrations:
        raise HTTPException(409, "Jira is switched off for this project. Switch it on in the project settings or paste a list.")
    if release and release not in ws.releases:
        raise HTTPException(422, f"Release {release} is not one of this project's quarters.")
    clauses = [f"({c.settings.jira_feature_jql})"]
    if release:
        clauses.append(c.settings.jira_release_jql.replace("{release}", release))
    q = q.strip()
    if q:
        clauses.append(f'summary ~ "{safe_words(q)}*"')
    jql = " AND ".join(clauses) + " ORDER BY updated DESC"
    res = await c.tools.call("jira.search", {"jql": jql, "max_results": max(1, min(limit, 100))},
                             allowed={"jira.search"})
    if not res.ok:
        raise HTTPException(502, f"Jira search failed: {res.error}")
    return {"jql": jql, "mock": res.mock, "cached": res.cached,
            "items": [_issue(i) for i in (res.data or {}).get("issues", [])]}


MAX_PER_CHUNK = 5000


def quarters_of(issue: dict) -> set[str]:
    """Quarters in the ticket's own title, else in its parent's title, else in its fix versions."""
    f = issue.get("fields", {})
    parent = ((f.get("parent") or {}).get("fields") or {}).get("summary")
    versions = " ".join(v.get("name") or "" for v in f.get("fixVersions") or [])
    return set(master.quarters(f.get("summary"), parent, versions))


@router.get("/runs/{run_id}/imports/by-release")
async def by_release(run_id: str, refresh: bool = False, db: Session = Depends(get_db),
                     c: Container = Depends(get_container)):
    """Every feature of every quarter in the workspace's scope with its stories and tasks, for the checklist. One
    quarter failing is reported on that quarter and does not hide the others."""
    run = _run(db, run_id)
    ws = db.get(Workspace, run.workspace_id)
    c = container_for(c, ws)
    if "jira" not in ws.enabled_integrations:
        raise HTTPException(409, "Jira is switched off for this project. Switch it on in the project settings or paste a list.")

    async def read_many(jqls: list[str], limit: int) -> list[dict]:
        rows = await c.workers.gather_io(read(c, j, limit, refresh) for j in jqls)
        return [r if isinstance(r, dict) else {"issues": [], "error": f"{type(r).__name__}: {r}", "mock": False,
                                               "truncated": False} for r in rows]

    found = await read_many([release_jql(c.settings, r) for r in ws.releases], MAX_PER_RELEASE)
    keys = sorted({i["key"] for r in found for i in r["issues"]})
    kids = await read_many([f"parent in ({', '.join(keys[n:n + 50])}) AND ({c.settings.jira_child_jql}) "
                            "AND issuetype not in subTaskIssueTypes() ORDER BY created ASC"
                            for n in range(0, len(keys), 50)], MAX_PER_CHUNK)
    by_parent: dict[str, list[dict]] = {}
    for i in (i for r in kids for i in r["issues"]):
        by_parent.setdefault(((i["fields"].get("parent") or {}).get("key")), []).append(_row(i))
    # tickets to list although no listed Epic contains them: in their quarter, or at the end when they have none.
    # Those of a quarter outside the workspace's scope are left out.
    listed = set(keys) | {k["key"] for rows in by_parent.values() for k in rows}
    extra = (await read_many([f"({c.settings.jira_extra_jql}) AND issuetype not in subTaskIssueTypes() "
                              "ORDER BY created ASC"], MAX_PER_CHUNK))[0] if c.settings.jira_extra_jql.strip() else \
        {"issues": [], "error": None, "truncated": False}
    loose: dict[str | None, list[dict]] = {}
    for i in extra["issues"]:
        f = i["fields"]
        if i["key"] in listed or (f.get("issuetype") or {}).get("name") == "Epic":
            continue
        parent = f.get("parent") or {}
        row = {**_row(i), "adhoc": is_adhoc(i), "parent_key": parent.get("key"),
               "parent_summary": (parent.get("fields") or {}).get("summary")}
        qs = quarters_of(i)
        for q in qs & set(ws.releases) if qs else [None]:
            loose.setdefault(q, []).append(row)
    kids.append(extra)
    return {"no_quarter": loose.get(None, []),
            "releases": [{"release": rel, "loose": loose.get(rel, []), "error": r["error"], "mock": r["mock"], "truncated": r["truncated"],
                          "items": [{**_row(i), "adhoc": is_adhoc(i), "children": by_parent.get(i["key"], [])}
                                    for i in r["issues"]]}
                         for rel, r in zip(ws.releases, found)],
            "children_error": next((r["error"] for r in kids if r["error"]), None),
            "children_truncated": any(r["truncated"] for r in kids),
            "mock": any(r["mock"] for r in found)}


@router.post("/runs/{run_id}/imports", status_code=202)
async def create_import(run_id: str, body: ImportCreateIn, db: Session = Depends(get_db),
                        c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Save the batch first (nothing pasted is ever lost), then start step 2 on it."""
    run = _run(db, run_id)
    require(db, run_id, actor, "work", "add features")
    _check_size(body)
    if not body.text.strip() and not body.browse_items:
        raise HTTPException(422, "Paste at least one feature or pick one from Jira.")
    ok, why = engine.can_start(db, run_id, STAGE)
    if not ok:
        raise HTTPException(409, why)
    browse = [b.model_dump() for b in body.browse_items]
    batch = ImportBatch(workspace_id=run.workspace_id, run_id=run_id, name=body.name, raw_text=body.text,
                        browse_items=browse, options={"split_commas": body.split_commas, **({"files_only": True} if body.files_only else {})},
                        text_sha256=hashlib.sha256(body.text.encode()).hexdigest(), status="processing")
    db.add(batch)
    db.flush()
    engine.audit(db, "import.saved", workspace_id=run.workspace_id, run_id=run_id, actor=batch.created_by,
                 batch_id=batch.id, name=batch.name, lines=len(body.text.splitlines()), browse=len(browse))
    engine.mark_running(db, run_id, STAGE, None, {"batch_id": batch.id})
    db.commit()
    ws_id = run.workspace_id
    c.jobs.submit(f"{run_id}:{STAGE}", lambda: execute_stage(c, run_id, STAGE, ws_id, None))
    return {"batch_id": batch.id, "status": "running"}


@router.get("/workspaces/{workspace_id}/imports")
def list_imports(workspace_id: str, db: Session = Depends(get_db)):
    """Lists the import batches of a project, newest first. Each has id, name, status, stats, options, created_at and browse_count."""
    if db.get(Workspace, workspace_id) is None:
        raise HTTPException(404, "Project not found.")
    rows = db.scalars(select(ImportBatch).where(ImportBatch.workspace_id == workspace_id)
                      .order_by(ImportBatch.created_at.desc())).all()
    return [_batch_out(b) for b in rows]


@router.get("/imports/{batch_id}")
def get_import(batch_id: str, db: Session = Depends(get_db)):
    """Returns one import batch with its raw pasted text, the issues picked from Jira and every parsed `entries` item (name, aliases, jira_key, url,
    status, sources, possible duplicate, included and files_only).
    """
    b = db.get(ImportBatch, batch_id)
    if b is None:
        raise HTTPException(404, "Import batch not found.")
    return _batch_out(b, with_entries=True)


@router.patch("/imports/{batch_id}/entries")
def toggle_entries(batch_id: str, body: EntryToggleIn, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """Include or exclude entries, or choose where their documents come from. Allowed until step 3 has used this batch."""
    b = db.get(ImportBatch, batch_id)
    if b is None:
        raise HTTPException(404, "Import batch not found.")
    require(db, b.run_id, actor, "work", "change the feature list")
    if b.status != "saved":
        raise HTTPException(409, f"This batch is {b.status}; only the active saved batch can be changed.")
    nxt = engine.get_stage(db, b.run_id, STAGE + 1)
    if nxt.status in ("running", "completed"):
        raise HTTPException(409, "Step 3 has already used this list. Reopen step 2 to change it.")
    entries = db.scalars(select(ImportEntry).where(ImportEntry.batch_id == batch_id,
                                                   ImportEntry.id.in_(body.entry_ids))).all()
    if len(entries) != len(set(body.entry_ids)):
        raise HTTPException(404, "Some entries were not found in this batch.")
    if body.included and any(e.status == "not_a_feature" for e in entries):
        raise HTTPException(422, "Lines that are not features cannot be included.")
    for e in entries:
        if body.included is not None:
            e.included = body.included
        if body.files_only is not None:
            e.files_only = body.files_only
    db.flush()
    included = db.scalars(select(ImportEntry).where(ImportEntry.batch_id == batch_id,
                                                    ImportEntry.included.is_(True))).all()
    b.stats = {**b.stats, "included": len(included)}
    engine.audit(db, "import.entries_toggled", run_id=b.run_id, batch_id=batch_id, count=len(entries),
                 **body.model_dump(include={"included", "files_only"}, exclude_none=True))
    db.commit()
    return {"updated": len(entries), "included_total": len(included)}
