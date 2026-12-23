"""Engineering Intelligence, A. Repository intelligence and B. the quality gate of pull requests.

Records: di_code_changes (pull requests, commits and branches) from the connectors GitHub code, GitLab code and Bitbucket code (Import →
Connectors), an upload or by hand; their `paths` (files changed) when the host says; their `quality` (SonarQube's analysis of a pull
request) from the connector "SonarQube pull requests". Plus open security findings (di_security_findings, e.g. Semgrep through SARIF) and
the latest SonarQube measures of the project (di_quality_measures).

* repository_intelligence: for each story of a sprint that needs code, the evidence ladder (branch → commits → pull request → reviewed →
  merged), where the Jira status and that evidence disagree, evidence-based progress next to status-based progress, repository activity,
  the files each story changed, and stories whose code spans more than one repository.
* code_quality_gate: for each open pull request, SonarQube's quality gate, open critical or high security findings in the services it
  touches, and a merge verdict combining these with merge readiness (code_common.readiness). It only advises; merging stays a developer's decision.

Nothing here calls a model or writes to another system: every figure is counted from the records, and advice goes to the Decision register.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.delivery import connectors, insights
from app.delivery.agents.base import Evidence
from app.delivery.insights import Col, Ctx, Note, Proposal, Report, Section, Tile
from app.delivery.intel import code_common as cc
from app.delivery.intel.code import _apply, _yes, branch_rows
from app.delivery.intel.code_trace import code_work
from app.delivery.models import DiCodeChange, DiPeriod, DiPerson, DiQualityMeasure, DiSecurityFinding, DiWorkItem
from app.delivery.test_progress import sprint
from app.pipeline.engine import audit

STEPS = ("none", "branch", "commits", "pr opened", "reviewed", "merged")     # the evidence ladder, lowest first
LADDER = "branch created → commits → pull request opened → reviewed (a first review or an approval) → merged"
BRING = ("Bring code in with Import → Connectors → GitHub code (setting branches: yes), GitLab code or Bitbucket code, "
         "or upload a JSON export of pull requests, commits and branches under Code intelligence.")
TOP_PATHS = 10


# ------------------------------------------------------------------ the evidence of one story

def reviewed(x: DiCodeChange) -> bool:
    return bool(x.first_review_at or x.approvals or x.changes_requested)


def ladder(mine: list[DiCodeChange]) -> dict:
    """Which steps a story's code has reached. A pull request implies its branch, and commits imply a branch; commits count only when
    commits naming the story are recorded (a pull request does not say which of its commits name it)."""
    prs = [x for x in mine if x.kind == "pull_request"]
    has = {
        "branch": any(x.kind == "branch" for x in mine) or bool(prs),
        "commits": any(x.kind == "commit" for x in mine),
        "pr opened": bool(prs),
        "reviewed": any(reviewed(x) for x in prs),
        "merged": any(x.status == "merged" for x in prs),
    }
    if has["commits"] and not has["branch"]:
        has["branch"] = True                                    # commits are on some branch
    top = max((n for n, s in enumerate(STEPS) if n and has[s]), default=0)
    return {"has": has, "step": top, "step_name": STEPS[top]}


def evidence(mine: list[DiCodeChange]) -> list[str]:
    """Short references to the code of a story: PR #101 (example/learning-portal, merged), branch …, commit …"""
    out = []
    for x in sorted(mine, key=lambda c: ({"pull_request": 0, "branch": 1, "commit": 2}[c.kind] if c.kind in ("pull_request", "branch", "commit") else 3, c.ref)):
        what = {"pull_request": f"PR #{x.ref}", "branch": f"branch {x.ref}", "commit": f"commit {x.ref[:7]}"}.get(x.kind, x.ref)
        out.append(f"{what} ({x.repo or 'no repository'}, {x.status})")
    return out[:12]


def mismatch(i: DiWorkItem, lad: dict, mine: list[DiCodeChange], idle: float | None, stale: int) -> tuple[str, str, str] | None:
    """Where the status and the code disagree: (what, severity, suggested status). None when they agree."""
    has, open_prs = lad["has"], [x for x in mine if x.kind == "pull_request" and x.status in ("open", "draft")]
    if i.status == "in_progress" and not lad["step"] and idle is not None and idle > stale:
        return f"In progress for {idle:g} days, but no branch, commit or pull request names it", "warning", ""
    if i.status == "done" and not has["merged"]:
        if open_prs:
            return f"Done, but pull request {', '.join('#' + x.ref for x in open_prs[:3])} is still open", "warning", "in_review"
        return ("Done, but nothing is merged" + (" (commits only)" if has["commits"] else ""), "warning" if not has["commits"] else "info",
                "" if has["commits"] else "in_progress")
    if i.status == "todo" and lad["step"]:
        return f"To do, but code exists ({lad['step_name']})", "warning", "in_review" if open_prs else "in_progress"
    if i.status == "in_review" and not open_prs:
        if has["merged"]:
            return "In review, but its code is merged and no pull request is open", "info", "qa"
        return "In review, but no pull request is open", "warning", "in_progress"
    if i.status == "in_progress" and has["merged"] and not open_prs and not any(x.kind == "branch" and x.status == "open" and not _merged_branch(x, mine) for x in mine):
        return "In progress, but all its code is merged", "info", "in_review"
    return None


def _merged_branch(b: DiCodeChange, mine: list[DiCodeChange]) -> bool:
    return any(x.kind == "pull_request" and x.status == "merged" and x.branch == b.ref and x.repo == b.repo for x in mine)


# ------------------------------------------------------------------ repository intelligence

class RepoParams(BaseModel):
    period_id: str | None = None          # default: the running sprint
    repo: str = Field(default="", max_length=200)


def _epic_of(i: DiWorkItem, by_id: dict[str, DiWorkItem]) -> DiWorkItem | None:
    seen, x = set(), i
    while x is not None and x.parent_id and x.parent_id not in seen and len(seen) < 6:
        seen.add(x.parent_id)
        x = by_id.get(x.parent_id)
        if x is not None and x.kind == "epic":
            return x
    return None


def _window(per: DiPeriod, today: date) -> tuple[date, date]:
    end = per.ends_on or today
    return per.starts_on or (end - timedelta(days=30)), end


