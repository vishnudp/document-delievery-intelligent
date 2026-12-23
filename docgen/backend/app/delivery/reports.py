"""Delivery reports and trends across quarters (phases 3 and 5).

A report is written from the hub by fixed rules, in Markdown, so that every figure can be traced to its records; no model is
used. It is kept as a draft; approving it (action report.approve) marks it approved and makes it read-only. A draft can be
written again; an approved report cannot.

Advanced level: a local model may add a short summary in words to a draft (POST …/summary). It reads only the report, and its
text is kept only when every figure in it is in the report too, and what it says with them (work done, more or less than) agrees with
the report (meaning_problems); it is marked with the model's name. Approving still needs a person.

Trends: for each quarter, what was committed (the baseline if one was frozen, otherwise the estimate now), what was delivered,
the effort, how far effort was from the estimate of finished work, and the average velocity of its closed sprints.
"""
from __future__ import annotations

import re
from datetime import date

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.delivery import ai, governance, hierarchy
from app.delivery.models import DiBaseline, DiDecision, DiMeeting, DiPeriod, DiReport
from app.pipeline.engine import audit

KINDS = ("quarter", "sprint", "release", "project")


def _h(v) -> str:
    return "–" if v is None else f"{v:g} h"


def _pct(v) -> str:
    return "–" if v is None else f"{round(v * 100)}%"


def trends(db: Session, tenant_id: str, project_id: str) -> dict:
    plan = hierarchy.plan(db, tenant_id, project_id)
    periods = list(db.scalars(select(DiPeriod).where(DiPeriod.project_id == project_id)))
    quarters = sorted([p for p in periods if p.kind == "quarter"], key=lambda p: (p.starts_on or date.max, p.name))
    rows = []
    for q in quarters:
        nodes = hierarchy.rows_of(plan, "quarter_id", q.id)
        est = sum(n["estimate_h"] or 0 for n in nodes)
        done = [n for n in nodes if n["status"] == "done"]
        done_est = sum(n["estimate_h"] or 0 for n in done if n["estimate_h"] is not None)
        done_spent = sum(n["spent_h"] or 0 for n in done if n["estimate_h"] is not None)
        b = db.scalar(select(DiBaseline).where(DiBaseline.period_id == q.id).order_by(DiBaseline.created_at).limit(1))
        sprints = [p for p in periods if p.kind == "sprint" and p.parent_id == q.id and p.status == "closed"]
        vel = [sum(r["estimate_h"] or 0 for r in hierarchy.rows_of(plan, "period_id", s.id) if r["status"] == "done") for s in sprints]
        rows.append({"quarter_id": q.id, "quarter": q.name, "status": q.status, "committed_h": round(b.totals.get("estimate_h", 0) if b else est, 1),
                     "committed_from": "baseline" if b else "estimate now", "items": len(nodes), "done": len(done), "delivered_h": round(done_est, 1),
                     "spent_h": round(sum(n["spent_h"] or 0 for n in nodes), 1),
                     "effort_vs_estimate": round(done_spent / done_est, 2) if done_est else None,
                     "say_do": round(done_est / denom, 2) if (denom := (b.totals.get("estimate_h") if b else None) or est) else None,
                     "velocity_h": round(sum(vel) / len(vel), 1) if vel else None, "closed_sprints": len(vel)})
    return {"quarters": rows, "formulas": {"effort_vs_estimate": "effort of finished items / their estimate (1.0 = as estimated)",
                                           "say_do": "estimate of finished items / committed estimate", "velocity_h": "average estimate finished per closed sprint"}}


