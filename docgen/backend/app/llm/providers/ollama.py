from __future__ import annotations

import asyncio
import json
import time

import httpx

from app.llm.config import ModelConfig
from app.llm.providers.base import LLMProvider, LLMRequest, LLMResponse, ProviderError


PARALLEL_KNOWN_S = 600      # ask again after this, because Ollama can be restarted with other settings


class OllamaProvider(LLMProvider):
    """Local models through Ollama's /api/chat, with schema-constrained output when the model config allows it."""

    def __init__(self, cfg):
        super().__init__(cfg)
        self._ctx: dict[str, int] = {}
        self._parallel: dict[str, float] = {}      # model -> when it was last seen answering two requests at once

    def _num_ctx(self, model: ModelConfig, req: LLMRequest) -> int:
        """Smallest context that fits. The window costs memory and time even when empty. Changing it reloads
        the model and loses the cached prompt, so it only ever grows."""
        chars = len(req.system) + sum(len(m["content"]) for m in req.messages)
        need = chars // 3 + req.max_tokens + 256   # 3 characters a token is pessimistic for English and JSON
        size = next((s for s in (8192, 16384, 32768, 65536) if s >= need), need)
        size = max(min(size, model.context_window), self._ctx.get(model.model, 0))
        self._ctx[model.model] = size
        return size

    async def complete(self, model: ModelConfig, req: LLMRequest, on_tokens=None) -> LLMResponse:
        stream = on_tokens is not None
        payload: dict = {
            "model": model.model,
            "messages": [{"role": "system", "content": req.system}, *req.messages],
            "stream": stream,
            "options": {"temperature": req.temperature, "num_predict": req.max_tokens, "num_ctx": self._num_ctx(model, req)},
        }
        if self.cfg.keep_alive:
            payload["keep_alive"] = self.cfg.keep_alive
        if model.think is not None:
            payload["think"] = model.think
        if req.json_schema is not None:
            payload["format"] = req.json_schema if model.structured_output == "schema" else "json"
        t0 = time.perf_counter()
        url = f"{self.cfg.base_url.rstrip('/')}/api/chat"
        try:
            async with httpx.AsyncClient(timeout=self.cfg.timeout_s) as client:
                if not stream:
                    r = await client.post(url, json=payload)
                    r.raise_for_status()
                    data = r.json()
                else:
                    data = await self._stream(client, url, payload, on_tokens)
        except httpx.HTTPError as e:
            raise ProviderError(f"ollama: {e}") from e
        return LLMResponse(
            text=data.get("message", {}).get("content", ""),
            model=model.model,
            provider="ollama",
            latency_ms=int((time.perf_counter() - t0) * 1000),
            usage={"prompt_tokens": data.get("prompt_eval_count"), "completion_tokens": data.get("eval_count")},
        )

    async def _loaded_ctx(self, client: httpx.AsyncClient, model: ModelConfig) -> int:
        """The context the model is loaded with. Asking with another one would load it again."""
        r = await client.get(f"{self.cfg.base_url.rstrip('/')}/api/ps", timeout=10)
        r.raise_for_status()
        loaded = {m.get("name"): m.get("context_length") for m in r.json().get("models", [])}
        size = loaded.get(model.model) or loaded.get(f"{model.model}:latest") or self._ctx.get(model.model) or min(16384, model.context_window)
        self._ctx[model.model] = max(size, self._ctx.get(model.model, 0))
        return self._ctx[model.model]

    async def parallel(self, model: ModelConfig) -> bool:
        """Two very short requests at once. With OLLAMA_NUM_PARALLEL=1 the second one starts when the first has ended.
        Ollama does not tell the number, so it is tried out."""
        if time.monotonic() - self._parallel.get(model.model, -PARALLEL_KNOWN_S) < PARALLEL_KNOWN_S:
            return True
        url = f"{self.cfg.base_url.rstrip('/')}/api/chat"

        async def ask(client, ctx, n) -> tuple[float, float]:
            payload = {"model": model.model, "messages": [{"role": "user", "content": f"Count from {n} to {n + 40}."}], "stream": True,
                       "options": {"temperature": 0, "num_predict": 12, "num_ctx": ctx}}
            if self.cfg.keep_alive:
                payload["keep_alive"] = self.cfg.keep_alive
            if model.think is not None:
                payload["think"] = model.think
            first = None
            async with client.stream("POST", url, json=payload) as r:
                r.raise_for_status()
                async for line in r.aiter_lines():
                    if line.strip() and first is None:
                        first = time.perf_counter()
            end = time.perf_counter()
            return first or end, end

        try:
            async with httpx.AsyncClient(timeout=self.cfg.timeout_s) as client:
                ctx = await self._loaded_ctx(client, model)
                a, b = await asyncio.gather(ask(client, ctx, 1), ask(client, ctx, 100))
        except httpx.HTTPError:
            return False       # the step reports what is wrong when it asks for real
        both = max(a[0], b[0]) < min(a[1], b[1])       # both were writing at the same moment
        if both:
            self._parallel[model.model] = time.monotonic()
        return both

    async def health(self, model: ModelConfig) -> tuple[bool, str]:
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                r = await client.get(f"{self.cfg.base_url.rstrip('/')}/api/tags")
                r.raise_for_status()
                names = {m.get("name") for m in r.json().get("models", [])}
        except httpx.HTTPError as e:
            return False, f"Ollama not reachable at {self.cfg.base_url}: {e}"
        wanted = model.model if ":" in model.model else f"{model.model}:latest"
        if wanted in names or model.model in names:
            return True, "model available"
        return False, f"model {model.model} not pulled; run `ollama pull {model.model}`"

    @staticmethod
    async def _stream(client: httpx.AsyncClient, url: str, payload: dict, on_tokens) -> dict:
        parts: list[str] = []
        n = 0
        final: dict = {}
        async with client.stream("POST", url, json=payload) as r:
            r.raise_for_status()
            async for line in r.aiter_lines():
                if not line.strip():
                    continue
                chunk = json.loads(line)
                if chunk.get("error"):
                    raise ProviderError(f"ollama: {chunk['error']}")
                piece = chunk.get("message", {}).get("content", "")
                if piece:
                    parts.append(piece)
                    n += 1
                    on_tokens(n)
                if chunk.get("done"):
                    final = chunk
        return {**final, "message": {"content": "".join(parts)}}
