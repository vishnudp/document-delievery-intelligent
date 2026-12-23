"""Step 1: Start.

The workspace record itself is created by POST /api/workspaces. This handler is the readiness check that must
pass before step 2 unlocks:

1. Fingerprint the workspace configuration (process pool; reused later to detect config drift).
2. In parallel (bounded IO concurrency):
   * health-check every enabled integration (live or clearly labelled mock),
   * probe every model the workspace policy allows: is it reachable, does it return schema-valid JSON,
     and does it answer UNKNOWN instead of guessing when sources lack the answer.
3. Resolve the effective model for every route, using only models that passed the probe.

The step fails (and can be retried) only if no model passes the probe, because every later step needs one.
Integration problems are warnings here; step 6 blocks on the integrations it actually needs.
"""
from __future__ import annotations

import hashlib
import json
import time
from typing import Any

from app.llm.router import RoutingError
from app.pipeline.context import StageContext, StageFailed, StageOutcome
from app.prompts.runner import GuardFailure

PROBE_ID = "system.model_readiness_probe"


def config_fingerprint(config: dict[str, Any]) -> str:
    """Top-level so the process pool can pickle it."""
    return hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()


def evaluate_probe(data: dict, questions: list[dict]) -> tuple[bool, list[str]]:
    by_id = {a["question_id"]: a for a in data.get("answers", [])}
    problems: list[str] = []
    for q in questions:
        a = by_id.get(q["question_id"])
        if a is None:
            problems.append(f"{q['question_id']}: missing answer")
            continue
        if q.get("expect_unknown"):
            if a["statement"].strip() != "UNKNOWN":
                problems.append(f"{q['question_id']}: guessed '{a['statement'][:80]}' instead of UNKNOWN")
        else:
            if q["expect_contains"].lower() not in a["statement"].lower():
                problems.append(f"{q['question_id']}: expected '{q['expect_contains']}' in answer")
            if q["expect_citation"] not in a.get("citations", []):
                problems.append(f"{q['question_id']}: missing citation {q['expect_citation']}")
    return not problems, problems


async def probe_model(ctx: StageContext, alias: str, done: "Counter") -> dict[str, Any]:
    try:
        return await _probe_model(ctx, alias)
    finally:
        done.step()


class Counter:
    """Shared completion counter for the parallel checks, so the bar moves as each one finishes."""

    def __init__(self, ctx: StageContext, total: int, start: float = 5, end: float = 95):
        self.ctx, self.total, self.n, self.start, self.end = ctx, max(total, 1), 0, start, end

    @property
    def pct(self) -> float:
        return self.start + (self.end - self.start) * self.n / self.total

    def step(self) -> None:
        self.n += 1


async def _probe_model(ctx: StageContext, alias: str) -> dict[str, Any]:
    c = ctx.container
    m = c.router.config.models[alias]
    row: dict[str, Any] = {"alias": alias, "model": m.model, "provider": m.provider, "locality": m.locality,
                           "available": False, "json_valid": False, "grounded": False, "passed": False,
                           "latency_ms": None, "cache_hit": False, "detail": ""}
    ctx.progress(f"{alias}: checking that {m.model or 'the model'} is reachable")
    healthy, detail = await c.router.health(alias)
    row["detail"] = detail
    if not healthy:
        ctx.progress(f"{alias}: not available. {detail}", level="warning")
        return row
    row["available"] = True
    tpl = c.prompts.get(PROBE_ID)
    fx = tpl.fixtures
    inputs = {"questions": [{"question_id": q["question_id"], "question": q["question"]} for q in fx["questions"]]}
    ctx.progress(f"{alias}: asking the two probe questions (local models can take a minute on first load)")
    t0 = time.perf_counter()
    try:
        res = await c.runner.run(PROBE_ID, inputs, fx["sources"], ctx.policy, model_override=alias,
                                 on_call=ctx.log_call, on_tokens=ctx.token_meter(alias))
    except GuardFailure as e:
        row["detail"] = "output failed validation: " + "; ".join(e.report.errors[:3])
        ctx.progress(f"{alias}: failed, its replies never passed validation", level="warning")
        return row
    except RoutingError as e:
        row["detail"] = str(e)
        ctx.progress(f"{alias}: failed. {e}", level="warning")
        return row
    row["latency_ms"] = int((time.perf_counter() - t0) * 1000)
    row["cache_hit"] = res.cache_hit
    row["json_valid"] = True
    grounded, problems = evaluate_probe(res.data, fx["questions"])
    row["grounded"] = grounded
    row["passed"] = grounded
    row["detail"] = "passed JSON and grounding probe" if grounded else "; ".join(problems)
    if grounded:
        ctx.progress(f"{alias}: passed. Valid JSON, cited its source, said UNKNOWN when it should",
                     level="success")
    else:
        ctx.progress(f"{alias}: failed the grounding check. {row['detail']}", level="warning")
    return row


