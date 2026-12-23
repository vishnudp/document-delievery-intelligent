"""Projects: overview, settings, master prompt, and the features Jira has for a quarter."""
from __future__ import annotations

import re
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_actor, get_container, get_db
from app.auth import visible, workable
from app.container import Container
from app.domain import catalog, jira_lists, master, project, public_site, swagger
from app.domain.delete_project import delete_rows
from app.domain.project import ProjectSettings
from app.domain.storage import delete_run_files
from app.models import DocumentVersion, LLMCall, MasterFeature, PipelineRun, PromptVersion, Tenant, Workspace
from app.pipeline import engine
from app.roles import require
from app.tenancy import month
from app.tools.factory import SUPPORTED_INTEGRATIONS

router = APIRouter(prefix="/api/projects", tags=["projects"])


def get_project(db: Session, ws_id: str) -> Workspace:
    ws = db.get(Workspace, ws_id)
    if ws is None:
        raise HTTPException(404, "Project not found.")
    return ws


@router.get("/overview")
def overview(request: Request, db: Session = Depends(get_db)):
    """What each project holds, for the list of projects."""
    feats = dict(db.execute(select(MasterFeature.workspace_id, func.count()).where(MasterFeature.category == "product")
                            .group_by(MasterFeature.workspace_id)).all())
    held = select(PipelineRun.workspace_id, func.count(func.distinct(
        func.coalesce(DocumentVersion.master_id, DocumentVersion.feature_id) + ":" + func.coalesce(
            DocumentVersion.doc_key, DocumentVersion.code))), func.max(DocumentVersion.created_at)).join(
        PipelineRun, PipelineRun.id == DocumentVersion.run_id).group_by(PipelineRun.workspace_id)
    docs = {r[0]: r[1:] for r in db.execute(held)}
    works, mine = workable(request), visible(request)
    if mine - works:       # a reader only knows of approved documents
        ok = {r[0]: r[1:] for r in db.execute(held.where(DocumentVersion.status.in_(("approved", "published"))))}
        docs = {w: d for w, d in docs.items() if w in works} | {w: d for w, d in ok.items() if w not in works}
    return {"projects": {w: {"features": feats.get(w, 0), "documents": docs.get(w, (0, None))[0], "latest_at": docs.get(w, (0, None))[1]}
                         for w in db.scalars(select(Workspace.id)) if w in mine}}


class ArchiveIn(BaseModel):
    archived: bool


@router.post("/{ws_id}/archive")
def archive(ws_id: str, body: ArchiveIn, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """An archived project keeps everything; it is only left out of the lists."""
    ws = get_project(db, ws_id)
    require(db, ws_id, actor, "settings", "archive this project")
    ws.archived = body.archived
    engine.audit(db, "workspace.archived" if body.archived else "workspace.restored", workspace_id=ws_id, actor=actor)
    db.commit()
    return {"archived": ws.archived}


@router.delete("/{ws_id}")
async def delete_project(ws_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container),
                         actor: str = Depends(get_actor)):
    """Delete a project for good: features, runs, documents, settings, prompt and files. Pages that were already
    published are not touched. Runs on the event loop without waiting, so no step can start in between."""
    ws = get_project(db, ws_id)
    require(db, ws_id, actor, "delete_project", "delete this project")
    runs = list(db.scalars(select(PipelineRun.id).where(PipelineRun.workspace_id == ws_id)))
    if c.jobs.busy(runs):
        raise HTTPException(409, "A step of this project is still running. Delete the project when it has finished.")
    name = ws.name
    used = int(db.scalar(select(func.sum(func.coalesce(LLMCall.input_tokens, 0) + func.coalesce(LLMCall.output_tokens, 0)))
                         .where(LLMCall.run_id.in_(runs), LLMCall.at >= month(), LLMCall.cache_hit.is_(False))) or 0)
    if used:       # its records go, what it used this month still counts
        t, now = db.get(Tenant, ws.tenant_id), f"{month():%Y-%m}"
        t.deleted_usage = {now: (t.deleted_usage or {}).get(now, 0) + used}
        db.flush()
    db.expunge_all()
    delete_rows(db, ws_id)
    engine.audit(db, "workspace.deleted", workspace_id=ws_id, actor=actor, name=name, runs=len(runs))
    db.commit()
    for run_id in runs:
        delete_run_files(run_id)
    public_site.remove(c.settings, ws_id, public_site.paths(db))
    return {"deleted": ws_id}


# ------------------------------------------------------------------ settings

FIELDS = [k for k in ProjectSettings.model_fields if k not in project.NOT_IN_ENV]


def _settings(c: Container, ws: Workspace) -> dict:
    own = ProjectSettings(**(ws.settings or {}))
    now = project.effective(c.settings, own)
    live = {n: not i.mock for n, i in c.tools.integrations().items()}
    return {"own": own.model_dump(), "defaults": {k: getattr(c.settings, k) for k in FIELDS},
            "effective": {k: getattr(now, k) for k in FIELDS},
            "connections": [{"name": n, "live": live.get(n, False),
                             "address": {"jira": c.settings.jira_base_url, "confluence": c.settings.confluence_base_url}.get(n)}
                            for n in SUPPORTED_INTEGRATIONS]}


