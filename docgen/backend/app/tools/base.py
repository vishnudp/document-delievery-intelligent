"""Agentic tool layer.

An Integration (Jira, Confluence, GitHub, Postman ...) exposes a health check and a set of Tools.
Tools are the only way agents and stages touch external systems:
* typed JSON input schema (validated before the call),
* read_only flag (write tools need an explicit allow-list entry AND an approval gate upstream),
* outputs are redacted and tagged with a source_ref so they can be cited,
* read-only results are cached,
* mock adapters are labelled mock=True everywhere they surface.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from typing import Any

from jsonschema import Draft202012Validator
from pydantic import BaseModel, Field

from app.cache import CacheBackend, make_key
from app.security import redact


class ToolSpec(BaseModel):
    name: str
    description: str
    input_schema: dict[str, Any]
    read_only: bool = True
    integration: str


class ToolResult(BaseModel):
    ok: bool
    data: Any = None
    error: str | None = None
    source_ref: str | None = None
    mock: bool = False
    cached: bool = False


class HealthResult(BaseModel):
    integration: str
    ok: bool
    mode: str  # live | mock | disabled
    detail: str
    checked_scopes: list[str] = Field(default_factory=list)


Handler = Callable[..., Awaitable[ToolResult]]


class Tool:
    def __init__(self, spec: ToolSpec, handler: Handler, cache_ttl: int = 300):
        self.spec = spec
        self.handler = handler
        self.cache_ttl = cache_ttl
        self._validator = Draft202012Validator(spec.input_schema)

    def validate(self, args: dict[str, Any]) -> list[str]:
        return [e.message for e in self._validator.iter_errors(args)]


class Integration(ABC):
    name: str
    mock: bool = False

    @abstractmethod
    async def health(self) -> HealthResult: ...

    @abstractmethod
    def tools(self) -> list[Tool]: ...


class ToolPermissionError(PermissionError):
    pass


class ToolRegistry:
    def __init__(self, cache: CacheBackend):
        self.cache = cache
        self._integrations: dict[str, Integration] = {}
        self._tools: dict[str, Tool] = {}

    def register(self, integration: Integration) -> None:
        self._integrations[integration.name] = integration
        for t in integration.tools():
            self._tools[t.spec.name] = t

    def integrations(self) -> dict[str, Integration]:
        return dict(self._integrations)

    def specs(self, allowed: set[str] | None = None) -> list[dict[str, Any]]:
        return [t.spec.model_dump() for n, t in self._tools.items() if allowed is None or n in allowed]

    async def health(self, integration: str) -> HealthResult:
        integ = self._integrations.get(integration)
        if integ is None:
            return HealthResult(integration=integration, ok=False, mode="disabled", detail="integration not registered")
        try:
            return await integ.health()
        except Exception as e:  # health checks must never crash a stage
            return HealthResult(integration=integration, ok=False, mode="mock" if integ.mock else "live",
                                detail=f"{type(e).__name__}: {e}")

    async def call(self, name: str, args: dict[str, Any], allowed: set[str] | None = None,
                   allow_write: bool = False, refresh: bool = False) -> ToolResult:
        tool = self._tools.get(name)
        if tool is None:
            return ToolResult(ok=False, error=f"unknown tool '{name}'")
        if allowed is not None and name not in allowed:
            raise ToolPermissionError(f"tool '{name}' is not allowed in this stage")
        if not tool.spec.read_only and not allow_write:
            raise ToolPermissionError(f"tool '{name}' writes to an external system and needs explicit approval")
        errors = tool.validate(args)
        if errors:
            return ToolResult(ok=False, error="invalid arguments: " + "; ".join(errors))

        # made-up answers must not be served once the real system is connected
        mock = self._integrations[tool.spec.integration].mock
        key = make_key("tool", name=name, args=args, mock=mock) if tool.spec.read_only and tool.cache_ttl > 0 else None
        if key and not refresh:
            hit = self.cache.get(key)
            if hit is not None:
                return ToolResult(**{**hit, "cached": True})
        try:
            result = await tool.handler(**args)
        except Exception as e:
            return ToolResult(ok=False, error=f"{type(e).__name__}: {redact(str(e))}")
        result.data = redact(result.data)
        if key and result.ok:
            self.cache.set(key, result.model_dump(), tool.cache_ttl)
        return result
