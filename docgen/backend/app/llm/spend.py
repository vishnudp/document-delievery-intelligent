"""Model calls of Delivery Intelligence and the Assistant, in the same table as the pipeline's (llm_calls), so "Usage and cost"
can show which part of the platform uses the most tokens, and for what. Recording never stops the work that asked the model."""
from __future__ import annotations

import logging
import math

from app.llm.usage import CHARS_PER_TOKEN, counted
from app.models import LLMCall
from app import correlation

log = logging.getLogger("docgen.spend")
PARTS = ("delivery", "docs", "assistant")


def record(c, tenant_id: str | None, part: str, project_id: str | None, purpose: str, req, resp, model, latency_ms: int, ok: bool = True) -> None:
    """One row for one call. `purpose`: what the call was for, such as delivery.meeting_actions; it is the reason shown on the page."""
    try:
        db = c.session_factory()
    except Exception:  # noqa: BLE001
        log.warning("no session to record a model call of %s", part, exc_info=True)
        return
    try:
        i, o, cached = counted(getattr(resp, "usage", None) or {})
        sent = len(req.system or "") + sum(len(str(m.get("content", ""))) for m in req.messages)
        source = "model"
        if i is None or o is None:      # the model did not say: estimate from the length, and say so
            i, o, source = math.ceil(sent / CHARS_PER_TOKEN), math.ceil(len(getattr(resp, "text", "") or "") / CHARS_PER_TOKEN), "estimate"
        db.add(LLMCall(tenant_id=tenant_id or "default", part=part, project_id=project_id, prompt_id=purpose[:120], prompt_version="-",
                       model_alias=getattr(model, "alias", "") or "", provider=getattr(model, "provider", "") or "", model_id=getattr(resp, "model", None),
                       latency_ms=int(latency_ms), guard_ok=ok, guard_report={}, input_tokens=i, output_tokens=o, cached_tokens=cached, tokens_from=source,
                       parts={"instructions": len(req.system or ""), "task": sent - len(req.system or "")}, correlation_id=correlation.get()))
        db.commit()
    except Exception:  # noqa: BLE001  the figures are not worth failing the work for
        log.warning("could not record a model call of %s", part, exc_info=True)
        db.rollback()
    finally:
        db.close()
