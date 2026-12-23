"""What a request to a model used. Everything here is for the figures on the "Usage and cost" page: nothing in it may stop a step.

`input` counts everything that was sent. `repeated` is the part of it that the request before, to the same model, began with too:
an online service with a prompt cache charges much less for it. `cached` is what the service itself says it read from its cache.
"""
from __future__ import annotations

import logging
import math
import os
from dataclasses import dataclass
from typing import Any

from sqlalchemy import update

from app.llm.providers.base import LLMRequest, LLMResponse
from app.models import DocumentVersion, LLMCall

log = logging.getLogger("docgen.usage")
CHARS_PER_TOKEN = 4      # for a model that does not say how much it used. Marked as an estimate wherever it is shown


@dataclass
class Usage:
    input: int | None = None
    output: int | None = None
    repeated: int | None = None
    cached: int | None = None
    source: str | None = None       # model: counted by the model | log: read from its log later | estimate: from the length of the text
    parts: dict[str, int] | None = None


def counted(usage: dict[str, Any]) -> tuple[int | None, int | None, int | None]:
    """(input, output, cached) from the answer of Ollama, OpenAI or Anthropic. Each has its own names for them."""
    if usage.get("input_tokens") is not None:       # Anthropic counts what it took from its cache apart from the input
        cached = usage.get("cache_read_input_tokens") or 0
        return usage["input_tokens"] + cached + (usage.get("cache_creation_input_tokens") or 0), usage.get("output_tokens"), cached
    return usage.get("prompt_tokens"), usage.get("completion_tokens"), (usage.get("prompt_tokens_details") or {}).get("cached_tokens")


class Meter:
    """One for the whole server: it remembers the last request to each model."""

    def __init__(self) -> None:
        self._last: dict[str, str] = {}

    def measure(self, alias: str, req: LLMRequest, resp: LLMResponse, sources: list[dict]) -> Usage:
        try:
            return self._measure(alias, req, resp, sources)
        except Exception:
            log.exception("a request could not be counted")
            return Usage()

    def _measure(self, alias: str, req: LLMRequest, resp: LLMResponse, sources: list[dict]) -> Usage:
        text = "\n".join([req.system, *(m["content"] for m in req.messages)])
        same = len(os.path.commonprefix([text, self._last.get(alias, "")]))
        self._last[alias] = text
        sent, written, cached = counted(resp.usage or {})
        source = "model"
        if sent is None or written is None:
            source = "estimate"
            sent = math.ceil(len(text) / CHARS_PER_TOKEN) if sent is None else sent
            written = math.ceil(len(resp.text) / CHARS_PER_TOKEN) if written is None else written
        first = len(req.messages[0]["content"])
        evidence = min(sum(len(str(s.get("text", ""))) for s in sources), first)
        return Usage(sent, written, round(sent * same / max(len(text), 1)), cached, source,
                     {"instructions": len(req.system), "sources": evidence, "task": first - evidence,
                      "corrections": sum(len(m["content"]) for m in req.messages[1:])})


def belongs_to(db, v: DocumentVersion) -> None:
    """The requests that wrote this document, since its last version was saved."""
    db.execute(update(LLMCall).where(LLMCall.run_id == v.run_id, LLMCall.feature_id == v.feature_id, LLMCall.doc_code == v.code, LLMCall.stage_no == 13,
                                     LLMCall.document_version_id.is_(None)).values(document_version_id=v.id))
