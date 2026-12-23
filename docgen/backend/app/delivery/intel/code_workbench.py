"""Developer workbench: one person's day in one view. Their open items of the sprint (and overdue ones elsewhere), what blocks each and
whom they block, their pull requests and the reviews asked of them, failing builds of their branches, failing tests of their items,
open defects assigned to them, and the technical documents of the Documentation Pipeline about the same features."""
from __future__ import annotations

import re
from datetime import date

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import or_, select

from app.delivery import capacity, insights
from app.delivery.insights import Col, Ctx, Note, Report, Section, Tile
from app.delivery.intel import code_common as cc
from app.delivery.models import DiBuild, DiDependency, DiPeriod, DiTestCase, DiTestRun, DiWorkItem
from app.delivery.test_progress import sprint

URL = re.compile(r"https?://[^\s)\]>\"']+")
STOP = {"the", "and", "for", "with", "from", "into", "page", "story", "task", "feature", "epic", "this", "that", "add", "new", "make", "show",
        "user", "users", "should", "when", "able", "can", "fix", "bug", "update", "change", "support", "allow", "use"}


class Params(BaseModel):
    person: str = Field(default="", max_length=120)     # default: the signed-in user
    period_id: str | None = None                        # default: the running sprint


def _words(*texts: str) -> set[str]:
    return {w for t in texts for w in re.findall(r"[a-z][a-z0-9]{3,}", (t or "").lower()) if w not in STOP}


def documents(ctx: Ctx) -> list[dict]:
    """The latest version of each document of the project's Documentation Pipeline, with its feature: [{fid, key, title, status, feature, jira, words}]."""
    from app.models import DocumentVersion as D, MasterFeature, PipelineRun
    rows = ctx.db.execute(select(D.master_id, D.feature_id, D.doc_key, D.code, D.title, D.status, MasterFeature.name, MasterFeature.jira_key,
                                 MasterFeature.jira_issues)
                          .join(PipelineRun, PipelineRun.id == D.run_id).outerjoin(MasterFeature, MasterFeature.id == D.master_id)
                          .where(PipelineRun.workspace_id == ctx.project_id, D.is_latest.is_(True), D.status != "superseded").limit(3000))
    out, seen = [], set()
    for m, f, key, code, title, status, name, jira, issues in rows:
        fid, k = m or f, key or code
        if (fid, k) in seen:
            continue
        seen.add((fid, k))
        feature = name or (title or "").split(":")[0]
        jira_keys = {(jira or "").upper()} | {str((i or {}).get("key") or "").upper() for i in issues or [] if isinstance(i, dict)}
        out.append({"fid": fid, "key": k, "title": title, "status": status, "feature": feature, "jira": jira_keys - {""}, "words": _words(feature)})
    return out


def _match(item: DiWorkItem, parent: DiWorkItem | None, docs: list[dict]) -> list[tuple[dict, str]]:
    keys = {item.key.upper()} | ({parent.key.upper()} if parent else set())
    wanted = _words(item.module, parent.title if parent else "", item.title)
    module = (item.module or "").strip().lower()
    out = []
    for d in docs:
        if d["jira"] & keys:
            out.append((d, "same Jira key"))
        elif module and len(module) > 3 and module in d["feature"].lower():
            out.append((d, f"module {item.module}"))
        elif len(d["words"] & wanted) >= 2 or (d["words"] and d["words"] <= wanted):
            out.append((d, "words: " + ", ".join(sorted(d["words"] & wanted)[:4])))
    return out


