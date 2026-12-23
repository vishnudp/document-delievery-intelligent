"""HTTP API of continuous documentation: /api/projects/{ws_id}/docops/…, and the GitHub webhook.

Reading needs the right to see the project; running checks and impact analyses the right to work in it; deciding proposals and
scanning pull requests the right to handle source changes (publish); adding document types the right to change settings.
"""
from __future__ import annotations

import importlib
import json
import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_actor, get_container, get_db
from app.container import Container
from app.docops import changes, core, proposals, templates
from app.docops.models import DocCheck, DocProposal
from app.models import Workspace
from app.roles import can, require

log = logging.getLogger("docgen.docops")
router = APIRouter(prefix="/api/projects/{ws_id}/docops", tags=["continuous documentation"])
hooks = APIRouter(prefix="/api/hooks", tags=["continuous documentation"])

CHECKS = {"drift": "app.docops.drift", "contract": "app.docops.contract", "debt": "app.docops.debt"}


def _ws(db: Session, ws_id: str) -> Workspace:
    ws = db.get(Workspace, ws_id)
    if ws is None:
        raise HTTPException(404, "Project not found.")
    return ws


def _see(db: Session, ws_id: str, actor: str) -> None:
    _ws(db, ws_id)
    require(db, ws_id, actor, "see", "see continuous documentation")


def _run_or_409(db: Session, ws_id: str):
    run = core.base_run(db, ws_id)
    if run is None:
        raise HTTPException(409, "No run of this project has analysed code yet (step 11), so there is nothing to compare with.")
    return run


