from __future__ import annotations

import time

import httpx

from app.llm.config import ModelConfig
from app.llm.providers.base import LLMProvider, LLMRequest, LLMResponse, ProviderError, refusal


THINKING = 8000     # current models think before they answer, and that counts as output too


class AnthropicProvider(LLMProvider):
    """JSON is enforced by the prompt contract and the output guard (structured_output: prompt)."""

    async def complete(self, model: ModelConfig, req: LLMRequest, on_tokens=None) -> LLMResponse:
        key = await self.ready()
        body = {
            "model": model.model,
            "max_tokens": req.max_tokens + THINKING,        # no temperature: the API refuses it since October 2026
            "system": req.system,
            "messages": req.messages,
        }
        t0 = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=self.cfg.timeout_s) as client:
                r = await client.post(
                    f"{self.cfg.base_url.rstrip('/')}/v1/messages",
                    json=body,
                    headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
                )
                if r.is_error:
                    raise ProviderError(f"anthropic: {refusal(r)}")
                data = r.json()
        except httpx.HTTPError as e:
            raise ProviderError(f"anthropic: {e}") from e
        text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
        return LLMResponse(
            text=text,
            model=model.model,
            provider="anthropic",
            latency_ms=int((time.perf_counter() - t0) * 1000),
            usage=data.get("usage", {}),
        )

    async def health(self, model: ModelConfig) -> tuple[bool, str]:
        if not model.configured:
            return False, "no model id configured"
        if not self.cfg.api_key:
            return False, f"set {self.cfg.api_key_env} to enable" if self.cfg.api_key_env else "its key is missing"
        return True, "credentials present (reachability checked by probe)"