def write(db: Session, tenant_id: str, project_id: str, project_name: str, kind: str, period: DiPeriod | None) -> tuple[str, str, dict]:
    if kind not in KINDS:
        raise HTTPException(422, f"Kind is one of {', '.join(KINDS)}.")
    if kind != "project" and (period is None or period.kind != kind):
        raise HTTPException(422, f"Choose a {kind}.")
    plan = hierarchy.plan(db, tenant_id, project_id)
    field = {"quarter": "quarter_id", "release": "release_id", "sprint": "period_id"}.get(kind)
    nodes = hierarchy.rows_of(plan, field, period.id) if period else [n for n in hierarchy.walk(plan) if n["parent_id"] is None and n["kind"] != "epic"] + \
        [n for n in plan["epics"]]
    done = [n for n in nodes if n["status"] == "done"]
    est = round(sum(n["estimate_h"] or 0 for n in nodes), 1)
    spent = round(sum(n["spent_h"] or 0 for n in nodes), 1)
    title = f"{project_name}: {kind} report" + (f", {period.name}" if period else "")
    md = [f"# {title}", "", f"Written from the delivery records on {date.today().isoformat()}. Every figure below comes from the work items, "
          "effort and decisions of the project.", ""]
    if period:
        md += [f"Period: {period.name} ({period.starts_on or '–'} to {period.ends_on or '–'}), status {period.status}.", ""]
    md += ["## Summary", "", "| Measure | Value |", "|---|---|", f"| Items | {len(nodes)} |", f"| Done | {len(done)} |", f"| Estimate | {_h(est)} |",
           f"| Effort recorded | {_h(spent)} |"]
    done_est = sum(n["estimate_h"] or 0 for n in done if n["estimate_h"] is not None)
    done_spent = sum(n["spent_h"] or 0 for n in done if n["estimate_h"] is not None)
    md.append(f"| Effort against estimate of finished work | {_pct(done_spent / done_est) if done_est else '–'} |")
    data: dict = {"items": len(nodes), "done": len(done), "estimate_h": est, "spent_h": spent,
                  "done_estimate_h": round(done_est, 1), "done_spent_h": round(done_spent, 1)}
    if period:
        b = db.scalar(select(DiBaseline).where(DiBaseline.period_id == period.id).order_by(DiBaseline.created_at).limit(1))
        if b:
            from app.delivery import sizing
            c = sizing.compare(db, tenant_id, project_id, b)
            md += [f"| Say/do against baseline *{b.name}* | {_pct(c['say_do'])} |", f"| Scope change since the baseline | {c['scope_change_h']:+g} h |"]
            data["baseline"] = {"name": b.name, "say_do": c["say_do"], "scope_change_h": c["scope_change_h"]}
    md += ["", "## Work", "", "| Key | Title | Kind | Status | Estimate | Effort |", "|---|---|---|---|---|---|"]
    for n in sorted(nodes, key=lambda n: n["key"])[:300]:
        md.append(f"| {n['key']} | {n['title'].replace('|', '/')} | {n['kind']} | {n['status']} | {_h(n['estimate_h'])} | {_h(n['spent_h'])} |")
    over = [n for n in done if n["estimate_h"] and (n["spent_h"] or 0) > n["estimate_h"] * 1.25]
    if over:
        md += ["", "## Finished above the estimate (more than 25%)", ""] + [f"- {n['key']} {n['title']}: {_h(n['spent_h'])} for {_h(n['estimate_h'])}" for n in over]
    if kind == "release" and period:
        from app.delivery import qa
        g = qa.gates(db, tenant_id, project_id, period)
        md += ["", "## Quality gates", "", "| Gate | Result | How |", "|---|---|---|"] + \
              [f"| {x['title']} | {'passes' if x['passed'] else 'fails'} | {x['how']} |" for x in g["gates"]]
        data["gates_passed"] = g["all_passed"]
    decs = list(db.scalars(select(DiDecision).where(DiDecision.project_id == project_id, *( [DiDecision.period_id == period.id] if period else []))
                           .order_by(DiDecision.number)))
    if decs:
        md += ["", "## Decisions", "", "| # | Decision | Status | Decided by |", "|---|---|---|---|"] + \
              [f"| {d.number} | {d.title.replace('|', '/')} | {d.status} | {d.decided_by or '–'} |" for d in decs[:100]]
    if period:
        meets = list(db.scalars(select(DiMeeting).where(DiMeeting.project_id == project_id, DiMeeting.period_id == period.id).order_by(DiMeeting.held_on)))
        agreed = [(m, x) for m in meets for x in (m.extracted or {}).get("decisions", [])]
        risks = [(m, x) for m in meets for x in (m.extracted or {}).get("risks", [])]
        if agreed or risks:
            md += ["", "## From the meetings", ""] + [f"- Agreed ({m.title}, {m.held_on}): {x['text']}" for m, x in agreed] + \
                  [f"- Risk ({m.title}, {m.held_on}): {x['text']}" for m, x in risks]
    if kind in ("quarter", "project"):
        t = trends(db, tenant_id, project_id)["quarters"]
        if t:
            md += ["", "## Trend across quarters", "", "| Quarter | Committed | Delivered | Effort vs estimate | Velocity per sprint |", "|---|---|---|---|---|"] + \
                  [f"| {r['quarter']} | {_h(r['committed_h'])} | {_h(r['delivered_h'])} | {_pct(r['effort_vs_estimate'])} | {_h(r['velocity_h'])} |" for r in t]
    md += ["", "---", "", "How the figures are calculated: estimate of an item = its hours, else the hours of its T-shirt size, else the sum of its parts; "
           "effort = recorded effort of the item and its parts."]
    return title, "\n".join(md) + "\n", data


