"""The reusable insights (app/delivery/insights.py): one definition is an agent, an HTTP endpoint, a Markdown report, an assistant
capability and an MCP tool, and they all give the same figures."""
from __future__ import annotations

from pydantic import BaseModel
from sqlalchemy import func, select

from app.delivery import insights
from app.delivery.agents.base import AGENTS
from app.delivery.models import DiWorkItem
from tests.test_delivery_foundation import DEV, di, post  # noqa: F401  (di is a fixture)


class _P(BaseModel):
    kind: str = "story"


def _count(ctx: insights.Ctx, p: _P) -> insights.Report:
    n = ctx.db.scalar(select(func.count()).select_from(DiWorkItem).where(DiWorkItem.project_id == ctx.project_id, DiWorkItem.kind == p.kind)) or 0
    return insights.Report(summary=f"{n} {p.kind}(s).", records=n, scope={"kind": p.kind},
                           tiles=[insights.Tile(key="items", label="Items", value=n, formula="count of work items of the kind")],
                           sections=[insights.Section(key="all", title="All", columns=[insights.Col(key="n", label="Number", format="num")], rows=[{"n": n}])],
                           findings=[insights.Note(statement="Few items.", severity="warning")] if n < 3 else [],
                           proposals=[insights.Proposal(action="advice", title="Add more items", summary="There are few items.")] if n < 3 else [])


SAMPLE = insights.Insight(key="sample_count", title="Sample count", module="delivery", description="Counts work items of a kind", Params=_P,
                          compute=_count, how=["Counts."], runs=["By hand."], proposes="Advice when there are few.", tab="plan",
                          phrases=(r"\bsample count\b",), examples=("What is the sample count?",))


def test_one_definition_is_an_agent_an_endpoint_a_report_and_a_capability(di):  # noqa: F811
    d = di
    if "sample_count" not in insights.INSIGHTS:
        insights.register(SAMPLE)
    assert "sample_count" in AGENTS and AGENTS["sample_count"].how == ["Counts."]
    post(d, "/items", {"title": "One", "kind": "story"}, user=DEV, status=201)

    r = d.client.get(f"{d.base}/insights/sample_count", params={"kind": "story"})
    assert r.status_code == 200 and r.json()["tiles"][0]["value"] == 1 and r.json()["summary"] == "1 story(s)."
    assert d.client.get(f"{d.base}/insights/sample_count", params={"kind": ["x"] * 0 or "bug"}).json()["records"] == 0
    md = d.client.get(f"{d.base}/insights/sample_count/report")
    assert md.status_code == 200 and "| Items | 1 |" in md.text and "## Findings" in md.text
    assert d.client.get(f"{d.base}/insights/nothing").status_code == 404
    listed = {i["key"]: i for i in d.client.get(f"{d.base}/insights").json()["insights"]}
    assert listed["sample_count"]["on"] and listed["sample_count"]["params"]["properties"]["kind"]

    run = post(d, "/agents/sample_count/runs", {"params": {"kind": "story", "propose": True}}, user=DEV, status=201).json()
    out = run["output"]
    assert out["metrics"][0]["value"] == 1 and out["summary"] == "1 story(s)." and out["confidence"] == "medium"
    assert out["decisions"] and out["proposals"][0]["title"] == "Add more items"          # the advice went to the register

    from app.assistant.capabilities import CAPABILITIES, load
    load()
    assert CAPABILITIES["insight.sample_count"].score("what is the sample count") > 0
