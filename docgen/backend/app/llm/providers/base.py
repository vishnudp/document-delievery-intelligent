from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, Field

from app.llm.config import ModelConfig, ProviderConfig


class ProviderError(RuntimeError):
    """Transport/provider failure. The router treats it as 'retry, then try the next model'."""


def refusal(r) -> str:
    """What the service said when it refused a request. The status alone does not tell what to change."""
    try:
        said = r.json()["error"]["message"]
    except (ValueError, KeyError, TypeError):
        said = r.text
    return f"{r.status_code} {str(said)[:300]}"


class LLMRequest(BaseModel):
    system: str
    messages: list[dict[str, str]]
    json_schema: dict[str, Any] | None = None
    temperature: float = 0.0
    max_tokens: int = 2048


class LLMResponse(BaseModel):
    text: str
    model: str
    provider: str
    latency_ms: int = 0
    usage: dict[str, Any] = Field(default_factory=dict)


class LLMProvider(ABC):
    def __init__(self, cfg: ProviderConfig):
        self.cfg = cfg

    @abstractmethod
    async def complete(self, model: ModelConfig, req: LLMRequest,
                       on_tokens: Callable[[int], None] | None = None) -> LLMResponse:
        """`on_tokens(n)` is called with the running output token count when the provider streams."""

    async def ready(self) -> str | None:
        """The key for a request. Refuses a missing one, and an address inside the network of the server that an organisation typed."""
        key = self.cfg.api_key
        if not key and self.cfg.needs_key:
            raise ProviderError(f"missing API key env {self.cfg.api_key_env}" if self.cfg.api_key_env else "its key is missing")
        if self.cfg.public_only:
            from app.domain.swagger import check_address
            try:
                await check_address(self.cfg.base_url, setting=None, instead=" Use an address that is reachable from the internet.")
            except ValueError as e:
                raise ProviderError(str(e)) from e
        return key

    def unavailable(self) -> str | None:
        """Why this provider cannot be used on this computer at all. Such a model is passed over without trying it."""
        return None

    async def parallel(self, model: ModelConfig) -> bool:
        """Does the server work on two requests at the same time? Online services do."""
        return True

    @abstractmethod
    async def health(self, model: ModelConfig) -> tuple[bool, str]:
        """Return (reachable_and_model_available, detail)."""