def _week(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _in(x: datetime | None, start: date, end: date) -> bool:
    d = cc.on(x)
    return d is not None and start <= d <= end


def compute(ctx: Ctx, p: RepoParams) -> Report:
    db = ctx.db
    per = sprint(db, ctx.project_id, p.period_id, ctx.today)
    stale = int(cc.setting(ctx, "code.stale_days"))
    all_items = list(db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == ctx.project_id)))
    by_id = {i.id: i for i in all_items}
    items = sorted((i for i in all_items if i.period_id == per.id and not i.archived and i.kind != "epic" and i.status != "cancelled"), key=lambda i: i.key)
    _, prefixes = cc.project_keys(db, ctx.project_id)
    allc = cc.changes(db, ctx.project_id, p.repo)
    by_key: dict[str, list[DiCodeChange]] = defaultdict(list)
    for x in allc:
        for k in cc.story_keys(x, prefixes):
            by_key[k].append(x)
    start, end = _window(per, ctx.today)

    stories, mism, files, cross = [], [], [], []
    epics: dict[str, dict] = {}
    for i in items:
        mine = by_key.get(i.key.upper(), [])
        epic = _epic_of(i, by_id)
        ename = f"{epic.key} {epic.title}" if epic else "(no epic)"
        e = epics.setdefault(ename, {"epic": ename, "stories": 0, "done": 0, "need_code": 0, **{s: 0 for s in STEPS}})
        e["stories"] += 1
        e["done"] += i.status == "done"
        if not code_work(i):
            continue
        lad = ladder(mine)
        e["need_code"] += 1
        e[lad["step_name"]] += 1
        since = max(d for d in (i.starts_on, per.starts_on) if d) if (i.starts_on or per.starts_on) else None
        idle = insights.days_between(since, ctx.today) if since else None
        mm = mismatch(i, lad, mine, idle, stale)
        repos = sorted({x.repo for x in mine if x.repo})
        links = [x.url for x in mine if x.kind == "pull_request" and x.url][:5]
        row = {"key": i.key, "title": i.title, "status": i.status, "assignee": i.assignee, "epic": ename,
               **{s.replace(" ", "_"): lad["has"][s] for s in STEPS[1:]}, "step": lad["step_name"], "repos": repos,
               "evidence": evidence(mine), "links": links, "mismatch": mm[0] if mm else "", "suggested": mm[2] if mm else "", "_id": i.id}
        stories.append(row)
        if mm:
            mism.append((i, mm))
        if mine:
            files.append(_files_row(i, ename, mine))
        if len(repos) > 1:
            cross.append(_cross_row(i, mine, repos))

    rows = [{k: v for k, v in r.items() if k != "_id"} for r in stories]
    total = {"epic": "Total", "stories": sum(e["stories"] for e in epics.values()), "done": sum(e["done"] for e in epics.values()),
             "need_code": sum(e["need_code"] for e in epics.values()), **{s: sum(e[s] for e in epics.values()) for s in STEPS}}
    progress = [_progress_row(e) for e in sorted(epics.values(), key=lambda e: e["epic"])] + ([_progress_row(total)] if epics else [])
    activity, weekly = _activity(allc, start, end)
    calls, calls_note = _service_calls(db, ctx.project_id)

    n_code = total["need_code"]
    code_prog = insights.ratio(total["merged"], n_code)
    status_prog = insights.ratio(total["done"], total["stories"])
    started = sum(1 for r in stories if r["step"] != "none")
    tiles = [
        Tile(key="need_code", label="Stories that need code", value=n_code, hint=f"of {total['stories']} in {per.name}",
             formula="stories of the sprint, less documentation, analysis, design and spikes (code_trace.code_work)"),
        Tile(key="started", label="With code evidence", value=started, tone="good" if n_code and started >= n_code * 0.8 else "",
             formula="stories that need code with at least a branch, commit or pull request naming them", inputs={"need_code": n_code}),
        Tile(key="code_progress", label="Code progress", value=code_prog, format="pct",
             formula="stories with a merged pull request ÷ stories that need code", inputs={"merged": total["merged"], "need_code": n_code},
             hint=f"status says {insights.pct(status_prog)}"),
        Tile(key="status_progress", label="Status progress", value=status_prog, format="pct",
             formula="stories done ÷ stories of the sprint (Jira status)", inputs={"done": total["done"], "stories": total["stories"]}),
        Tile(key="mismatches", label="Status mismatches", value=len(mism), tone="warn" if mism else "good",
             formula="stories whose status and code disagree: in progress without code after code.stale_days, done without a merge, "
                     "to do with code, in review without an open pull request"),
        Tile(key="cross_repo", label="Stories across repositories", value=len(cross), formula="stories whose code is in two or more repositories"),
        Tile(key="repos", label="Repositories active", value=len(activity),
             formula=f"repositories with a commit, pull request or branch dated {start} to {end}"),
    ]
    findings = [Note(statement=f"{i.key} ({i.status.replace('_', ' ')}): {what}." + (f" Its status could be {sug.replace('_', ' ')}." if sug else ""),
                     severity=sev, ref=f"work_item:{i.id}", ref_text=i.title) for i, (what, sev, sug) in mism]
    open_cross = [c for c in cross if c["still_open"]]
    if open_cross:
        findings.append(Note(statement=f"{len(open_cross)} story(ies) have code in several repositories with part still open: "
                                       + ", ".join(f"{c['key']} ({', '.join(c['still_open'])})" for c in open_cross[:5]) + ".", severity="info"))
    sections = _sections(rows, progress, activity, weekly, files, cross, calls)
    notes = []
    if not allc:
        notes.append("No code changes are recorded. " + BRING)
    if not any(x.kind == "branch" for x in allc):
        notes.append("No branches are recorded, so a story with a branch but no commit or pull request shows no evidence. " + BRING)
    if allc and not any(x.paths for x in allc):
        notes.append("No changed files are recorded (paths); files changed per feature shows the services only.")
    notes.append(f"The ladder: {LADDER}. A pull request implies its branch; commits imply a branch.")
    notes.append(f"A story in progress counts as without code after {stale} day(s) (setting code.stale_days).")
    if calls_note:
        notes.append(calls_note)
    summary = (f"{per.name}: {started} of {n_code} stories that need code show code evidence; code progress {insights.pct(code_prog)} "
               f"(merged) against status progress {insights.pct(status_prog)} (done). {len(mism)} status mismatch(es), "
               f"{len(cross)} story(ies) span several repositories." if allc else
               f"{per.name}: no code changes are recorded yet, so the stories' status cannot be checked against the code.")
    return Report(summary=summary, scope={"sprint": per.name, "repo": p.repo or "all", "window": f"{start} to {end}"}, tiles=tiles,
                  sections=sections, findings=findings, notes=notes, records=(len(allc) + len(items)) if allc else 0,
                  options={"period_id": insights.period_options(db, ctx.project_id)}, proposals=_proposals(per, mism, stories))


