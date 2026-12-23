"""Code intelligence (pull requests, commits and branches linked to the stories they name) and code review intelligence (turnaround,
review quality and merge readiness). Both read di_code_changes, filled by the connector "GitHub code", an upload or by hand."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import timedelta

from pydantic import BaseModel, Field
from sqlalchemy import select

from app.delivery import insights
from app.delivery.agents.base import Evidence
from app.delivery.insights import Col, Ctx, Note, Proposal, Report, Section, Tile
from app.delivery.intel import code_common as cc
from app.delivery.models import DiWorkItem
from app.delivery.test_progress import sprint

NO_CODE_TYPES = ("docs", "documentation", "analysis", "design", "research", "spike", "process", "training")
NO_CODE_KINDS = ("epic", "spike", "initiative", "feature")
WORKING = ("in_progress", "in_review")
BRING = "Bring code in with Import → Connectors → GitHub code, or upload a JSON export of pull requests and commits under Code intelligence."


def code_work(i: DiWorkItem) -> bool:
    """Whether a story is expected to change code: not when it says so (custom no_code) or is documentation, analysis or design."""
    c = i.custom or {}
    if c.get("no_code") or (i.requirement_type or "").strip().lower() in NO_CODE_TYPES or i.kind in NO_CODE_KINDS:
        return False
    return True


# ------------------------------------------------------------------ code intelligence

class TraceParams(BaseModel):
    period_id: str | None = None          # default: the running sprint
    repo: str = Field(default="", max_length=200)


def trace(ctx: Ctx, p: TraceParams) -> Report:
    db = ctx.db
    per = sprint(db, ctx.project_id, p.period_id, ctx.today)
    stale = int(cc.setting(ctx, "code.stale_days"))
    items = list(db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == ctx.project_id, DiWorkItem.period_id == per.id,
                                                     DiWorkItem.archived.is_(False), DiWorkItem.kind != "epic").order_by(DiWorkItem.key)))
    keys, prefixes = cc.project_keys(db, ctx.project_id)
    allc = cc.changes(db, ctx.project_id, p.repo)
    start, end = per.starts_on, per.ends_on
    in_window = [x for x in allc if (start is None or cc.on(x.opened_at) >= start) and (end is None or cc.on(x.opened_at) <= end)]
    by_key: dict[str, list] = defaultdict(list)
    for x in allc:
        for k in cc.story_keys(x, prefixes):
            by_key[k].append(x)
    rows, done_no_code, no_code_yet = [], [], []
    linked_items = 0
    for i in items:
        mine = by_key.get(i.key.upper(), [])
        prs = [x for x in mine if x.kind == "pull_request"]
        merged = [x for x in prs if x.status == "merged"]
        commits = [x for x in mine if x.kind == "commit"]
        landed = merged or [x for x in commits if x.status in ("pushed", "merged")]
        last = max((cc.when(x) for x in mine), default=None)
        since = max(d for d in (i.starts_on, start) if d) if (i.starts_on or start) else None
        idle = insights.days_between(since, ctx.today) if since else None
        if mine:
            linked_items += 1
        if not code_work(i):
            state = "not code work"
        elif i.status == "done" and not landed:
            state = "missing code"
            done_no_code.append(i)
        elif i.status in WORKING and not mine and idle is not None and idle > stale:
            state = "stale, no code"
            no_code_yet.append((i, idle))
        elif merged:
            state = "merged"
        elif mine:
            state = "in review" if any(x.status in ("open", "draft") for x in prs) else "linked"
        else:
            state = "no code"
        rows.append({"key": i.key, "title": i.title, "status": i.status, "assignee": i.assignee, "prs_open": sum(x.status in ("open", "draft") for x in prs),
                     "prs_merged": len(merged), "commits": len(commits), "lines": sum(cc.lines(x) for x in prs) or sum(cc.lines(x) for x in commits),
                     "services": sorted({s for x in mine for s in x.services or []}), "last_change": last.isoformat(timespec="minutes") if last else None,
                     "state": state, "module": i.module})
    linked = [x for x in in_window if any(k in keys for k in x.item_keys or [])]
    linked_ids = {x.id for x in linked}
    unknown = [(x, [k for k in cc.story_keys(x, prefixes) if k not in keys]) for x in in_window if x.id not in linked_ids]
    unknown = [(x, ks) for x, ks in unknown if ks]
    untracked = [x for x in in_window if x.id not in linked_ids and not cc.story_keys(x, prefixes)]
    linked_share = insights.ratio(len(linked), len(in_window))
    open_prs = [x for x in in_window if x.kind == "pull_request" and x.status in ("open", "draft")]
    by_author = Counter(x.author or "unknown" for x in untracked)
    churn: dict[str, dict] = {}
    item_by_key = {i.key.upper(): i for i in items}
    for x in in_window:
        mods = {item_by_key[k].module or "(no module)" for k in cc.story_keys(x, prefixes) if k in item_by_key}
        for m in mods or {"(no story)"}:
            c = churn.setdefault(m, {"module": m, "changes": 0, "lines": 0, "authors": set()})
            c["changes"] += 1
            c["lines"] += cc.lines(x)
            c["authors"].add(x.author)
    n_items, n_code = len(items), sum(1 for i in items if code_work(i))
    with_code = sum(1 for r in rows if r["prs_open"] or r["prs_merged"] or r["commits"])
    tiles = [
        Tile(key="stories_with_code", label="Stories with code", value=with_code, hint=f"of {n_code} that need code",
             formula="stories of the sprint named by at least one pull request, commit or branch", inputs={"stories": n_items, "need_code": n_code},
             tone="good" if n_code and with_code >= n_code * 0.8 else ""),
        Tile(key="done_without_code", label="Done without code", value=len(done_no_code), tone="bad" if done_no_code else "good",
             formula="stories done with no merged pull request or pushed commit naming them (documentation, analysis and design left out)"),
        Tile(key="untracked", label="Untracked changes", value=len(untracked), tone="warn" if untracked else "good",
             formula="pull requests and commits of the sprint's dates that name no story of the project"),
        Tile(key="prs_open", label="Pull requests open", value=len(open_prs), formula="pull requests opened in the sprint and still open or draft"),
        Tile(key="linked_share", label="Linked share", value=linked_share, format="pct", tone="good" if (linked_share or 0) >= 0.9 else "warn",
             formula="changes of the sprint's dates naming an existing story ÷ all changes of those dates",
             inputs={"changes": len(in_window), "linked": len(linked), "untracked": len(untracked), "unknown_keys": len(unknown)}),
    ]
    findings = [Note(statement=f"{i.key} is done but no merged pull request or commit names it.", severity="warning", ref=f"work_item:{i.id}", ref_text=i.title)
                for i in done_no_code]
    findings += [Note(statement=f"{i.key} has been in progress for {idle:g} days with no branch or pull request naming it.", severity="warning",
                      ref=f"work_item:{i.id}", ref_text=i.title) for i, idle in no_code_yet]
    findings += [Note(statement=f"{x.kind.replace('_', ' ').capitalize()} {x.ref} by {x.author or 'unknown'} names {', '.join(ks)}, which does not exist.",
                      severity="warning", ref=f"code_change:{x.id}", ref_text=x.title) for x, ks in unknown]
    if untracked:
        findings.append(Note(statement=f"{len(untracked)} change(s) name no story: " + ", ".join(f"{a} {n}" for a, n in by_author.most_common(5)) + ".",
                             severity="info"))
    sections = [
        Section(key="stories", title="Stories and their code", description="Each story of the sprint with the pull requests and commits that name it.",
                columns=[Col(key="key", label="Story"), Col(key="title", label="Title"), Col(key="status", label="Status", format="status"),
                         Col(key="assignee", label="Assignee"), Col(key="prs_open", label="PRs open", format="num"),
                         Col(key="prs_merged", label="PRs merged", format="num"), Col(key="commits", label="Commits", format="num"),
                         Col(key="lines", label="Lines changed", format="num"), Col(key="services", label="Services", format="list"),
                         Col(key="last_change", label="Last change", format="datetime"), Col(key="state", label="Code", format="status")],
                rows=rows, empty="The sprint has no stories.", ask=r"\b(stor(y|ies)|traceab\w*|linked)\b"),
        Section(key="untracked", title="Untracked changes", description="Changes of the sprint's dates that name no story: work nobody planned or forgot to link.",
                columns=[Col(key="kind", label="Kind"), Col(key="ref", label="Ref"), Col(key="title", label="Title"), Col(key="author", label="Author"),
                         Col(key="opened_at", label="When", format="datetime"), Col(key="lines", label="Lines", format="num"), Col(key="url", label="Link", format="link")],
                rows=[{"kind": x.kind.replace("_", " "), "ref": x.ref, "title": x.title, "author": x.author, "opened_at": cc.when(x).isoformat(timespec="minutes"),
                       "lines": cc.lines(x), "url": x.url} for x in untracked],
                empty="Every change names a story.", ask=r"\b(untracked|unlinked|no story|without (a )?story)\b"),
        Section(key="unknown_keys", title="Changes naming a key that does not exist",
                columns=[Col(key="ref", label="Ref"), Col(key="title", label="Title"), Col(key="author", label="Author"), Col(key="keys", label="Keys", format="list")],
                rows=[{"ref": x.ref, "title": x.title, "author": x.author, "keys": ks} for x, ks in unknown], empty="Every key named exists.",
                ask=r"\b(wrong|unknown|missing|does not exist)\b.*\bkeys?\b"),
        Section(key="churn", title="Churn by module", description="Lines changed in the sprint's dates, by the module of the stories they name.",
                columns=[Col(key="module", label="Module"), Col(key="changes", label="Changes", format="num"), Col(key="lines", label="Lines", format="num"),
                         Col(key="authors", label="Authors", format="list")],
                rows=sorted(({**c, "authors": sorted(a for a in c["authors"] if a)} for c in churn.values()), key=lambda r: -r["lines"]),
                empty="No changes in the sprint's dates.", ask=r"\b(churn|modules?|services?)\b"),
    ]
    notes = []
    if not allc:
        notes.append("No code changes are recorded. " + BRING)
    elif not in_window:
        notes.append(f"No code change is dated within {per.name} ({start} to {end}).")
    notes.append(f"A story counts as stale when in progress for more than {stale} day(s) with no change naming it (setting code.stale_days).")
    proposals = []
    if untracked or done_no_code:
        ev = [Evidence(ref=f"code_change:{x.id}", text=f"{x.ref}: {x.title}"[:200]) for x in untracked[:10]]
        ev += [Evidence(ref=f"work_item:{i.id}", text=f"{i.key} done without code") for i in done_no_code[:10]]
        proposals.append(Proposal(action="advice", title=f"Link code to stories in {per.name}",
                                  summary=(f"{len(untracked)} change(s) name no story and {len(done_no_code)} story(ies) are done without code. "
                                           "Ask the authors to name the story key in the branch or title, and check the stories done without code."),
                                  payload={"untracked": [x.id for x in untracked], "done_without_code": [i.key for i in done_no_code]}, evidence=ev, risk="low"))
    summary = (f"{per.name}: {with_code} of {n_code} stories that need code have code linked; {len(done_no_code)} done without code, "
               f"{len(untracked)} untracked change(s), {len(open_prs)} pull request(s) open." if allc else
               f"{per.name}: no code changes are recorded yet, so stories cannot be traced to code.")
    return Report(summary=summary, scope={"sprint": per.name, "repo": p.repo or "all"}, tiles=tiles, sections=sections, findings=findings, notes=notes,
                  records=len(in_window) + sum(len(v) for v in by_key.values()) if allc else 0,
                  options={"period_id": insights.period_options(db, ctx.project_id)}, proposals=proposals)


# ------------------------------------------------------------------ code review intelligence

class ReviewParams(BaseModel):
    days: int = Field(default=30, ge=1, le=365)
    repo: str = Field(default="", max_length=200)


def p75(xs: list[float]) -> float | None:
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    k = (len(xs) - 1) * 0.75
    lo = int(k)
    hi = min(lo + 1, len(xs) - 1)
    return round(xs[lo] + (xs[hi] - xs[lo]) * (k - lo), 1)


def review(ctx: Ctx, p: ReviewParams) -> Report:
    db = ctx.db
    now = insights.now()
    since = now - timedelta(days=p.days)
    required = int(cc.setting(ctx, "code.required_approvals"))
    sla = float(cc.setting(ctx, "code.review_sla_hours"))
    large = int(cc.setting(ctx, "code.large_pr_lines"))
    _, prefixes = cc.project_keys(db, ctx.project_id)
    prs = cc.changes(db, ctx.project_id, p.repo, ("pull_request",))
    window = [x for x in prs if cc._utc(x.opened_at) >= since]
    open_prs = [x for x in prs if x.status in ("open", "draft")]
    first = [insights.hours_between(x.opened_at, x.first_review_at) for x in window if x.first_review_at]
    merged = [x for x in window if x.status == "merged"]
    to_merge = [insights.hours_between(x.opened_at, x.merged_at) for x in merged if x.merged_at]
    reviewed = [x for x in window if x.first_review_at or x.approvals or x.changes_requested]
    rounds = [x.changes_requested for x in reviewed]
    sizes = [cc.lines(x) for x in window]
    big = [x for x in window if cc.lines(x) > large]
    approved_merges = [x for x in merged if x.approvals >= 1]
    unreviewed = [x for x in merged if not x.approvals and not x.first_review_at]
    ready_rows, overdue = [], []
    for x in open_prs:
        state, why = cc.readiness(x, required, sla, large, prefixes, now)
        if state == "overdue for review":
            overdue.append(x)
        ready_rows.append({"ref": x.ref, "title": x.title, "author": x.author, "reviewers": x.reviewers or [], "approvals": x.approvals,
                           "checks": x.checks or "–", "lines": cc.lines(x), "size": "large" if cc.lines(x) > large else "ok",
                           "age_h": insights.hours_between(x.opened_at, now), "state": state, "why": why, "url": x.url})
    ready_rows.sort(key=lambda r: ({"ready": 0, "overdue for review": 1}.get(r["state"], 2), -(r["age_h"] or 0)))
    overdue_ids = {x.id for x in overdue}
    unreviewed_ids = {x.id for x in unreviewed}
    load: dict[str, dict] = {}
    for x in open_prs:
        if x.status == "draft":
            continue
        for r in x.reviewers or []:
            if r == x.author:
                continue
            row = load.setdefault(r, {"reviewer": r, "open": 0, "overdue": 0, "oldest_h": 0.0})
            row["open"] += 1
            row["overdue"] += x.id in overdue_ids
            row["oldest_h"] = max(row["oldest_h"], insights.hours_between(x.opened_at, now) or 0)
    done_by = Counter(r for x in window for r in (x.reviewers or []) if x.first_review_at)
    for r, n in done_by.items():
        load.setdefault(r, {"reviewer": r, "open": 0, "overdue": 0, "oldest_h": 0.0})["reviewed"] = n
    med_first, med_merge = insights.median(first), insights.median(to_merge)
    tiles = [
        Tile(key="opened", label="Pull requests opened", value=len(window), formula=f"pull requests opened in the last {p.days} days"),
        Tile(key="first_review_h", label="Time to first review (median)", value=med_first, format="hours",
             hint=f"75% within {p75(first):g} h" if first else "no reviews yet", tone="bad" if (med_first or 0) > sla else "good" if first else "",
             formula="median of (first review − opened) over reviewed pull requests of the window", inputs={"reviewed": len(first), "p75_h": p75(first)}),
        Tile(key="merge_h", label="Time to merge (median)", value=med_merge, format="hours", formula="median of (merged − opened) over merged pull requests"),
        Tile(key="approved_share", label="Merged with approval", value=insights.ratio(len(approved_merges), len(merged)), format="pct",
             tone="bad" if unreviewed else "good" if merged else "", formula="merged pull requests with at least one approval ÷ merged pull requests",
             inputs={"merged": len(merged), "unreviewed": len(unreviewed)}),
        Tile(key="overdue", label="Reviews overdue", value=len(overdue), tone="bad" if overdue else "good",
             formula=f"open pull requests with no review after {sla:g} h (setting code.review_sla_hours)"),
        Tile(key="large_share", label="Large pull requests", value=insights.ratio(len(big), len(window)), format="pct", tone="warn" if big else "",
             hint=f"over {large} lines changed", formula="pull requests with additions + deletions above code.large_pr_lines ÷ pull requests opened",
             inputs={"large": len(big), "median_lines": insights.median(sizes)}),
        Tile(key="ready", label="Ready to merge", value=sum(r["state"] == "ready" for r in ready_rows),
             formula=f"open pull requests with ≥ {required} approval(s), checks passed, no conflicts, no changes asked, naming a story, not a draft"),
        Tile(key="rounds", label="Review rounds (mean)", value=round(sum(rounds) / len(rounds), 2) if rounds else None,
             formula="mean number of reviews asking for changes, over reviewed pull requests",
             inputs={"comments_per_pr": round(sum(x.comments for x in window) / len(window), 1) if window else None}),
    ]
    findings = [Note(statement=f"Pull request {x.ref} by {x.author or 'unknown'} has waited {insights.hours_between(x.opened_at, now):g} h for a review"
                               + (f" from {', '.join(x.reviewers)}." if x.reviewers else " and has no reviewer."), severity="warning",
                     ref=f"code_change:{x.id}", ref_text=x.title) for x in overdue]
    findings += [Note(statement=f"Pull request {x.ref} by {x.author or 'unknown'} was merged without any review.", severity="problem",
                      ref=f"code_change:{x.id}", ref_text=x.title) for x in unreviewed]
    findings += [Note(statement=f"Pull request {x.ref} is large ({cc.lines(x)} lines): it is harder to review well; consider splitting it.", severity="info",
                      ref=f"code_change:{x.id}", ref_text=x.title) for x in big if x.status in ("open", "draft")]
    sections = [
        Section(key="readiness", title="Merge readiness of open pull requests",
                description="What stands in the way of each open pull request, the first obstacle first.",
                columns=[Col(key="ref", label="PR"), Col(key="title", label="Title"), Col(key="author", label="Author"), Col(key="reviewers", label="Reviewers", format="list"),
                         Col(key="approvals", label="Approvals", format="num"), Col(key="checks", label="Checks", format="status"),
                         Col(key="lines", label="Lines", format="num"), Col(key="age_h", label="Open for", format="hours"),
                         Col(key="state", label="Readiness", format="status"), Col(key="why", label="Why"), Col(key="url", label="Link", format="link")],
                rows=ready_rows, empty="No pull request is open.", ask=r"\b(ready to merge|merge readiness|open (prs?|pull requests?)|waiting|overdue|blocked)\b"),
        Section(key="reviewers", title="Reviewers' load", description="Open pull requests waiting on each reviewer, and reviews they gave in the window.",
                columns=[Col(key="reviewer", label="Reviewer"), Col(key="open", label="Waiting on them", format="num"), Col(key="overdue", label="Overdue", format="num"),
                         Col(key="oldest_h", label="Oldest waiting", format="hours"), Col(key="reviewed", label="Reviewed (window)", format="num")],
                rows=sorted(({**r, "reviewed": r.get("reviewed", 0), "oldest_h": round(r["oldest_h"], 1)} for r in load.values()), key=lambda r: (-r["open"], r["reviewer"])),
                empty="No reviewer is named on an open pull request.", ask=r"\b(reviewers?|load|who reviews)\b"),
        Section(key="merged", title="Merged pull requests", description=f"Pull requests opened in the last {p.days} days and merged.",
                columns=[Col(key="ref", label="PR"), Col(key="title", label="Title"), Col(key="author", label="Author"), Col(key="first_h", label="First review after", format="hours"),
                         Col(key="merge_h", label="Merged after", format="hours"), Col(key="approvals", label="Approvals", format="num"),
                         Col(key="rounds", label="Changes asked", format="num"), Col(key="lines", label="Lines", format="num"), Col(key="state", label="Review", format="status")],
                rows=[{"ref": x.ref, "title": x.title, "author": x.author, "first_h": insights.hours_between(x.opened_at, x.first_review_at),
                       "merge_h": insights.hours_between(x.opened_at, x.merged_at), "approvals": x.approvals, "rounds": x.changes_requested, "lines": cc.lines(x),
                       "state": "unreviewed" if x.id in unreviewed_ids else "reviewed"} for x in merged],
                empty="Nothing merged in the window.", ask=r"\b(merged|unreviewed|turnaround|time to merge)\b"),
    ]
    notes = [] if prs else ["No pull requests are recorded. " + BRING]
    if merged:
        notes.append("Who merged is not recorded, so self-merges show as merges without review.")
    proposals = []
    if overdue:
        proposals.append(Proposal(action="advice", title=f"Review {len(overdue)} pull request(s) waiting over {sla:g} hours",
                                  summary="These pull requests have had no review within the agreed time: " +
                                          ", ".join(f"{x.ref} ({', '.join(x.reviewers) or 'no reviewer'})" for x in overdue[:10]) + ".",
                                  payload={"pull_requests": [x.ref for x in overdue], "sla_hours": sla},
                                  evidence=[Evidence(ref=f"code_change:{x.id}", text=f"{x.ref}: {x.title}"[:200]) for x in overdue[:10]], risk="low"))
    summary = (f"Last {p.days} days: {len(window)} pull request(s) opened; first review after {med_first if med_first is not None else '–'} h (median), "
               f"merge after {med_merge if med_merge is not None else '–'} h. {len(open_prs)} open, {sum(r['state'] == 'ready' for r in ready_rows)} ready to merge, "
               f"{len(overdue)} overdue for review, {len(unreviewed)} merged without review." if prs else "No pull requests are recorded yet.")
    return Report(summary=summary, scope={"days": p.days, "repo": p.repo or "all"}, tiles=tiles, sections=sections, findings=findings, notes=notes,
                  records=len({x.id for x in window} | {x.id for x in open_prs}), proposals=proposals)
