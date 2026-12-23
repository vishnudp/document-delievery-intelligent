"""What a person sets for the use of Playwright MCP (app/domain/ui_check.py): the portals of a project, and what each feature uses.

A password is never stored or typed in here. A role names a file on the server that holds a signed-in session."""
from __future__ import annotations

import re
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator

NAME = r"^[a-z0-9][a-z0-9-]{0,39}$"


class Role(BaseModel):
    """A kind of user. `sign_in` names a file on the server with a signed-in session; without one the role is a visitor."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=60)
    sign_in: str | None = Field(default=None, pattern=NAME)


class Portal(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    id: str = Field(pattern=NAME)
    name: str = Field(min_length=1, max_length=80)
    url: str = Field(max_length=500)
    roles: list[Role] = Field(min_length=1, max_length=8)

    @field_validator("url")
    @classmethod
    def _url(cls, v: str) -> str:
        u = urlsplit(v)
        if u.scheme not in ("http", "https") or not u.hostname or "@" in u.netloc or re.search(r"\s", v):
            raise ValueError("The address of a portal starts with http:// or https:// and has no user name in it")
        return v

    @field_validator("roles")
    @classmethod
    def _roles(cls, v: list[Role]) -> list[Role]:
        if len({r.name.casefold() for r in v}) != len(v):
            raise ValueError("Two roles of a portal have the same name")
        return v


class Step(BaseModel):
    """One action a person wrote down. Only these press or fill in anything."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    do: Literal["open", "click", "type", "choose"]
    on: str = Field(min_length=1, max_length=200)       # a path to open, or the name that is shown on the button, link or field
    value: str = Field(default="", max_length=300)


class Where(BaseModel):
    model_config = ConfigDict(extra="forbid")
    portal: str = Field(pattern=NAME)
    roles: list[str] = Field(default_factory=list, max_length=8)      # empty: all roles of the portal


class FeatureConfig(BaseModel):
    """Saved with the names of the product's configuration (FeatureDocumentationConfig)."""
    model_config = ConfigDict(extra="forbid")
    enabled: bool = False
    gapAnalysis: bool = True
    userManual: bool = True
    uiValidation: bool = True
    screenshotCapture: bool = True
    networkCapture: bool = False
    where: list[Where] = Field(default_factory=list, max_length=10)      # empty: every portal of the project
    paths: list[str] = Field(default_factory=list, max_length=20)        # start pages. Empty: the address of the portal
    steps: list[Step] = Field(default_factory=list, max_length=40)
    max_pages: int = Field(default=8, ge=1, le=30)                       # for each role

    @field_validator("paths")
    @classmethod
    def _paths(cls, v: list[str]) -> list[str]:
        v = list(dict.fromkeys(p.strip() for p in v if p.strip()))
        if any(len(p) > 500 or re.search(r"\s", p) or not re.match(r"/|#|https?://", p) for p in v):
            raise ValueError("A start page is a path such as /app/events, or a full address on the portal")
        return v


def config_of(stored: dict | None) -> FeatureConfig:
    return FeatureConfig(**(stored or {}))


def chosen(cfg: FeatureConfig, portals: list[Portal]) -> list[tuple[Portal, list[Role]]]:
    """The portals and roles a feature is looked at with."""
    if not cfg.where:
        return [(p, p.roles) for p in portals]
    by = {p.id: p for p in portals}
    out = []
    for w in cfg.where:
        if p := by.get(w.portal):
            roles = [r for r in p.roles if not w.roles or r.name in w.roles]
            if roles:
                out.append((p, roles))
    return out