def _progress_row(e: dict) -> dict:
    return {**{k: e[k] for k in ("epic", "stories", "done", "need_code")}, **{s.replace(" ", "_"): e[s] for s in STEPS},
            "code_progress": insights.ratio(e["merged"], e["need_code"]), "status_progress": insights.ratio(e["done"], e["stories"])}


def _files_row(i: DiWorkItem, epic: str, mine: list[DiCodeChange]) -> dict:
    """The files a story changed, most often changed first; the services they are in. Without paths: the services only."""
    counted = Counter(pth for x in mine for pth in (x.paths or []))
    services = sorted({s for x in mine for s in x.services or []})
    return {"epic": epic, "key": i.key, "title": i.title, "repos": sorted({x.repo for x in mine if x.repo}), "files": len(counted),
            "paths": [pth for pth, _ in counted.most_common(TOP_PATHS)], "services": services,
            "lines": sum(cc.lines(x) for x in mine if x.kind == "pull_request") or sum(cc.lines(x) for x in mine if x.kind == "commit"),
            "basis": "files" if counted else "services only" if services else "nothing said"}


def _cross_row(i: DiWorkItem, mine: list[DiCodeChange], repos: list[str]) -> dict:
    """A story with code in several repositories: what each one holds, the order the merges came in and what is still open."""
    state = {}
    for r in repos:
        lad = ladder([x for x in mine if x.repo == r])
        state[r] = lad["step_name"]
    merged = sorted((x for x in mine if x.kind == "pull_request" and x.status == "merged" and x.merged_at), key=lambda x: cc._utc(x.merged_at))
    return {"key": i.key, "title": i.title, "status": i.status, "repos": repos, "state": [f"{r}: {s}" for r, s in state.items()],
            "merge_order": [f"{x.repo} #{x.ref} ({cc.on(x.merged_at)})" for x in merged],
            "still_open": [r for r, s in state.items() if s != "merged"]}


def _activity(allc: list[DiCodeChange], start: date, end: date) -> tuple[list[dict], list[dict]]:
    """Per repository in the window: commits, pull requests opened and merged, branches with activity, how many people contributed
    (a count; nobody is ranked), the last activity; and the same per week (Monday first)."""
    per: dict[str, dict] = {}
    weeks: dict[tuple[str, date], dict] = {}
    for x in allc:
        repo = x.repo or "(no repository)"
        when = [d for d in (x.opened_at, x.merged_at) if d is not None and _in(d, start, end)]
        if not when:
            continue
        a = per.setdefault(repo, {"repo": repo, "commits": 0, "prs_opened": 0, "prs_merged": 0, "branches": 0, "_who": set(), "last": None})
        last = max(cc._utc(d) for d in when)
        a["last"] = max(a["last"], last) if a["last"] else last
        if x.author:
            a["_who"].add(x.author.lower())
        opened = _in(x.opened_at, start, end)

        def wk(d: datetime) -> dict:
            k = (repo, _week(cc.on(d)))
            return weeks.setdefault(k, {"repo": repo, "week": k[1].isoformat(), "commits": 0, "prs_opened": 0, "prs_merged": 0, "branches": 0})
        if x.kind == "commit" and opened:
            a["commits"] += 1
            wk(x.opened_at)["commits"] += 1
        elif x.kind == "branch" and opened:
            a["branches"] += 1
            wk(x.opened_at)["branches"] += 1
        elif x.kind == "pull_request":
            if opened:
                a["prs_opened"] += 1
                wk(x.opened_at)["prs_opened"] += 1
            if x.status == "merged" and _in(x.merged_at, start, end):
                a["prs_merged"] += 1
                wk(x.merged_at)["prs_merged"] += 1
    rows = [{**{k: v for k, v in a.items() if not k.startswith("_") and k != "last"}, "contributors": len(a["_who"]),
             "last_activity": a["last"].isoformat(timespec="minutes") if a["last"] else None} for a in per.values()]
    rows.sort(key=lambda r: (-(r["commits"] + r["prs_opened"] + r["prs_merged"]), r["repo"]))
    return rows, sorted(weeks.values(), key=lambda w: (w["repo"], w["week"]))


def _service_calls(db: Session, project_id: str) -> tuple[list[dict], str]:
    """Calls between repositories found by the Documentation Pipeline (client calls of one repository matching endpoints of another),
    when the project has an analysed run. Optional: any problem leaves the table empty."""
    try:
        from app.docops import core
        from app.docops.graph import path_matches
        run = core.base_run(db, project_id)
        if run is None:
            return [], ""
        facts = core.load(db, run)
        endpoints = [e for ff in facts.features if ff.analysis for e in ff.analysis.endpoints or [] if isinstance(e, dict)]
        calls: dict[tuple[str, str], dict] = {}
        for ff in facts.features:
            for c in (ff.analysis.client_calls if ff.analysis else []) or []:
                for e in endpoints:
                    if e.get("repo") and c.get("repo") and e["repo"] != c["repo"] and str(e.get("method", "")).upper() == str(c.get("method", "")).upper() \
                            and path_matches(c.get("path", ""), e.get("path", "")):
                        row = calls.setdefault((c["repo"], e["repo"]), {"from_repo": c["repo"], "to_repo": e["repo"], "calls": 0, "example": ""})
                        row["calls"] += 1
                        row["example"] = row["example"] or f"{e.get('method', '').upper()} {e.get('path', '')}"
                        break
        return sorted(calls.values(), key=lambda r: -r["calls"]), ""
    except Exception:  # noqa: BLE001  the Documentation Pipeline is optional here
        return [], "Calls between services from the Documentation Pipeline could not be read."


