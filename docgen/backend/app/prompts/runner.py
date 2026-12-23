"""PromptRunner = template + router + guard + cache + call logging. Every stage calls the LLM through this."""
from __future__ import annotations

import copy
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from app.cache import CacheBackend, make_key
from app.llm.providers import LLMRequest
from app.llm import usage
from app.llm.router import LLMRouter, RoutingError, WorkspaceLLMPolicy
from app.prompts.guard import GuardReport, check_output, repair_message, without_unsupported
from app.prompts.registry import PromptRegistry


class GuardFailure(RuntimeError):
    def __init__(self, prompt_id: str, report: GuardReport):
        super().__init__(f"{prompt_id}: output failed validation: {report.errors[:5]}")
        self.report = report


@dataclass
class CallRecord:
    prompt_id: str
    prompt_version: str
    model_alias: str
    provider: str
    cache_hit: bool
    latency_ms: int
    guard_ok: bool
    guard_report: dict
    model_id: str | None = None
    used: usage.Usage = field(default_factory=usage.Usage)
    attempt: int = 1


@dataclass
class GuardedResult:
    data: Any
    model_alias: str
    prompt_id: str
    prompt_version: str
    cache_hit: bool
    report: GuardReport
    attempts: int = 1
    latency_ms: int = 0
    calls: list[CallRecord] = field(default_factory=list)


class PromptRunner:
    def __init__(self, registry: PromptRegistry, router: LLMRouter, cache: CacheBackend, cache_ttl: int = 86_400):
        self.registry = registry
        self.router = router
        self.cache = cache
        self.cache_ttl = cache_ttl
        self.platform = "iGOT Karmayogi"
        self.meter = usage.Meter()

    def for_platform(self, platform: str) -> PromptRunner:
        """The same runner, with the project's platform named in every prompt."""
        other = copy.copy(self)
        other.platform = platform
        return other

    def with_services(self, router: LLMRouter, cache: CacheBackend) -> PromptRunner:
        """The same runner, with the models and the cache of one organisation."""
        other = copy.copy(self)
        other.router, other.cache = router, cache
        return other

    async def run(
        self,
        prompt_id: str,
        inputs: Any,
        sources: list[dict],
        policy: WorkspaceLLMPolicy,
        model_override: str | None = None,
        tools: list[dict] | None = None,
        on_call: Callable[[CallRecord], None] | None = None,
        on_tokens: Callable[[int], None] | None = None,
        on_attempt: Callable[[str, int], None] | None = None,
        refresh: bool = False,
        master: str | None = None,
        schema: dict | None = None,
        tries: int | None = None,
    ) -> GuardedResult:
        """`refresh` ignores a cached answer (the new one replaces it), for an explicit "regenerate".
        `master`: the project's writing instructions, for a template that has a place for them.
        `tries`: how often the model may answer, if not as often as the template says."""
        t = self.registry.get(prompt_id)
        if schema is not None:      # another shape of answer, with the same rules
            t = t.model_copy(update={"output_schema": schema})
        source_ids = {s["id"] for s in sources}
        source_texts = {s["id"]: str(s.get("text", "")) for s in sources}
        titles = {s["id"]: str(s.get("title", "")) for s in sources}
        system = self.registry.system_for(t, self.platform, master)
        user = self.registry.render_user(t, inputs, sources, tools)

        decision = self.router.resolve(t.route, policy, model_override)
        # One key per candidate: an answer from a fallback model is cached too, under that model's own key.
        keys: dict[str, str] = {}
        if t.cache and t.generation.temperature == 0:
            keys = {m.alias: make_key("llm", model=f"{m.alias}:{m.model}", prompt=t.id, version=t.version,
                                      base=self.registry.base_version, system=system, user=user)
                    for m in decision.candidates}
        for key in [] if refresh else keys.values():
            hit = copy.deepcopy(self.cache.get(key))  # callers edit the data; the cached copy must not change
            if hit is not None:
                rec = CallRecord(t.id, t.version, hit["model_alias"], "cache", True, 0, True, {}, next((m.model for m in decision.candidates if m.alias == hit["model_alias"]), None))
                if on_call:
                    on_call(rec)
                return GuardedResult(hit["data"], hit["model_alias"], t.id, t.version, True,
                                     GuardReport(**hit["report"]), 0, 0, [rec])

        messages = [{"role": "user", "content": user}]
        result_calls: list[CallRecord] = []
        report = GuardReport(ok=False, errors=["not attempted"])
        total_latency = 0
        tries = tries or t.max_repair_attempts + 1
        for attempt in range(tries):
            req = LLMRequest(system=system, messages=messages, json_schema=t.output_schema,
                             temperature=t.generation.temperature, max_tokens=t.generation.max_tokens)
            resp, model = await self.router.complete(req, t.route, policy, model_override,
                                                     on_tokens=on_tokens, on_attempt=on_attempt)
            total_latency += resp.latency_ms
            data, report = check_output(resp.text, t, source_ids, source_texts, titles)
            if not report.ok and t.grounding.drop_unsupported:
                last = attempt == tries - 1     # rather a short text than none
                fixed, less = without_unsupported(resp.text, t, source_ids, source_texts, 0.01 if last else 0.6, titles)
                if fixed is not None:
                    data, report = fixed, less
            rec = CallRecord(t.id, t.version, model.alias, resp.provider, False, resp.latency_ms,
                             report.ok, report.model_dump(), model.model, self.meter.measure(model.alias, req, resp, sources), attempt + 1)
            result_calls.append(rec)
            if on_call:
                on_call(rec)
            if report.ok:
                if model.alias in keys:
                    self.cache.set(keys[model.alias], {"data": copy.deepcopy(data), "model_alias": model.alias,
                                                       "report": report.model_dump()}, self.cache_ttl)
                return GuardedResult(data, model.alias, t.id, t.version, False, report,
                                     attempt + 1, total_latency, result_calls)
            messages = [*messages, {"role": "assistant", "content": resp.text},
                        {"role": "user", "content": repair_message(report)}]
        raise GuardFailure(t.id, report)


__all__ = ["PromptRunner", "GuardFailure", "GuardedResult", "CallRecord", "RoutingError"]
