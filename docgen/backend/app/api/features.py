"""Steps 3-5: resolving features, choosing actions, choosing documents."""
from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_actor, get_container, get_db
from app.container import Container
from app.domain.docsite import inspect_location, slug
from app.domain import catalog, files_only, master
from app.domain.documents import missing_dependencies
from app.domain.project import for_run
from app.domain.runs import add_feature
from app.domain.features import feature_out, features, in_scope
from app.domain.issues import jira_keys, jira_url, read_issues
from app.domain.jira_lists import safe_words, search_issues
from app.imports.parser import canon_name
from app.models import CustomDocumentType, Feature, ImportEntry, MasterFeature, PipelineRun, StageRun, Workspace
from app.pipeline import engine, rewrite
from app.pipeline.handlers.stage13_generate import refresh_overview
from app.pipeline.handlers.stage03_resolve import find_in_jira
from app.pipeline.handlers.stage04_actions import docs_repo
from app.pipeline.handlers.stage05_documents import existing_codes, prepare, recommendations, recommended_codes
from app.roles import require

router = APIRouter(prefix="/api/runs/{run_id}", tags=["steps 3-5: features"])
WAITING = "awaiting_review"


def _feature(db: Session, run_id: str, fid: str) -> Feature:
    f = db.get(Feature, fid)
    if f is None or f.run_id != run_id:
        raise HTTPException(404, "Feature not found.")
    return f


def _editable(db: Session, run_id: str, stage_no: int, actor: str) -> None:
    if db.get(PipelineRun, run_id) is None:
        raise HTTPException(404, "Run not found.")
    require(db, run_id, actor, "work", "change this step")
    try:
        engine.require_status(db, run_id, stage_no, WAITING)
    except engine.EngineError as e:
        raise HTTPException(409, str(e)) from e


def _documents_editable(db: Session, run_id: str, actor: str) -> None:
    """The choice of documents can be changed at any time after step 5 ran: no source and no requirement depends on it."""
    if engine.get_stage(db, run_id, 5).status in ("completed", "stale"):
        require(db, run_id, actor, "work", "change this step")
        if busy := db.scalar(select(StageRun.stage_no).where(StageRun.run_id == run_id, StageRun.status == "running")):
            raise HTTPException(409, f"Step {busy} is working. Change the documents when it has finished.")
        return
    _editable(db, run_id, 5, actor)


def _documents_changed(db: Session, c: Container, run_id: str, before: dict[str, list[str]], actor: str) -> None:
    changed = [f for f in features(db, run_id) if f.id in before and set(before[f.id]) != set(f.documents or [])]
    for f in changed:
        rewrite.change_selection(db, f, before[f.id])
        refresh_overview(db, run_id, f.id, for_run(c, db, run_id).settings.docs_features_path)
    if changed and engine.get_stage(db, run_id, 5).status == "completed":
        rewrite.outdate_documents(db, run_id, actor)


def _chosen(db: Session, run_id: str) -> dict[str, list[str]]:
    return {f.id: list(f.documents or []) for f in features(db, run_id)}


@router.get("/features")
def list_features(run_id: str, db: Session = Depends(get_db)):
    """Lists the features of the run with their Jira match, chosen action, chosen documents and uploaded files, as set in Parse and resolve (step
    3), Action per feature (step 4) and Document selection (step 5). Also returns `document_types`, the document catalogue of the run.
    """
    if db.get(PipelineRun, run_id) is None:
        raise HTTPException(404, "Run not found.")
    out = []
    cat = catalog.for_run(db, run_id)
    for f in features(db, run_id):
        d = feature_out(f)
        existing = existing_codes(f)
        d["files"] = [{"id": s.id, "title": s.title, "doc_type": s.doc_type, "size": s.size} for s in files_only.uploads(db, f.id)]
        d["dependency_problems"] = missing_dependencies(f.documents or [], existing, cat.by_code) if f.documents else {}
        out.append(d)
    return {"features": out, "document_types": cat.types}


