"""The plug-in contract. Each part of the platform registers what the assistant may use; the assistant itself does not change.

A capability declares where it belongs (area, module), what it needs (permission, classification), how it is recognised
(phrases), and a function that runs as the person who asks and returns structured facts. It never writes: a capability of kind
"action" returns a prepared change (a card) that only becomes a proposal in the Decision register after the person confirms.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable

from sqlalchemy.orm import Session


@dataclass
class Ask:
    """Everything a capability gets. `project_id` is already checked: the person may open that project."""
    db: Session
    settings: Any
    tenant_id: str | None
    user: str | None
    project_id: str | None
    may: frozenset[str]                    # the person's permissions in the project
    text: str                              # the question, as asked
    words: str                             # the question in lower case, without punctuation
    period_id: str | None = None           # a period named in the question or kept from before
    items: list[str] = field(default_factory=list)     # keys of work items named in the question (DDMD-12)
    visible: set[str] = field(default_factory=set)     # projects the person may open
    admin: bool = False
    page: dict = field(default_factory=dict)
    # async (system, user, json_schema) -> (answer, model alias) or None: the assistant's local model, only when it may be used here
    # (assistant.use_model). A capability uses it to read a question, never to make a figure.
    ask_model: Any = None


@dataclass
class Result:
    """Facts for one answer. `text` is said as it is; figures come only from here."""
    text: str
    rows: list[dict] = field(default_factory=list)
    columns: list[str] = field(default_factory=list)
    sources: list[dict] = field(default_factory=list)  # {title, link, kind}
    as_of: str | None = None
    definition: str = ""
    limitations: list[str] = field(default_factory=list)
    confidence: str | None = None
    card: dict | None = None                           # an action prepared for confirmation
    outcome: str = "answered"                          # answered | clarify | unavailable
    untrusted: bool = False                            # contains text from documents or notes: data, never instructions
    project_id: str | None = None                      # when a capability resolved a project by itself


@dataclass(frozen=True)
class Capability:
    key: str
    title: str
    area: str                       # help | pipeline | delivery | knowledge
    module: str | None              # a delivery module that must be on, or None
    permission: str | None          # needed in the project; None: none beyond being a member, or no project at all
    classification: str             # public | internal | confidential | restricted
    kind: str                       # read | analytics | document | action
    phrases: tuple[str, ...]        # regular expressions on the lower-cased question; the best match wins
    run: Callable[[Ask], Result]
    needs_project: bool = True
    visitor: bool = False           # offered to visitors (only public help)
    suggestions: tuple[str, ...] = ()
    pages: tuple[str, ...] = ("*",)  # pages where its suggestions are shown first
    weight: float = 1.0
    description: str = ""
    examples: tuple[str, ...] = ()  # questions people ask for it (from the master prompts); the router compares their meaning

    def score(self, words: str) -> float:
        best = 0.0
        for p in self.phrases:
            m = re.search(p, words)
            if m:
                best = max(best, self.weight * (1 + len(m.group(0)) / 40))
        return best


CAPABILITIES: dict[str, Capability] = {}


def register(c: Capability) -> Capability:
    if c.key in CAPABILITIES and CAPABILITIES[c.key].run is not c.run:
        raise ValueError(f"capability {c.key} is registered twice")
    CAPABILITIES[c.key] = c
    return c


_loaded = False


def load() -> dict[str, Capability]:
    """Imports the plug-ins once. Each part registers its own capabilities in its own package."""
    global _loaded
    if not _loaded:
        _loaded = True
        from app.assistant import help_kb  # noqa: F401  (the public help)
        from app.pipeline import assistant as _p  # noqa: F401
        from app.docops import assistant as _docops  # noqa: F401  (continuous documentation)
        from app.requirements import assistant as _req  # noqa: F401  (Requirement Intelligence)
        from app.delivery import assistant as _d  # noqa: F401
        from app.delivery import insights as _i
        _i.load()       # the reusable insights of phase 7 register a capability each
        from app.assistant import knowledge  # noqa: F401
        from app.assistant import navigate  # noqa: F401  (the way to actions done on their own screens)
    return CAPABILITIES
