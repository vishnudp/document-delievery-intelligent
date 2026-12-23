"""Models that were added in the app, besides those of llm_config.yaml.

A model belongs to the platform, which offers it to the organisations it chooses, or to one organisation only. It runs in Ollama on this
server, on another server of our own, or at an online service with a key of its own. The key is kept encrypted (app/secret_box.py).
A project decides as before whether text may leave the server: a model counts as online or local like one of the file.
"""
from __future__ import annotations

import asyncio
import ipaddress
import json
import re
from urllib.parse import urlsplit

import httpx
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.llm.config import LLMConfig, ModelConfig, ProviderConfig
from app.llm.providers import PROVIDER_TYPES, LLMProvider, LLMRequest, ProviderError
from app.models import AddedModel
from app.secret_box import CannotRead, unlock

TYPES = {"ollama": "ollama", "own": "openai_compatible", "openai": "openai_compatible", "anthropic": "anthropic"}
ANTHROPIC = "https://api.anthropic.com"
MOST_CONTEXT = 32768      # of a model in Ollama: more needs more memory and time, also when it stays empty


def rows(db: Session, tenant_id: str | None) -> list[AddedModel]:
    """Those of the platform, and those of one organisation."""
    q = select(AddedModel).order_by(AddedModel.created_at, AddedModel.id)
    return list(db.scalars(q.where(or_(AddedModel.tenant_id.is_(None), AddedModel.tenant_id == tenant_id) if tenant_id else AddedModel.tenant_id.is_(None))))


def ollama_name(config: LLMConfig) -> str | None:
    return next((n for n, p in config.providers.items() if p.type == "ollama"), None)


def owner(row_id: str) -> str:
    return f"model:{row_id}"


def describe(s: Settings, config: LLMConfig, r: AddedModel) -> tuple[ModelConfig, ProviderConfig | None]:
    """What the router needs. None: the Ollama of this server, which is there already."""
    local = r.kind in ("ollama", "own")
    m = ModelConfig(alias=r.alias, provider=(ollama_name(config) or "ollama") if r.kind == "ollama" else owner(r.id), model=r.model, locality="local" if local else "online",
                    context_window=r.context_window, structured_output={"ollama": "schema", "anthropic": "prompt"}.get(r.kind, "json"), think=False if r.thinks else None)
    if r.kind == "ollama":
        return m, None
    key = ""
    if r.secret:
        try:
            key = unlock(s, owner(r.id), r.secret).get("token", "")
        except CannotRead:
            m.problem = "its saved key cannot be read; enter it again"
    return m, ProviderConfig(type=TYPES[r.kind], base_url=r.address, key=key, needs_key=not local, public_only=not local and not r.by_platform, timeout_s=3600 if local else 180)


def merged(s: Settings, config: LLMConfig, providers: dict[str, LLMProvider], extra: list[AddedModel]) -> tuple[LLMConfig, dict[str, LLMProvider]]:
    """The file with the added models. They come last in the automatic order, so they change nothing that worked before."""
    models, confs, live = dict(config.models), dict(config.providers), dict(providers)
    new = []
    for r in extra:
        if r.alias in models:       # the file got a model of this name later
            continue
        m, p = describe(s, config, r)
        if p is not None:
            confs[m.provider], live[m.provider] = p, PROVIDER_TYPES[p.type](p)
        elif m.provider not in confs:
            continue
        models[r.alias] = m
        new.append(r.alias)
    return config.model_copy(update={"models": models, "providers": confs, "routes": {k: [*v, *new] for k, v in config.routes.items()}}), live


# ------------------------------------------------------------------ trying one before it is saved

async def check_own_server(address: str) -> None:
    """A model counts as local only when its server is not on the internet. Else a project that forbids online models would send its text there."""
    u = urlsplit(address)
    if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password:
        raise ValueError("The address must start with http:// or https://, without a user name.")
    try:
        found = await asyncio.get_running_loop().getaddrinfo(u.hostname, u.port or (443 if u.scheme == "https" else 80))
    except (OSError, UnicodeError) as e:
        raise ValueError(f"The address {u.hostname} was not found.") from e
    for f in found:
        ip = ipaddress.ip_address(f[4][0].split("%")[0])
        if (getattr(ip, "ipv4_mapped", None) or ip).is_global:
            raise ValueError(f"{u.hostname} is on the internet, so text would leave your network. Add it as an online service.")


async def try_out(provider: LLMProvider, m: ModelConfig) -> None:
    """One very short question. ValueError with what the service said."""
    try:
        await asyncio.wait_for(provider.complete(m, LLMRequest(system="Answer with one word.", messages=[{"role": "user", "content": "Say OK."}], max_tokens=50)), 90)
    except asyncio.TimeoutError as e:
        raise ValueError("The model did not answer within 90 seconds.") from e
    except (ProviderError, KeyError, ValueError, IndexError, TypeError) as e:
        raise ValueError(f"The model did not answer: {e}") from e


# ------------------------------------------------------------------ Ollama on this server

class Ollama:
    def __init__(self, base_url: str, transport: httpx.AsyncBaseTransport | None = None):
        self.base, self.transport = base_url.rstrip("/"), transport

    def _client(self, timeout: float | None = 10) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=timeout, transport=self.transport)

    async def installed(self) -> list[dict]:
        """Without those that cannot write text, such as embeddings."""
        async with self._client() as c:
            r = await c.get(f"{self.base}/api/tags")
            r.raise_for_status()
        return [{"name": m["name"], "size": m.get("size"), "parameters": (m.get("details") or {}).get("parameter_size")} for m in r.json().get("models", [])
                if "bert" not in ((m.get("details") or {}).get("family") or "")]

    async def about(self, name: str) -> dict:
        """{context_window, thinks}. ValueError: not here, or it cannot write."""
        async with self._client() as c:
            r = await c.post(f"{self.base}/api/show", json={"model": name})
        if r.status_code == 404:
            raise ValueError(f"{name} is not installed on this server. Download it first.")
        r.raise_for_status()
        d = r.json()
        can = d.get("capabilities")
        if can is not None and "completion" not in can:
            raise ValueError(f"{name} cannot write text, so it is of no use here.")
        size = next((v for k, v in (d.get("model_info") or {}).items() if k.endswith(".context_length") and isinstance(v, int)), 8192)
        return {"context_window": min(size, MOST_CONTEXT), "thinks": "thinking" in (can or [])}

    async def download(self, name: str, state: dict) -> None:
        """Fills `state` with {status, done, total} while it runs, and {error} when it fails."""
        try:
            async with self._client(None) as c, c.stream("POST", f"{self.base}/api/pull", json={"model": name}) as r:
                if r.is_error:
                    await r.aread()
                    raise ValueError(_said(r))
                async for line in r.aiter_lines():
                    if not line.strip():
                        continue
                    d = json.loads(line)
                    if d.get("error"):
                        raise ValueError(d["error"])
                    state["status"] = d.get("status", "")
                    if d.get("total"):
                        state["parts"][d.get("digest", "")] = (d.get("completed", 0), d["total"])
            if state["status"] != "success":
                raise ValueError("The download ended too early. Start it again: it goes on where it stopped.")
            state["finished"] = True
        except (httpx.HTTPError, ValueError) as e:
            state["error"] = str(e) or type(e).__name__
        finally:
            state["running"] = False


def _said(r: httpx.Response) -> str:
    try:
        return str(r.json()["error"])
    except (ValueError, KeyError, TypeError):
        return f"Ollama answered {r.status_code}."


NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/:-]{0,199}")
