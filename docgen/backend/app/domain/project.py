"""A project's own settings and master prompt.

backend/.env holds the defaults; a project stores only what differs from them. The connections are those of its organisation
(app/tenancy.py): a project never has tokens of its own.
"""
from __future__ import annotations

import dataclasses
import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import tenancy
from app.agent.runner import AgentRunner
from app.config import Settings
from app.models import PipelineRun, PromptVersion, Workspace

from app.domain.jira_lists import PROJECT_CLAUSE as _PROJECT
from app.domain.portals import Portal
_Jql = Annotated[str | None, Field(max_length=2000)]


NOT_IN_ENV = {"jira_project_keys", "swagger_urls", "portals"}      # only a project has these


class ProjectSettings(BaseModel):
    """None: the server's default."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    jira_project_keys: list[str] = Field(default=[], max_length=20)
    swagger_urls: list[str] = Field(default=[], max_length=10)    # read again for every run
    portals: list[Portal] = Field(default=[], max_length=10)      # what Playwright may open (app/domain/ui_check.py)
    jira_feature_jql: _Jql = None
    jira_release_jql: _Jql = None
    jira_child_jql: _Jql = None
    jira_extra_jql: _Jql = None      # "": list nothing outside the features
    docs_repo: str | None = Field(default=None, max_length=200, pattern=r"^([\w.-]+/[\w.-]+)?$")   # "": none
    docs_features_path: str | None = Field(default=None, max_length=300)
    docs_base_branch: str | None = Field(default=None, max_length=200)
    analysis_branch_policy: str | None = Field(default=None, max_length=200)
    architecture_review_required: bool | None = None
    monitor_interval_minutes: int | None = Field(default=None, ge=0, le=43_200)
    analysis_max_files: int | None = Field(default=None, ge=5, le=1000)
    system_max_files: int | None = Field(default=None, ge=5, le=2000)
    document_source_chars: int | None = Field(default=None, ge=2000, le=200_000)
    requirement_mode: Literal["quick", "thorough"] | None = None
    requirement_limit: int | None = Field(default=None, ge=20, le=5000)
    requirement_chunk_chars: int | None = Field(default=None, ge=1000, le=100_000)

    @field_validator("jira_project_keys")
    @classmethod
    def _keys(cls, v: list[str]) -> list[str]:
        v = list(dict.fromkeys(k.strip().upper() for k in v if k.strip()))
        bad = [k for k in v if not re.fullmatch(r"[A-Z][A-Z0-9_]{1,19}", k)]
        if bad:
            raise ValueError(f"{', '.join(bad)} is not a Jira project key. A key looks like KB")
        return v

    @field_validator("swagger_urls")
    @classmethod
    def _links(cls, v: list[str]) -> list[str]:
        v = list(dict.fromkeys(u.strip() for u in v if u.strip()))
        if any(len(u) > 1000 or not re.fullmatch(r"https?://[^\s/@]+(/\S*)?", u) for u in v):
            raise ValueError("Each Swagger link is on its own line, starts with http:// or https:// and has no user name in it")
        return v

    @field_validator("portals")
    @classmethod
    def _portals(cls, v: list[Portal]) -> list[Portal]:
        if len({p.id for p in v}) != len(v) or len({p.name.casefold() for p in v}) != len(v):
            raise ValueError("Two portals have the same name")
        return v

    @field_validator("jira_feature_jql", "jira_release_jql", "jira_child_jql", "jira_extra_jql")
    @classmethod
    def _no_order(cls, v: str | None) -> str | None:
        if v and re.search(r"\border\s+by\b", v, re.I):
            raise ValueError("leave ORDER BY out, the app sorts the result")
        return v

    @field_validator("jira_feature_jql", "jira_child_jql", "jira_release_jql", "docs_features_path")
    @classmethod
    def _not_empty(cls, v: str | None) -> str | None:
        if v == "":
            raise ValueError("cannot be empty. Use the default instead")
        return v

    @field_validator("jira_release_jql")
    @classmethod
    def _release(cls, v: str | None) -> str | None:
        if v and "{release}" not in v:
            raise ValueError("must contain {release}, which is replaced by the quarter, for example Q7")
        return v


def scoped(jql: str, keys: list[str], own: bool) -> str:
    """The query limited to the project's Jira projects. A query written for this project keeps its own project clause."""
    if not keys or not jql.strip():
        return jql
    clause = f'project = "{keys[0]}"' if len(keys) == 1 else "project in ({})".format(", ".join(f'"{k}"' for k in keys))
    if _PROJECT.search(jql):
        return jql if own else _PROJECT.sub(lambda _: clause, jql)
    return f"{clause} AND ({jql})"


