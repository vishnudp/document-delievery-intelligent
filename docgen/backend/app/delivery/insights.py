"""Reusable insights: one definition, used everywhere.

An Insight is a capability of Delivery Intelligence written once, as a function of the Project Data Hub:

    compute(ctx, params) -> Report

`register(insight)` then makes it available in five places, all from that one function, so they can never disagree:

1. a delivery agent (app/delivery/agents/base.py AGENTS): it runs in the orchestrator, in workflows and on a schedule, its result is kept,
   and with propose=true its advice goes into the Decision register. It is listed on Help → Platform → Agents;
2. the MCP tool delivery_<key> (Help → Platform → MCP), which is that agent seen from outside the platform;
3. an HTTP endpoint, GET /api/projects/{id}/delivery/insights/{key}, for the screens and for any other program,
   and GET …/insights/{key}/report for the same report in Markdown;
4. an assistant capability (app/assistant/capabilities.py): questions in plain words get the same figures, the section asked about, and
   a link to the screen;
5. one generic screen in the app (frontend/src/delivery/Insight.tsx), because every report has the same shape.

A Report is deliberately plain: tiles (headline figures with their formula), sections (tables), findings (statements with their
evidence), notes about the data, and proposals. No language model is used: every figure is counted from records and can be checked.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Any, Callable, ClassVar

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.delivery.agents.base import (Agent, AgentContext, AgentResult, DataQuality, Evidence, Finding, Metric, Proposal,
                                      register as register_agent)

FORMATS = ("text", "num", "pct", "hours", "days", "minutes", "date", "datetime", "status", "list", "link")


# ------------------------------------------------------------------ the shape every report has

class Col(BaseModel):
    key: str
    label: str
    format: str = "text"                 # one of FORMATS: how the screen and the Markdown show it


class Tile(BaseModel):
    key: str                             # also the metric key of the agent: <insight>.<name>
    label: str
    value: float | str | None
    format: str = "num"
    hint: str = ""                       # one line under the figure
    tone: str = ""                       # good | warn | bad | "" (the screen colours it, with a word as well)
    formula: str = ""
    inputs: dict[str, Any] = Field(default_factory=dict)


class Section(BaseModel):
    key: str
    title: str
    description: str = ""
    columns: list[Col] = Field(default_factory=list)
    rows: list[dict] = Field(default_factory=list)
    empty: str = "Nothing to show."
    ask: str = ""                        # a regular expression on the question: the assistant shows this table when it matches


class Note(BaseModel):
    statement: str
    severity: str = "info"               # info | warning | problem
    ref: str = ""                        # work_item:<id>, code_change:<id>, incident:<id>, …
    ref_text: str = ""


class Report(BaseModel):
    key: str = ""
    title: str = ""
    summary: str = ""
    as_of: str | None = None
    scope: dict[str, Any] = Field(default_factory=dict)          # what it is about: sprint, release, person, day…
    tiles: list[Tile] = Field(default_factory=list)
    sections: list[Section] = Field(default_factory=list)
    findings: list[Note] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)               # about the data: what is missing, what is assumed
    records: int = 0                                             # how many records it read; 0: nothing to go on
    confidence: str | None = None                                # high | medium | low | insufficient; None: from records
    options: dict[str, list[dict]] = Field(default_factory=dict)  # choices for the parameters on the screen: {"period_id": [{value, label}]}
    proposals: list[Proposal] = Field(default_factory=list)      # filed only when the agent runs with propose=true


@dataclass
class Ctx:
    db: Session
    settings: Any
    tenant_id: str
    project_id: str
    actor: str
    today: date = field(default_factory=date.today)


@dataclass
class Insight:
    key: str                              # also the agent key and the MCP tool delivery_<key>
    title: str
    module: str                           # app/delivery/modules.py: must be on
    description: str
    Params: type[BaseModel]
    compute: Callable[[Ctx, Any], Report]
    how: list[str]                        # how it works, step by step (Help → Platform → Agents)
    runs: list[str]                       # when it runs
    proposes: str                         # what it puts into Decisions, if anything
    tab: str                              # where it is shown: a delivery tab (requirements, plan, team, engineering, devops, operations, agile)
    phrases: tuple[str, ...] = ()         # assistant: regular expressions on the question
    examples: tuple[str, ...] = ()        # assistant: questions people ask for it
    suggestions: tuple[str, ...] = ()
    weight: float = 1.2
    permission: str = "see"
    order: int = 50                       # position on its tab
    group: str = ""                       # area of its tab (GROUPS): Engineering Intelligence A–E, or DevOps build | deploy | release | environment


INSIGHTS: dict[str, Insight] = {}

# The five areas of Engineering Intelligence (the tab "engineering"), and where the insights written before them belong.
GROUPS = {"repository": "A. Repository", "review": "B. Code review and quality", "assist": "C. Development assistance",
          "tests": "D. Test automation", "productivity": "E. Engineering productivity",
          # DevOps and release (the tab "devops")
          "build": "Build intelligence", "deploy": "Deployment intelligence", "release": "Release intelligence",
          "environment": "Environment intelligence",
          # Production and incidents (the tab "operations")
          "monitor": "Monitoring and observability", "incident": "Incidents", "cause": "Root cause and defects", "learn": "Production quality"}
GROUP_OF = {"code_intelligence": "repository", "code_review": "review", "tech_debt": "review", "security_intelligence": "review",
            "developer_workbench": "assist", "test_orchestration": "tests", "cicd_intelligence": "build",
            "environment_management": "environment", "release_intelligence": "release",
            "production_monitoring": "monitor", "root_cause": "cause"}


# ------------------------------------------------------------------ small helpers for the insights

def pct(x: float | None) -> str:
    return "–" if x is None else f"{round(x * 100)}%"


def ratio(a: float, b: float) -> float | None:
    return round(a / b, 3) if b else None


def days_between(a: datetime | date | None, b: datetime | date | None) -> float | None:
    if a is None or b is None:
        return None
    if isinstance(a, datetime) and isinstance(b, datetime):
        a, b = _aware(a), _aware(b)
        return round((b - a).total_seconds() / 86400, 2)
    return float(((b.date() if isinstance(b, datetime) else b) - (a.date() if isinstance(a, datetime) else a)).days)


def hours_between(a: datetime | None, b: datetime | None) -> float | None:
    if a is None or b is None:
        return None
    return round((_aware(b) - _aware(a)).total_seconds() / 3600, 1)


def _aware(x: datetime) -> datetime:
    return x if x.tzinfo else x.replace(tzinfo=timezone.utc)


def now() -> datetime:
    return datetime.now(timezone.utc)


def median(xs: list[float]) -> float | None:
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    m = len(xs) // 2
    return round(xs[m] if len(xs) % 2 else (xs[m - 1] + xs[m]) / 2, 2)


KEY = re.compile(r"\b([A-Z][A-Z0-9]{1,14}-\d{1,7})\b")


def item_keys(*texts: str) -> list[str]:
    """Work item keys named in titles, branch names or messages: DDMD-12, feature/DDMD-12-login, "Fix DDMD-12"."""
    out: list[str] = []
    for t in texts:
        for k in KEY.findall((t or "").upper().replace("_", "-")):
            if k not in out:
                out.append(k)
    return out


def period_options(db: Session, project_id: str, kinds: tuple[str, ...] = ("sprint",)) -> list[dict]:
    from sqlalchemy import select

    from app.delivery.models import DiPeriod
    rows = db.scalars(select(DiPeriod).where(DiPeriod.project_id == project_id, DiPeriod.kind.in_(kinds)).order_by(DiPeriod.starts_on, DiPeriod.name))
    return [{"value": p.id, "label": p.name + (" (running)" if p.status == "active" else ""), "kind": p.kind, "status": p.status} for p in rows]


# ------------------------------------------------------------------ one definition → agent, assistant, HTTP, MCP, Markdown

def register(ins: Insight) -> Insight:
    if ins.key in INSIGHTS and INSIGHTS[ins.key] is not ins:
        raise ValueError(f"insight {ins.key} is registered twice")
    INSIGHTS[ins.key] = ins
    register_agent(_agent(ins))
    _capability(ins)
    return ins


def run(ins: Insight, ctx: Ctx, params: BaseModel | dict | None) -> Report:
    p = params if isinstance(params, ins.Params) else ins.Params.model_validate(params or {})
    r = ins.compute(ctx, p)
    r.key, r.title = ins.key, r.title or ins.title
    r.as_of = r.as_of or now().isoformat(timespec="seconds")
    return r


def confidence(r: Report) -> str:
    if r.confidence:
        return r.confidence
    return "insufficient" if not r.records else "medium" if r.records < 10 else "high"


def to_result(ins: Insight, r: Report, propose: bool) -> AgentResult:
    res = AgentResult(summary=r.summary, data_as_of=r.as_of, limitations=list(r.notes))
    for t in r.tiles:
        if t.value is None or isinstance(t.value, (int, float)):
            res.metrics.append(Metric(key=t.key if "." in t.key else f"{ins.key}.{t.key}", title=t.label, value=t.value,
                                      unit={"pct": "share"}.get(t.format, t.format), formula=t.formula, inputs=t.inputs))
    for f in r.findings:
        res.findings.append(Finding(statement=f.statement, severity=f.severity, evidence=[Evidence(ref=f.ref, text=f.ref_text)] if f.ref else []))
    c = confidence(r)
    res.confidence = c
    res.confidence_reason = "Counted from the records." if r.records else "There are no records to go on yet."
    res.data_quality = DataQuality(records=r.records, sample_size=r.records, notes=list(r.notes),
                                   grade="good" if c == "high" else "fair" if c == "medium" else "poor" if c == "low" else "unknown")
    if propose and r.records:
        res.proposals = list(r.proposals)
    return res


def _agent(ins: Insight) -> Agent:
    fields = dict(ins.Params.model_fields)

    class P(ins.Params):  # type: ignore[misc, valid-type]
        if "propose" not in fields:
            propose: bool = False        # put its advice into the Decision register

    P.__name__ = f"{ins.key.title().replace('_', '')}Params"

    class InsightAgent(Agent):
        key = ins.key
        title = ins.title
        module = ins.module
        description = ins.description
        Params = P
        how: ClassVar[list[str]] = ins.how
        runs: ClassVar[list[str]] = ins.runs
        proposes: ClassVar[str] = ins.proposes
        insight: ClassVar[Insight] = ins

        async def run(self, ctx: AgentContext, params: BaseModel) -> AgentResult:
            c = Ctx(ctx.db, ctx.settings, ctx.tenant_id, ctx.project_id, ctx.actor)
            r = run(ins, c, params.model_dump(exclude={"propose"}) if "propose" not in fields else params)
            return to_result(ins, r, bool(getattr(params, "propose", False)))

    InsightAgent.__name__ = InsightAgent.__qualname__ = f"{P.__name__[:-6]}Agent"
    InsightAgent.__module__ = ins.compute.__module__
    return InsightAgent()


def _capability(ins: Insight) -> None:
    if not ins.phrases:
        return
    from app.assistant.capabilities import CAPABILITIES, Capability, register as register_cap
    key = f"insight.{ins.key}"
    if key in CAPABILITIES:
        return
    register_cap(Capability(key, ins.title, "delivery", ins.module, ins.permission, "internal", "read", ins.phrases, lambda a: answer(ins, a),
                            suggestions=ins.suggestions, pages=(f"delivery/{ins.tab}",), weight=ins.weight, description=ins.description,
                            examples=ins.examples))


def answer(ins: Insight, a):
    """The assistant's answer: the summary, the main findings and the table the question is about, with a link to the screen."""
    from app.assistant.capabilities import Result
    fields = ins.Params.model_fields
    p: dict[str, Any] = {}
    if "period_id" in fields and a.period_id:
        p["period_id"] = a.period_id
    if "release_id" in fields and a.period_id:
        p["release_id"] = a.period_id
    if "day" in fields:
        from app.delivery.assistant import _asked_day
        d = _asked_day(a.text)
        if d:
            p["day"] = d
    if "person" in fields and a.user and re.search(r"\b(me|my|mine|i)\b", a.words):
        p["person"] = a.user
    if "item_key" in fields and a.items:
        p["item_key"] = a.items[0]
    ctx = Ctx(a.db, a.settings, a.tenant_id or "", a.project_id, a.user or "assistant")
    try:
        r = run(ins, ctx, p)
    except Exception as e:      # noqa: BLE001  a 404/409/422 of the insight: say it, do not fail the conversation
        detail = getattr(e, "detail", None)
        if detail is None:
            raise
        return Result(str(detail), outcome="unavailable")
    text = r.summary
    top = [f.statement for f in r.findings if f.severity in ("problem", "warning")][:3]
    if top:
        text += " " + " ".join(top)
    sec = next((s for s in r.sections if s.ask and s.rows and re.search(s.ask, a.words)), None) or next((s for s in r.sections if s.rows), None)
    rows, cols = [], []
    if sec is not None:
        cols = [c.label for c in sec.columns]
        rows = [{c.label: show(row.get(c.key), c.format) for c in sec.columns} for row in sec.rows[:50]]
    return Result(text, rows=rows, columns=cols, as_of=r.as_of, outcome="answered" if r.records else "unavailable",
                  sources=[{"title": f"{ins.title}" + (f": {sec.title}" if sec else ""), "link": f"#ws-{a.project_id}/delivery/{ins.tab}", "kind": "screen"}],
                  definition=" ".join(f"{t.label}: {t.formula}." for t in r.tiles if t.formula)[:600], limitations=r.notes[:4],
                  confidence={"insufficient": "low"}.get(confidence(r), confidence(r)))