def _sections(rows, progress, activity, weekly, files, cross, calls) -> list[Section]:
    yes = lambda k, label: Col(key=k, label=label, format="status")  # noqa: E731
    return [
        Section(key="ladder", title="Evidence ladder per story",
                description=f"Each story of the sprint that needs code, and how far its code has gone: {LADDER}.",
                columns=[Col(key="key", label="Story"), Col(key="title", label="Title"), Col(key="status", label="Status", format="status"),
                         yes("branch", "Branch"), yes("commits", "Commits"), yes("pr_opened", "PR"), yes("reviewed", "Reviewed"), yes("merged", "Merged"),
                         Col(key="step", label="Reached", format="status"), Col(key="repos", label="Repositories", format="list"),
                         Col(key="evidence", label="Evidence", format="list"), Col(key="mismatch", label="Mismatch")],
                rows=rows, empty="The sprint has no stories that need code.",
                ask=r"\b(branch|ladder|evidence|been (created|reviewed|merged)|any commits|pr (created|opened))\b"),
        Section(key="mismatches", title="Status mismatches", description="Stories whose Jira status and code evidence disagree, with a status that would fit the code.",
                columns=[Col(key="key", label="Story"), Col(key="title", label="Title"), Col(key="status", label="Status", format="status"),
                         Col(key="step", label="Code reached", format="status"), Col(key="mismatch", label="What disagrees"),
                         Col(key="suggested", label="Status that fits", format="status"), Col(key="links", label="Pull requests", format="list")],
                rows=[r for r in rows if r["mismatch"]], empty="Every story's status fits its code.", ask=r"\b(mismatch\w*|disagree|does ?n[o']t match|wrong status)\b"),
        Section(key="progress", title="Evidence-based progress per epic",
                description="Stories at each highest step, and code progress (merged ÷ stories that need code) next to status progress (done ÷ stories).",
                columns=[Col(key="epic", label="Epic"), Col(key="stories", label="Stories", format="num"), Col(key="need_code", label="Need code", format="num"),
                         Col(key="none", label="No code", format="num"), Col(key="branch", label="Branch", format="num"), Col(key="commits", label="Commits", format="num"),
                         Col(key="pr_opened", label="PR open", format="num"), Col(key="reviewed", label="Reviewed", format="num"),
                         Col(key="merged", label="Merged", format="num"), Col(key="code_progress", label="Code progress", format="pct"),
                         Col(key="status_progress", label="Status progress", format="pct")],
                rows=progress, empty="The sprint has no stories.", ask=r"\b(progress|epics?)\b"),
        Section(key="activity", title="Repository activity", description="Per repository in the sprint's dates. Contributors is a count: nobody is ranked.",
                columns=[Col(key="repo", label="Repository"), Col(key="commits", label="Commits", format="num"), Col(key="prs_opened", label="PRs opened", format="num"),
                         Col(key="prs_merged", label="PRs merged", format="num"), Col(key="branches", label="Branches with activity", format="num"),
                         Col(key="contributors", label="Contributors", format="num"), Col(key="last_activity", label="Last activity", format="datetime")],
                rows=activity, empty="No repository activity is recorded.", ask=r"\b(repositor(y|ies)|repos?) activity\b|\bactivity\b"),
        Section(key="weekly", title="Repository activity per week",
                columns=[Col(key="repo", label="Repository"), Col(key="week", label="Week of", format="date"), Col(key="commits", label="Commits", format="num"),
                         Col(key="prs_opened", label="PRs opened", format="num"), Col(key="prs_merged", label="PRs merged", format="num"),
                         Col(key="branches", label="Branches", format="num")],
                rows=weekly, empty="No activity in the sprint's dates.", ask=r"\b(weekly|per week|each week)\b"),
        Section(key="files", title="Files changed per feature",
                description=f"Per story (with its epic): the files its code changed, most often first (top {TOP_PATHS}), and the services they are in.",
                columns=[Col(key="epic", label="Epic"), Col(key="key", label="Story"), Col(key="title", label="Title"), Col(key="repos", label="Repositories", format="list"),
                         Col(key="files", label="Files", format="num"), Col(key="paths", label="Files changed", format="list"),
                         Col(key="services", label="Services", format="list"), Col(key="lines", label="Lines", format="num"), Col(key="basis", label="From")],
                rows=files, empty="No story has code yet.", ask=r"\bfiles? (changed|touched)\b|\bwhich files\b"),
        Section(key="cross_repo", title="Cross-repository work",
                description="Stories whose code is in two or more repositories: how far each repository is, the order of the merges and what is still open.",
                columns=[Col(key="key", label="Story"), Col(key="title", label="Title"), Col(key="status", label="Status", format="status"),
                         Col(key="repos", label="Repositories", format="list"), Col(key="state", label="Per repository", format="list"),
                         Col(key="merge_order", label="Merged, in order", format="list"), Col(key="still_open", label="Still open", format="list")],
                rows=cross, empty="No story spans more than one repository.", ask=r"\bcross[- ]?repo\w*|\b(several|multiple|two|many) repo\w*|\bdependenc\w*\b"),
        Section(key="service_calls", title="Calls between repositories (Documentation Pipeline)",
                description="Client calls in one repository that reach an endpoint of another, from the latest analysed documentation run.",
                columns=[Col(key="from_repo", label="From"), Col(key="to_repo", label="To"), Col(key="calls", label="Calls", format="num"), Col(key="example", label="For example")],
                rows=calls, empty="No calls between repositories are known (the Documentation Pipeline has not analysed this project's code).",
                ask=r"\b(calls?|service) (between|to)\b"),
    ]


def _proposals(per: DiPeriod, mism: list, stories: list[dict]) -> list[Proposal]:
    out = []
    fix = [(i, m) for i, m in mism if m[2]]
    if fix:
        out.append(Proposal(action="advice", title=f"Check the status of {len(fix)} story(ies) in {per.name} against their code",
                            summary="Their status and their code disagree: " + "; ".join(f"{i.key} {i.status.replace('_', ' ')} → {m[2].replace('_', ' ')}" for i, m in fix[:10])
                                    + ". Update the status in Jira if the code is right; nothing is changed here.",
                            payload={"stories": [{"key": i.key, "status": i.status, "suggested": m[2], "why": m[0]} for i, m in fix]},
                            evidence=[Evidence(ref=f"work_item:{i.id}", text=f"{i.key}: {m[0]}"[:200]) for i, m in fix[:10]], risk="low"))
    silent = [(i, m) for i, m in mism if not m[2] and i.status == "in_progress"]
    if silent:
        out.append(Proposal(action="advice", title=f"Link the work of {len(silent)} story(ies) in progress without code",
                            summary="No branch, commit or pull request names them: " + ", ".join(i.key for i, _ in silent[:10])
                                    + ". Ask for the story key in the branch name or pull request title, or check whether the work has started.",
                            payload={"stories": [i.key for i, _ in silent]},
                            evidence=[Evidence(ref=f"work_item:{i.id}", text=f"{i.key}: {m[0]}"[:200]) for i, m in silent[:10]], risk="low"))
    return out


