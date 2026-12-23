"""The contract every agent keeps.

An agent reads the Project Data Hub and returns an AgentResult. It never writes to another system and never carries out an action:
what it wants done goes into `proposals`, which the orchestrator hands to app/delivery/governance.py. Numbers come with their formula
and inputs so they can be recomputed; statements come with evidence; every result says how good the data was and how sure it is.
When the data is not good enough, it says so and proposes nothing.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, ClassVar

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

CONFIDENCE = ("high", "medium", "low", "insufficient")


class Evidence(BaseModel):
    ref: str                      # "work_item:<id>", "worklog:<id>", "period:<id>", "source:<system>:<record>"
    text: str = ""


class Finding(BaseModel):
    statement: str
    severity: str = "info"        # info | warning | problem
    evidence: list[Evidence] = Field(default_factory=list)


class Metric(BaseModel):
    key: str
    title: str
    value: float | None
    unit: str = ""
    formula: str = ""
    inputs: dict[str, Any] = Field(default_factory=dict)


class Proposal(BaseModel):
    action: str
    title: str
    summary: str = ""
    payload: dict = Field(default_factory=dict)
    evidence: list[Evidence] = Field(default_factory=list)
    options: list = Field(default_factory=list)
    risk: str | None = None


class DataQuality(BaseModel):
    records: int = 0
    completeness: float | None = None
    sample_size: int = 0
    stale_share: float | None = None
    conflicts: int = 0
    grade: str = "unknown"        # good | fair | poor | unknown
    notes: list[str] = Field(default_factory=list)


class AgentResult(BaseModel):
    summary: str = ""
    findings: list[Finding] = Field(default_factory=list)
    metrics: list[Metric] = Field(default_factory=list)
    proposals: list[Proposal] = Field(default_factory=list)
    data_quality: DataQuality = Field(default_factory=DataQuality)
    confidence: str = "insufficient"
    confidence_reason: str = ""
    assumptions: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    ai_generated: list[str] = Field(default_factory=list)       # which fields a model wrote; empty: none
    data_as_of: str | None = None


@dataclass(frozen=True)
class AgentContext:
    db: Session
    settings: Any
    tenant_id: str
    project_id: str
    actor: str
    trigger: str


class Agent:
    key: ClassVar[str]
    title: ClassVar[str]
    module: ClassVar[str]
    description: ClassVar[str] = ""
    timeout_s: ClassVar[float] = 120
    max_attempts: ClassVar[int] = 2
    Params: ClassVar[type[BaseModel]] = BaseModel

    async def run(self, ctx: AgentContext, params: BaseModel) -> AgentResult:  # pragma: no cover - interface
        raise NotImplementedError


AGENTS: dict[str, Agent] = {}


def register(agent: Agent) -> Agent:
    AGENTS[agent.key] = agent
    return agent
