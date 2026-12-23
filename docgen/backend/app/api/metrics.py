"""Usage and cost of an organisation, for its administrators."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app import langfuse
from app.api.deps import get_container, get_db, get_tenant_id, organisation_admin, platform_admin
from app.container import Container
from app.domain import metrics
from app.llm.prices import price_list


router = APIRouter(prefix="/api/admin/metrics", tags=["metrics"], dependencies=[Depends(organisation_admin)])


@router.get("")
def usage(project: str | None = None, feature: str | None = None, document: str | None = None, days: int | None = Query(None, ge=1, le=3660),
          part: str | None = Query(None, pattern="^(delivery|docs|assistant)$"),
          db: Session = Depends(get_db), tenant: str = Depends(get_tenant_id)):
    """Returns model usage and cost for the organisation (organisation administrators only). Query: `project`, `feature`, `document` (type), `days`
    (look-back period) and `part` (delivery, docs or assistant). Returns `total` calls, tokens, cost and speed, plus breakdowns by part, ranking
    by model/step/feature, `documents`, daily `costs` and the price list used.
    """
    return metrics.page(db, price_list(), tenant, project, feature, document, days, part)


@router.get("/langfuse", dependencies=[Depends(platform_admin)])
async def langfuse_state(days: int | None = Query(None, ge=1, le=3660), c: Container = Depends(get_container)):
    """Returns whether Langfuse tracing is set up and, if so, its address, how many model calls wait to be sent, the last problem and per-model
    counts, latency, tokens and cost for the last `days` (platform administrators only).
    """
    return await langfuse.state(c, days)