# ------------------------------------------------------------------ B. quality gate of open pull requests

class GateParams(BaseModel):
    repo: str = Field(default="", max_length=200)


SEVERE = ("critical", "high")
DEBT_METRICS = ("duplicated_lines_density", "code_smells", "sqale_index", "technical_debt", "coverage")


def touched(x: DiCodeChange) -> set[str]:
    """The services a pull request touches, from its services and the top-level folders of its files."""
    from app.tools.eng_code import services_of
    return {s.lower() for s in [*(x.services or []), *services_of(x.paths or [])] if s}


def _hits(x: DiCodeChange, found: list[DiSecurityFinding]) -> list[DiSecurityFinding]:
    """Open findings in what the pull request touches: the finding's component is one of its services or its repository, or the file
    of the finding is one it changes or lies in one of its services."""
    from app.tools.eng_code import services_of
    svc, paths = touched(x), set(x.paths or [])
    repo = {(x.repo or "").lower(), (x.repo or "").lower().rsplit("/", 1)[-1]} - {""}
    out = []
    for f in found:
        comp = (f.component or "").lower()
        if comp in svc or comp in repo or (f.package and (f.package in paths or {s.lower() for s in services_of([f.package])} & svc)):
            out.append(f)
    return out


def gate(ctx: Ctx, p: GateParams) -> Report:
    db = ctx.db
    now = insights.now()
    required = int(cc.setting(ctx, "code.required_approvals"))
    sla = float(cc.setting(ctx, "code.review_sla_hours"))
    large = int(cc.setting(ctx, "code.large_pr_lines"))
    _, prefixes = cc.project_keys(db, ctx.project_id)
    prs = [x for x in cc.changes(db, ctx.project_id, p.repo, ("pull_request",)) if x.status in ("open", "draft")]
    found = list(db.scalars(select(DiSecurityFinding).where(DiSecurityFinding.project_id == ctx.project_id, DiSecurityFinding.status == "open")))
    measures: dict[str, float] = {}
    for m in db.scalars(select(DiQualityMeasure).where(DiQualityMeasure.project_id == ctx.project_id).order_by(DiQualityMeasure.measured_at.desc())):
        measures.setdefault(m.metric, m.value)
    rows, held, failed_gate, with_sec = [], [], [], []
    for x in prs:
        state, why = cc.readiness(x, required, sla, large, prefixes, now)
        q = x.quality or {}
        hits = _hits(x, found)
        severe = [f for f in hits if f.severity in SEVERE]
        reasons = [] if state == "ready" else [f"{state}: {why}"]
        if str(q.get("gate", "")).upper() == "ERROR":
            reasons.append("SonarQube quality gate failed")
            failed_gate.append(x)
        if severe:
            reasons.append(f"{len(severe)} open critical/high security finding(s) in {', '.join(sorted({f.component or f.package for f in severe}))[:120]}")
            with_sec.append(x)
        verdict = "hold" if reasons else "ready" if q else "ready, not analysed"
        if reasons:
            held.append((x, reasons))
        rows.append({"repo": x.repo, "ref": x.ref, "title": x.title, "author": x.author, "readiness": state, "gate": q.get("gate") or "–",
                     "bugs": q.get("bugs"), "vulnerabilities": q.get("vulnerabilities"), "smells": q.get("code_smells"),
                     "duplication": (q["duplicated_lines_density"] / 100) if isinstance(q.get("duplicated_lines_density"), (int, float)) else None,
                     "coverage": (q["coverage"] / 100) if isinstance(q.get("coverage"), (int, float)) else None,
                     "services": sorted(touched(x)), "security": len(severe), "findings": [f"{f.severity} {f.identifier or f.title}"[:80] for f in hits[:5]],
                     "verdict": verdict, "why": "; ".join(reasons) or ("approved, checks passed, quality gate passed" if q else "approved, checks passed; no SonarQube analysis"),
                     "url": x.url})
    rows.sort(key=lambda r: ({"hold": 1, "ready": 0, "ready, not analysed": 0}[r["verdict"]], r["repo"], r["ref"]))
    analysed = [x for x in prs if x.quality]
    tiles = [
        Tile(key="open", label="Open pull requests", value=len(prs), formula="pull requests open or draft"),
        Tile(key="analysed", label="Analysed by SonarQube", value=insights.ratio(len(analysed), len(prs)), format="pct",
             formula="open pull requests with a SonarQube analysis ÷ open pull requests", inputs={"analysed": len(analysed)}),
        Tile(key="gate_failed", label="Quality gate failed", value=len(failed_gate), tone="bad" if failed_gate else "good",
             formula="open pull requests whose SonarQube quality gate is ERROR"),
        Tile(key="security", label="Touching open security findings", value=len(with_sec), tone="bad" if with_sec else "good",
             formula="open pull requests touching a service, repository or file with an open critical or high finding"),
        Tile(key="ready", label="Ready to merge", value=sum(r["verdict"] != "hold" for r in rows), tone="good" if rows and not held else "",
             formula="merge readiness 'ready' (code_common.readiness), quality gate not failed, no open critical/high finding in a touched service"),
        Tile(key="duplication", label="Duplication (project)", value=(measures["duplicated_lines_density"] / 100) if "duplicated_lines_density" in measures else None,
             format="pct", formula="latest SonarQube duplicated_lines_density of the project"),
        Tile(key="debt_hours", label="Technical debt (project)", value=round(measures.get("sqale_index", measures.get("technical_debt", 0)) / 60, 1)
             if ("sqale_index" in measures or "technical_debt" in measures) else None, format="hours",
             formula="latest SonarQube sqale_index (minutes) ÷ 60", inputs={k: measures[k] for k in DEBT_METRICS if k in measures}),
    ]
    findings = [Note(statement=f"Pull request {x.ref} ({x.repo or 'no repository'}) should wait: {'; '.join(r)}.",
                     severity="problem" if any("security" in s or "gate" in s for s in r) else "warning", ref=f"code_change:{x.id}", ref_text=x.title)
                for x, r in held if any("security" in s or "gate" in s for s in r)]
    sections = [
        Section(key="pull_requests", title="Quality gate of open pull requests",
                description="SonarQube's analysis, open security findings in what each pull request touches, merge readiness, and a verdict. "
                            "Advice only: merging stays a developer's decision.",
                columns=[Col(key="repo", label="Repository"), Col(key="ref", label="PR"), Col(key="title", label="Title"),
                         Col(key="readiness", label="Readiness", format="status"), Col(key="gate", label="Quality gate", format="status"),
                         Col(key="bugs", label="Bugs", format="num"), Col(key="vulnerabilities", label="Vulnerabilities", format="num"),
                         Col(key="smells", label="Smells", format="num"), Col(key="duplication", label="Duplication", format="pct"),
                         Col(key="coverage", label="Coverage", format="pct"), Col(key="security", label="Critical/high findings", format="num"),
                         Col(key="verdict", label="Verdict", format="status"), Col(key="why", label="Why"), Col(key="url", label="Link", format="link")],
                rows=rows, empty="No pull request is open.", ask=r"\b(quality gate|sonar\w*|verdict|safe to merge)\b"),
        Section(key="security", title="Security findings in touched services",
                columns=[Col(key="ref", label="PR"), Col(key="services", label="Services touched", format="list"), Col(key="findings", label="Open findings", format="list")],
                rows=[{"ref": r["ref"], "services": r["services"], "findings": r["findings"]} for r in rows if r["findings"]],
                empty="No open security finding is in what the open pull requests touch.", ask=r"\b(security|vulnerab\w*|semgrep|findings?)\b"),
        Section(key="measures", title="Duplication and debt of the project (latest SonarQube)",
                columns=[Col(key="metric", label="Measure"), Col(key="value", label="Value", format="num")],
                rows=[{"metric": k, "value": measures[k]} for k in DEBT_METRICS if k in measures], empty="No SonarQube figures are recorded.",
                ask=r"\b(duplicat\w*|debt|smells?)\b"),
    ]
    notes = ["Advice only: the verdict never merges, approves or blocks anything; merging stays a developer's decision."]
    if not prs:
        notes.append("No pull request is open. " + BRING)
    elif not analysed:
        notes.append("No open pull request has a SonarQube analysis: add the connector Import → Connectors → SonarQube pull requests.")
    if not found:
        notes.append("No open security findings are recorded (upload a SARIF report of Semgrep or CodeQL under Security intelligence).")
    proposals = []
    if held and (failed_gate or with_sec):
        bad = [(x, r) for x, r in held if x in failed_gate or x in with_sec]
        proposals.append(Proposal(action="advice", title=f"Hold {len(bad)} pull request(s) until their quality and security issues are fixed",
                                  summary="; ".join(f"#{x.ref} ({x.repo}): {', '.join(r)}" for x, r in bad[:10]) + ". The developers decide; nothing is blocked here.",
                                  payload={"pull_requests": [{"repo": x.repo, "ref": x.ref, "why": r} for x, r in bad]},
                                  evidence=[Evidence(ref=f"code_change:{x.id}", text=f"{x.ref}: {x.title}"[:200]) for x, _ in bad[:10]], risk="low"))
    summary = (f"{len(prs)} open pull request(s): {len(analysed)} analysed by SonarQube, {len(failed_gate)} failing the quality gate, "
               f"{len(with_sec)} touching an open critical/high security finding; {sum(r['verdict'] != 'hold' for r in rows)} could be merged. "
               "Merging stays a developer's decision." if prs else "No pull request is open.")
    return Report(summary=summary, scope={"repo": p.repo or "all"}, tiles=tiles, sections=sections, findings=findings, notes=notes,
                  records=len(prs) + len(found), proposals=proposals)