@router.get("")
def overview(ws_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """The reference run, its features and repositories, proposal counts, the last check of each kind and what the person may do."""
    _see(db, ws_id, actor)
    run = core.base_run(db, ws_id)
    facts = core.load(db, run) if run else None
    counts = dict(db.execute(select(DocProposal.status, func.count()).where(DocProposal.workspace_id == ws_id)
                             .group_by(DocProposal.status)).all())
    last = {}
    for k in ("drift", "contract", "debt", "impact"):
        chk = db.scalar(select(DocCheck).where(DocCheck.workspace_id == ws_id, DocCheck.kind == k)
                        .order_by(DocCheck.created_at.desc()).limit(1))
        last[k] = changes.check_view(chk) if chk else None
    envs = []
    try:
        from app.delivery.models import DiEnvironment
        envs = [{"name": e.name, "kind": e.kind, "url": e.url} for e in db.scalars(
            select(DiEnvironment).where(DiEnvironment.project_id == ws_id).order_by(DiEnvironment.position))]
    except Exception:   # Delivery Intelligence is optional
        pass
    mine = can(db, ws_id, actor)
    from app.domain.project import container_for
    return {"run": {"id": run.id, "name": getattr(run, "name", None) or run.id[:8], "created_at": run.created_at.isoformat() if run.created_at else None} if run else None,
            "features": [{"id": f.id, "label": f.label} for f in (facts.features if facts else [])],
            "repos": facts.repos if facts else [],
            "counts": {k: counts.get(k, 0) for k in ("proposed", "approved", "rejected")},
            "last_checks": last, "environments": envs,
            "may": {"decide": "publish" in mine, "check": "work" in mine, "templates": "settings" in mine},
            "schedule_minutes": container_for(c, _ws(db, ws_id)).settings.monitor_interval_minutes}


# ------------------------------------------------------------------ proposals

@router.get("/proposals")
def list_proposals(ws_id: str, status: str | None = None, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    _see(db, ws_id, actor)
    q = select(DocProposal).where(DocProposal.workspace_id == ws_id)
    if status:
        q = q.where(DocProposal.status == status)
    rows = db.scalars(q.order_by(DocProposal.created_at.desc()).limit(200))
    return {"proposals": [proposals.view(db, p) for p in rows]}


def _proposal(db: Session, ws_id: str, pid: str) -> DocProposal:
    p = db.get(DocProposal, pid)
    if p is None or p.workspace_id != ws_id:
        raise HTTPException(404, "Proposal not found.")
    return p


@router.get("/proposals/{pid}")
def get_proposal(ws_id: str, pid: str, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    _see(db, ws_id, actor)
    return proposals.view(db, _proposal(db, ws_id, pid), full=True)


class DecisionIn(BaseModel):
    decision: str = Field(pattern="^(approve|reject)$")
    note: str = Field(default="", max_length=2000)
    codes: list[str] | None = None


@router.post("/proposals/{pid}/decision")
async def decide(ws_id: str, pid: str, body: DecisionIn, db: Session = Depends(get_db), c: Container = Depends(get_container),
           actor: str = Depends(get_actor)):
    """Approve: the change is recorded for step 19 and an update run regenerates the chosen documents (reviewed at step 15, published
    at step 17). Reject: closed with the reason; nothing changes."""
    _ws(db, ws_id)
    require(db, ws_id, actor, "publish", "decide documentation update proposals")
    return proposals.decide(db, c, _proposal(db, ws_id, pid), body.decision, actor, body.note, body.codes)


# ------------------------------------------------------------------ change impact

class FileIn(BaseModel):
    path: str = Field(min_length=1, max_length=500)
    status: str = "modified"


class ImpactIn(BaseModel):
    repo: str = Field(min_length=3, max_length=200)
    number: int | None = Field(default=None, ge=1)
    files: list[FileIn] | None = Field(default=None, max_length=500)
    ref: str | None = Field(default=None, max_length=200)
    title: str | None = Field(default=None, max_length=300)
    propose: bool = False


@router.post("/impact")
async def change_impact(ws_id: str, body: ImpactIn, db: Session = Depends(get_db), c: Container = Depends(get_container),
                        actor: str = Depends(get_actor)):
    """Which requirements, APIs, data models, diagrams, tests and documents a pull request (or a list of changed files) affects."""
    _ws(db, ws_id)
    require(db, ws_id, actor, "work", "analyse the impact of a change")
    if body.propose:
        require(db, ws_id, actor, "work", "propose a documentation update")
    _run_or_409(db, ws_id)
    db.close()
    if body.number:
        res = await changes.pull_request(c, ws_id, body.repo, body.number, actor, body.propose)
    elif body.files:
        files = [f.model_dump() for f in body.files]
        res = await changes.analyse_files(c, ws_id, body.repo, files, body.ref, body.title or f"Change in {body.repo}",
                                          "", body.propose, actor, {"files": files})
    else:
        raise HTTPException(422, "Give a pull request number or the changed files.")
    if res.get("check") is None:
        raise HTTPException(409, res.get("note") or "Nothing to analyse.")
    return res


@router.post("/scan")
async def scan(ws_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Analyses merged pull requests that were not analysed yet and proposes the updates they need."""
    _ws(db, ws_id)
    require(db, ws_id, actor, "publish", "check merged pull requests")
    db.close()
    return await changes.scan(c, ws_id, actor)


# ------------------------------------------------------------------ checks

@router.get("/checks")
def list_checks(ws_id: str, kind: str | None = None, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    _see(db, ws_id, actor)
    q = select(DocCheck).where(DocCheck.workspace_id == ws_id)
    if kind:
        q = q.where(DocCheck.kind == kind)
    return {"checks": [changes.check_view(x) for x in db.scalars(q.order_by(DocCheck.created_at.desc()).limit(50))]}


def _check(db: Session, ws_id: str, cid: str) -> DocCheck:
    chk = db.get(DocCheck, cid)
    if chk is None or chk.workspace_id != ws_id:
        raise HTTPException(404, "Check not found.")
    return chk


@router.get("/checks/{cid}")
def get_check(ws_id: str, cid: str, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    _see(db, ws_id, actor)
    return changes.check_view(_check(db, ws_id, cid), full=True)


@router.get("/checks/{cid}/report.md", response_class=PlainTextResponse)
def check_report(ws_id: str, cid: str, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    _see(db, ws_id, actor)
    chk = _check(db, ws_id, cid)
    text = importlib.import_module(CHECKS[chk.kind]).markdown(chk.result) if chk.kind in CHECKS else impact_markdown(chk)
    return PlainTextResponse(text, media_type="text/markdown; charset=utf-8",
                             headers={"Content-Disposition": f'attachment; filename="{chk.kind}-{chk.created_at:%Y%m%d-%H%M}.md"'})


class CheckIn(BaseModel):
    url: str | None = Field(default=None, max_length=1000)
    environment: str | None = Field(default=None, max_length=40)
    spec: str | None = Field(default=None, max_length=5_000_000)
    propose: bool = True


async def run_named_check(c: Container, ws_id: str, kind: str, actor: str, propose: bool = True, **params) -> dict:
    """Runs drift, contract or debt against the reference run, stores it and, when documents are affected, proposes the update."""
    mod = importlib.import_module(CHECKS[kind])
    with c.session_factory() as db:
        run = core.base_run(db, ws_id)
        if run is None:
            raise HTTPException(409, "No run of this project has analysed code yet (step 11), so there is nothing to compare with.")
        facts = core.load(db, run)
        try:
            res = await mod.check(c, db, facts, **{k: v for k, v in params.items() if v})
        except HTTPException:
            raise
        except Exception as e:   # a check that breaks is recorded as failed, with the reason
            log.exception("docops %s check failed", kind)
            res = {"status": "failed", "target": "", "summary": f"The check failed: {e}", "findings": [], "stats": {}}
        chk = DocCheck(workspace_id=ws_id, run_id=run.id, kind=kind, target=(res.get("target") or "")[:500],
                       status=res.get("status", "ok"), summary=res.get("summary", ""), result=res, created_by=actor)
        db.add(chk)
        db.flush()
        p = proposals.from_check(db, chk, mod.TRIGGER, f"{mod.TITLE}: {res.get('summary', '')}"[:300], actor) if propose else None
        db.commit()
        return {"check": changes.check_view(chk, full=True), "proposal": proposals.view(db, p) if p else None}


@router.post("/checks/{kind}")
async def run_check(ws_id: str, kind: str, body: CheckIn, db: Session = Depends(get_db), c: Container = Depends(get_container),
                    actor: str = Depends(get_actor)):
    if kind not in CHECKS:
        raise HTTPException(404, "Unknown check. Use drift, contract or debt.")
    _ws(db, ws_id)
    require(db, ws_id, actor, "work", f"run the {kind} check")
    if kind == "contract" and not (body.url or body.environment or body.spec):
        raise HTTPException(422, "Give the address of the deployed API's specification, an environment, or upload the specification.")
    if body.url:
        from app.domain.swagger import check_address
        try:
            await check_address(body.url)
        except ValueError as e:
            raise HTTPException(422, str(e))
    db.close()
    return await run_named_check(c, ws_id, kind, actor, body.propose, url=body.url, environment=body.environment, spec=body.spec)


# ------------------------------------------------------------------ knowledge graph, traceability, packs

@router.get("/graph")
def graph(ws_id: str, focus: str | None = None, depth: int = 2, types: str | None = None, db: Session = Depends(get_db),
          actor: str = Depends(get_actor)):
    """Requirements, stories, APIs, repositories, services, tests, documents and pull requests, and how the evidence connects them."""
    _see(db, ws_id, actor)
    from app.docops import graph as g
    g_all = g.build(db, core.load(db, _run_or_409(db, ws_id)))
    want = [t for t in (types or "").split(",") if t]
    if focus or want:
        return g.neighbourhood(g_all, focus, max(1, min(depth, 4)), want or None) if focus else \
            {**g_all, "nodes": [n for n in g_all["nodes"] if n["type"] in want],
             "edges": [e for e in g_all["edges"] if {e["from"], e["to"]} <= {n["id"] for n in g_all["nodes"] if n["type"] in want}]}
    return g_all


@router.get("/traceability")
def traceability(ws_id: str, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    _see(db, ws_id, actor)
    from app.docops import graph as g
    return g.traceability(g.build(db, core.load(db, _run_or_409(db, ws_id))))


@router.get("/traceability.md", response_class=PlainTextResponse)
def traceability_md(ws_id: str, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    return _pack(ws_id, "traceability", db, actor)


@router.get("/packs/{kind}.md", response_class=PlainTextResponse)
def pack(ws_id: str, kind: str, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    return _pack(ws_id, kind, db, actor)


def _pack(ws_id: str, kind: str, db: Session, actor: str) -> PlainTextResponse:
    _see(db, ws_id, actor)
    from app.docops import packs
    if kind == "tech-debt":
        chk = db.scalar(select(DocCheck).where(DocCheck.workspace_id == ws_id, DocCheck.kind == "debt")
                        .order_by(DocCheck.created_at.desc()).limit(1))
        if chk is None:
            raise HTTPException(404, "Run the technical debt check first.")
        text = importlib.import_module(CHECKS["debt"]).markdown(chk.result)
    elif kind in packs.PACKS:
        text = packs.PACKS[kind][1](db, core.load(db, _run_or_409(db, ws_id)))
    else:
        raise HTTPException(404, "Unknown pack.")
    return PlainTextResponse(text, media_type="text/markdown; charset=utf-8",
                             headers={"Content-Disposition": f'attachment; filename="{kind}.md"'})


# ------------------------------------------------------------------ engineering document types

@router.get("/templates")
def list_templates(ws_id: str, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    _see(db, ws_id, actor)
    return {"templates": templates.listing(db, ws_id), "groups": templates.GROUPS}


class TemplatesIn(BaseModel):
    keys: list[str] = Field(min_length=1, max_length=len(templates.TEMPLATES))


@router.post("/templates", status_code=201)
def add_templates(ws_id: str, body: TemplatesIn, db: Session = Depends(get_db), actor: str = Depends(get_actor)):
    """Adds test, security, release, operational or technical debt documents to the project's document types. They are chosen
    per feature at step 5 (or recommended in an update run) and go through review and approval like every document."""
    _ws(db, ws_id)
    require(db, ws_id, actor, "settings", "add document types")
    unknown = [k for k in body.keys if k not in templates.TEMPLATES]
    if unknown:
        raise HTTPException(422, f"Unknown document type(s): {', '.join(unknown)}.")
    added = templates.add(db, ws_id, body.keys, actor)
    from app.pipeline import engine
    engine.audit(db, "docops.templates_added", workspace_id=ws_id, actor=actor, added=[a["code"] for a in added])
    db.commit()
    return {"added": added}


# ------------------------------------------------------------------ reports

def impact_markdown(chk: DocCheck) -> str:
    r = chk.result or {}
    out = [f"# Change impact: {chk.target}", "", r.get("summary", ""), "", f"Severity: {r.get('severity', '-')}", ""]

    def table(title, cols, rows):
        if not rows:
            return
        out.extend([f"## {title}", "", "| " + " | ".join(c for c, _ in cols) + " |", "|" + "---|" * len(cols)])
        for x in rows:
            out.append("| " + " | ".join(str(x.get(k, "") if not isinstance(x.get(k), list) else ", ".join(map(str, x.get(k)))).replace("|", "\\|")
                                         for _, k in cols) + " |")
        out.append("")
    table("Documents", [("Feature", "feature"), ("Document", "title"), ("Why", "reason"), ("Sections", "sections")], r.get("documents", []))
    table("APIs", [("API", "api"), ("Change", "change"), ("File", "file"), ("Feature", "feature")], r.get("apis", []))
    table("Data models", [("Model", "name"), ("Change", "change"), ("File", "file")], r.get("data_models", []))
    table("Requirements", [("Id", "req_id"), ("Statement", "statement"), ("Feature", "feature")], r.get("requirements", []))
    table("Diagrams", [("Feature", "feature"), ("Diagram", "title"), ("Why", "why")], r.get("diagrams", []))
    table("Tests", [("Test", "key"), ("Title", "title"), ("Why", "why")], r.get("tests", []))
    table("Components", [("Component", "name"), ("Kind", "kind"), ("Why", "why")], r.get("components", []))
    table("Changed files", [("File", "path"), ("Status", "status"), ("Kind", "kind"), ("Used by", "features")], r.get("files", []))
    return "\n".join(out)


# ------------------------------------------------------------------ the GitHub webhook

@hooks.post("/github/{ws_id}", status_code=202)
async def github_hook(ws_id: str, request: Request, c: Container = Depends(get_container)):
    """GitHub sends pull_request events here (Content type application/json, the secret of GITHUB_WEBHOOK_SECRET). A merged pull
    request of a repository the project's documents use is analysed in the background; a proposal waits for approval."""
    secret = c.settings.github_webhook_secret
    if not secret:
        raise HTTPException(404, "The GitHub webhook is not set up (GITHUB_WEBHOOK_SECRET).")
    body = await request.body()
    if not changes.signature_ok(secret, body, request.headers.get("X-Hub-Signature-256")):
        raise HTTPException(401, "Signature does not match.")
    event = request.headers.get("X-GitHub-Event", "")
    if event == "ping":
        return {"ok": True}
    try:
        d = json.loads(body)
    except ValueError:
        raise HTTPException(422, "Not JSON.")
    pr = d.get("pull_request") or {}
    if event != "pull_request" or d.get("action") != "closed" or not pr.get("merged"):
        return {"ignored": True}
    repo = (d.get("repository") or {}).get("full_name", "")
    with c.session_factory() as db:
        if db.get(Workspace, ws_id) is None:
            raise HTTPException(404, "Project not found.")
        run = core.base_run(db, ws_id)
        if run is None or repo not in core.load(db, run).repos:
            return {"ignored": True, "reason": "The project's documents do not use this repository."}
    number = int(pr.get("number") or d.get("number"))
    c.jobs.submit(f"docops:{ws_id}:{repo}#{number}", lambda: changes.pull_request(c, ws_id, repo, number, "github"))
    return {"accepted": f"{repo}#{number}"}
