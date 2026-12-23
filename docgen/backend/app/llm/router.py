"""Model router: picks a model per task route, honours on-demand overrides, enforces data policy, falls back on failure."""
from __future__ import annotations

import asyncio
import copy
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from pydantic import BaseModel

from app.llm.config import LLMConfig, ModelConfig
from app.llm.providers import PROVIDER_TYPES, LLMProvider, LLMRequest, LLMResponse, ProviderError


class RoutingError(RuntimeError):
    pass


WRITING = "long_document"
DOCUMENT = "document:"      # "document:srs": the model of one document type
EVERY = "*"                 # the model a project chose for every task
TASK_ROUTES = ("requirements", "diagrams", WRITING, "gap_analysis")
DOWN_S = 300                # how long a model that costs credits or minutes is left alone after it did not answer


class WorkspaceLLMPolicy(BaseModel):
    """Per-workspace policy captured in stage 1. It can only narrow the global policy."""

    allow_online: bool = False
    data_classification: str = "internal"  # public | internal | confidential | restricted
    # {task, "document:<type>" or "*": model alias}. The most exact one counts.
    route_overrides: dict[str, str] = {}

    def chosen(self, route: str) -> str | None:
        steps = [route, WRITING] if route.startswith(DOCUMENT) else [route]
        if steps[-1] in TASK_ROUTES:
            steps.append(EVERY)
        return next((self.route_overrides[r] for r in steps if self.route_overrides.get(r)), None)


@dataclass
class RouteDecision:
    candidates: list[ModelConfig]
    skipped: dict[str, str] = field(default_factory=dict)


class LLMRouter:
    def __init__(self, config: LLMConfig, providers: dict[str, LLMProvider] | None = None):
        self.config = config
        self.providers: dict[str, LLMProvider] = providers or {
            name: PROVIDER_TYPES[p.type](p) for name, p in config.providers.items() if p.type in PROVIDER_TYPES
        }
        self._down: dict[str, float] = {}
        self.only: set[str] | None = None            # models released for one organisation (app/tenancy.py). None: all
        self.before: Callable[[], None] | None = None     # asked before every request; raises RoutingError when it must not be made

    def limited(self, only: list[str] | None, before: Callable[[], None] | None = None) -> LLMRouter:
        other = copy.copy(self)
        other.only, other.before = None if only is None else set(only), before
        return other

    def with_models(self, config: LLMConfig, providers: dict[str, LLMProvider]) -> LLMRouter:
        """The same router with more models (app/llm/added.py)."""
        other = copy.copy(self)
        other.config, other.providers = config, providers
        return other

    def online_allowed(self, policy: WorkspaceLLMPolicy) -> tuple[bool, str]:
        g = self.config.policy
        if not g.allow_online:
            return False, "online models disabled globally"
        if not policy.allow_online:
            return False, "this project does not allow online models"
        if policy.data_classification in g.block_online_for_classifications:
            return False, f"data classification '{policy.data_classification}' must stay local"
        return True, ""

    def blocked(self, m: ModelConfig, policy: WorkspaceLLMPolicy) -> str | None:
        if self.only is not None and m.alias not in self.only:
            return "not released for this organisation"
        if not m.configured:
            return "no model id configured"
        if m.problem:
            return m.problem
        if m.provider not in self.providers:
            return f"provider {m.provider} not available"
        if why := self.providers[m.provider].unavailable():
            return why
        if m.locality == "online":
            ok, why = self.online_allowed(policy)
            if not ok:
                return why
        return None

    def resolve(self, route: str, policy: WorkspaceLLMPolicy, override: str | None = None) -> RouteDecision:
        if override:
            m = self.config.models.get(override)
            if m is None:
                raise RoutingError(f"unknown model alias '{override}'")
            why = self.blocked(m, policy)
            if why:
                raise RoutingError(f"model '{override}' not allowed: {why}")
            return RouteDecision([m])

        route_override = policy.chosen(route)
        if route_override not in self.config.models:      # its model was taken out of the configuration
            route_override = None
        chain = [route_override] if route_override else []
        base = WRITING if route.startswith(DOCUMENT) else route
        chain += [a for a in self.config.routes.get(base, self.config.routes["default"]) if a not in chain]

        decision = RouteDecision([])
        if route_override and self.config.models[route_override].locality == "local":
            # the project chose its own model for this task: when it fails, the text must not go to an online one instead
            for alias in [a for a in chain if self.config.models[a].locality == "online"]:
                chain.remove(alias)
                decision.skipped[alias] = "a local model is chosen for this task"
        for alias in chain:
            m = self.config.models[alias]
            why = self.blocked(m, policy)
            if why:
                decision.skipped[alias] = why
            else:
                decision.candidates.append(m)
        if not decision.candidates:
            raise RoutingError(f"no allowed model for route '{route}': {decision.skipped}")
        return decision

    def allowed_models(self, policy: WorkspaceLLMPolicy) -> list[ModelConfig]:
        return [m for m in self.config.models.values() if self.blocked(m, policy) is None]

    async def complete(
        self, req: LLMRequest, route: str, policy: WorkspaceLLMPolicy, override: str | None = None,
        on_tokens=None, on_attempt=None,
    ) -> tuple[LLMResponse, ModelConfig]:
        decision = self.resolve(route, policy, override)
        if self.before:
            self.before()
        errors: list[str] = []
        for m in decision.candidates:
            provider = self.providers[m.provider]
            if m.whole_document and m is not decision.candidates[-1] and time.monotonic() - self._down.get(m.alias, -DOWN_S) < DOWN_S:
                errors.append(f"{m.alias}: did not answer a moment ago")
                continue
            for attempt in range(1 if m.whole_document else self.config.policy.max_retries_per_model):
                if on_attempt:
                    on_attempt(m.alias, attempt + 1)
                try:
                    return await provider.complete(m, req, on_tokens), m
                except ProviderError as e:
                    errors.append(f"{m.alias}#{attempt + 1}: {e}")
                    if m.whole_document:
                        self._down[m.alias] = time.monotonic()
                        break
                    await asyncio.sleep(min(2 ** attempt, 8) * 0.25)
        raise RoutingError("all candidate models failed: " + " | ".join(errors))

    async def health(self, alias: str) -> tuple[bool, str]:
        m = self.config.models[alias]
        if self.only is not None and alias not in self.only:
            return False, "not released for this organisation"
        if m.provider not in self.providers:
            return False, f"provider {m.provider} not available"
        return await self.providers[m.provider].health(m)