def compute(ctx: Ctx, p: Params) -> Report:
    db = ctx.db
    person = (p.person or ctx.actor or "").strip()
    if not person:
        raise HTTPException(422, "Say whose workbench to show.")
    me = cc.aliases(db, ctx.project_id, person)
    try:
        per: DiPeriod | None = sprint(db, ctx.project_id, p.period_id, ctx.today)
    except HTTPException as e:
        if p.period_id or e.status_code != 409:
            raise
        per = None
    now, today = insights.now(), ctx.today
    required = int(cc.setting(ctx, "code.required_approvals"))
    sla = float(cc.setting(ctx, "code.review_sla_hours"))
    large = int(cc.setting(ctx, "code.large_pr_lines"))
    _, prefixes = cc.project_keys(db, ctx.project_id)

    q = select(DiWorkItem).where(DiWorkItem.project_id == ctx.project_id, DiWorkItem.archived.is_(False), DiWorkItem.status.in_(cc.OPEN_ITEM))
    mine_all = [i for i in db.scalars(q) if (i.assignee or "").strip().lower() in me]
    defects = sorted((i for i in mine_all if i.kind == "bug"), key=lambda i: (_prio(i.priority), i.key))
    items = sorted((i for i in mine_all if i.kind not in ("bug", "epic") and ((per and i.period_id == per.id) or (i.due_on and i.due_on < today))),
                   key=lambda i: (i.due_on or date.max, _prio(i.priority), i.key))
    ids = {i.id for i in items} | {i.id for i in defects}
    deps = list(db.scalars(select(DiDependency).where(DiDependency.project_id == ctx.project_id, DiDependency.kind.in_(("blocks", "depends_on")),
                                                      or_(DiDependency.from_item_id.in_(ids), DiDependency.to_item_id.in_(ids))))) if ids else []
    other_ids = {d.from_item_id for d in deps} | {d.to_item_id for d in deps}
    parents = {i.parent_id for i in items if i.parent_id}
    others = {i.id: i for i in db.scalars(select(DiWorkItem).where(DiWorkItem.id.in_(other_ids | parents)))} if other_ids | parents else {}
    blockers: dict[str, list[DiWorkItem]] = {}
    waiting: list[tuple[DiWorkItem, DiWorkItem]] = []
    for d in deps:
        first, then = (d.from_item_id, d.to_item_id) if d.kind == "blocks" else (d.to_item_id, d.from_item_id)     # first blocks then
        a, b = others.get(first), others.get(then)
        if a is None or b is None:
            continue
        if then in ids and a.status not in cc.CLOSED_ITEM:
            blockers.setdefault(then, []).append(a)
        if first in ids and b.status not in cc.CLOSED_ITEM and (b.assignee or "").strip().lower() not in me:
            waiting.append((a, b))

    prs = cc.changes(db, ctx.project_id, kinds=("pull_request",))
    open_prs = [x for x in prs if x.status in ("open", "draft")]
    my_prs = [x for x in open_prs if (x.author or "").lower() in me]
    to_review = [x for x in open_prs if x.status != "draft" and (x.author or "").lower() not in me and any(r.lower() in me for r in x.reviewers or [])]
    pr_rows = []
    for x in my_prs:
        state, why = cc.readiness(x, required, sla, large, prefixes, now)
        pr_rows.append({"ref": x.ref, "title": x.title, "items": x.item_keys or [], "state": state, "why": why, "approvals": x.approvals,
                        "checks": x.checks or "–", "age_h": insights.hours_between(x.opened_at, now), "url": x.url})
    review_rows = [{"ref": x.ref, "title": x.title, "author": x.author, "lines": cc.lines(x), "age_h": insights.hours_between(x.opened_at, now),
                    "state": "overdue for review" if not x.first_review_at and (insights.hours_between(x.opened_at, now) or 0) > sla else "waiting for review",
                    "url": x.url} for x in sorted(to_review, key=lambda x: x.opened_at)]
    branches = {x.branch for x in my_prs if x.branch}
    build_rows = []
    if branches:
        latest: dict[str, DiBuild] = {}
        for b in db.scalars(select(DiBuild).where(DiBuild.project_id == ctx.project_id, DiBuild.branch.in_(branches)).order_by(DiBuild.started_at.desc())):
            latest.setdefault(b.branch, b)
        build_rows = [{"branch": b.branch, "pipeline": b.pipeline, "status": b.status, "stage": b.failed_stage, "at": cc._iso(b.started_at), "url": b.url}
                      for b in latest.values() if b.status == "failed"]
    test_rows = []
    item_ids = {i.id for i in items}
    if item_ids:
        cases = {c.id: c for c in db.scalars(select(DiTestCase).where(DiTestCase.item_id.in_(item_ids), DiTestCase.archived.is_(False)))}
        if cases:
            last: dict[str, DiTestRun] = {}
            for r in db.scalars(select(DiTestRun).where(DiTestRun.case_id.in_(cases)).order_by(DiTestRun.executed_on.desc(), DiTestRun.created_at.desc())):
                last.setdefault(r.case_id, r)
            key_of = {i.id: i.key for i in items}
            test_rows = [{"case": cases[cid].key, "title": cases[cid].title, "item": key_of.get(cases[cid].item_id, ""), "result": r.result,
                          "on": r.executed_on.isoformat(), "note": r.note} for cid, r in last.items() if r.result in ("failed", "blocked")]
    docs = documents(ctx) if items else []
    doc_rows = []
    for i in items:
        for d, why in _match(i, others.get(i.parent_id) if i.parent_id else None, docs)[:6]:
            doc_rows.append({"item": i.key, "document": d["title"], "feature": d["feature"], "status": d["status"], "why": why,
                             "link": f"#ws-{ctx.project_id}/docs/{d['fid']}/{d['key']}"})
        for u in list(dict.fromkeys(URL.findall(i.description or "")))[:5]:
            doc_rows.append({"item": i.key, "document": u, "feature": "", "status": "", "why": "linked in the description", "link": u})

    remaining = round(sum((i.remaining_hours if i.remaining_hours is not None else i.estimate_hours or 0) for i in items if per and i.period_id == per.id), 1)
    free = None
    notes: list[str] = []
    if per and per.starts_on and per.ends_on:
        row = next((r for r in capacity.period_capacity(db, ctx.tenant_id, ctx.project_id, per)["people"] if r["person"].lower() in me), None)
        if row:
            total = capacity.workdays(per.starts_on, per.ends_on)
            left = capacity.workdays(max(today, per.starts_on), per.ends_on)
            free = round(row["hours"] * (left / total), 1) if total else 0.0
        else:
            notes.append(f"{person} is not in the team list (Team), so their free capacity is not known.")
    elif per is None:
        notes.append("The project has no sprint yet, so only overdue items and defects are shown.")
    blocked = [i for i in items + defects if i.id in blockers or i.status == "blocked"]
    failing = len(build_rows) + len(test_rows)
    item_rows = [{"key": i.key, "title": i.title, "kind": i.kind, "status": i.status, "priority": i.priority or "–",
                  "remaining_h": i.remaining_hours if i.remaining_hours is not None else i.estimate_hours, "due": i.due_on.isoformat() if i.due_on else None,
                  "blocked_by": [b.key for b in blockers.get(i.id, [])], "blocks": [b.key for a, b in waiting if a.id == i.id],
                  "prs": [x.ref for x in my_prs if i.key.upper() in (x.item_keys or [])],
                  "where": "sprint" if per and i.period_id == per.id else "overdue"} for i in items]

    tiles = [
        Tile(key="open_items", label="My open items", value=len(items) + len(defects), hint=f"{len(defects)} defect(s)",
             formula="open items assigned to me in the sprint, overdue items elsewhere and open defects assigned to me"),
        Tile(key="blocked", label="Blocked", value=len(blocked), tone="bad" if blocked else "good",
             formula="my open items with status blocked or blocked by an item that is not done"),
        Tile(key="reviews_waiting", label="Reviews waiting for me", value=len(review_rows),
             tone="bad" if any(r["state"] == "overdue for review" for r in review_rows) else "warn" if review_rows else "good",
             formula="open pull requests of others that name me as reviewer"),
        Tile(key="my_prs_waiting", label="My PRs waiting", value=sum(r["state"] != "ready" for r in pr_rows), hint=f"{sum(r['state'] == 'ready' for r in pr_rows)} ready to merge",
             formula="my open pull requests that are not ready to merge (review, changes, checks, conflicts)"),
        Tile(key="failing", label="Failing builds and tests", value=failing, tone="bad" if failing else "good",
             formula="latest build of each branch of my open pull requests that failed + test cases of my items whose latest result is failed or blocked"),
        Tile(key="hours_remaining", label="Hours remaining", value=remaining, format="hours",
             hint=f"about {free:g} h free left in the sprint" if free is not None else "free capacity not known",
             tone="bad" if free is not None and remaining > free else "good" if free is not None else "",
             formula="remaining hours (or estimate) of my sprint items, against my capacity × share of the sprint's working days left",
             inputs={"free_h": free}),
    ]
    findings: list[Note] = []
    for i in blocked:
        bs = blockers.get(i.id, [])
        findings.append(Note(statement=f"{i.key} is blocked" + (" by " + ", ".join(f"{b.key} ({b.assignee or 'unassigned'}, {b.status})" for b in bs) if bs else "") + ".",
                             severity="warning", ref=f"work_item:{i.id}", ref_text=i.title))
    for i in items:
        if i.due_on and i.due_on < today:
            findings.append(Note(statement=f"{i.key} was due on {i.due_on.isoformat()}.", severity="warning", ref=f"work_item:{i.id}", ref_text=i.title))
    for r in review_rows:
        if r["state"] == "overdue for review":
            findings.append(Note(statement=f"Review pull request {r['ref']} of {r['author']}: it has waited {r['age_h']:g} h.", severity="warning"))
    for r in pr_rows:
        if r["state"] in ("changes requested", "checks failing", "conflicts"):
            findings.append(Note(statement=f"Your pull request {r['ref']}: {r['why']}.", severity="warning"))
    for b in build_rows:
        findings.append(Note(statement=f"The latest build of {b['branch']} failed" + (f" at {b['stage']}." if b["stage"] else "."), severity="problem"))
    for t in test_rows:
        findings.append(Note(statement=f"Test {t['case']} of {t['item']} is {t['result']}.", severity="warning"))
    for i in defects:
        if (i.priority or "").lower() in ("critical", "blocker", "highest", "high"):
            findings.append(Note(statement=f"Defect {i.key} ({i.priority}) is assigned to you.", severity="warning", ref=f"work_item:{i.id}", ref_text=i.title))
    for a, b in waiting:
        findings.append(Note(statement=f"{b.assignee or 'Somebody'} is waiting on your {a.key} for {b.key}.", severity="info", ref=f"work_item:{a.id}", ref_text=a.title))

    sections = [
        Section(key="items", title="My items", description="Open items of the sprint assigned to me, and overdue ones from elsewhere.",
                columns=[Col(key="key", label="Item"), Col(key="title", label="Title"), Col(key="status", label="Status", format="status"),
                         Col(key="priority", label="Priority", format="status"), Col(key="remaining_h", label="Remaining", format="hours"),
                         Col(key="due", label="Due", format="date"), Col(key="blocked_by", label="Blocked by", format="list"),
                         Col(key="blocks", label="Blocks", format="list"), Col(key="prs", label="PRs", format="list"), Col(key="where", label="Where")],
                rows=item_rows, empty="Nothing is assigned to you in the sprint.", ask=r"\b(tasks?|items?|stories|work|assigned|today)\b"),
        Section(key="blockers", title="What blocks me and who waits on me",
                columns=[Col(key="mine", label="My item"), Col(key="direction", label=""), Col(key="other", label="Other item"),
                         Col(key="other_title", label="Title"), Col(key="status", label="Status", format="status"), Col(key="assignee", label="Assignee")],
                rows=[{"mine": i.key, "direction": "blocked by", "other": b.key, "other_title": b.title, "status": b.status, "assignee": b.assignee}
                      for i in items + defects for b in blockers.get(i.id, [])]
                + [{"mine": a.key, "direction": "blocks", "other": b.key, "other_title": b.title, "status": b.status, "assignee": b.assignee} for a, b in waiting],
                empty="No dependencies in the way.", ask=r"\b(block\w*|dependenc\w*|waiting on)\b"),
        Section(key="reviews", title="Reviews asked of me",
                columns=[Col(key="ref", label="PR"), Col(key="title", label="Title"), Col(key="author", label="Author"), Col(key="lines", label="Lines", format="num"),
                         Col(key="age_h", label="Waiting", format="hours"), Col(key="state", label="State", format="status"), Col(key="url", label="Link", format="link")],
                rows=review_rows, empty="No review is waiting for you.", ask=r"\breviews?\b"),
        Section(key="prs", title="My pull requests",
                columns=[Col(key="ref", label="PR"), Col(key="title", label="Title"), Col(key="items", label="Stories", format="list"),
                         Col(key="approvals", label="Approvals", format="num"), Col(key="checks", label="Checks", format="status"),
                         Col(key="age_h", label="Open for", format="hours"), Col(key="state", label="Readiness", format="status"), Col(key="why", label="Why"),
                         Col(key="url", label="Link", format="link")],
                rows=pr_rows, empty="You have no open pull request.", ask=r"\b(my (prs?|pull requests?)|merge)\b"),
        Section(key="failing", title="Failing builds of my branches",
                columns=[Col(key="branch", label="Branch"), Col(key="pipeline", label="Pipeline"), Col(key="status", label="Status", format="status"),
                         Col(key="stage", label="Failed at"), Col(key="at", label="Started", format="datetime"), Col(key="url", label="Link", format="link")],
                rows=build_rows, empty="No failing build on your branches.", ask=r"\b(builds?|pipelines?|ci)\b"),
        Section(key="tests", title="Failing tests of my items",
                columns=[Col(key="case", label="Case"), Col(key="title", label="Title"), Col(key="item", label="Item"), Col(key="result", label="Result", format="status"),
                         Col(key="on", label="On", format="date"), Col(key="note", label="Note")],
                rows=test_rows, empty="No test of your items fails.", ask=r"\btests?\b"),
        Section(key="defects", title="Open defects assigned to me",
                columns=[Col(key="key", label="Defect"), Col(key="title", label="Title"), Col(key="priority", label="Priority", format="status"),
                         Col(key="status", label="Status", format="status"), Col(key="due", label="Due", format="date")],
                rows=[{"key": i.key, "title": i.title, "priority": i.priority or "–", "status": i.status, "due": i.due_on.isoformat() if i.due_on else None} for i in defects],
                empty="No open defect is assigned to you.", ask=r"\b(defects?|bugs?)\b"),
        Section(key="documents", title="Technical documentation for my items",
                description="Documents of the Documentation Pipeline about the same feature (by Jira key, module or title words), and links in the items.",
                columns=[Col(key="item", label="Item"), Col(key="document", label="Document"), Col(key="feature", label="Feature"),
                         Col(key="status", label="Status", format="status"), Col(key="why", label="Matched by"), Col(key="link", label="Link", format="link")],
                rows=doc_rows, empty="No document matches your items.", ask=r"\b(docs?|documents?|documentation|design|spec\w*)\b"),
    ]
    n = len(items) + len(defects) + len(my_prs) + len(review_rows)
    if not n:
        notes.insert(0, f"Nothing is assigned to {person}: no open items, defects, pull requests or reviews.")
    if not prs:
        notes.append("No pull requests are recorded, so code is not shown. Add the connector Import → Connectors → GitHub code.")
    summary = (f"{person}: {len(items)} open item(s)" + (f" in {per.name}" if per else "") + f", {len(defects)} defect(s), {len(blocked)} blocked; "
               f"{len(review_rows)} review(s) waiting, {len(my_prs)} pull request(s) of mine open; {failing} failing build(s) or test(s); "
               f"{remaining:g} h remaining" + (f" against about {free:g} h free." if free is not None else "."))
    return Report(summary=summary, scope={"person": person, "sprint": per.name if per else None}, tiles=tiles, sections=sections, findings=findings,
                  notes=notes, records=n, options={"period_id": insights.period_options(db, ctx.project_id),
                                                   "person": [{"value": x.person, "label": x.display_name or x.person} for x in cc.people(db, ctx.project_id) if x.active]})


def _prio(p: str) -> int:
    return {"critical": 0, "blocker": 0, "highest": 0, "high": 1, "medium": 2, "low": 3, "lowest": 4}.get((p or "").lower(), 2)
