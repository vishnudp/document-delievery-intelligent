"""Is the assistant available, what may it read, what may it prepare: three separate questions.

Settings of the assistant use the inherited settings (platform → organisation → business unit → project) with one extra rule:
a lower level can only narrow. A switch that is off anywhere above stays off below; a list of what is allowed is the intersection
of the lists set on the way; a list of what is switched off is their union; the way of acting is the strictest one. Below the
project come the person (as_user_access) and their roles (assistant.roles_off).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.assistant.models import AsUserAccess
from app.core import settings as config
from app.core.settings import Key

G = "Assistant"
LEVELS = ("platform", "tenant", "business_unit", "project")
CLASSES = ("public", "internal", "confidential", "restricted")
MODES = ("read_only", "approval", "controlled")          # strictest first
VERTICALS = ("help", "pipeline", "delivery", "knowledge")

for k in (
    Key("assistant.enabled", "Assistant available", "bool", True, LEVELS, G,
        help="Off at any level: off for everything below it. A lower level cannot switch it on again."),
    Key("assistant.signed_in.enabled", "Assistant for signed-in people", "bool", True, LEVELS, G, help="The project copilot."),
    Key("assistant.visitor.enabled", "Assistant for visitors (public help only)", "bool", True, ("platform",), G,
        help="Visitors only ever get answers from the public help."),
    Key("assistant.areas", "Areas the assistant may answer about", "list", list(VERTICALS), LEVELS, G, choices=VERTICALS,
        help="help: the guides; pipeline: projects, runs, documents; delivery: delivery intelligence; knowledge: search in documents, decisions and notes."),
    Key("assistant.capabilities_off", "Capabilities switched off", "list", [], LEVELS, G, allow_empty=True,
        help="Keys of capabilities, for example finance.summary. The permission simulator lists them."),
    Key("assistant.classifications", "Data classifications it may show", "list", ["public", "internal", "confidential"], LEVELS, G, choices=CLASSES,
        help="A capability whose data has another classification is refused, whatever the person's permissions."),
    Key("assistant.actions", "What the assistant may do", "enum", "approval", LEVELS, G, choices=MODES,
        help="read_only: answers only. approval: prepares changes; after you confirm they go to the Decision register. "
             "controlled: as approval, and drafts with low risk (a report) are written right after you confirm."),
    Key("assistant.roles_off", "Roles without the assistant", "list", [], ("tenant", "business_unit", "project"), G, allow_empty=True,
        help="People whose roles in the project are all in this list do not get the assistant there."),
    Key("assistant.pii", "Personal data in answers", "enum", "mask", LEVELS, G, choices=("mask", "block"),
        help="mask: e-mail, phone, Aadhaar, PAN, account numbers and similar are shown as [hidden]; block: an answer that contains them is refused."),
    Key("assistant.use_model", "Let a local model phrase the answers", "bool", True, LEVELS, G,
        help="Figures always come from the records; the model may only rephrase them, and a text with a figure that is not in the records is "
             "thrown away. Only local models are used: the small one of assistant.model. When it is not installed or too slow "
             "(assistant.phrase_seconds), the answer from the records is shown as it is."),
    Key("assistant.embeddings", "Understand questions by meaning with a local embedding model", "bool", True, LEVELS, G,
        help="nomic-embed-text through the local Ollama; without it (or when it does not answer) the words are compared by TF-IDF alone."),
    Key("assistant.model", "Local model for the assistant", "str", "local-fast", ("platform", "tenant"), G, allow_empty=True,
        help="An alias from the model list whose locality is local; local-fast (qwen3:4b) by default, small enough to phrase every answer. "
             "An alias that is not installed or not local: no phrasing. Empty: the default local chain (larger and slower)."),
    Key("assistant.phrase_seconds", "Seconds the model may take to phrase an answer", "int", 20, ("platform", "tenant"), G, minimum=3, maximum=120,
        help="After this the answer from the records is shown as it is. Choosing a tool for a question in other words gets the same time."),
    Key("assistant.executive_roles", "Roles that get answers worded for executives", "list", [], LEVELS, G, allow_empty=True,
        help="Keys of roles, for example a Sponsor role of your organisation: the outcome first, short, without item detail. "
             "The person can choose another wording in the assistant panel. It never changes what they may see."),
    Key("assistant.vendor_roles", "Roles that get answers worded for a vendor team", "list", [], LEVELS, G, allow_empty=True,
        help="Keys of roles: answers start from the team's commitments and say what is expected next."),
    Key("assistant.context_minutes", "Minutes a conversation remembers its project and question", "int", 30, ("platform", "tenant"), G, minimum=1, maximum=1440,
        help="After this long without a question, the next question starts afresh: no project, sprint or waiting question is taken from before. "
             "Sign-in itself expires separately."),
    Key("assistant.rate_per_hour", "Questions per person per hour", "int", 120, LEVELS, G, minimum=1, maximum=5000),
    Key("assistant.visitor.rate_per_hour", "Visitor questions per address per hour", "int", 30, ("platform",), G, minimum=1, maximum=1000),
    Key("assistant.retention_days", "Days conversations are kept", "int", 90, ("platform", "tenant"), G, minimum=1, maximum=3650),
):
    config.register(k)

NARROW_BOOL = ("assistant.enabled", "assistant.signed_in.enabled", "assistant.use_model")
NARROW_ALLOWED = ("assistant.areas", "assistant.classifications")
NARROW_UNION = ("assistant.capabilities_off", "assistant.roles_off")
NARROW_MIN = {"assistant.actions": MODES, "assistant.pii": ("block", "mask")}


def _links(db: Session, tenant_id: str | None, project_id: str | None) -> list[tuple[str, str]]:
    if not tenant_id:
        return [("platform", config.PLATFORM_ID)]
    return config.chain(db, tenant_id, project_id)


def narrowed(db: Session, tenant_id: str | None, project_id: str | None, key: str) -> tuple[Any, str]:
    """The value of a setting under the narrow-only rule, and the level that decided it."""
    k = config.KEYS[key]
    links = _links(db, tenant_id, project_id)
    rows = config._rows(db, links, [key])
    values = [(lvl, rows[(lvl, sid, key)].value) for lvl, sid in links if (lvl, sid, key) in rows]
    if not values:
        return k.default, "default"
    if key in NARROW_BOOL:
        off = next(((lvl, v) for lvl, v in values if v is False), None)
        return (False, off[0]) if off else (True, values[-1][0])
    if key in NARROW_ALLOWED:
        every = list(k.choices or k.default)
        allowed = set(every)
        for _, v in values:
            allowed &= set(v)
        return [x for x in every if x in allowed], values[-1][0]
    if key in NARROW_UNION:
        out: list = []
        for _, v in values:
            out += [x for x in v if x not in out]
        return out, values[-1][0]
    if key in NARROW_MIN:
        order = NARROW_MIN[key]
        lvl, v = min(values, key=lambda x: order.index(x[1]) if x[1] in order else len(order))
        return v, lvl
    return values[-1][1], values[-1][0]      # numbers and text: the lowest level that sets it, as other settings


def value(db: Session, tenant_id: str | None, project_id: str | None, key: str) -> Any:
    return narrowed(db, tenant_id, project_id, key)[0]


def refuse_widening(db: Session, tenant_id: str | None, level: str, scope_id: str, project_id: str | None, key: str, v: Any) -> str | None:
    """Why a value may not be set at this level because a higher level is stricter, or None. Explicit deny above wins."""
    if key not in NARROW_BOOL + NARROW_ALLOWED + tuple(NARROW_MIN) or v is None:
        return None
    links = config.links_for(db, tenant_id or "", level, scope_id, project_id)
    above = links[:-1]
    rows = config._rows(db, above, [key])
    for lvl, sid in above:
        r = rows.get((lvl, sid, key))
        if r is None:
            continue
        name = lvl.replace("tenant", "organisation").replace("_", " ")
        if key in NARROW_BOOL and r.value is False and v is True:
            return f"It is switched off for the {name}. A lower level cannot switch it on again."
        if key in NARROW_ALLOWED and set(v) - set(r.value):
            return f"The {name} allows only {', '.join(r.value)}. A lower level can only narrow that."
        if key in NARROW_MIN:
            order = NARROW_MIN[key]
            if v in order and r.value in order and order.index(v) > order.index(r.value):
                return f"The {name} sets {r.value}. A lower level cannot allow more."
    return None


@dataclass
class Access:
    """What the assistant is for this person in this place. `on` False: `why` says it in words fit to show."""
    on: bool
    why: str = ""
    areas: list[str] = field(default_factory=list)
    off: list[str] = field(default_factory=list)
    classes: list[str] = field(default_factory=list)
    actions: str = "read_only"
    pii: str = "mask"
    use_model: bool = False
    origin: dict = field(default_factory=dict)


def access(db: Session, settings, tenant_id: str | None, project_id: str | None, user: str | None, roles: list[str] | None = None) -> Access:
    if not getattr(settings, "assistant", True):
        return Access(False, "The assistant is not installed on this server.")
    origin = {}
    for key in ("assistant.enabled", "assistant.signed_in.enabled"):
        on, where = narrowed(db, tenant_id, project_id, key)
        origin[key] = where
        if not on:
            return Access(False, "The assistant is switched off here by your organisation." if where != "platform"
                          else "The assistant is switched off on this platform.", origin=origin)
    ua = db.scalar(select(AsUserAccess).where(AsUserAccess.tenant_id == tenant_id, AsUserAccess.user == user)) if user and tenant_id else None
    if ua is not None and not ua.enabled:
        return Access(False, "The assistant is switched off for your account. Ask an administrator of your organisation.", origin={**origin, "user": "user"})
    if project_id and roles:
        off_roles, where = narrowed(db, tenant_id, project_id, "assistant.roles_off")
        if off_roles and all(r in off_roles for r in roles):
            return Access(False, "The assistant is not offered for your role in this project.", origin={**origin, "assistant.roles_off": where})
    a = Access(True, areas=value(db, tenant_id, project_id, "assistant.areas"), off=value(db, tenant_id, project_id, "assistant.capabilities_off"),
               classes=value(db, tenant_id, project_id, "assistant.classifications"), actions=value(db, tenant_id, project_id, "assistant.actions"),
               pii=value(db, tenant_id, project_id, "assistant.pii"), use_model=value(db, tenant_id, project_id, "assistant.use_model"), origin=origin)
    if ua is not None and ua.read_only:
        a.actions, a.origin["assistant.actions"] = "read_only", "user"
    return a


def describe(db: Session, tenant_id: str | None, level: str, scope_id: str, project_id: str | None = None) -> list[dict]:
    """The assistant's settings at one level, with the value in force under the narrow-only rule."""
    rows = [s for s in config.describe(db, tenant_id or "", level, scope_id, project_id) if s["key"].startswith("assistant.")]
    for s in rows:
        if s["key"] in NARROW_BOOL + NARROW_ALLOWED + NARROW_UNION + tuple(NARROW_MIN):
            pid = project_id if level == "project" else None
            v, where = narrowed(db, tenant_id if level != "platform" else None, pid, s["key"])
            s["effective"], s["effective_from"] = v, where
            s["narrow_only"] = True
    return rows