# ------------------------------------------------------------------ step 3

class ResolveIn(BaseModel):
    action: Literal["pick", "set_key", "issues", "manual", "exclude", "include"]
    key: str | None = Field(default=None, pattern=r"^[A-Za-z][A-Za-z0-9]{1,9}-\d{1,7}$")
    keys: list[Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9]{1,9}-\d{1,7}$")]] = Field(default=[], max_length=100)   # for "issues"
    name: str | None = Field(default=None, max_length=300)


@router.get("/features/{fid}/issues")
async def possible_issues(run_id: str, fid: str, q: str = Query(max_length=200), refresh: bool = False,
                          db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Epics and tickets whose title has these words, to tick the ones that belong to the feature."""
    _feature(db, run_id, fid)
    if len(safe_words(q)) < 2:
        raise HTTPException(422, "Enter at least one word to search for.")
    ws = db.get(Workspace, db.get(PipelineRun, run_id).workspace_id)
    if "jira" not in ws.enabled_integrations:
        raise HTTPException(409, "Jira is switched off for this project. Switch it on in the project settings.")
    found = await search_issues(for_run(c, db, run_id), q, refresh)
    if found["error"] and not found["epics"] and not found["tickets"]:
        raise HTTPException(502, f"Jira search failed: {found['error']}")
    return found


@router.post("/features/{fid}/resolve")
async def resolve(run_id: str, fid: str, body: ResolveIn, db: Session = Depends(get_db),
                  c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Settles how one feature is matched to Jira during Parse and resolve (step 3). Body: `action` (pick a candidate, set_key, issues for several
    keys, manual to keep it by name only, exclude or include), `key`/`keys` (Jira keys) and `name`. Reads the issues from Jira; nothing is
    written to Jira. Returns the updated feature.
    """
    _editable(db, run_id, 3, actor)
    f = _feature(db, run_id, fid)
    if body.action in ("pick", "set_key", "issues"):
        keys = [k.upper() for k in (body.keys if body.action == "issues" else [body.key] if body.key else [])]
        if not keys:
            raise HTTPException(422, "Give the Jira key.")
        if body.action == "pick" and keys[0] not in {x["key"] for x in f.candidates}:
            raise HTTPException(422, f"{keys[0]} is not one of the candidates. Use 'Enter a key' instead.")
        for o in features(db, run_id):
            if o.id != f.id and o.resolution == "resolved" and (same := set(keys) & set(jira_keys(o))):
                raise HTTPException(409, f"{', '.join(sorted(same))} already belongs to the feature '{o.name}'. Leave it out here, "
                                         "or exclude one of the two features, so it is not documented twice.")
        fields, problems = await read_issues(c, keys, (body.name or "").strip() or f.input_label)
        if problems:
            raise HTTPException(422, " ".join(problems))
        if fields["jira_issues"] and (o := next((o for o in features(db, run_id) if o.id != f.id and not o.jira_key
                and o.resolution in ("resolved", "manual") and canon_name(o.name or "") == canon_name(fields["name"])), None)):
            raise HTTPException(409, f"Another feature of this run is also named '{o.name}'. Give this one its own name.")
        for k, v in fields.items():
            setattr(f, k, v)
        f.resolution, f.files_only = "resolved", False
        f.notes = [n for n in f.notes if n != files_only.NOTE]
        picked = [i["key"] for i in f.jira_issues]
        asked = ("No issue has exactly", "No Jira issue matches", "Jira issues have exactly")   # answered now
        f.notes = [*(n for n in f.notes if not any(x in n for x in asked)), f"{actor} chose {len(picked)} Jira issues: {', '.join(picked)}." if picked else
                   f"{actor} {'entered' if body.action == 'set_key' else 'picked'} {f.jira_key}."]
    elif body.action == "manual":
        name = (body.name or f.name or f.input_label or "").strip()
        if not name:
            raise HTTPException(422, "Give the feature a name.")
        f.name, f.resolution, f.jira_key, f.jira_issues = name, "manual", None, []
        m = master.find(db, db.get(PipelineRun, run_id).workspace_id, None, name)
        if m and m.jira_issues:
            m.jira_issues = []   # looking up again must not bring the issues back
        f.notes = [*f.notes, f"{actor} kept this feature by name, without a Jira issue."]
    elif body.action == "exclude":
        f.resolution = "excluded"
        f.notes = [*f.notes, f"{actor} excluded this feature."]
    else:  # include again
        f.resolution = "resolved" if jira_keys(f) and f.name else ("manual" if f.name else "unmatched")
    db.flush()
    files_only.keep(db, f)
    master.link_run(db, run_id)   # remembered at once, so looking up again keeps the choice
    engine.audit(db, "feature.resolved", run_id=run_id, actor=actor, feature_id=fid, choice=body.action,
                 key=f.jira_key, **({"keys": jira_keys(f)} if f.jira_issues else {}))
    db.commit()
    return feature_out(f)


class FilesOnlyIn(BaseModel):
    feature_ids: list[str] | None = Field(default=None, max_length=5000)   # None: every feature of the run
    files_only: bool


@router.put("/features/files-only")
async def set_files_only(run_id: str, body: FilesOnlyIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Use uploaded files instead of Jira and Confluence, or Jira and Confluence again: for some features or all. In step 3 or in step 6."""
    if db.get(PipelineRun, run_id) is None:
        raise HTTPException(404, "Run not found.")
    require(db, run_id, actor, "work", "change where the documents come from")
    no = next((n for n in (3, 6) if engine.get_stage(db, run_id, n).status == WAITING), None)
    if no is None:
        raise HTTPException(409, "This can be changed while step 3 or step 6 is open. Open one of them with 'Change this step'.")
    everyone = [f for f in (features(db, run_id) if no == 3 else in_scope(db, run_id)) if f.resolution != "excluded"]
    chosen = everyone if body.feature_ids is None else [_feature(db, run_id, i) for i in dict.fromkeys(body.feature_ids)]
    todo = [f for f in chosen if f.files_only != body.files_only]
    undecided = []
    if body.files_only:
        for f in todo:
            files_only.switch_on(db, f)
    elif todo:
        undecided = await _back_to_jira(db, for_run(c, db, run_id), run_id, todo, final=no == 6)
    db.flush()
    if no == 3:
        master.link_run(db, run_id)
    engine.audit(db, "features.files_only" if body.files_only else "features.jira", run_id=run_id, actor=actor, features=[f.name or f.input_label for f in todo][:50], count=len(todo))
    db.commit()
    return {"changed": len(todo), "undecided": undecided, "discover_again": no == 6 and not body.files_only and bool(todo)}


async def _back_to_jira(db: Session, c: Container, run_id: str, todo: list[Feature], final: bool) -> list[str]:
    """Looks the features up as step 3 does. `final`: step 3 is over, so one without a certain match keeps its name only. Returns those."""
    ws = db.get(Workspace, db.get(PipelineRun, run_id).workspace_id)
    wanted = []
    for f in todo:
        m = db.get(MasterFeature, f.master_id) if f.master_id else None
        key = next((e.jira_key for e in db.scalars(select(ImportEntry).where(ImportEntry.id.in_(f.entry_ids or []))) if e.jira_key), None) or (m.jira_key if m else None)
        wanted.append((f.name or f.input_label, key, [i["key"] for i in m.jira_issues or []] if m else []))
    on = "jira" in ws.enabled_integrations
    found = await c.workers.gather_io(find_in_jira(c, None if name == key else name, key, issues) for name, key, issues in wanted) if on else [None] * len(todo)
    taken = {k for o in features(db, run_id) if o not in todo for k in jira_keys(o)}
    undecided = []
    for f, (_, key, _), res in zip(todo, wanted, found):
        if not on:
            res = {"resolution": "manual", "notes": ["Kept by name: Jira is switched off for this project."]}
        elif isinstance(res, BaseException):
            res = {"resolution": "unmatched", "notes": [f"Jira could not be read: {res}"]}
        if same := taken & set(jira_keys({"jira_key": res.get("jira_key"), "jira_issues": res.get("jira_issues")})):
            res = {"resolution": "unmatched", "notes": [f"{', '.join(sorted(same))} already belongs to another feature of this run."]}
        if res["resolution"] != "resolved" and on:
            undecided.append(f.name or f.input_label)
            if final:
                res = {"resolution": "manual", "notes": [*res.get("notes", []), "Kept by name. Choose its Jira issues in step 3."]}
        f.files_only = False
        for k, v in files_only.NO_JIRA.items():
            setattr(f, k, res.get(k) or v)
        f.name, f.resolution, f.notes = res.get("name") or f.name, res["resolution"], res.get("notes", [])
        f.mock = bool(res.get("mock"))
        if f.jira_key and not f.mock:
            f.url = jira_url(c.settings, f.jira_key)
        if f.resolution == "unmatched":
            f.jira_key = None if not key else f.jira_key
        taken |= set(jira_keys(f))
        files_only.keep(db, f)
    return undecided


# ------------------------------------------------------------------ step 4

class ActionsIn(BaseModel):
    feature_ids: list[str] = Field(min_length=1)
    action: Literal["create", "update", "skip"]
    acknowledge: bool = False


@router.patch("/features/actions")
def set_actions(run_id: str, body: ActionsIn, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """Sets the action (create, update or skip) for several features during Action per feature (step 4). Body: `feature_ids`, `action` and
    `acknowledge` (accept a warning about the choice). A changed action clears the chosen documents. Returns `updated`, the count changed.
    """
    _editable(db, run_id, 4, actor)
    changed = []
    for fid in body.feature_ids:
        f = _feature(db, run_id, fid)
        if f.resolution not in ("resolved", "manual"):
            continue
        if f.action != body.action:
            f.documents, f.doc_mode = [], None  # step 5 recomputes defaults for the new action
        f.action, f.action_ack = body.action, body.acknowledge
        changed.append(fid)
    engine.audit(db, "feature.action", run_id=run_id, actor=actor, features=changed, choice=body.action,
                 acknowledged=body.acknowledge)
    db.commit()
    return {"updated": len(changed)}


class ExistingIn(BaseModel):
    path: str | None = Field(default=None, max_length=500)  # None: "this feature has no existing documentation"


@router.post("/features/{fid}/existing-docs")
async def set_existing(run_id: str, fid: str, body: ExistingIn, db: Session = Depends(get_db),
                       c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Confirm or correct where a feature's existing documentation lives."""
    _editable(db, run_id, 4, actor)
    f = _feature(db, run_id, fid)
    repo = docs_repo(for_run(c, db, run_id).settings)
    if body.path is None:
        f.existing_docs = {"status": "not_found", "detail": f"{actor} confirmed there is no existing documentation.",
                           "candidates": f.existing_docs.get("candidates", [])}
        if f.action == "update":
            f.action, f.action_ack = "create", False
    else:
        if not repo:
            raise HTTPException(409, "This project has no documentation repository. Set it in the project settings.")
        path = body.path.strip("/")
        parent = path.rsplit("/", 1)[0] if "/" in path else ""
        listing = await c.tools.call("git.list_dir", {"repo": repo, "path": parent})
        entry = next((e for e in (listing.data or {}).get("entries", []) if e["path"] == path), None) if listing.ok else None
        if entry is None:
            raise HTTPException(422, f"{path} was not found in {repo}.")
        docs = await inspect_location(c.tools, repo, entry)
        f.existing_docs = {"status": "found", "confirmed": True, "match": {**entry, "confidence": 1.0,
                                                                           "method": f"confirmed by {actor}"},
                           "documents": docs, "candidates": f.existing_docs.get("candidates", []),
                           "mock": listing.mock, "detail": f"{actor} confirmed {path}."}
    f.action_ack = False
    engine.audit(db, "feature.existing_docs", run_id=run_id, actor=actor, feature_id=fid, path=body.path)
    db.commit()
    return feature_out(f)


# ------------------------------------------------------------------ step 5

class DocumentsIn(BaseModel):
    feature_ids: list[str] = Field(min_length=1)
    mode: Literal["all", "recommended", "custom"]
    documents: list[str] | None = None
    add_dependencies: bool = False


@router.put("/features/documents")
def set_documents(run_id: str, body: DocumentsIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Chooses which documents to write for several features in Document selection (step 5). Body: `feature_ids`, `mode` (all, recommended or
    custom), `documents` (document codes, for custom) and `add_dependencies` (also add documents the chosen ones depend on). Returns, per feature
    id, the chosen `documents` and any `dependency_problems`.
    """
    _documents_editable(db, run_id, actor)
    before = _chosen(db, run_id)
    if body.mode == "custom" and body.documents is None:
        raise HTTPException(422, "List the documents for a custom selection.")
    cat = catalog.for_run(db, run_id)
    bad = set(body.documents or []) - set(cat.codes)
    if bad:
        raise HTTPException(422, f"Unknown document codes {sorted(bad)}.")
    out = {}
    for fid in body.feature_ids:
        f = _feature(db, run_id, fid)
        if f.action not in ("create", "update"):
            continue
        if not f.recommendations:
            f.recommendations = recommendations(f, cat, master.is_topic(db, f))
        docs = (cat.standard(f.documents) if body.mode == "all" else
                recommended_codes(f, cat) if body.mode == "recommended" else
                [cd for cd in cat.codes if cd in (body.documents or [])])
        if body.add_dependencies:
            while True:
                miss = missing_dependencies(docs, existing_codes(f), cat.by_code)
                extra = {m for ms in miss.values() for m in ms}
                if not extra:
                    break
                docs = [cd for cd in cat.codes if cd in set(docs) | extra]
        f.doc_mode, f.documents = body.mode, docs
        out[fid] = {"documents": docs, "dependency_problems": missing_dependencies(docs, existing_codes(f), cat.by_code)}
    _documents_changed(db, c, run_id, before, actor)
    engine.audit(db, "feature.documents", run_id=run_id, actor=actor, features=list(out), mode=body.mode)
    db.commit()
    return out


class SelectionIn(BaseModel):
    add: list[str] = Field(default=[], max_length=200)      # ids in the feature master
    remove: list[str] = Field(default=[], max_length=200)   # ids of this run's features


@router.put("/features/selection")
async def select_features(run_id: str, body: SelectionIn, db: Session = Depends(get_db),
                          c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Choose which features of the master this run documents. A feature taken out is set to Skip."""
    _editable(db, run_id, 5, actor)
    masters = [m for i in dict.fromkeys(body.add) if (m := db.get(MasterFeature, i))]
    ws_id = db.get(PipelineRun, run_id).workspace_id
    if len(masters) < len(set(body.add)) or any(m.workspace_id != ws_id for m in masters):
        raise HTTPException(404, "A feature is no longer in the feature list. Reload the page.")
    out = [_feature(db, run_id, fid) for fid in body.remove]
    if not masters and not {f.id for f in in_scope(db, run_id)} - {f.id for f in out}:
        raise HTTPException(422, "Keep at least one feature in the run.")
    for f in out:
        f.action = "skip"
    cat = catalog.for_run(db, run_id)
    for m in masters:
        f = await add_feature(c, db, run_id, m)
        prepare(f, cat, master.is_topic(db, f))
    engine.audit(db, "features.selected", run_id=run_id, actor=actor, added=[m.name for m in masters],
                 removed=[f.name for f in out])
    db.commit()
    return {"added": len(masters), "removed": len(out)}


# ------------------------------------------------------------------ document types added by users

class SectionIn(BaseModel):
    title: str = Field(min_length=2, max_length=120)
    guidance: str = Field(min_length=5, max_length=2000)


class DocumentTypeIn(BaseModel):
    title: str = Field(min_length=3, max_length=80)
    audience: str = Field(default="product and engineering teams", min_length=3, max_length=200)
    sections: list[SectionIn] = Field(min_length=1, max_length=12)
    needs_code: bool = False
    select: bool = True   # also select it for every feature in this run
    feature_id: str | None = None   # add it for this feature only; `select` is then ignored

    @field_validator("title", "audience")
    @classmethod
    def _strip(cls, v: str) -> str:
        return " ".join(v.split())


@router.post("/document-types", status_code=201)
def add_document_type(run_id: str, body: DocumentTypeIn, db: Session = Depends(get_db), c: Container = Depends(get_container),
                      actor: str = Depends(get_actor)):
    """Add a document type to the workspace while choosing documents. Later runs can use it too."""
    _documents_editable(db, run_id, actor)
    before = _chosen(db, run_id)
    ws_id = db.get(PipelineRun, run_id).workspace_id
    if body.feature_id and body.feature_id not in {f.id for f in in_scope(db, run_id)}:
        raise HTTPException(404, "Feature not found in this run.")
    cat = catalog.for_workspace(db, ws_id)
    base = slug(body.title)
    if not base:
        raise HTTPException(422, "Use letters or numbers in the title.")
    if any(t["title"].casefold() == body.title.casefold() for t in cat.types):
        raise HTTPException(409, f"A document type named '{body.title}' already exists.")
    code = next((c for c in catalog.CUSTOM_CODES if c not in cat.by_code), None)
    if code is None:
        raise HTTPException(409, "This project has reached the limit of added document types.")
    file_name = f"{base}.md"
    if file_name in cat.file_names.values():
        file_name = f"{base}-{code.lower()}.md"
    db.add(CustomDocumentType(workspace_id=ws_id, code=code, title=body.title, file_name=file_name,
                              audience=body.audience, sections=[s.model_dump() for s in body.sections],
                              needs_code=body.needs_code, optional=bool(body.feature_id), created_by=actor))
    for f in in_scope(db, run_id):
        f.recommendations = [*f.recommendations, {"code": code, "recommended": not body.feature_id,
                                                  "reason": f"Added by {actor}."}]
        if f.id == body.feature_id if body.feature_id else body.select or f.doc_mode == "all":
            f.documents = [*f.documents, code]
    _documents_changed(db, c, run_id, before, actor)
    engine.audit(db, "document_type.added", workspace_id=ws_id, run_id=run_id, actor=actor, code=code,
                 title=body.title, sections=len(body.sections), feature_id=body.feature_id)
    db.commit()
    return catalog.for_workspace(db, ws_id).by_code[code]


@router.delete("/document-types/{code}")
def remove_document_type(run_id: str, code: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Archive an added type: it can no longer be selected. Documents already generated from it are kept."""
    _documents_editable(db, run_id, actor)
    before = _chosen(db, run_id)
    ws_id = db.get(PipelineRun, run_id).workspace_id
    t = db.scalar(select(CustomDocumentType).where(CustomDocumentType.workspace_id == ws_id,
                                                   CustomDocumentType.code == code, CustomDocumentType.active.is_(True)))
    if t is None:
        raise HTTPException(404, "Only document types added in this project can be removed.")
    t.active = False
    for f in features(db, run_id):
        f.documents = [c for c in f.documents or [] if c != code]
        f.recommendations = [r for r in f.recommendations or [] if r["code"] != code]
    _documents_changed(db, c, run_id, before, actor)
    engine.audit(db, "document_type.removed", workspace_id=ws_id, run_id=run_id, actor=actor, code=code, title=t.title)
    db.commit()
    return {"removed": code}
