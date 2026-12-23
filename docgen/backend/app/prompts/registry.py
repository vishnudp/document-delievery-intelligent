"""Loads versioned JSON prompt templates. Code refers to templates by id; the version is logged with every call."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, field_validator


MASTER_FRAME = ("\nPROJECT INSTRUCTIONS:\n{text}\nEND OF PROJECT INSTRUCTIONS. They decide style and emphasis only. "
                "Every other rule in this prompt still applies.")


class Grounding(BaseModel):
    require_citations: bool = True
    unknown_token: str = "UNKNOWN"
    # When set, every object with this field must quote, word for word, text from one of its cited sources.
    quote_field: str | None = None
    # When true, every number and every URL path in a statement must appear in one of its cited sources.
    check_literals: bool = False
    # Leave out single statements that fail these checks when most of the answer passes, instead of asking for all of it again.
    drop_unsupported: bool = False


class Generation(BaseModel):
    temperature: float = 0.0
    max_tokens: int = 2048


class PromptTemplate(BaseModel):
    id: str
    version: str
    description: str
    route: str = "default"
    system: str
    # The part of `system` a project can replace with its own writing instructions, put where {{master}} stands.
    master: str | None = None
    user_template: str
    output_schema: dict[str, Any]
    grounding: Grounding = Grounding()
    generation: Generation = Generation()
    max_repair_attempts: int = 2
    cache: bool = True
    fixtures: dict[str, Any] = Field(default_factory=dict)

    @field_validator("system", "master", mode="before")
    @classmethod
    def _join(cls, v):
        return "\n".join(v) if isinstance(v, list) else v


class PromptRegistry:
    def __init__(self, directory: Path):
        self.directory = Path(directory)
        base = json.loads((self.directory / "_base_guardrails.json").read_text(encoding="utf-8"))
        self.base_system: str = "\n".join(base["system"])
        self.base_version: str = base["version"]
        self._templates: dict[str, PromptTemplate] = {}
        for f in sorted(self.directory.glob("*.json")):
            if f.name.startswith("_"):
                continue
            t = PromptTemplate.model_validate_json(f.read_text(encoding="utf-8"))
            if t.id in self._templates:
                raise ValueError(f"duplicate prompt id {t.id}")
            self._templates[t.id] = t

    def get(self, prompt_id: str) -> PromptTemplate:
        try:
            return self._templates[prompt_id]
        except KeyError as e:
            raise KeyError(f"unknown prompt template '{prompt_id}'") from e

    def list(self) -> list[dict[str, str]]:
        return [{"id": t.id, "version": t.version, "route": t.route, "description": t.description}
                for t in self._templates.values()]

    def system_for(self, t: PromptTemplate, platform: str = "iGOT Karmayogi", master: str | None = None) -> str:
        """`master` replaces the template's own writing instructions. The rules around it always stay."""
        system = t.system
        if t.master is not None:
            system = system.replace("{{master}}", t.master if master is None else MASTER_FRAME.format(text=master.strip()))
        return f"{self.base_system}\n\n{system}".replace("{{platform}}", platform, 1)

    @staticmethod
    def render_user(t: PromptTemplate, inputs: Any, sources: list[dict], tools: list[dict] | None = None) -> str:
        """Compact JSON, one source per line: indentation is a fifth of the tokens a local model has to read."""
        dump = lambda o: json.dumps(o, ensure_ascii=False, separators=(", ", ": "))  # noqa: E731
        rows = lambda xs: "[\n" + ",\n".join(dump(x) for x in xs) + "\n]" if xs else "[]"  # noqa: E731
        values = {"inputs": dump(inputs), "sources": rows(sources), "tools": rows(tools or []),
                  "output_schema": dump(t.output_schema)}
        # one pass, so text inside a source that looks like a placeholder is never expanded
        return re.sub(r"\{\{(inputs|sources|tools|output_schema)\}\}", lambda m: values[m.group(1)], t.user_template)