# ------------------------------------------------------------------ registration

insights.register(insights.Insight(
    key="repository_intelligence", title="Repository intelligence", module="repository", tab="engineering", order=15, group="repository",
    description="Repository Intelligence: branches, commits and pull requests of GitHub, GitLab and Bitbucket against each story's status: evidence of development progress.",
    Params=RepoParams, compute=compute,
    how=["Reads the branches, commits and pull requests recorded from GitHub, GitLab and Bitbucket (Import → Connectors), uploads or by hand.",
         f"For each story of the sprint that needs code, climbs the evidence ladder: {LADDER}, with the references and repositories as evidence.",
         "Compares that with the status: in progress with no code after code.stale_days, done with nothing merged, to do with code, in review with no open pull request.",
         "Works out code progress (merged ÷ stories that need code) per epic, next to status progress (done ÷ stories).",
         "Counts the activity of each repository in the sprint's dates (commits, pull requests, branches, the number of contributors, per week); "
         "lists the files each story changed and the stories whose code spans several repositories, with calls between them from the Documentation Pipeline."],
    runs=["By hand on Engineering → Repository intelligence.", "From the assistant: \"has a branch been created for DDMD-12?\", \"show status mismatches\".",
          "After a pull of the code connectors, in workflows and through MCP (delivery_repository_intelligence)."],
    proposes="Advice: check the status of the stories whose code says otherwise, and link the work of stories in progress without code. Nothing is changed in Jira.",
    phrases=(r"\bhas (a|the|any) branch been (created|made|opened|started)\b(.*\b(for|in)\b.*)?", r"\b(is|are) there (any )?(branch(es)?|commits) for\b",
             r"\bstatus mismatch(es)?\b", r"\bstatus (and|vs\.?|versus) (the )?code\b", r"\b(jira )?status (does ?n[o']t|do ?n[o']t) match\w* (the )?code\b",
             r"\bevidence (of|for) (development |dev |actual )?progress\b", r"\bevidence[- ]based progress\b", r"\b(actual )?code progress\b",
             r"\bdevelopment progress (from|based on) (the )?code\b", r"\brepositor(y|ies) (activity|intelligence)\b", r"\brepo(sitory)? activity\b",
             r"\bfiles changed (for|per|by|in)\b", r"\bcross[- ]repo(sitory)?\b", r"\b(gitlab|bitbucket) (merge requests?|prs?|pull requests?|branch(es)?|commits?)\b",
             r"\bevidence ladder\b"),
    examples=("Has a branch been created for the stories in progress?", "Show status mismatches between Jira and the code.",
              "What is the evidence of development progress this sprint?", "Show repository activity.", "Which files changed for each feature?",
              "Which stories are cross-repo?"),
    suggestions=("Show status mismatches between Jira and the code.", "Which stories are cross-repo?"), weight=1.45))

