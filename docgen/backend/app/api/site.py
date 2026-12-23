"""The project's documents as a documentation site: what it contains, and a search in the text."""
from __future__ import annotations

import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.auth import logo_url
from app.api.deps import get_actor, get_db
from app.api.projects import get_project
from app.auth import is_reader
from app.domain import catalog, menu, site_versions
from app.models import DocumentVersion, MasterFeature, PipelineRun, Tenant, Workspace
from app.pipeline import engine
from app.roles import can, require

router = APIRouter(prefix="/api/projects/{ws_id}/site", tags=["docs site"])
D = DocumentVersion
def _versions(db: Session, ws_id: str, *more) -> dict[tuple[str, str], list]:
    """(feature, document key) -> its versions in all runs, newest first."""
    q = select(D.id, D.run_id, D.master_id, D.feature_id, D.code, D.doc_key, D.title, D.version, D.status, D.created_at, *more).join(
        PipelineRun, PipelineRun.id == D.run_id).where(PipelineRun.workspace_id == ws_id)
    out: dict[tuple[str, str], list] = {}
    for r in db.execute(q.order_by(D.version.desc(), D.created_at.desc())):
        out.setdefault((r.master_id or r.feature_id, r.doc_key or r.code), []).append(r)
    return out


def _pages(db: Session, ws_id: str, approved: bool, *more) -> list:
    """The version of every document that the docs site shows (app/domain/site_versions.py). `approved`: to a reader or the public."""
    project = site_versions.project_mode(db.get(Workspace, ws_id))
    own = dict(db.execute(select(MasterFeature.id, MasterFeature.site_versions).where(MasterFeature.workspace_id == ws_id)).all())
    # a document of a run that belongs to no feature of the list cannot be chosen, so it follows the newest version
    return [r for (fid, key), rows in _versions(db, ws_id, *more).items()
            if (r := site_versions.pick(rows, project if fid in own else "latest", own.get(fid), key, approved))]


def on_site(db: Session, ws_id: str) -> set[str]:
    """The versions that the team sees in the docs site."""
    return {r.id for r in _pages(db, ws_id, False)}


def readable(db: Session, ws_id: str) -> set[str]:
    """The versions that a reader may open."""
    return {r.id for r in _pages(db, ws_id, True)}


def _summary(content: dict) -> str | None:
    """The first thing the overview says about the feature."""
    for s in content.get("sections", []):
        for b in s.get("blocks", []):
            text = _plain(b.get("text") or "")
            if s.get("llm") and b.get("type") == "para" and text and text != "UNKNOWN":
                return text if len(text) <= 320 else text[:320].rsplit(" ", 1)[0] + "…"
    return None


@router.get("")
def site(ws_id: str, request: Request, approved: bool = False, db: Session = Depends(get_db)):
    """Returns the docs site of a project: its features in menu order, each with its documents (key, title, version, path, diagrams) and a summary.
    Query: `approved` (true shows only approved versions, as readers see them; readers always get this).
    """
    return build_site(db, ws_id, approved or is_reader(request))


