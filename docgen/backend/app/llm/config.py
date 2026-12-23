from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Literal

import yaml
from dotenv import dotenv_values
from pydantic import BaseModel, Field

_ENV = re.compile(r"\$\{([A-Z0-9_]+)(?::-([^}]*))?\}")


def _env(name: str) -> str | None:
    """The process environment, then backend/.env (which pydantic-settings reads without exporting it)."""
    return os.environ.get(name) or dotenv_values(".env").get(name) or None


def _expand(value):
    if isinstance(value, str):
        return _ENV.sub(lambda m: _env(m.group(1)) or m.group(2) or "", value)
    if isinstance(value, dict):
        return {k: _expand(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_expand(v) for v in value]
    return value


class ProviderConfig(BaseModel):
    type: Literal["ollama", "openai_compatible", "anthropic", "rovo_cli", "fake"]
    base_url: str = ""
    command: str = ""               # Rovo: how its command line tool is started
    api_key_env: str | None = None
    timeout_s: float = 120
    keep_alive: str | None = None   # Ollama: how long the model stays loaded between requests
    # of a model that was added in the app (app/llm/added.py)
    key: str | None = Field(default=None, repr=False)      # None: from the environment
    needs_key: bool = True
    public_only: bool = False       # an organisation typed the address, so it must not lead into the network of the server

    @property
    def api_key(self) -> str | None:
        if self.key is not None:
            return self.key or None
        return _env(self.api_key_env) if self.api_key_env else None


class ModelConfig(BaseModel):
    alias: str = ""
    provider: str
    model: str
    locality: Literal["local", "online"]
    context_window: int = 8192
    structured_output: Literal["schema", "json", "prompt"] = "prompt"
    whole_document: bool = False    # write a document in one request, instead of one request for each section
    source_chars: int | None = None # evidence sent with one request; None: DOCUMENT_SOURCE_CHARS
    problem: str | None = None      # why it cannot be used at the moment
    think: bool | None = None       # Ollama reasoning models: false skips the hidden reasoning, which is slow

    @property
    def configured(self) -> bool:
        return bool(self.model)


class GlobalPolicy(BaseModel):
    allow_online: bool = True
    block_online_for_classifications: list[str] = Field(default_factory=lambda: ["restricted"])
    max_retries_per_model: int = 2


class LLMConfig(BaseModel):
    providers: dict[str, ProviderConfig]
    models: dict[str, ModelConfig]
    routes: dict[str, list[str]]
    policy: GlobalPolicy = GlobalPolicy()

    def model_post_init(self, _ctx) -> None:
        for alias, m in self.models.items():
            m.alias = alias
            if m.provider not in self.providers:
                raise ValueError(f"model {alias} references unknown provider {m.provider}")
        for route, chain in self.routes.items():
            for alias in chain:
                if alias not in self.models:
                    raise ValueError(f"route {route} references unknown model {alias}")
        if "default" not in self.routes:
            raise ValueError("routes.default is required")


def load_llm_config(path: Path | str) -> LLMConfig:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return LLMConfig.model_validate(_expand(raw))
