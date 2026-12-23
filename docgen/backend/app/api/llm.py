from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_container, get_db
from app.container import Container
from app.llm.providers.rovo import RovoProvider
from app.domain import catalog
from app.llm.router import DOCUMENT, EVERY, WRITING, RoutingError, WorkspaceLLMPolicy
from app.models import Workspace
from app.pipeline.stages import STAGES

router = APIRouter(prefix="/api/llm", tags=["llm"])


# Everything a model is asked to do, in the order of the steps, besides the single document types. All other steps work with rules.
TASKS = [
    {"route": "requirements", "title": "Find requirements", "where": "Step 9", "hint": "Used when the project reads requirements thoroughly. The quick way works with rules."},
    {"route": "diagrams", "title": "Find connections for diagrams", "where": "Step 11", "hint": "Used for platform topics."},
    {"route": "long_document", "title": "Write documents", "where": "Step 13", "hint": "Every document type below that has no choice of its own."},
    {"route": "gap_analysis", "title": "GAP analysis", "where": "After step 10", "hint": "Compares each requirement with the code."},
]


MODEL_STEPS = {9, 11, 13}


def _documents(db: Session, ws_id: str | None) -> list[dict]:
    cat = catalog.for_workspace(db, ws_id) if ws_id else catalog.BUILTIN
    return [{"route": DOCUMENT + cat.doc_key(code), "title": cat.title(code), "where": code, "document": True,
             "by_model": any(s["llm"] for s in cat.specs[code]), "hint": ""} for code in cat.codes]


def known_route(route: str) -> bool:
    return route == EVERY or route.startswith(DOCUMENT) or route in {t["route"] for t in TASKS}


@router.get("/models")
def list_models(workspace_id: str | None = None, project_id: str | None = None, allow_online: bool | None = None,
                data_classification: str | None = None,
                db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Models with routes and whether the given workspace (or draft policy) may use them. `project_id`: with a draft policy, whose
    document types are listed."""
    if workspace_id:
        ws = db.get(Workspace, workspace_id)
        if ws is None:
            raise HTTPException(404, "Project not found.")
        policy = WorkspaceLLMPolicy(**ws.llm_policy)
    else:
        policy = WorkspaceLLMPolicy(allow_online=bool(allow_online),
                                    data_classification=data_classification or "internal")
    why = {alias: c.router.blocked(m, policy) for alias, m in c.router.config.models.items()}
    allowed = {a for a, w in why.items() if w is None}
    online_ok, online_why = c.router.online_allowed(policy)
    out = []
    for alias, m in c.router.config.models.items():
        if c.router.only is not None and alias not in c.router.only:      # another organisation's affair
            continue
        out.append({
            "alias": alias, "provider": m.provider, "model": m.model or None, "locality": m.locality,
            "configured": m.configured, "allowed": alias in allowed,
            "blocked_reason": why[alias],
            "routes": [r for r, chain in c.router.config.routes.items() if alias in chain],
        })
    try:
        writer = c.router.resolve(WRITING, policy).candidates[0].alias
    except RoutingError:
        writer = None
    plain = policy.model_copy(update={"route_overrides": {}})

    def chain(route: str, policy: WorkspaceLLMPolicy) -> list[str]:
        try:
            return [m.alias for m in c.router.resolve(route, policy).candidates]
        except RoutingError:
            return []
    rovo = c.router.providers.get("rovo")
    return {"models": out, "online_allowed": online_ok, "online_reason": online_why, "document_writer": writer,
            "tasks": [{**t, "chain": chain(t["route"], plain), "now": chain(t["route"], policy), "models": sorted(allowed, key=list(why).index)}
                      for t in [*TASKS, *_documents(db, workspace_id or project_id)]],
            "by_rules": [{"no": s.no, "title": s.title} for s in STAGES if s.no not in MODEL_STEPS],
            "rovo": rovo.setup() if isinstance(rovo, RovoProvider) and any(m.provider == "rovo" and (c.router.only is None or a in c.router.only) for a, m in c.router.config.models.items()) else None}


@router.get("/routes")
def list_routes(c: Container = Depends(get_container)):
    """Returns the model routing table: for each kind of task (route) the models it uses, in order of preference."""
    return c.router.config.routes


@router.get("/prompts")
def list_prompts(c: Container = Depends(get_container)):
    """Lists the prompt templates the steps use, with their names and versions."""
    return c.prompts.list()


@router.post("/models/{alias}/health")
async def model_health(alias: str, c: Container = Depends(get_container)):
    """Sends a small test request to one model to check that it answers. `alias` is the model name from the model list. Returns {alias, ok, detail};
    404 for an unknown alias.
    """
    if alias not in c.router.config.models:
        raise HTTPException(404, "Unknown model alias.")
    ok, detail = await c.router.health(alias)
    return {"alias": alias, "ok": ok, "detail": detail}