insights.register(insights.Insight(
    key="code_quality_gate", title="Pull request quality gate", module="code_review", tab="engineering", order=35, group="review",
    description="Code Review Intelligence: SonarQube's quality gate of each open pull request, security findings in what it touches, and a merge verdict (advice only).",
    Params=GateParams, compute=gate,
    how=["Takes the open pull requests with their SonarQube analysis (connector SonarQube pull requests: gate, bugs, vulnerabilities, smells, duplication, coverage).",
         "Finds open security findings (Semgrep or CodeQL through SARIF, dependency scanners) in the services, repository or files each pull request touches.",
         "Works out merge readiness (approvals, checks, conflicts, changes asked, story link, draft) and adds: quality gate failed, open critical/high finding in a touched service.",
         "Shows the project's latest duplication and technical debt from SonarQube.",
         "Says ready or hold with the reasons; it never merges or blocks: merging stays a developer's decision."],
    runs=["By hand on Engineering → Pull request quality gate.", "From the assistant: \"what is the quality gate of the pull requests?\".",
          "After a pull of the connector SonarQube pull requests, in workflows and through MCP (delivery_code_quality_gate)."],
    proposes="Advice: hold the pull requests that fail the quality gate or touch an open critical/high finding until fixed. Nothing is blocked.",
    phrases=(r"\bquality gates? (of|for|on) (the |this |our |all )?(open )?(prs?|pull requests?|merge requests?)\b", r"\b(prs?|pull requests?|merge requests?)\b.*\bquality gates?\b",
             r"\bsonar(qube)? (analysis |results? )?(of|for|on) (the |our )?(open )?(prs?|pull requests?|merge requests?)\b",
             r"\bsafe to merge\b", r"\bsecurity findings? (in|of|for|touched by) (the |open )?(prs?|pull requests?)\b", r"\bmerge verdict\b"),
    examples=("What is the quality gate of the open pull requests?", "Which pull requests are safe to merge?", "Are there security findings in the open pull requests?",
              "Show the SonarQube analysis of the pull requests."),
    suggestions=("Which pull requests are safe to merge?", "What is the quality gate of the open pull requests?"), weight=1.45))


# ------------------------------------------------------------------ connectors: GitLab code, Bitbucket code, SonarQube pull requests

def _host_apply(host: str):
    def apply(db, tenant_id, project_id, actor, source, data, mock):
        return _apply(db, tenant_id, project_id, actor, source, data, mock, host=host)
    return apply


def _count(d: dict) -> int:
    return len(d.get("pulls") or []) + len(d.get("commits") or []) + len(d.get("branches") or [])


connectors.register_kind(connectors.Kind(
    kind="gitlab_code", title="GitLab code", tool="gitlab.merge_requests", needs=("project",), brings="code", integration="gitlab_code",
    args=lambda cfg: {"project": cfg["project"], "state": "all", "limit": 100, "with_commits": True, "with_branches": not cfg.get("branches") or _yes(cfg.get("branches")),
                      **({"base": cfg["base"]} if cfg.get("base") else {})},
    count=_count, apply=_host_apply("gitlab"),
    hint="Merge requests (approvals, changed files, notes, pipeline status), the latest commits and the branches of a GitLab project, linked to the "
         "stories they name. Uses the server's GitLab token; read only.",
    fields={"project": "group/project", "base": "default branch, e.g. main (optional)", "branches": "no: leave the branches out (optional)"}))

connectors.register_kind(connectors.Kind(
    kind="bitbucket_code", title="Bitbucket code", tool="bitbucket.pulls", needs=("repo",), brings="code", integration="bitbucket_code",
    args=lambda cfg: {"repo": cfg["repo"], "state": "all", "limit": 100, "with_commits": True, "with_branches": not cfg.get("branches") or _yes(cfg.get("branches")),
                      **({"base": cfg["base"]} if cfg.get("base") else {})},
    count=_count, apply=_host_apply("bitbucket"),
    hint="Pull requests (approvals, changed files, build status), the latest commits and the branches of a Bitbucket Cloud repository, linked to "
         "the stories they name. Uses the server's Bitbucket app password; read only.",
    fields={"repo": "workspace/repository", "base": "default branch, e.g. main (optional)", "branches": "no: leave the branches out (optional)"}))


def match_pr(db: Session, project_id: str, key: str, branch: str, repo: str = "") -> tuple[DiCodeChange | None, str]:
    """The recorded pull request SonarQube analysed: same number and, when SonarQube says it, same branch; only in `repo` when the
    connector names one. A number alone that fits pull requests of several repositories is ambiguous and left alone."""
    q = select(DiCodeChange).where(DiCodeChange.project_id == project_id, DiCodeChange.kind == "pull_request")
    if repo:
        q = q.where(DiCodeChange.repo == repo)
    by_ref = list(db.scalars(q.where(DiCodeChange.ref == key))) if key else []
    if branch:
        both = [x for x in by_ref if x.branch == branch]
        if both:
            by_ref = both
        elif by_ref:
            return None, "branch differs"
        else:
            by_ref = list(db.scalars(q.where(DiCodeChange.branch == branch)))
    if len(by_ref) == 1:
        return by_ref[0], "matched"
    return None, "ambiguous" if by_ref else "not recorded"


def _sonar_apply(db: Session, tenant_id: str, project_id: str, actor: str, source, data: dict, mock: bool) -> dict:
    """Writes SonarQube's analysis onto the matching recorded pull requests (their `quality`). Nothing else changes."""
    cfg = (source.defaults or {}).get("connector") or {}
    counts = Counter()
    for pr in data.get("pull_requests") or []:
        x, why = match_pr(db, project_id, str(pr.get("key") or ""), str(pr.get("branch") or ""), cfg.get("repo", ""))
        if x is None:
            counts[why] += 1
            continue
        try:
            q = cc.ChangeIn.model_validate({"ref": "x", "quality": pr.get("quality") or {}}).quality
        except ValueError:
            counts["error"] += 1
            continue
        if x.quality == q:
            counts["unchanged"] += 1
            continue
        x.quality = q
        counts["updated"] += 1
    db.flush()
    audit(db, "di.code_change.quality_pulled", tenant_id=tenant_id, workspace_id=project_id, actor=actor, source=source.id, mock=mock, **counts)
    missed = counts["not recorded"] + counts["ambiguous"] + counts["branch differs"]
    return {"summary": f"{counts['updated']} pull request(s) given their SonarQube analysis, {counts['unchanged']} unchanged, {missed} not matched.",
            "counts": dict(counts),
            "notes": ([f"{missed} analysed pull request(s) match no single recorded pull request (by number and branch): pull the code connector first, "
                       "or set repo to the repository SonarQube analyses."] if missed else [])}