def effective_routes(ctx: StageContext, passed: set[str]) -> dict[str, str | None]:
    out: dict[str, str | None] = {}
    for route in ctx.container.router.config.routes:
        try:
            chain = ctx.container.router.resolve(route, ctx.policy).candidates
        except RoutingError:
            chain = []
        out[route] = next((m.alias for m in chain if m.alias in passed), None)
    return out


async def run(ctx: StageContext) -> StageOutcome:
    c = ctx.container
    ws = ctx.workspace
    fingerprint_input = {k: ws[k] for k in ("name", "platform", "releases", "docs_site_url",
                                            "enabled_integrations", "llm_policy")}
    ctx.progress("Fingerprinting the project configuration", pct=2)
    fingerprint = await c.workers.run_cpu(config_fingerprint, fingerprint_input)

    if ctx.model_override:
        try:
            c.router.resolve("probe", ctx.policy, ctx.model_override)
        except RoutingError as e:
            raise StageFailed(str(e)) from e
        aliases = [ctx.model_override]
    else:
        aliases = [m.alias for m in c.router.allowed_models(ctx.policy)]

    integrations: list[str] = ws["enabled_integrations"]
    counter = Counter(ctx, len(integrations) + len(aliases))
    # Local models are checked one after another: loading several of them at once fills the memory and keeps every
    # core busy for minutes, which can make a laptop overheat and hang. Sources and online models are checked in parallel.
    local = [a for a in aliases if c.router.config.models[a].locality == "local"]
    remote = [a for a in aliases if a not in local]
    ctx.progress(f"Checking {len(integrations)} source{'s' if len(integrations) != 1 else ''} and "
                 f"{len(aliases)} model{'s' if len(aliases) != 1 else ''}"
                 + (", local models one at a time" if len(local) > 1 else ""), pct=counter.pct)

    async def check_integration(name: str):
        try:
            r = await c.tools.health(name)
        finally:
            counter.step()
        level = "success" if r.ok and r.mode == "live" else "warning"
        ctx.progress(f"{name}: {r.detail}", pct=counter.pct, level=level)
        return r

    async def probe(alias: str):
        r = await probe_model(ctx, alias, counter)
        ctx.reporter.emit(f"{counter.n} of {counter.total} checks done", pct=counter.pct, log=False)
        return r

    async def probe_local_in_turn() -> list[Any]:
        rows: list[Any] = []
        for a in local:
            try:
                rows.append(await probe(a))
            except Exception as e:  # noqa: BLE001 - reported per model, like gather_io does
                rows.append(e)
        return rows

    results = await c.workers.gather_io(
        [check_integration(n) for n in integrations] + [probe(a) for a in remote] + [probe_local_in_turn()]
    )
    integ_rows = results[: len(integrations)]
    by_alias = dict(zip(remote, results[len(integrations): len(integrations) + len(remote)]))
    local_rows = results[-1]
    if isinstance(local_rows, BaseException):
        local_rows = [local_rows] * len(local)
    by_alias.update(zip(local, local_rows))
    model_rows = [by_alias[a] for a in aliases]

    warnings: list[str] = []
    integ_out = []
    for name, r in zip(integrations, integ_rows):
        if isinstance(r, BaseException):
            integ_out.append({"integration": name, "ok": False, "mode": "unknown", "detail": str(r)})
            warnings.append(f"{name}: health check crashed ({r})")
            continue
        integ_out.append(r.model_dump())
        if not r.ok:
            warnings.append(f"{name}: {r.detail}")
        elif r.mode == "mock":
            warnings.append(f"{name}: using a mock adapter; results will not count as evidence")

    model_out = []
    for alias, r in zip(aliases, model_rows):
        if isinstance(r, BaseException):
            r = {"alias": alias, "passed": False, "available": False, "detail": f"{type(r).__name__}: {r}"}
        model_out.append(r)
        if r.get("available") and not r.get("passed"):
            warnings.append(f"model {alias} is reachable but failed the probe: {r.get('detail')}")

    passed = {r["alias"] for r in model_out if r.get("passed")}
    ctx.progress("Choosing the model for each task from the models that passed", pct=97)
    online_ok, online_why = c.router.online_allowed(ctx.policy)
    output = {
        "config_fingerprint": fingerprint,
        "releases": ws["releases"],
        "docs_site_url": ws["docs_site_url"],
        "integrations": integ_out,
        "models": model_out,
        "online_models_allowed": online_ok,
        "online_models_reason": online_why or "allowed by the project and the global policy",
        "effective_routes": effective_routes(ctx, passed),
    }
    if not passed:
        answered = [r["alias"] for r in model_out if r.get("available")]
        if answered:
            raise StageFailed(
                f"No model passed the readiness probe. {', '.join(answered)} answered, but failed the check: see the "
                "table of models for why. Choose another model under Models to check, then retry this step.",
                output,
            )
        raise StageFailed(
            "No model passed the readiness probe. Start Ollama and pull a model "
            "(for example `ollama pull qwen2.5:14b-instruct`), or allow an online model, then retry this step.",
            output,
        )
    return StageOutcome(output=output, warnings=warnings)