SUMMARY_HEADING = "## Summary in words"


def _without_summary(md: str) -> str:
    if SUMMARY_HEADING not in md:
        return md
    head, rest = md.split(SUMMARY_HEADING, 1)
    nxt = rest.find("\n## ")
    return head.rstrip("\n") + "\n\n" + (rest[nxt + 1:] if nxt >= 0 else "")


# What a sentence says about finished work, and comparisons between two figures. A figure check proves that every number is in the
# report; these prove that what is said with the numbers is true of it ("effort 28 h is less than the estimate 158 h for the work done"
# has the report's figures, but is false when nothing is done).
_DONE_WORK = re.compile(r"\b(?:(?:work|items?|stories|tasks|scope)\s+(?:that\s+(?:is|was|were|are|has been|have been)\s+|already\s+)?"
                        r"(?:done|finished|completed|delivered)|(?:done|finished|completed|delivered)\s+(?:work|items?|stories|tasks|scope))\b", re.I)
_DONE_COUNT = re.compile(r"\b(\d+|no|none|nothing|zero)\b(?:\s+of\s+(?:the\s+|its\s+)?\d+)?(?:\s+(?:work\s+)?(?:items?|stories|tasks|of them))?"
                         r"\s+(?:is|are|was|were|has been|have been)\s+(?:already\s+)?(?:done|finished|completed|delivered)\b", re.I)
_NEGATED = re.compile(r"\b(?:no|not|none|nothing|cannot|can't|zero|yet to)\b", re.I)     # "no item is done, so effort cannot be compared": true
_HOURS = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s?(?:h|hours?)\b", re.I)
_LESS = re.compile(r"\b(?:less|lower|fewer|smaller)\s+than\b|\bbelow\b", re.I)          # "over" and "under" also mean other things: not read
_MORE = re.compile(r"\b(?:more|higher|greater|larger)\s+than\b|\babove\b|\bexceed(?:s|ed|ing)?\b", re.I)


def _num(x: str) -> float:
    return float(x.replace(",", ""))