def effective(base: Settings, own: ProjectSettings) -> Settings:
    values = {k: v for k, v in own.model_dump(exclude=NOT_IN_ENV).items() if v is not None}
    for k in ("jira_feature_jql", "jira_extra_jql"):
        values[k] = scoped(values.get(k, getattr(base, k)), own.jira_project_keys, k in values)
    for k in ("docs_repo", "docs_base_branch", "analysis_branch_policy"):
        if values.get(k) == "":
            values[k] = None
    return base.model_copy(update=values)


def container_for(c, ws: Workspace):
    """The services of the project's organisation with this project's settings. Everything that runs for a project gets this one."""
    c = tenancy.container_of_project(c, ws)
    runner = c.runner.for_platform(ws.platform)
    return dataclasses.replace(c, root=c.root or c, settings=effective(c.settings, ProjectSettings(**(ws.settings or {}))), runner=runner,
                               agent=AgentRunner(runner, c.tools))


def for_run(c, db: Session, run_id: str):
    return container_for(c, db.get(Workspace, db.get(PipelineRun, run_id).workspace_id))


# ------------------------------------------------------------------ master prompt

PROMPT_ID = "documents.section"


def current_prompt(db: Session, ws_id: str) -> PromptVersion | None:
    return db.scalar(select(PromptVersion).where(PromptVersion.workspace_id == ws_id).order_by(PromptVersion.version.desc()).limit(1))


_PLACE = re.compile(r"<\s*(feature|document|jira[ _-]?issues|jira|audience|platform)[ _-]?(?:names?|keys?)?\s*>", re.I)
MASTER_CHARS = 30_000
MASTER = "*"        # in the prompts of a feature: its own master prompt
DOCUMENT, AUDIENCE = "<DocumentName>", "<Audience>"


def issue_lines(keys: list[str], issues: list[dict] | None) -> str:
    """One line for each Jira issue of a feature, with what it is."""
    known = {i["key"]: i for i in issues or []}
    lines = []
    for k in keys:
        i = known.get(k, {})
        facts = ", ".join(filter(None, [i.get("type"), i.get("status")]))
        lines.append(f"- {k}" + (f": {i['summary'].strip()}" if i.get("summary") else "") + (f" ({facts})" if facts else ""))
    return "\n".join(lines) or "- None. The feature is known by its name only."


def fill(text: str, feature: str, document: str, keys: list[str], audience: str = "INPUTS.audience", platform: str = "", issues: list[dict] | None = None) -> str:
    """<FeatureName>, <DocumentName>, <JiraKeys>, <JiraIssues>, <Platform> and <Audience> in a prompt, also written as <feature_name> and so on."""
    values = {"feature": feature, "document": document, "jira": ", ".join(keys) or "no Jira issue", "jiraissues": issue_lines(keys, issues),
              "audience": audience, "platform": platform or "documented"}
    return _PLACE.sub(lambda m: values[re.sub(r"[ _-]", "", m.group(1).lower())], text)


def named(spec: list[dict], feature: str) -> list[dict]:
    """The sections with the name of the feature in their titles and guidance."""
    put = lambda t: fill(t, feature, DOCUMENT, [], AUDIENCE)  # noqa: E731
    return [{**s, "title": put(s["title"]), **({"table": [put(c) for c in s["table"]]} if s.get("table") else {}), **({"guidance": put(s["guidance"])} if s["llm"] else {})} for s in spec]


def instructions(p: PromptVersion | None, doc_key: str, default: str, prompts: dict | None = None) -> str:
    """The writing instructions for a document, with placeholders. `prompts`: what one feature has of its own."""
    own = (prompts or {}).get(doc_key)
    parts = [((p.documents or {}).get(doc_key) or "").strip() if p else "", ((own or {}).get("extra") or "").strip()]
    text = ((prompts or {}).get(MASTER) or {}).get("text") or (p.text if p and p.text is not None else default)
    for title, extra in zip(("For this document", "For this document of this feature"), parts):
        text += f"\n\n{title}:\n{extra}" if extra else ""
    return text


def guided(spec: list[dict], p: PromptVersion | None, doc_key: str, own: dict | None = None) -> list[dict]:
    """The sections of a document with the guidance of the feature, else of the project, else the default one."""
    changed = {**(((p.sections if p else None) or {}).get(doc_key) or {}), **((own or {}).get("sections") or {})}
    return [{**s, "guidance": changed[s["key"]]} if s["llm"] and changed.get(s["key"], "").strip() else s for s in spec]


def changed_sections(given: dict[str, dict[str, str]], specs: dict[str, list[dict]]) -> dict[str, dict[str, str]]:
    """Only known sections, and only where the text differs from `specs` (by doc_key)."""
    out: dict[str, dict[str, str]] = {}
    for key, secs in given.items():
        base = {s["key"]: s["guidance"] for s in specs.get(key, []) if s["llm"]}
        if mine := {k: v.strip() for k, v in secs.items() if k in base and v.strip() and v.strip() != base[k]}:
            out[key] = mine
    return out