# ------------------------------------------------------------------ the same report as text

def show(v: Any, fmt: str) -> str:
    if v is None or v == "":
        return "–"
    if fmt == "pct" and isinstance(v, (int, float)):
        return f"{round(v * 100)}%"
    if fmt in ("hours", "days", "minutes") and isinstance(v, (int, float)):
        return f"{v:g} {'h' if fmt == 'hours' else 'd' if fmt == 'days' else 'min'}"
    if fmt == "list" and isinstance(v, (list, tuple)):
        return ", ".join(str(x) for x in v) or "–"
    if fmt == "datetime" and isinstance(v, str):
        return v[:16].replace("T", " ")
    if isinstance(v, float):
        return f"{v:g}"
    return str(v)


def markdown(r: Report) -> str:
    out = [f"# {r.title}", "", r.summary, ""]
    scope = ", ".join(f"{k}: {v}" for k, v in r.scope.items() if v not in (None, "", []))
    if scope:
        out += [f"*{scope}. As of {(r.as_of or '')[:16].replace('T', ' ')}.*", ""]
    if r.tiles:
        out += ["| Figure | Value | How it is worked out |", "|---|---|---|"]
        out += [f"| {t.label} | {show(t.value, t.format)} | {t.formula or t.hint} |" for t in r.tiles]
        out.append("")
    if r.findings:
        out += ["## Findings", ""] + [f"- **{f.severity}**: {f.statement}" for f in r.findings] + [""]
    for s in r.sections:
        out += [f"## {s.title}", ""]
        if s.description:
            out += [s.description, ""]
        if not s.rows:
            out += [s.empty, ""]
            continue
        out += ["| " + " | ".join(c.label for c in s.columns) + " |", "|" + "---|" * len(s.columns)]
        out += ["| " + " | ".join(show(row.get(c.key), c.format).replace("|", "/") for c in s.columns) + " |" for row in s.rows[:500]]
        out.append("")
    if r.notes:
        out += ["## About the data", ""] + [f"- {n}" for n in r.notes] + [""]
    return "\n".join(out)


def listing() -> list[dict]:
    return [{"key": i.key, "title": i.title, "module": i.module, "description": i.description, "tab": i.tab, "order": i.order, "group": i.group or GROUP_OF.get(i.key, ""),
             "params": i.Params.model_json_schema(), "how": i.how, "runs": i.runs, "proposes": i.proposes, "examples": list(i.examples)}
            for i in sorted(INSIGHTS.values(), key=lambda x: (x.tab, x.order, x.title))]


def load() -> dict[str, Insight]:
    """Imports every insight once (they register themselves)."""
    from app.delivery import intel  # noqa: F401
    return INSIGHTS