connectors.register_kind(connectors.Kind(
    kind="sonarqube_prs", title="SonarQube pull requests", tool="sonar.pull_requests", needs=("project",), brings="quality", integration="sonar_prs",
    args=lambda cfg: {"project": cfg["project"]}, count=lambda d: len(d.get("pull_requests") or []), apply=_sonar_apply,
    hint="SonarQube's analysis of each pull request (quality gate, bugs, vulnerabilities, smells, duplication, coverage), written onto the recorded "
         "pull requests with the same number and branch. Uses the server's SonarQube token; read only.",
    fields={"project": "SonarQube project key", "repo": "repository of those pull requests, e.g. owner/repository (optional)"}))


# ------------------------------------------------------------------ demonstration data

DEMO_REPOS = ("example/learning-api", "example/mobile-app")


def demo(db: Session, tenant_id: str, project_id: str, actor: str = "demo") -> dict:
    """Adds branches, the GitLab and Bitbucket demonstration code (app/tools/eng_repos.py), changed files and SonarQube's analysis of the
    pull requests to a project that has the code demo (app/delivery/intel/code.py demo) already, naming its own items and people and
    dated like it. Does nothing a second time."""
    from app.tools import eng_code, eng_repos
    if not db.scalar(select(DiCodeChange.id).where(DiCodeChange.project_id == project_id, DiCodeChange.source == "demo").limit(1)):
        return {"added": 0, "note": "Add the code demonstration first (code changes with source demo)."}
    if db.scalar(select(DiCodeChange.id).where(DiCodeChange.project_id == project_id, DiCodeChange.repo.in_(DEMO_REPOS)).limit(1)):
        return {"added": 0, "note": "The repository demonstration is there already."}
    items = list(db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == project_id, DiWorkItem.archived.is_(False), DiWorkItem.kind != "epic")
                            .order_by(DiWorkItem.created_at, DiWorkItem.key)))
    names = [p.person for p in db.scalars(select(DiPerson).where(DiPerson.project_id == project_id, DiPerson.active.is_(True)).order_by(DiPerson.person))]
    names = names or sorted({i.assignee for i in items if i.assignee}) or ["developer"]
    who = {d: names[n % len(names)] for n, d in enumerate(("asha", "ravi", "meera", "kiran"))}
    keymap = {f"DDMD-{n}": items[(n - 1) % len(items)].key for n in range(1, 16)} if items else {}
    per = db.scalar(select(DiPeriod).where(DiPeriod.project_id == project_id, DiPeriod.kind == "sprint", DiPeriod.status == "active").limit(1))
    now = insights.now()
    target = min(now, cc.day_start(per.ends_on) + timedelta(hours=17)) if per and per.ends_on else now
    latest = max(cc.ChangeIn.model_validate(cc.normalise(p)).opened_at for p in eng_code.PULLS)
    shift = target - cc._utc(latest) - timedelta(hours=6)          # the same shift as the code demo, so the dates line up

    def swap(text: str) -> str:
        for k in sorted(keymap, key=len, reverse=True):
            text = text.replace(k, keymap[k])
        return text

    def moved(v: str) -> str:
        return (cc._utc(cc.ChangeIn.model_validate({"ref": "x", "opened_at": v}).opened_at) + shift).isoformat()

    def prepare(raw: dict) -> dict:
        r = dict(raw)
        for k in ("title", "branch", "message", "name", "ref"):
            if isinstance(r.get(k), str):
                r[k] = swap(r[k])
        r["author"] = who.get(r.get("author", ""), r.get("author") or names[0])
        r["reviewers"] = [who.get(x, x) for x in r.get("reviewers") or [] if who.get(x, x) != r["author"]]
        for k in ("created_at", "merged_at", "closed_at", "first_review_at", "date"):
            if r.get(k):
                r[k] = moved(r[k])
        return r

    added = 0
    hosts = [("example/learning-portal", "github", {"pulls": [], "commits": [], "branches": eng_code.BRANCHES}),
             ("example/learning-api", "gitlab", {"pulls": eng_repos.MERGE_REQUESTS, "commits": eng_repos.GITLAB_COMMITS, "branches": eng_repos.GITLAB_BRANCHES}),
             ("example/mobile-app", "bitbucket", {"pulls": eng_repos.BITBUCKET_PULLS, "commits": eng_repos.BITBUCKET_COMMITS,
                                                  "branches": eng_repos.BITBUCKET_BRANCHES})]
    for repo, host, data in hosts:
        raws = [*data["pulls"], *({**c, "kind": "commit"} for c in data["commits"]), *branch_rows({"commits": data["commits"], "branches": data["branches"]})]
        for raw in raws:
            body = cc.parse(prepare(raw), repo)
            _, state = cc.upsert(db, tenant_id, project_id, actor, body, "demo")
            added += state == "new"
    # changed files and SonarQube's analysis of the GitHub demonstration pull requests
    analysed = 0
    quality = {p["key"]: p["quality"] for p in eng_repos.SONAR_PULLS}
    for x in db.scalars(select(DiCodeChange).where(DiCodeChange.project_id == project_id, DiCodeChange.repo == "example/learning-portal",
                                                   DiCodeChange.kind == "pull_request", DiCodeChange.source == "demo")):
        n = int(x.ref) if x.ref.isdigit() else None
        if not x.paths and n in eng_code.PATHS:
            x.paths = list(eng_code.PATHS[n])
        if n is not None and str(n) in quality and x.status in ("open", "draft"):
            x.quality = dict(quality[str(n)])
            analysed += 1
    audit(db, "di.code_change.repo_demo", tenant_id=tenant_id, workspace_id=project_id, actor=actor, added=added, analysed=analysed)
    db.flush()
    return {"added": added, "analysed": analysed}