def build_site(db: Session, ws_id: str, approved: bool) -> dict:
    ws = get_project(db, ws_id)
    t = db.get(Tenant, ws.tenant_id)
    cat = catalog.for_workspace(db, ws_id)
    order = {c: i for i, c in enumerate([*cat.shown, *(x for x in cat.by_code if x not in cat.shown)])}
    masters = {m.id: m for m in db.scalars(select(MasterFeature).where(MasterFeature.workspace_id == ws_id))}
    feats: dict[str, dict] = {}
    diagrams = 0
    pages = _pages(db, ws_id, approved, D.content["path"].as_string().label("path"), func.json_array_length(D.diagrams).label("drawn"))
    overview = {r.id: r.master_id or r.feature_id for r in pages if r.code == "A"}
    for r in pages:
        fid, m = r.master_id or r.feature_id, masters.get(r.master_id)
        f = feats.setdefault(fid, {"id": fid, "name": m.name if m else r.title.split(":")[0], "category": m.category if m else "product",
                                   "jira_key": m.jira_key if m else None, "releases": m.releases if m else [], "parent_id": m.parent_id if m else None, "summary": None,
                                   "updated_at": r.created_at, "documents": []})
        n = r.drawn or 0
        diagrams += n
        f["documents"].append({"id": r.id, "run_id": r.run_id, "key": r.doc_key or r.code, "code": r.code,
                               "title": cat.by_code.get(r.code, {}).get("title", r.title), "version": r.version, "status": r.status,
                               "path": r.path, "updated_at": r.created_at, "diagrams": n})
        f["updated_at"] = max(f["updated_at"], r.created_at)
    for vid, content in db.execute(select(D.id, D.content).where(D.id.in_(overview))):
        feats[overview[vid]]["summary"] = _summary(content or {})
    for f in feats.values():
        f["documents"].sort(key=lambda d: order.get(d["code"], 99))
    place = {m.id: i for i, m in enumerate(menu.ordered(masters.values()))}
    at = lambda f: (place.get(f["id"], len(place)), f["name"].casefold())  # noqa: E731
    for f in feats.values():
        f["place"] = place.get(f["id"], len(place))
    newest = {at: rows[0].id for at, rows in _versions(db, ws_id).items() if at[0] in masters}
    return {"waiting": 0 if approved else len(set(newest.values()) - {r.id for r in pages}),
            "organisation": {"name": t.name, "logo": logo_url(t)},
            "project": {k: getattr(ws, k) for k in ("id", "name", "platform", "description", "docs_site_url")},
            "features": sorted(feats.values(), key=at),
            "empty": sorted(({"id": m.id, "name": m.name, "category": m.category, "parent_id": m.parent_id, "place": place[m.id]} for m in masters.values() if m.id not in feats),
                            key=at),
            "totals": {"features": sum(1 for f in feats.values() if f["category"] == "product"),
                       "topics": sum(1 for f in feats.values() if f["category"] != "product"),
                       "documents": sum(len(f["documents"]) for f in feats.values()), "diagrams": diagrams}}


class MenuItem(BaseModel):
    id: str
    parent_id: str | None = None


class MenuIn(BaseModel):
    items: list[MenuItem] = Field(max_length=5000)