def meaning_problems(text: str, facts: dict) -> list[str]:
    """What the summary says that the report's own figures contradict. Deterministic; facts are the report's data (items, done,
    estimate_h, spent_h, and for reports written since this check, done_estimate_h and done_spent_h). Empty: nothing contradicted."""
    done = facts.get("done")
    if done is None:
        return []
    out = []
    for sent in (x.strip() for x in re.split(r"(?<=[.!?;])\s+", text) if x.strip()):
        for m in _DONE_COUNT.finditer(sent):
            said = m.group(1).lower()
            n = 0 if said in ("no", "none", "nothing", "zero") else int(said)
            if n != done:
                out.append(f"it says {m.group(0).strip()!r}, but {done} item(s) are done")
        about_done = bool(_DONE_WORK.search(sent))
        if about_done and done == 0 and not _NEGATED.search(sent) and re.search(r"\b(estimate|estimated|effort|spent|recorded|hours?|\d+\s?h)\b", sent, re.I):
            out.append(f"it compares effort or estimate for the work done, but no item is done: {sent!r}")
            continue
        hours = [(_num(h.group(1)), h.start(), h.end()) for h in _HOURS.finditer(sent)]
        if about_done and done and facts.get("done_estimate_h") is not None:
            ok = {round(float(facts["done_estimate_h"]), 1), round(float(facts.get("done_spent_h") or 0), 1)}
            wrong = [v for v, _, _ in hours if round(v, 1) not in ok]
            if hours and len(wrong) == len(hours) and re.search(r"\b(estimate|estimated|effort|spent|recorded)\b", sent, re.I):
                out.append(f"for the work done the estimate is {facts['done_estimate_h']:g} h and the effort {facts.get('done_spent_h') or 0:g} h, "
                           f"but it says {', '.join(f'{v:g} h' for v in wrong)}")
                continue
        for (a, _, a_end), (b, b_start, _) in zip(hours, hours[1:]):
            between = sent[a_end:b_start]
            less, more = _LESS.search(between), _MORE.search(between)
            if less and not more and not a < b:
                out.append(f"it says {a:g} h is less than {b:g} h")
            elif more and not less and not a > b:
                out.append(f"it says {a:g} h is more than {b:g} h")
    return list(dict.fromkeys(out))


def _report_facts(r: DiReport, body: str) -> dict:
    """The report's figures for the meaning check: its data, or for an older report the Done row of its Summary table."""
    facts = dict(r.data or {})
    if "done" not in facts and (m := re.search(r"^\| Done \| (\d+) \|", body, re.M)):
        facts["done"] = int(m.group(1))
    return facts


async def summarise(db: Session, c, r: DiReport, actor: str) -> dict:
    """A summary in words by the local model, checked: a figure that is not in the report means it is not used (HTTP 422)."""
    if r.status != "draft":
        raise HTTPException(409, "An approved report is kept as it was approved.")
    body = _without_summary(r.markdown)
    facts = _report_facts(r, body)
    none_done = facts.get("done") == 0
    system = ("You write the summary of a project delivery report for a manager: four to six short sentences in plain English. Say what was "
              + ("planned, that no item is done yet, how much effort is recorded so far and how much work is estimated, without comparing the two, "
                 if none_done else "planned, what was done, how effort compared with the estimate, ")
              + "and what needs attention. Use only the report. Copy every number exactly as the report writes it; do not calculate new numbers.")
    schema = {"type": "object", "properties": {"summary": {"type": "string"}}, "required": ["summary"]}
    ask, text, alias, wrong = f"Report:\n{body[:14_000]}", "", "", []
    for _ in range(2):      # one more try when the meaning is wrong, told what was wrong
        try:
            data, alias = await ai.ask_json(db, c, r.tenant_id, r.project_id, system, ask, schema, max_tokens=600, purpose="delivery.report_summary")
        except ai.NoModel as e:
            raise HTTPException(503, str(e)) from None
        text = re.sub(r"\s+", " ", str(data.get("summary") or "")).strip()[:2000]
        wrong = meaning_problems(text, facts) if len(text) >= 20 and not ai.new_numbers(text, body) else []
        if not wrong:
            break
        ask = f"Report:\n{body[:14_000]}\n\nYour last summary was wrong: {'; '.join(wrong[:3])}. Write it again without this mistake."
    if len(text) < 20:
        raise HTTPException(422, "The local model gave no usable summary. Nothing was changed.")
    extra = ai.new_numbers(text, body)
    if extra:
        raise HTTPException(422, f"The summary of the local model had figures that are not in the report ({', '.join(sorted(extra)[:8])}). Nothing was changed.")
    wrong = meaning_problems(text, facts)
    if wrong:
        raise HTTPException(422, f"The summary of the local model says what the report's figures do not: {'; '.join(wrong[:3])}. Nothing was changed.")
    lines = body.split("\n")
    at = next((i for i, line in enumerate(lines) if line.startswith("## ")), len(lines))
    block = [SUMMARY_HEADING, "", text, "", f"*Written by the local model {alias} from this report on {date.today().isoformat()}; every figure in it was "
             "checked against the tables below.*", ""]
    r.markdown = "\n".join(lines[:at] + block + lines[at:])
    r.data = {**(r.data or {}), "ai_summary": {"model": alias, "on": date.today().isoformat(), "by": actor}}
    db.flush()
    audit(db, "di.report.summarised", tenant_id=r.tenant_id, workspace_id=r.project_id, actor=actor, report=r.id, model=alias)
    return {"summary": text, "model": alias}


