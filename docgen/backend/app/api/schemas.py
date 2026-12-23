from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.pipeline.stages import release_list
from app.tools.factory import SUPPORTED_INTEGRATIONS

Classification = Literal["public", "internal", "confidential", "restricted"]


class LLMPolicyIn(BaseModel):
    allow_online: bool = False
    data_classification: Classification = "internal"
    route_overrides: dict[str, str] = Field(default_factory=dict)


class WorkspaceCreate(BaseModel):
    name: str = Field(min_length=3, max_length=120)
    platform: str = Field(default="iGOT Karmayogi", min_length=2, max_length=120)
    description: str = Field(default="", max_length=2000)
    releases: list[str] = Field(min_length=1)
    docs_site_url: str = ""      # "": the project has no documentation site yet
    enabled_integrations: list[str] = Field(default_factory=lambda: list(SUPPORTED_INTEGRATIONS))
    llm_policy: LLMPolicyIn = LLMPolicyIn()

    @field_validator("name", "platform", "description")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip()

    @field_validator("releases")
    @classmethod
    def _releases(cls, v: list[str]) -> list[str]:
        return release_list(v)

    @field_validator("docs_site_url")
    @classmethod
    def _url(cls, v: str) -> str:
        v = v.strip()
        if v and not re.match(r"^https?://[^\s]+$", v):
            raise ValueError("docs_site_url must be an http(s) URL")
        return v

    @field_validator("enabled_integrations")
    @classmethod
    def _integrations(cls, v: list[str]) -> list[str]:
        bad = sorted(set(v) - set(SUPPORTED_INTEGRATIONS))
        if bad:
            raise ValueError(f"unsupported integrations {bad}")
        return sorted(set(v), key=SUPPORTED_INTEGRATIONS.index)


class ReleasesIn(BaseModel):
    releases: list[str] = Field(min_length=1, max_length=99)

    @field_validator("releases")
    @classmethod
    def _releases(cls, v: list[str]) -> list[str]:
        return release_list(v)


class WorkspaceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    platform: str
    description: str
    releases: list[str]
    docs_site_url: str
    enabled_integrations: list[str]
    llm_policy: dict[str, Any]
    created_at: datetime
    archived: bool = False
    menu_off: list[str] = []
    latest_run_id: str | None = None
    latest_requirements_run_id: str | None = None      # Requirement Intelligence (BRD, PRD, FRS), beside the documentation pipeline


class StageRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    stage_no: int
    stage_key: str
    status: str
    attempt: int
    model_override: str | None
    inputs: dict[str, Any] | None = None
    progress: dict[str, Any] | None = None
    output: dict[str, Any] | None
    warnings: list[str]
    error: str | None
    started_at: datetime | None
    completed_at: datetime | None


class RunOut(BaseModel):
    id: str
    workspace_id: str
    status: str
    kind: str = "documentation"      # documentation | requirements
    created_at: datetime
    reopened: int | None = None      # opened for a change that was not made yet, so it can be put back
    stages: list[StageRunOut]


class StartStageIn(BaseModel):
    model_override: str | None = None
    inputs: dict[str, Any] | None = None


class BrowseItem(BaseModel):
    key: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9]{1,9}-\d{1,7}$")
    summary: str | None = Field(default=None, max_length=300)


class ImportPreviewIn(BaseModel):
    text: str = Field(default="", max_length=500_000)
    browse_items: list[BrowseItem] = Field(default_factory=list, max_length=2000)
    split_commas: bool = True


class ImportCreateIn(ImportPreviewIn):
    name: str = Field(min_length=1, max_length=120)
    files_only: bool = False      # every feature of the list uses uploaded files instead of Jira and Confluence

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        return v.strip()


class EntryToggleIn(BaseModel):
    entry_ids: list[str] = Field(min_length=1, max_length=5000)
    included: bool | None = None
    files_only: bool | None = None