@router.put("/menu")
def put_menu(ws_id: str, body: MenuIn, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """Order of the features in the docs site, and the feature each one stands under."""
    get_project(db, ws_id)
    require(db, ws_id, actor, "work", "arrange the docs site")
    try:
        menu.arrange(db, ws_id, [(i.id, i.parent_id) for i in body.items])
    except menu.MenuError as e:
        raise HTTPException(422, str(e)) from e
    engine.audit(db, "site.arranged", workspace_id=ws_id, actor=actor, features=len(body.items))
    db.commit()
    return {"saved": len(body.items)}


# ------------------------------------------------------------------ which version is shown

@router.get("/versions")
def get_versions(ws_id: str, feature_id: str | None = None, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """Every document with its versions, what was chosen, and what the team and the readers see because of it."""
    ws = get_project(db, ws_id)
    require(db, ws_id, actor, "see", "see the versions of documents")
    cat, project = catalog.for_workspace(db, ws_id), site_versions.project_mode(ws)
    order = {cat.doc_key(c): i for i, c in enumerate(cat.shown)}
    brief = lambda v: v and {"id": v.id, "run_id": v.run_id, "version": v.version, "status": v.status}  # noqa: E731
    docs: dict[str, list] = {}
    masters = {m.id: m for m in db.scalars(select(MasterFeature).where(MasterFeature.workspace_id == ws_id))}
    for (fid, key), rows in _versions(db, ws_id).items():
        if fid not in masters or (feature_id and fid != feature_id):
            continue
        own = masters[fid].site_versions or {}
        choice = (own.get("documents") or {}).get(key)
        docs.setdefault(fid, []).append({
            "key": key, "title": cat.by_code.get(rows[0].code, {}).get("title", rows[0].title),
            "choice": choice if choice == site_versions.HIDDEN or any(v.id == choice for v in rows) else None,
            "versions": [{**brief(v), "created_at": v.created_at} for v in rows],
            "team": brief(site_versions.pick(rows, project, own, key, False)), "readers": brief(site_versions.pick(rows, project, own, key, True))})
    return {"mode": project, "may_change": "site" in can(db, ws_id, actor),
            "features": [{"id": m.id, "name": m.name, "mode": (m.site_versions or {}).get("mode"), "documents": sorted(docs[m.id], key=lambda d: order.get(d["key"], 99))}
                         for m in menu.ordered(masters.values()) if m.id in docs]}


class ProjectVersionsIn(BaseModel):
    mode: Literal["chosen", "latest", "approved"]


@router.put("/versions")
def put_versions(ws_id: str, body: ProjectVersionsIn, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """Chooses which document versions the project's docs site shows (needs the site permission). Body: `mode` (chosen: versions picked by hand,
    latest, or approved). Switching to chosen keeps what is shown now. Returns every document with its versions and what is shown.
    """
    ws = get_project(db, ws_id)
    require(db, ws_id, actor, "site", "choose the versions of the docs site")
    before = site_versions.project_mode(ws)
    if body.mode == site_versions.CHOSEN != before:      # what is shown now stays until somebody chooses another version
        have = _versions(db, ws_id)
        for m in db.scalars(select(MasterFeature).where(MasterFeature.workspace_id == ws_id)):
            if not (m.site_versions or {}).get("mode"):
                m.site_versions = site_versions.pin(m.site_versions, before, {key: rows for (fid, key), rows in have.items() if fid == m.id})
    ws.site_versions = {"mode": body.mode}
    engine.audit(db, "site.versions", workspace_id=ws_id, actor=actor, mode=body.mode)
    db.commit()
    return get_versions(ws_id, None, db, actor)


class FeatureVersionsIn(BaseModel):
    mode: Literal["chosen", "latest", "approved", "hidden"] | None = None      # None: as the project
    documents: dict[str, str] = Field(default_factory=dict, max_length=100)      # document key -> version id or "hidden"


@router.put("/versions/{mid}")
def put_feature_versions(ws_id: str, mid: str, body: FeatureVersionsIn, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """Chooses the document versions the docs site shows for one feature (needs the site permission). `mid` is the feature master id. Body: `mode`
    (chosen, latest, approved, hidden, or null to follow the project) and `documents` (document key to version id, or "hidden"). Returns the
    feature's documents with their versions and what is shown.
    """
    get_project(db, ws_id)
    require(db, ws_id, actor, "site", "choose the versions of the docs site")
    m = db.get(MasterFeature, mid)
    if m is None or m.workspace_id != ws_id:
        raise HTTPException(404, "Feature not found.")
    have = _versions(db, ws_id)
    for key, choice in body.documents.items():
        if choice != site_versions.HIDDEN and not any(v.id == choice for v in have.get((mid, key), [])):
            raise HTTPException(422, "One of the chosen versions no longer exists. Reload the page.")
    project, rows = site_versions.project_mode(db.get(Workspace, ws_id)), {key: r for (fid, key), r in have.items() if fid == mid}
    own, documents = m.site_versions or {}, body.documents
    if (body.mode or project) == site_versions.CHOSEN and (own.get("mode") or project) in ("latest", "approved"):
        own = site_versions.pin(own, project, rows)      # what is shown now stays until somebody chooses another version
        documents = {**own["documents"], **documents}
    m.site_versions = site_versions.choose(own, project, body.mode, documents, rows)
    engine.audit(db, "site.versions", workspace_id=ws_id, actor=actor, feature=m.name, **m.site_versions)
    db.commit()
    return get_versions(ws_id, mid, db, actor)


class ShowIn(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=5000)


@router.post("/show")
def show(ws_id: str, body: ShowIn, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """Show exactly these versions from now on. Of several versions of one document, the newest one."""
    ws = get_project(db, ws_id)
    require(db, ws_id, actor, "site", "choose the versions of the docs site")
    ids, have = set(body.ids), _versions(db, ws_id)
    picked = {at: v.id for at, rows in have.items() if (v := next((v for v in rows if v.id in ids), None))}
    shown = 0
    for mid in {fid for fid, _ in picked}:
        if (m := db.get(MasterFeature, mid)) is None:
            continue
        new = {key: v for (fid, key), v in picked.items() if fid == mid}
        own, rows = m.site_versions or {}, {key: r for (fid, key), r in have.items() if fid == mid}
        changed = site_versions.choose(own, site_versions.project_mode(ws), own.get("mode"), new, rows)
        m.site_versions = {"mode": own.get("mode"), "documents": {**(own.get("documents") or {}), **new},
                           "readers": {**{k: v for k, v in (own.get("readers") or {}).items() if k not in new}, **changed["readers"]}}
        engine.audit(db, "site.versions", workspace_id=ws_id, actor=actor, feature=m.name, **m.site_versions)
        shown += len(new)
    if not shown:
        raise HTTPException(404, "These documents no longer exist.")
    db.commit()
    return {"shown": shown}


_FENCE = re.compile(r"^```.*?^```", re.S | re.M)


def _plain(line: str) -> str:
    line = re.sub(r"!\[[^\]]*\]\([^)]*\)|\[\^\d+\]", "", line)
    line = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", line)
    return re.sub(r"\s+", " ", re.sub(r"^[\s>*#-]+|[*`|]", " ", line)).strip()


STOP = frozenset("a an the of to in on for and or is are was be do does did how what where when which who why can i we you it this that with by from at as me my our show find tell about".split())


def terms(q: str) -> list[str]:
    """The words that matter, without filler words; a plural matches its singular."""
    words = [w.strip(".,;:!?\"'()") for w in q.casefold().split()]
    kept = [w for w in words if w and w not in STOP] or [w for w in words if w]
    return [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in kept][:8]


def _has(w: str, text: str) -> bool:
    """A word, or the start of one: "login" finds "logins", "ai" does not find "maintain"."""
    return re.search(r"\b" + re.escape(w), text) is not None


def score(words: list[str], heading: str, text: str) -> tuple[int, int]:
    """(words found, words found in the heading)."""
    return sum(_has(w, text) or _has(w, heading) for w in words), sum(_has(w, heading) for w in words)


def need(words: list[str]) -> int:
    """All of one or two words; of more, all but one in three."""
    return len(words) - len(words) // 3


def snippet(lines: list[str], words: list[str]) -> str:
    useful = [x for x in lines if not x.casefold().lstrip("_ ").startswith("generated from")]
    if not useful:
        return ""
    line = max(useful, key=lambda x: sum(_has(w, x.casefold()) for w in words))
    first = next((w for w in words if _has(w, line.casefold())), "")
    at = max(0, line.casefold().find(first) - 60) if first else 0
    return ("…" if at else "") + line[at:at + 180] + ("…" if len(line) > at + 180 else "")


@router.get("/search")
def search(ws_id: str, q: str, request: Request, approved: bool = False, db: Session = Depends(get_db)):
    """Sections that contain the words that matter (most of them, when there are several), best first; at most three for each document."""
    get_project(db, ws_id)
    approved = approved or is_reader(request)
    words = terms(q)
    if not words or len(q.strip()) < 2:
        return {"hits": []}
    hits = []
    for r in _pages(db, ws_id, approved, D.markdown):
        found, body, title = [], _FENCE.sub("", r.markdown), (r.title or "").casefold()
        for part in re.split(r"(?m)^(?=#{1,4} )", body):
            first, _, rest = part.partition("\n")
            heading = _plain(first) if first.startswith("#") else None
            lines = [p for x in (rest if heading else part).splitlines() if not x.startswith("[^") and (p := _plain(x))]
            head, plain = (heading or "").casefold(), " ".join(x for x in lines if not x.casefold().lstrip("_ ").startswith("generated from")).casefold()
            got, top = score(words, head, plain)
            named = sum(_has(w, title) and not (_has(w, head) or _has(w, plain)) for w in words)    # found only in the title of the document
            if not got or got + named < need(words):
                continue
            found.append({"feature_id": r.master_id or r.feature_id, "key": r.doc_key or r.code, "heading": heading,
                          "in_heading": top == len(words), "score": got * 4 + top * 2 + named, "text": snippet(lines, words)})
        hits += sorted(found, key=lambda h: -h["score"])[:3]
    hits.sort(key=lambda h: (-h["score"], not h["in_heading"]))
    return {"hits": [{k: v for k, v in h.items() if k != "score"} for h in hits[:40]]}


def sections_of(md: str) -> list[tuple[str | None, str]]:
    """(heading, plain text) of every part of a document, for the search of the public site."""
    out = []
    for part in re.split(r"(?m)^(?=#{1,4} )", _FENCE.sub("", md)):
        first, _, rest = part.partition("\n")
        heading = _plain(first) if first.startswith("#") else None
        text = " ".join(p for x in (rest if heading else part).splitlines() if not x.startswith("[^") and (p := _plain(x)))
        if heading or text:
            out.append((heading, text))
    return out