class ReportIn(BaseModel):
    kind: str = Field(pattern="^(quarter|sprint|release|project)$")
    period_id: str | None = None


def report(db: Session, project_id: str, rid: str) -> DiReport:
    r = db.get(DiReport, rid)
    if r is None or r.project_id != project_id:
        raise HTTPException(404, "Report not found.")
    return r


def view(r: DiReport, full: bool = False) -> dict:
    out = {"id": r.id, "kind": r.kind, "period_id": r.period_id, "title": r.title, "status": r.status, "decision_id": r.decision_id, "data": r.data,
           "by": r.created_by, "at": r.created_at.isoformat(), "published": r.published or {}}
    if full:
        out["markdown"] = r.markdown
    return out


class ApproveReport(BaseModel):
    report_id: str
    fingerprint: str


def _approve(ctx: governance.Context, payload: dict) -> dict:
    r = ctx.db.get(DiReport, payload["report_id"])
    if r is None or r.project_id != ctx.project_id:
        raise governance.Stale("The report is gone.")
    if governance.fingerprint(r.markdown) != payload["fingerprint"]:
        raise governance.Stale("The report was written again after the proposal.")
    r.status = "approved"
    audit(ctx.db, "di.report.approved", tenant_id=ctx.tenant_id, workspace_id=ctx.project_id, actor=ctx.actor, report=r.id)
    return {"report": r.title}


governance.register(governance.Action("report.approve", "Approve a delivery report", "documents", "delivery_approve", ApproveReport, _approve,
                                      risk="low", allow_auto=True))


# ------------------------------------------------------------------ publishing an approved report to Confluence (action report.publish)

from app.delivery import config  # noqa: E402
from app.delivery.models import utcnow  # noqa: E402

config.register(config.Key("reports.confluence_space", "Confluence space key for delivery reports", "str", "", ("tenant", "business_unit", "project"),
                           "Reports", help="The key of the space, for example DEL. Empty: give it when publishing."))
config.register(config.Key("reports.confluence_parent", "Confluence parent page id for delivery reports", "str", "", ("tenant", "business_unit", "project"),
                           "Reports", help="Optional: the page under which reports are created."))


class PublishIn(BaseModel):
    space_key: str = Field(default="", max_length=60)
    parent_id: str = Field(default="", max_length=40, pattern=r"^\d*$")


class PublishReport(BaseModel):
    report_id: str
    fingerprint: str
    space_key: str = Field(min_length=1, max_length=60)
    parent_id: str = ""


def propose_publish(db: Session, tenant_id: str, project_id: str, actor: str, r: DiReport, body: PublishIn) -> DiDecision:
    if r.status != "approved":
        raise HTTPException(409, "Only an approved report can be published. Propose it for approval first.")
    space = body.space_key.strip() or config.value(db, tenant_id, project_id, "reports.confluence_space")
    if not space:
        raise HTTPException(422, "Give the Confluence space, or set reports.confluence_space in Settings.")
    parent = body.parent_id.strip() or config.value(db, tenant_id, project_id, "reports.confluence_parent")
    d = governance.propose(db, tenant_id, project_id, "report.publish", {"report_id": r.id, "fingerprint": governance.fingerprint(r.markdown),
                           "space_key": space, "parent_id": parent}, actor=actor, title=f"Publish the report {r.title} to Confluence ({space})",
                           summary="The approved report becomes a page in Confluence (or updates its page). Nothing else changes.", period_id=r.period_id)
    r.published = {**(r.published or {}), "state": "proposed", "space_key": space, "decision_id": d.id}
    return d


