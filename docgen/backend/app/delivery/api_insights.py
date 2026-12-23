"""Routes of the reusable insights (app/delivery/insights.py) and of the records they read (phase 7: engineering and operations).

GET …/insights lists them with the modules that are on; GET …/insights/{key} computes one with its parameters as query parameters
(the same function the agent, the assistant and the MCP tool use); GET …/insights/{key}/report gives it in Markdown.
The routes that write records of each group live in their own file in app/delivery/intel/ and are added to the same router.
"""
from __future__ import annotations

from fastapi import Depends, HTTPException, Request, Response
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.api.deps import get_actor, get_container, get_db
from app.container import Container
from app.delivery import insights, modules
from app.delivery.api import _on, _ws, project
from app.roles import require


def _insight(key: str) -> insights.Insight:
    ins = insights.load().get(key)
    if ins is None:
        raise HTTPException(404, f"There is no insight called {key}.")
    return ins


def _params(ins: insights.Insight, request: Request):
    q = dict(request.query_params)
    try:
        return ins.Params.model_validate({k: v for k, v in q.items() if k in ins.Params.model_fields and v != ""})
    except ValidationError as e:
        raise HTTPException(422, "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors())[:500]) from None


def _compute(db: Session, c: Container, ws_id: str, actor: str, key: str, request: Request) -> insights.Report:
    ins = _insight(key)
    ws = _ws(db, ws_id)
    _on(db, c, ws, "delivery")
    _on(db, c, ws, ins.module)
    if ins.permission != "see":
        require(db, ws_id, actor, ins.permission, f"see {ins.title.lower()}")
    return insights.run(ins, insights.Ctx(db, c.settings, ws.tenant_id, ws.id, actor), _params(ins, request))


@project.get("/insights")
def insight_list(ws_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """The insights of engineering and operations: what each one does, its parameters, the tab it is shown on and whether its module is on."""
    ws = _ws(db, ws_id)
    out = []
    for i in insights.listing():
        s = modules.state(db, c.settings, ws.tenant_id, ws.id, i["module"])
        out.append({**i, "on": s.on, "reason": s.reason})
    return {"insights": out, "groups": insights.GROUPS}


@project.get("/insights/{key}")
def insight_get(ws_id: str, key: str, request: Request, db: Session = Depends(get_db), c: Container = Depends(get_container),
                actor: str = Depends(get_actor)):
    """One insight, computed now from the project's records. Its parameters (period_id, release_id, person, day…) are query parameters,
    as listed by GET …/insights. Returns summary, tiles (headline figures with their formula), sections (tables), findings and notes about the data."""
    r = _compute(db, c, ws_id, actor, key, request)
    return r.model_dump(exclude={"proposals"}) | {"proposals": [{"title": p.title, "summary": p.summary} for p in r.proposals]}


@project.get("/insights/{key}/report")
def insight_report(ws_id: str, key: str, request: Request, db: Session = Depends(get_db), c: Container = Depends(get_container),
                   actor: str = Depends(get_actor)):
    """The same insight as a Markdown report to download (for a mail, Teams or Confluence)."""
    r = _compute(db, c, ws_id, actor, key, request)
    name = f"{key}-{(r.as_of or '')[:10]}.md"
    return Response(insights.markdown(r), media_type="text/markdown; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{name}"'})