@router.get("/{ws_id}/settings")
def get_settings(ws_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Returns a project's settings: `own` (what the project set), `defaults` (from the server), `effective` (what the steps use) and `connections`
    (Jira, Confluence, GitHub and others, with whether each is live).
    """
    return _settings(c, get_project(db, ws_id))


@router.put("/{ws_id}/settings")
def put_settings(ws_id: str, body: ProjectSettings, db: Session = Depends(get_db), c: Container = Depends(get_container),
                 actor: str = Depends(get_actor)):
    """Replaces a project's settings (needs the settings permission). The body is the full settings object as `own` from the settings endpoint
    returns it, for example Jira queries, quarters, repositories and portals. The change is written to the audit log. Returns the settings as the
    get endpoint does.
    """
    ws = get_project(db, ws_id)
    require(db, ws_id, actor, "settings", "change the project settings")
    if any(re.match(r"[0-9a-f]{8}-", r.sign_in or "") and not r.sign_in.startswith(f"{ws.id[:8]}-") for p in body.portals for r in p.roles):
        raise HTTPException(422, "A role uses the sign-in of another project. Sign in again for this project.")
    before, ws.settings = ws.settings, {k: v for k, v in body.model_dump().items() if v is not None and v != []}
    engine.audit(db, "workspace.settings", workspace_id=ws_id, actor=actor, before=before, after=ws.settings)
    db.commit()
    return _settings(c, ws)


class CheckIn(BaseModel):
    settings: ProjectSettings
    release: str = Field(pattern=r"^Q[1-9]\d?$")


@router.post("/{ws_id}/settings/check-jira")
async def check_jira(ws_id: str, body: CheckIn, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """What the queries on the form find for one quarter, before they are saved."""
    get_project(db, ws_id)
    s = project.effective(c.settings, body.settings)
    jql = jira_lists.release_jql(s, body.release)
    found = await jira_lists.read(c, jql, 100, refresh=True)
    return {"jql": jql, "error": found["error"], "mock": found["mock"], "count": len(found["issues"]), "more": found["truncated"],
            "examples": [{"key": i["key"], "name": i["fields"].get("summary")} for i in found["issues"][:5]]}


class SwaggerIn(BaseModel):
    url: str = Field(min_length=8, max_length=1000)


@router.post("/{ws_id}/settings/check-swagger")
async def check_swagger(ws_id: str, body: SwaggerIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """What a Swagger link gives, before it is saved."""
    get_project(db, ws_id)
    require(db, ws_id, actor, "settings", "change the project settings")
    try:
        meta = swagger.summarize(await swagger.read(body.url, c.settings.swagger_private_hosts))
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    return {"name": meta["name"], "operations": meta["request_count"]}


# ------------------------------------------------------------------ features of a quarter, from Jira

async def jira_features(c: Container, db: Session, ws: Workspace, release: str, refresh: bool) -> dict:
    if "jira" not in ws.enabled_integrations:
        raise HTTPException(409, "Jira is switched off for this project. Switch it on in the project settings.")
    if release not in ws.releases:
        raise HTTPException(422, f"{release} is not one of this project's quarters.")
    found = await jira_lists.read(c, jira_lists.release_jql(project.container_for(c, ws).settings, release),
                                  jira_lists.MAX_PER_RELEASE, refresh)
    if found["error"]:
        raise HTTPException(502, f"Jira could not be read: {found['error']}")
    return found


@router.get("/{ws_id}/jira-features")
async def list_jira_features(ws_id: str, release: str, refresh: bool = False, db: Session = Depends(get_db),
                             c: Container = Depends(get_container)):
    """Lists the Jira features of one quarter of the project, read from Jira. Query: `release` (a quarter of the project, for example Q3) and
    `refresh` (bypass the cache). Each item has key, name, status, `adhoc`, `in_list` (already in the feature master) and `documented`. Read
    only.
    """
    ws = get_project(db, ws_id)
    found = await jira_features(c, db, ws, release, refresh)
    have = {m.jira_key: m.id for m in db.scalars(select(MasterFeature).where(
        MasterFeature.workspace_id == ws_id, MasterFeature.jira_key.is_not(None)))}
    written = set(db.scalars(select(DocumentVersion.master_id).where(DocumentVersion.master_id.in_(have.values())))) if have else set()
    return {"mock": found["mock"], "truncated": found["truncated"], "items": [
        {"key": i["key"], "name": i["fields"].get("summary"), "status": (i["fields"].get("status") or {}).get("name"),
         "adhoc": jira_lists.is_adhoc(i), "in_list": i["key"] in have, "documented": have.get(i["key"]) in written}
        for i in found["issues"]]}


class JiraAddIn(BaseModel):
    release: str
    keys: list[str] = Field(min_length=1, max_length=jira_lists.MAX_PER_RELEASE)


@router.post("/{ws_id}/jira-features", status_code=201)
async def add_jira_features(ws_id: str, body: JiraAddIn, db: Session = Depends(get_db), c: Container = Depends(get_container),
                            actor: str = Depends(get_actor)):
    """Put these Jira features in the project's feature list. Returns all of them, also those already in it."""
    ws = get_project(db, ws_id)
    require(db, ws_id, actor, "work", "change the feature list")
    names = {i["key"]: i["fields"].get("summary") for i in (await jira_features(c, db, ws, body.release, False))["issues"]}
    if missing := [k for k in body.keys if not names.get(k)]:
        raise HTTPException(409, f"Jira no longer lists {', '.join(missing[:5])} in {body.release}. Load the list again.")
    known = {k for k in body.keys if master.find(db, ws_id, k, None)}
    ids = [master.ensure(db, ws_id, k, names[k], "product", actor, [body.release]).id for k in dict.fromkeys(body.keys)]
    engine.audit(db, "master.added_from_jira", workspace_id=ws_id, actor=actor, release=body.release, keys=body.keys)
    db.commit()
    return {"ids": ids, "added": len(ids) - len(known)}


# ------------------------------------------------------------------ master prompt

class PromptIn(BaseModel):
    text: str = Field(min_length=10, max_length=project.MASTER_CHARS)
    documents: dict[str, str] = Field(default={}, max_length=60)
    sections: dict[str, dict[str, Annotated[str, Field(max_length=4000)]]] = Field(default={}, max_length=60)


def _prompt(c: Container, db: Session, ws: Workspace) -> dict:
    t = c.prompts.get(project.PROMPT_ID)
    rows = list(db.scalars(select(PromptVersion).where(PromptVersion.workspace_id == ws.id).order_by(PromptVersion.version.desc())))
    cat = catalog.for_workspace(db, ws.id)
    before, after = c.prompts.system_for(t, ws.platform, "\0").split("\0")
    now = rows[0] if rows else None
    return {"version": now.version if now else 0, "default": t.master, "text": (now.text if now else None) or t.master,
            "documents": (now.documents if now else {}) or {}, "sections": (now.sections if now else {}) or {}, "fixed": {"before": before.strip(), "after": after.strip()},
            "limit": project.MASTER_CHARS, "history": [{"version": r.version, "text": r.text or t.master, "documents": r.documents, "sections": r.sections or {}, "created_by": r.created_by,
                         "created_at": r.created_at} for r in rows],
            "document_types": [{"key": cat.doc_key(x["code"]), "title": x["title"],
                                "code": x["code"], "sections": [{"key": s["key"], "title": s["title"], "guidance": s["guidance"], "diagram": s.get("diagram"), "table": s.get("table")} for s in cat.specs[x["code"]] if s["llm"]]}
                               for x in cat.types if any(s["llm"] for s in cat.specs[x["code"]])]}


@router.get("/{ws_id}/prompt")
def get_prompt(ws_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Returns the project's writing prompt used by the Generation engine (step 13): the current `text` and version, the default text, per-document
    and per-section instructions, the fixed parts before and after it, the character `limit`, the version `history` and the document types with
    their sections.
    """
    return _prompt(c, db, get_project(db, ws_id))


@router.put("/{ws_id}/prompt")
def put_prompt(ws_id: str, body: PromptIn, db: Session = Depends(get_db), c: Container = Depends(get_container),
               actor: str = Depends(get_actor)):
    """Save the prompt as a new version. Documents that exist are not touched."""
    ws = get_project(db, ws_id)
    require(db, ws_id, actor, "settings", "change the master prompt")
    default = c.prompts.get(project.PROMPT_ID).master
    text = None if body.text.strip() == default else body.text.strip()
    docs = {k: v.strip() for k, v in body.documents.items() if v.strip()}
    cat = catalog.for_workspace(db, ws_id)
    if bad := set(docs) - {cat.doc_key(x) for x in cat.by_code}:
        raise HTTPException(422, f"Unknown document type: {', '.join(sorted(bad))}.")
    if long := [k for k, v in docs.items() if len(v) > 10_000]:
        raise HTTPException(422, f"The instructions for {', '.join(long)} are longer than 10000 characters.")
    secs = project.changed_sections(body.sections, {cat.doc_key(x): cat.specs[x] for x in cat.by_code})
    now = project.current_prompt(db, ws_id)
    if (now.text if now else None, now.documents if now else {}, (now.sections if now else {}) or {}) != (text, docs, secs):
        db.add(PromptVersion(workspace_id=ws_id, version=(now.version if now else 0) + 1, text=text, documents=docs, sections=secs, created_by=actor))
        engine.audit(db, "prompt.saved", workspace_id=ws_id, actor=actor, version=(now.version if now else 0) + 1)
        db.commit()
    return _prompt(c, db, ws)