def _publish(ctx: governance.Context, payload: dict) -> dict:
    """Approval only queues the page: writing it to Confluence happens right after the decision (publish_queued), outside the database."""
    r = ctx.db.get(DiReport, payload["report_id"])
    if r is None or r.project_id != ctx.project_id:
        raise governance.Stale("The report is gone.")
    if r.status != "approved" or governance.fingerprint(r.markdown) != payload["fingerprint"]:
        raise governance.Stale("The report changed after the proposal.")
    r.published = {**(r.published or {}), "state": "queued", "space_key": payload["space_key"], "parent_id": payload.get("parent_id") or "",
                   "decision_id": ctx.decision_id, "approved_by": ctx.actor}
    audit(ctx.db, "di.report.publish_approved", tenant_id=ctx.tenant_id, workspace_id=ctx.project_id, actor=ctx.actor, report=r.id, space=payload["space_key"])
    return {"report": r.title, "space": payload["space_key"], "state": "queued"}


governance.register(governance.Action("report.publish", "Publish a delivery report to Confluence", "documents", "delivery_approve", PublishReport, _publish,
                                      risk="medium", always_approval=True))


def _url(c, page: dict) -> str:
    link = (page.get("_links") or {}).get("webui") or ""
    if link.startswith("http"):
        return link
    base = (getattr(c.settings, "confluence_base_url", "") or "").rstrip("/")
    return f"{base}/wiki{link}" if base and link and "/wiki" not in base else f"{base}{link}"


async def publish_queued(db: Session, c, r: DiReport) -> dict:
    """Write the approved, queued report as a Confluence page: a page with its title in the space is updated, otherwise one is created."""
    from app.domain.confluence_pages import storage
    p = dict(r.published or {})
    if p.get("state") not in ("queued", "failed"):
        raise HTTPException(409, "There is no approved publication of this report waiting.")
    allow = {"confluence.list_spaces", "confluence.find_page", "confluence.create_page", "confluence.update_page"}
    try:
        sp = await c.tools.call("confluence.list_spaces", {"key": p["space_key"]}, allowed=allow, refresh=True)
        space = ((sp.data or {}).get("results") or [None])[0] if sp.ok else None
        if space is None:
            raise ValueError(sp.error or f"There is no Confluence space {p['space_key']} (or the account cannot see it).")
        body = storage(r.markdown, "report.md", {}).text
        found = await c.tools.call("confluence.find_page", {"space_id": str(space["id"]), "title": r.title}, allowed=allow, refresh=True)
        old = ((found.data or {}).get("results") or [None])[0] if found.ok else None
        if old:
            res = await c.tools.call("confluence.update_page", {"page_id": str(old["id"]), "title": r.title, "body": body,
                                     "version": int((old.get("version") or {}).get("number", 1)) + 1}, allowed=allow, allow_write=True)
        else:
            res = await c.tools.call("confluence.create_page", {"space_id": str(space["id"]), "title": r.title, "body": body,
                                     **({"parent_id": p["parent_id"]} if p.get("parent_id") else {})}, allowed=allow, allow_write=True)
        if not res.ok:
            raise ValueError(res.error or "Confluence refused the page.")
        page = res.data or {}
        p.update(state="published", page_id=str(page.get("id")), url=_url(c, page), version=(page.get("version") or {}).get("number"), at=utcnow().isoformat(),
                 mock=bool(res.mock), error=None)
        audit(db, "di.report.published", tenant_id=r.tenant_id, workspace_id=r.project_id, actor=p.get("approved_by") or "system", report=r.id,
              page=p["page_id"], mock=p["mock"])
    except (ValueError, KeyError) as e:
        p.update(state="failed", error=str(e)[:500], at=utcnow().isoformat())
    r.published = p
    return p
