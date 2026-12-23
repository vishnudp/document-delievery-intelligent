"""Sends the record of each model request to Langfuse, and reads its figures back for the "Usage and cost" page.

The steps know nothing about it. They write their own record to the database as always, and a task of its own picks up what was not
sent yet. So Langfuse can be slow, switched off or added later without any effect on a step: what is missing is sent the next time.

It is on when LANGFUSE_HOST, LANGFUSE_PROJECT_ID and LANGFUSE_SECRET_KEY are set in backend/.env. Names, numbers and times are sent.
The text of prompts, sources and answers is never sent, because it is not in the record.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from collections.abc import Iterable
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import func, select, update

from app.config import Settings
from app.domain import metrics
from app.llm.prices import price_list
from app.models import LLMCall, utcnow

log = logging.getLogger("docgen.langfuse")
EVERY_S, BATCH, TIMEOUT_S = 15, 100, 15
_problem: dict[str, str | None] = {"text": None}      # why the last try did not work, for the page


def ready(s: Settings) -> bool:
    return bool(s.langfuse_host and s.langfuse_project_id and s.langfuse_secret_key)


def client(s: Settings) -> httpx.AsyncClient:
    return httpx.AsyncClient(base_url=s.langfuse_host.rstrip("/"), timeout=TIMEOUT_S, auth=(s.langfuse_project_id, s.langfuse_secret_key),
                             headers={"x-langfuse-ingestion-version": "4"})


def _value(v) -> dict:
    return {"boolValue": v} if isinstance(v, bool) else {"intValue": str(v)} if isinstance(v, int) else {"doubleValue": v} if isinstance(v, float) \
        else {"arrayValue": {"values": [_value(x) for x in v]}} if isinstance(v, (list, tuple)) else {"stringValue": str(v)}


def _ns(at: datetime) -> str:
    return str(int(at.timestamp() * 1000) * 1_000_000)


def span(c: metrics.Call) -> dict:
    """One request as a "generation". Its ids follow from the record, so sending it twice does not count it twice."""
    r = c.row
    what = ", ".join(filter(None, [c.feature_name if c.feature else None, c.doc_name])) or c.step
    trace = hashlib.sha256(f"{r.run_id}|{r.stage_no}|{r.feature_id}|{r.doc_code}".encode()).hexdigest()[:32]
    cached = min(r.cached_tokens or 0, r.input_tokens or 0)
    used = {"input": (r.input_tokens or 0) - cached, "input_cached_tokens": cached, "output": r.output_tokens or 0, "total": c.tokens}
    errors = (r.guard_report or {}).get("errors", [])
    a = {
        "langfuse.trace.name": what, "langfuse.session.id": r.run_id or "none",
        "langfuse.trace.tags": [x for x in (c.project_name, c.step, c.doc_name) if x],
        "langfuse.observation.type": "generation", "langfuse.observation.model.name": r.model_id or r.model_alias,
        "langfuse.observation.level": "DEFAULT" if r.guard_ok else "WARNING",
        **({} if r.guard_ok else {"langfuse.observation.status_message": f"Rejected by the check, {len(errors)} problem(s)"}),
        **({"langfuse.observation.usage_details": json.dumps(used)} if r.input_tokens is not None else {}),
        **{f"langfuse.observation.metadata.{k}": v for k, v in {
            "project": c.project_name, "feature": c.feature_name, "document": c.doc_name, "version": c.version, "section": r.section, "step": c.step, "prompt": r.prompt_id,
            "prompt_version": r.prompt_version, "attempt": r.attempt, "from_cache": r.cache_hit, "counted_by": r.tokens_from, "repeated_tokens": r.repeated_tokens}.items() if v not in (None, "")}}
    if r.provider not in metrics.ONLINE:      # a local model: without this, Langfuse would look for a price
        a["langfuse.observation.cost_details"] = json.dumps({"total": 0})
    elif (m := price_list().find(r.model_id)) and r.input_tokens is not None:
        i, o = m.on(r.at.date(), r.input_tokens).cost(r.input_tokens, r.output_tokens or 0, cached)
        a["langfuse.observation.cost_details"] = json.dumps({"input": i, "output": o, "total": i + o})
    return {"traceId": trace, "spanId": hashlib.sha256(r.id.encode()).hexdigest()[:16], "name": r.section or r.prompt_id, "kind": 3,
            "startTimeUnixNano": _ns(r.at - timedelta(milliseconds=r.latency_ms or 0)), "endTimeUnixNano": _ns(r.at),
            "attributes": [{"key": k, "value": _value(v)} for k, v in a.items()], "status": {}}


def body(calls: Iterable[metrics.Call]) -> dict:
    return {"resourceSpans": [{"resource": {"attributes": [{"key": "service.name", "value": _value("docgen")}]},
                               "scopeSpans": [{"scope": {"name": "docgen"}, "spans": [span(c) for c in calls]}]}]}


async def send(container) -> int:
    """Send what was not sent yet, oldest first. Returns how many."""
    s, sent = container.settings, 0
    async with client(s) as http:
        while True:
            def next_ones():
                with container.session_factory() as db:
                    ids = set(db.scalars(select(LLMCall.id).where(LLMCall.traced_at.is_(None)).order_by(LLMCall.at).limit(BATCH)))
                    return metrics.read(db, None, ids=ids) if ids else []
            calls = await asyncio.to_thread(next_ones)
            if not calls:
                return sent
            r = await http.post("/api/public/otel/v1/traces", json=body(calls))
            r.raise_for_status()

            def done():
                with container.session_factory() as db:
                    db.execute(update(LLMCall).where(LLMCall.id.in_([c.row.id for c in calls])).values(traced_at=utcnow()))
                    db.commit()
            await asyncio.to_thread(done)
            sent += len(calls)


def _said(e: Exception) -> str:
    if isinstance(e, httpx.HTTPStatusError):
        return "Langfuse refuses the key. Check LANGFUSE_PROJECT_ID and LANGFUSE_SECRET_KEY." if e.response.status_code in (401, 403) else f"Langfuse answers with error {e.response.status_code}."
    return "Langfuse does not answer at this address." if isinstance(e, httpx.HTTPError) else f"The records could not be sent ({type(e).__name__})."


async def loop(container) -> None:
    if not ready(container.settings):
        return
    while True:
        try:
            await send(container)
            _problem["text"] = None
        except Exception as e:      # whatever it is, only the sending waits
            if _problem["text"] is None:
                log.warning("Langfuse: %s", _said(e))
            _problem["text"] = _said(e)
        await asyncio.sleep(EVERY_S)


# ------------------------------------------------------------------ reading back

async def state(container, days: int | None) -> dict:
    s = container.settings
    if not ready(s):
        return {"on": False, "missing": [k for k in ("LANGFUSE_HOST", "LANGFUSE_PROJECT_ID", "LANGFUSE_SECRET_KEY") if not getattr(s, k.lower())]}
    with container.session_factory() as db:
        waiting = db.scalar(select(func.count()).select_from(LLMCall).where(LLMCall.traced_at.is_(None)))
    out = {"on": True, "url": f"{s.langfuse_host.rstrip('/')}/project/{s.langfuse_project_id}", "waiting": waiting, "problem": _problem["text"], "models": None}
    now = datetime.now(timezone.utc)
    q = {"view": "observations", "dimensions": [{"field": "providedModelName"}], "filters": [{"column": "type", "operator": "=", "value": "GENERATION", "type": "string"}],
         "metrics": [{"measure": m, "aggregation": a} for m, a in (("count", "count"), ("latency", "p50"), ("latency", "p95"), ("totalTokens", "sum"), ("outputTokensPerSecond", "avg"), ("totalCost", "sum"))],
         "fromTimestamp": (now - timedelta(days=days or 3660)).isoformat(), "toTimestamp": (now + timedelta(minutes=5)).isoformat()}
    levels = {**q, "dimensions": [{"field": "level"}], "metrics": q["metrics"][:1]}
    try:
        async with client(s) as http:
            rows, level = [(await http.get("/api/public/v2/metrics", params={"query": json.dumps(x)})).raise_for_status().json()["data"] for x in (q, levels)]
    except Exception as e:
        out["problem"] = out["problem"] or _said(e)
        return out

    def num(row: dict, name: str) -> float | None:
        v = row.get(name)
        return float(v) if v is not None else None
    out["models"] = [{"model": r.get("providedModelName") or "unknown", "requests": num(r, "count_count"), "p50": num(r, "p50_latency"), "p95": num(r, "p95_latency"),
                      "tokens": num(r, "sum_totalTokens"), "speed": num(r, "avg_outputTokensPerSecond"), "cost": num(r, "sum_totalCost")} for r in rows]
    out["levels"] = {r.get("level"): num(r, "count_count") for r in level}
    return out
