from __future__ import annotations

import time

import httpx

from app.llm.config import ModelConfig
from app.llm.providers.base import LLMProvider, LLMRequest, LLMResponse, ProviderError, refusal


class OpenAICompatibleProvider(LLMProvider):
    """OpenAI /chat/completions shape. Also covers Azure OpenAI, vLLM, LM Studio and similar gateways."""

    def __init__(self, cfg):
        super().__init__(cfg)
        self._reasons: set[str] = set()     # models that take max_completion_tokens and no temperature

    async def complete(self, model: ModelConfig, req: LLMRequest, on_tokens=None) -> LLMResponse:
        key = await self.ready()
        body: dict = {
            "model": model.model,
            "messages": [{"role": "system", "content": req.system}, *req.messages],
            "temperature": req.temperature,
            "max_tokens": req.max_tokens,
        }
        if req.json_schema is not None:
            if model.structured_output == "schema":
                body["response_format"] = {
                    "type": "json_schema",
                    "json_schema": {"name": "output", "schema": req.json_schema, "strict": False},
                }
            else:
                body["response_format"] = {"type": "json_object"}
        t0 = time.perf_counter()
        if model.model in self._reasons:
            self._for_reasoning(body)
        try:
            async with httpx.AsyncClient(timeout=self.cfg.timeout_s) as client:
                url, headers = f"{self.cfg.base_url.rstrip('/')}/chat/completions", {"Authorization": f"Bearer {key}"} if key else {}
                r = await client.post(url, json=body, headers=headers)
                if r.status_code == 400 and "temperature" in body and any(w in r.text for w in ("max_completion_tokens", "temperature")):
                    self._reasons.add(model.model)
                    self._for_reasoning(body)
                    r = await client.post(url, json=body, headers=headers)
                if r.is_error:
                    raise ProviderError(f"openai-compatible: {refusal(r)}")
                data = r.json()
        except httpx.HTTPError as e:
            raise ProviderError(f"openai-compatible: {e}") from e
        return LLMResponse(
            text=data["choices"][0]["message"].get("content") or "",
            model=model.model,
            provider="openai_compatible",
            latency_ms=int((time.perf_counter() - t0) * 1000),
            usage=data.get("usage", {}),
        )

    @staticmethod
    def _for_reasoning(body: dict) -> None:
        """Reasoning models name the limit differently, count their reasoning in it and refuse a temperature."""
        body.pop("temperature", None)
        body["max_completion_tokens"] = body.pop("max_tokens") + 8000

    async def health(self, model: ModelConfig) -> tuple[bool, str]:
        if not model.configured:
            return False, "no model id configured"
        if not self.cfg.api_key and self.cfg.needs_key:
            return False, f"set {self.cfg.api_key_env} to enable" if self.cfg.api_key_env else "its key is missing"
        return True, "credentials present (reachability checked by probe)"
