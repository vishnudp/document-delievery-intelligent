"""Engineering productivity (Engineering Intelligence, area E): how well the engineering process flows, counted from the records.

These figures describe the PROCESS: how long work waits, how often it comes back, how often builds break and how many defects get in.
They are never a measure of a person. Nothing here is broken down by person, ranks people or names a "top" or "bottom" contributor:
the only breakdowns are by week, repository, service and team (a team only when it has at least MIN_TEAM people; smaller teams and
people without a team are merged into "other", and "other" is left out when it is smaller than MIN_TEAM as well). A question that asks
to rank developers ("who commits the most", "lines of code per developer") gets a polite refusal with the team-level figures instead
(the capability engineering.no_ranking below).

The window is the last `weeks` weeks (12 by default), split into weeks counted back from now; the trend compares the first half of the
window with the second half, as CI/CD intelligence does for build durations.

How each figure is worked out (no model; each formula is also shown on its tile):

* Development cycle time, per story done in the window (done_on): first code evidence (the earliest branch, commit or pull request
  naming the story's key, opened_at) → the last merge of a pull request naming it. Median and 75th percentile in days. A story done
  without a merged pull request naming it is left out (counted in the inputs).
* PR cycle time, over pull requests opened in the window and merged (as code_review counts them): opened → merged in hours, split into
  waiting for the first review (opened → first review) and review to merge (first review → merged). Median and 75th percentile.
* Code review delays, over pull requests opened in the window that had a first review: the share that waited longer than
  code.review_sla_hours (the setting code review intelligence uses), and the median wait (the same figure as code review's
  "time to first review" for the same number of days).
* Rework: (a) merged pull requests with at least one review asking for changes ÷ merged pull requests; (b) when the changed files are
  known (paths): lines of merged pull requests touching a file that another pull request merged in the previous 21 days also changed
  ÷ lines of all merged pull requests with known files (code churn); (c) stories reopened: not available, the status history of an
  item is not kept (said in the notes).
* Development vs QA effort: hours logged in the window by people whose role (team list) is a developer role vs a tester or QA role;
  any other or unknown role is "other". Shares of all hours, and per week. Totals only, never per person.
* Build failure rate: failed ÷ (succeeded + failed) builds started in the window; cancelled and running left out. This is
  1 − the build success rate of CI/CD intelligence over the same days and pipelines.
* Defect introduction rate: bugs created in the window ÷ stories done in the window × 10 (bugs per 10 stories). Escaped defects: bugs
  created in the window that were found in production: a production incident points to them (bug_id or their key) or their custom
  field environment / found_in is a production environment.
* Technical debt trend: debt items (code_debt.is_debt: kind, label or title) opened (created) and closed (done_on) per week, and the
  last SonarQube debt (sqale_index minutes), code smells and duplicated lines recorded in each week.
"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select

from app.delivery import insights
from app.delivery.agents.base import Evidence
from app.delivery.insights import Col, Ctx, Note, Proposal, Report, Section, Tile
from app.delivery.intel import code_common as cc
from app.delivery.intel import code_debt
from app.delivery.intel.code_trace import p75
from app.delivery.intel.pipeline_base import production
from app.delivery.models import DiBuild, DiIncident, DiPerson, DiQualityMeasure, DiWorkItem, DiWorklog

KEY = "engineering_productivity"
MIN_TEAM = 3                    # a team smaller than this is never shown on its own
CHURN_DAYS = 21                 # rework (b): a file changed again within this many days
STORY_KINDS = ("story",)
PRINCIPLE = "These figures describe the process. They are not a measure of any one person, and are not broken down by person."
REWORK_LIMIT, BUILD_LIMIT, LATE_LIMIT = 0.30, 0.20, 0.25

# Keys that would identify a person: no column of this report may carry one (checked before the report leaves compute).
PERSON_KEYS = frozenset({"author", "authors", "person", "people", "assignee", "developer", "developers", "reviewer", "reviewers",
                         "user", "login", "committer", "contributor", "member", "members", "name", "display_name", "reporter", "tester"})

TESTER = re.compile(r"\b(test\w*|qa|quality|sdet)\b", re.I)
DEVELOPER = re.compile(r"\b(dev|developer|development|engineer|programmer|coder|software|backend|back-end|frontend|front-end|full ?stack|"
                       r"full-stack|mobile|android|ios)\b", re.I)


class Params(BaseModel):
    weeks: int = Field(default=12, ge=4, le=52, description="How many weeks back")
    repo: str = Field(default="", max_length=200, description="Only this repository (code changes and builds)")
    team: str = Field(default="", max_length=60, description=f"Only this team (it must have at least {MIN_TEAM} people)")


# ------------------------------------------------------------------ small helpers

def role_class(role: str) -> str:
    """developer | qa | other, from the role on the team list. A tester or QA role wins over "engineer" (a "QA engineer" is QA)."""
    r = (role or "").strip()
    if not r:
        return "other"
    if TESTER.search(r):
        return "qa"
    if "devops" in r.lower():
        return "other"
    return "developer" if DEVELOPER.search(r) else "other"


def _names(p: DiPerson) -> set[str]:
    return {(p.person or "").strip().lower(), (p.display_name or "").strip().lower()} - {""}


def trend(first: float | None, second: float | None) -> tuple[float | None, str]:
    """(relative change, direction) of the second half against the first: rising / falling beyond 10%, else steady."""
    if first is None or second is None:
        return None, "–"
    if first == 0:
        return None, "rising" if second > 0 else "steady"
    ch = round((second - first) / first, 3)
    return ch, "rising" if ch > 0.1 else "falling" if ch < -0.1 else "steady"


def _avg(xs: list[float]) -> float | None:
    return round(sum(xs) / len(xs), 3) if xs else None


def _process_only(r: Report) -> Report:
    """Defence in depth: refuses to return a report with a person-level column or section."""
    for s in r.sections:
        bad = {c.key for c in s.columns} & PERSON_KEYS
        if bad or any(PERSON_KEYS & set(row) for row in s.rows):
            raise ValueError(f"engineering productivity must not break figures down by person (section {s.key}: {sorted(bad)})")
    return r


# ------------------------------------------------------------------ the insight

def compute(ctx: Ctx, p: Params) -> Report:
    db, pid = ctx.db, ctx.project_id
    end = insights.now()
    since = end - timedelta(weeks=p.weeks)
    mid = since + (end - since) / 2
    sla = float(cc.setting(ctx, "code.review_sla_hours"))
    prod = production(db, ctx.tenant_id, pid)
    people = list(db.scalars(select(DiPerson).where(DiPerson.project_id == pid)))
    team_of: dict[str, str] = {}
    team_size: dict[str, int] = defaultdict(int)
    role_of: dict[str, str] = {}
    for x in people:
        t = (x.team or "").strip()
        if x.active and t:
            team_size[t.lower()] += 1
        for n in _names(x):
            role_of[n] = role_class(x.role)
            if t:
                team_of[n] = t.lower()
    teams_ok = sorted({(x.team or "").strip() for x in people if (x.team or "").strip() and team_size[(x.team or "").strip().lower()] >= MIN_TEAM},
                      key=str.casefold)
    repos = sorted({r for r in db.scalars(select(DiBuild.repo).where(DiBuild.project_id == pid).distinct()) if r}
                   | {x.repo for x in cc.changes(db, pid) if x.repo}, key=str.casefold)
    options = {"weeks": [{"value": w, "label": f"Last {w} weeks"} for w in (4, 8, 12, 26, 52)],
               "repo": [{"value": "", "label": "All repositories"}] + [{"value": r, "label": r} for r in repos[:200]],
               "team": [{"value": "", "label": "Whole project"}] + [{"value": t, "label": t} for t in teams_ok]}
    scope = {"weeks": p.weeks, "repo": p.repo or "all", "team": p.team or "whole project"}

    want_team = p.team.strip().lower()
    if want_team and team_size.get(want_team, 0) < MIN_TEAM:
        n = team_size.get(want_team, 0)
        why = (f"The team \"{p.team}\" has {n} active {'person' if n == 1 else 'people'} on the team list; figures are shown for a team only "
               f"when it has at least {MIN_TEAM}, so that they cannot be read as figures about one person.")
        return Report(summary=f"Not shown for the team \"{p.team}\": it is smaller than {MIN_TEAM} people. Choose the whole project or a larger team.",
                      scope=scope, options=options, records=0, confidence="insufficient",
                      findings=[Note(statement=why, severity="info")], notes=[why, PRINCIPLE])

    def in_team(who: str) -> bool:
        return not want_team or team_of.get((who or "").strip().lower()) == want_team

    def week(t: datetime | date) -> int | None:
        """The index of the week of the window a time falls in (0 = oldest), or None outside the window."""
        if isinstance(t, datetime):
            t = cc._utc(t)
        else:
            t = cc.day_start(t)
        if t < since or t > end:
            return None
        return min(int((t - since).total_seconds() // (7 * 86400)), p.weeks - 1)

    def half(t: datetime | date) -> int:
        tt = cc._utc(t) if isinstance(t, datetime) else cc.day_start(t)
        return 0 if tt < mid else 1

    # ---- records
    _, prefixes = cc.project_keys(db, pid)
    allc = cc.changes(db, pid, p.repo)
    prs_all = [x for x in allc if x.kind == "pull_request"]
    prs_scope = [x for x in prs_all if in_team(x.author)]
    window_prs = [x for x in prs_scope if week(x.opened_at) is not None]
    merged = [x for x in window_prs if x.status == "merged" and x.merged_at]
    reviewed = [x for x in window_prs if x.first_review_at]
    items = list(db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == pid, DiWorkItem.archived.is_(False))))
    stories_done = [i for i in items if i.kind in STORY_KINDS and i.status == "done" and i.done_on and week(i.done_on) is not None and in_team(i.assignee)]
    done_undated = sum(1 for i in items if i.kind in STORY_KINDS and i.status == "done" and not i.done_on)
    bugs = [i for i in items if i.kind == "bug" and i.created_at and week(i.created_at) is not None and in_team(i.assignee)]
    bq = select(DiBuild).where(DiBuild.project_id == pid, DiBuild.started_at >= since)
    if p.repo:
        bq = bq.where(DiBuild.repo == p.repo)
    builds = [b for b in db.scalars(bq) if b.status in ("succeeded", "failed")]
    logs = [w for w in db.scalars(select(DiWorklog).where(DiWorklog.project_id == pid, DiWorklog.on_date >= since.date(), DiWorklog.on_date <= end.date()))
            if in_team(w.person)]
    incidents = [x for x in db.scalars(select(DiIncident).where(DiIncident.project_id == pid)) if (x.environment or "").lower() in prod]
    measures = list(db.scalars(select(DiQualityMeasure).where(DiQualityMeasure.project_id == pid, DiQualityMeasure.measured_at >= since)
                               .order_by(DiQualityMeasure.measured_at)))

    # ---- development cycle time (per story)
    by_key: dict[str, list] = defaultdict(list)
    for x in allc:
        for k in cc.story_keys(x, prefixes):
            by_key[k].append(x)
    dev_cycle: list[tuple[DiWorkItem, float]] = []
    no_merge = 0
    for i in stories_done:
        mine = by_key.get(i.key.upper(), [])
        merges = [cc._utc(x.merged_at) for x in mine if x.kind == "pull_request" and x.status == "merged" and x.merged_at]
        if not merges:
            no_merge += 1
            continue
        first = min(cc._utc(x.opened_at) for x in mine)
        d = insights.days_between(first, max(merges))
        if d is not None and d >= 0:
            dev_cycle.append((i, d))
    cycle_days = [d for _, d in dev_cycle]

    # ---- PR cycle time and review delays
    pr_cycle = [insights.hours_between(x.opened_at, x.merged_at) for x in merged]
    wait = [insights.hours_between(x.opened_at, x.first_review_at) for x in reviewed]
    to_merge = [insights.hours_between(x.first_review_at, x.merged_at) for x in merged if x.first_review_at]
    late = [x for x in reviewed if (insights.hours_between(x.opened_at, x.first_review_at) or 0) > sla]
    late_share = insights.ratio(len(late), len(reviewed))
    waiting_now = [x for x in prs_scope if x.status == "open" and not x.first_review_at and (insights.hours_between(x.opened_at, end) or 0) > sla]

    # ---- rework
    needed_changes = [x for x in merged if (x.changes_requested or 0) >= 1]
    rework_a = insights.ratio(len(needed_changes), len(merged))
    with_paths = [x for x in merged if x.paths]
    history = sorted((x for x in prs_all if x.status == "merged" and x.merged_at and x.paths), key=lambda x: cc._utc(x.merged_at))
    churn_lines = all_lines = 0
    churned: list = []
    for x in with_paths:
        t = cc._utc(x.merged_at)
        files = set(x.paths)
        before = [y for y in history if y.id != x.id and t - timedelta(days=CHURN_DAYS) <= cc._utc(y.merged_at) < t]
        hit = any(files & set(y.paths) for y in before)
        all_lines += cc.lines(x)
        if hit:
            churn_lines += cc.lines(x)
            churned.append(x)
    rework_b = insights.ratio(churn_lines, all_lines) if with_paths else None

    # ---- development vs QA effort
    hours = {"developer": 0.0, "qa": 0.0, "other": 0.0}
    week_hours: dict[int, dict[str, float]] = defaultdict(lambda: {"developer": 0.0, "qa": 0.0, "other": 0.0})
    for w in logs:
        c = role_of.get((w.person or "").strip().lower(), "other")
        hours[c] += w.hours or 0
        wk = week(w.on_date)
        if wk is not None:
            week_hours[wk][c] += w.hours or 0
    total_h = sum(hours.values())
    dev_share, qa_share = insights.ratio(hours["developer"], total_h), insights.ratio(hours["qa"], total_h)

    # ---- builds
    failed = [b for b in builds if b.status == "failed"]
    fail_rate = insights.ratio(len(failed), len(builds))

    # ---- defects
    bug_ids = {b.id for b in bugs}
    bug_keys = {b.key.upper(): b.id for b in bugs}
    escaped: set[str] = set()
    for x in incidents:
        if x.bug_id in bug_ids:
            escaped.add(x.bug_id)
        for k in x.item_keys or []:
            if str(k).upper() in bug_keys:
                escaped.add(bug_keys[str(k).upper()])
    for b in bugs:
        env = str((b.custom or {}).get("environment") or (b.custom or {}).get("found_in") or "").strip().lower()
        if env and env in prod:
            escaped.add(b.id)
    intro = round(len(bugs) / len(stories_done) * 10, 2) if stories_done else None

    # ---- technical debt
    debt = [i for i in items if code_debt.is_debt(i) and i.kind != "epic"]
    debt_opened = [i for i in debt if i.created_at and week(i.created_at) is not None]
    debt_closed = [i for i in debt if i.status in cc.CLOSED_ITEM and i.done_on and week(i.done_on) is not None]

    # ---- weekly rows
    W: dict[int, dict[str, Any]] = {k: defaultdict(list) for k in range(p.weeks)}
    for x in window_prs:
        W[week(x.opened_at)]["opened"].append(x)
    for x in merged:
        W[week(x.opened_at)]["merged"].append(x)
    for x in reviewed:
        W[week(x.opened_at)]["reviewed"].append(x)
    for b in builds:
        k = week(b.started_at)
        if k is not None:
            W[k]["builds"].append(b)
    for i in stories_done:
        W[week(i.done_on)]["done"].append(i)
    for i in bugs:
        W[week(i.created_at)]["bugs"].append(i)
    for i in debt_opened:
        W[week(i.created_at)]["debt_opened"].append(i)
    for i in debt_closed:
        W[week(i.done_on)]["debt_closed"].append(i)
    for i, d in dev_cycle:
        W[week(i.done_on)]["cycle"].append(d)
    sonar: dict[int, dict[str, float]] = defaultdict(dict)
    for m in measures:
        k = week(m.measured_at)
        if k is not None and m.metric in ("sqale_index", "technical_debt", "code_smells", "duplicated_lines_density"):
            sonar[k]["sqale_index" if m.metric == "technical_debt" else m.metric] = m.value      # the last of the week wins (ordered)
    week_rows = []
    for k in range(p.weeks):
        w = W[k]
        start = (since + timedelta(weeks=k)).date()
        wb, wf = w["builds"], [b for b in w["builds"] if b.status == "failed"]
        wh = week_hours.get(k, {"developer": 0.0, "qa": 0.0, "other": 0.0})
        week_rows.append({
            "week": start.isoformat(), "prs_opened": len(w["opened"]), "prs_merged": len(w["merged"]),
            "pr_cycle_h": insights.median([insights.hours_between(x.opened_at, x.merged_at) for x in w["merged"]]),
            "review_wait_h": insights.median([insights.hours_between(x.opened_at, x.first_review_at) for x in w["reviewed"]]),
            "rework": insights.ratio(sum(1 for x in w["merged"] if (x.changes_requested or 0) >= 1), len(w["merged"])),
            "dev_cycle_d": insights.median(w["cycle"]),
            "builds": len(wb), "build_failure": insights.ratio(len(wf), len(wb)),
            "dev_h": round(wh["developer"], 1), "qa_h": round(wh["qa"], 1), "other_h": round(wh["other"], 1),
            "stories_done": len(w["done"]), "bugs": len(w["bugs"]),
            "debt_opened": len(w["debt_opened"]), "debt_closed": len(w["debt_closed"]),
            "code_smells": sonar.get(k, {}).get("code_smells"), "debt_min": sonar.get(k, {}).get("sqale_index"),
            "duplicated": sonar.get(k, {}).get("duplicated_lines_density"),
        })

    # ---- first half against second half
    def halves(xs: list[tuple[datetime | date, float | None]], how: str = "median") -> tuple[float | None, float | None]:
        out = []
        for h in (0, 1):
            vals = [v for t, v in xs if half(t) == h and v is not None]
            out.append(insights.median(vals) if how == "median" else _avg(vals))
        return out[0], out[1]

    def share_halves(xs: list[tuple[datetime | date, bool]]) -> tuple[float | None, float | None]:
        return tuple(insights.ratio(sum(1 for t, v in xs if half(t) == h and v), sum(1 for t, _ in xs if half(t) == h)) for h in (0, 1))  # type: ignore[return-value]

    def per10(h: int) -> float | None:
        s = sum(1 for i in stories_done if half(i.done_on) == h)
        b = sum(1 for i in bugs if half(i.created_at) == h)
        return round(b / s * 10, 2) if s else None

    halves_rows = []
    for key, label, (a, b), worse_up, fmt in (
        ("dev_cycle", "Development cycle time (median days)", halves([(i.done_on, d) for i, d in dev_cycle]), True, "days"),
        ("pr_cycle", "PR cycle time (median hours)", halves([(x.opened_at, insights.hours_between(x.opened_at, x.merged_at)) for x in merged]), True, "hours"),
        ("review_wait", "Wait for first review (median hours)", halves([(x.opened_at, insights.hours_between(x.opened_at, x.first_review_at)) for x in reviewed]), True, "hours"),
        ("late_reviews", "Reviews later than the agreed time", share_halves([(x.opened_at, x in late) for x in reviewed]), True, "pct"),
        ("rework", "Rework (PRs that needed changes)", share_halves([(x.opened_at, (x.changes_requested or 0) >= 1) for x in merged]), True, "pct"),
        ("build_failure", "Build failure rate", share_halves([(b.started_at, b.status == "failed") for b in builds]), True, "pct"),
        ("defect_intro", "Defects per 10 stories done", (per10(0), per10(1)), True, "num"),
        ("debt_net", "Debt items opened − closed", (float(sum(1 for i in debt_opened if half(i.created_at) == 0) - sum(1 for i in debt_closed if half(i.done_on) == 0)),
                                                    float(sum(1 for i in debt_opened if half(i.created_at) == 1) - sum(1 for i in debt_closed if half(i.done_on) == 1)))
         if debt_opened or debt_closed else (None, None), True, "num"),
    ):
        ch, direction = trend(a, b)
        halves_rows.append({"key": key, "figure": label, "first": insights.show(a, fmt), "second": insights.show(b, fmt), "change": ch,
                            "direction": direction, "reading": "–" if direction in ("–", "steady") else ("worse" if (direction == "rising") == worse_up else "better")})
    trend_of = {r["key"]: r for r in halves_rows}

    # ---- breakdowns: repository, service, team (never person)
    def group_row(name_key: str, name: str, prs: list, bl: list | None) -> dict:
        m = [x for x in prs if x.status == "merged" and x.merged_at]
        rv = [x for x in prs if x.first_review_at]
        row = {name_key: name, "prs_opened": len(prs), "prs_merged": len(m),
               "pr_cycle_h": insights.median([insights.hours_between(x.opened_at, x.merged_at) for x in m]),
               "review_wait_h": insights.median([insights.hours_between(x.opened_at, x.first_review_at) for x in rv]),
               "rework": insights.ratio(sum(1 for x in m if (x.changes_requested or 0) >= 1), len(m)),
               "lines": sum(cc.lines(x) for x in m)}
        if bl is not None:
            row["builds"] = len(bl)
            row["build_failure"] = insights.ratio(sum(1 for b in bl if b.status == "failed"), len(bl))
        return row

    by_repo: dict[str, list] = defaultdict(list)
    for x in window_prs:
        by_repo[x.repo or "(no repository)"].append(x)
    builds_by_repo: dict[str, list] = defaultdict(list)
    for b in builds:
        builds_by_repo[b.repo or "(no repository)"].append(b)
    repo_rows = [group_row("repo", r, by_repo.get(r, []), builds_by_repo.get(r, [])) for r in sorted(set(by_repo) | set(builds_by_repo), key=str.casefold)]
    by_service: dict[str, list] = defaultdict(list)
    for x in window_prs:
        for s in (x.services or ["(no service)"]):
            by_service[s].append(x)
    service_rows = [group_row("service", s, xs, None) for s, xs in sorted(by_service.items(), key=lambda kv: kv[0].casefold())]
    by_pipe: dict[tuple[str, str], list] = defaultdict(list)
    for b in builds:
        by_pipe[(b.pipeline, b.repo or "")].append(b)
    pipe_rows = [{"pipeline": pp, "repo": rr or "–", "finished": len(xs), "failed": sum(1 for b in xs if b.status == "failed"),
                  "failure_rate": insights.ratio(sum(1 for b in xs if b.status == "failed"), len(xs))}
                 for (pp, rr), xs in sorted(by_pipe.items(), key=lambda kv: (kv[0][0].casefold(), kv[0][1]))]
    # teams: at least MIN_TEAM people; the rest together as "other", left out when that is smaller than MIN_TEAM too
    big = {t.lower() for t in teams_ok}
    group_of: dict[str, str] = {}
    other_people = 0
    for x in people:
        if not x.active:
            continue
        t = (x.team or "").strip()
        g = t if t.lower() in big else "other"
        other_people += g == "other"
        for n in _names(x):
            group_of[n] = g
    team_rows, other_dropped = [], False
    prs_window_all = [x for x in prs_all if week(x.opened_at) is not None]
    logs_all = logs if not want_team else [w for w in db.scalars(select(DiWorklog).where(DiWorklog.project_id == pid, DiWorklog.on_date >= since.date(),
                                                                                         DiWorklog.on_date <= end.date()))]
    for g in [*teams_ok, "other"]:
        if g == "other" and other_people < MIN_TEAM:
            other_dropped = other_people > 0
            continue
        if want_team and g.lower() != want_team:
            continue
        gp = [x for x in prs_window_all if group_of.get((x.author or "").strip().lower(), "other") == g]
        gl = [w for w in logs_all if group_of.get((w.person or "").strip().lower(), "other") == g]
        gh = {"developer": 0.0, "qa": 0.0}
        for w in gl:
            c = role_of.get((w.person or "").strip().lower(), "other")
            if c in gh:
                gh[c] += w.hours or 0
        row = group_row("team", g, gp, None)
        row.update(size=sum(1 for x in people if x.active and ((x.team or "").strip() if (x.team or "").strip().lower() in big else "other") == g),
                   dev_h=round(gh["developer"], 1), qa_h=round(gh["qa"], 1))
        team_rows.append(row)

    # ---- tiles
    med_cycle, med_pr, med_wait = insights.median(cycle_days), insights.median(pr_cycle), insights.median(wait)
    tiles = [
        Tile(key="dev_cycle_days", label="Development cycle time (median)", value=med_cycle, format="days",
             hint=f"75% within {p75(cycle_days):g} d" if cycle_days else "no story with merged code done in the window",
             formula="per story done in the window: first branch, commit or pull request naming it → last pull request naming it merged; median",
             inputs={"stories": len(dev_cycle), "p75_days": p75(cycle_days), "done_without_merged_pr": no_merge}),
        Tile(key="pr_cycle_hours", label="PR cycle time (median)", value=med_pr, format="hours",
             hint=f"75% within {p75(pr_cycle):g} h" if pr_cycle else "nothing merged",
             formula="opened → merged, over pull requests opened in the window and merged; median",
             inputs={"merged": len(merged), "p75_h": p75(pr_cycle), "wait_for_review_h": med_wait, "review_to_merge_h": insights.median(to_merge),
                     "review_to_merge_p75_h": p75(to_merge)}),
        Tile(key="review_wait_hours", label="Wait for first review (median)", value=med_wait, format="hours",
             hint=f"75% within {p75(wait):g} h" if wait else "no reviews", tone="bad" if (med_wait or 0) > sla else "good" if wait else "",
             formula="opened → first review, over reviewed pull requests opened in the window; median", inputs={"reviewed": len(wait), "p75_h": p75(wait)}),
        Tile(key="late_review_share", label="Reviews later than agreed", value=late_share, format="pct",
             tone="" if late_share is None else "bad" if late_share > LATE_LIMIT else "good",
             hint=f"over {sla:g} h (code.review_sla_hours)",
             formula=f"reviewed pull requests whose first review came after {sla:g} h ÷ reviewed pull requests opened in the window",
             inputs={"late": len(late), "reviewed": len(reviewed), "sla_hours": sla, "open_waiting_over_sla": len(waiting_now)}),
        Tile(key="rework_share", label="Rework (changes asked)", value=rework_a, format="pct",
             tone="" if rework_a is None else "bad" if rework_a > REWORK_LIMIT else "good",
             formula="merged pull requests with at least one review asking for changes ÷ merged pull requests (opened in the window)",
             inputs={"needed_changes": len(needed_changes), "merged": len(merged)}),
        Tile(key="churn_share", label="Code churn rework", value=rework_b, format="pct",
             tone="" if rework_b is None else "bad" if rework_b > REWORK_LIMIT else "good",
             hint="needs the changed files of pull requests" if rework_b is None else f"files changed again within {CHURN_DAYS} days",
             formula=f"lines of merged pull requests touching a file another pull request changed in the {CHURN_DAYS} days before its merge "
                     "÷ lines of merged pull requests with known files",
             inputs={"churn_lines": churn_lines, "lines": all_lines, "prs_with_files": len(with_paths), "prs_churned": len(churned)}),
        Tile(key="dev_effort_share", label="Development effort", value=dev_share, format="pct",
             hint=f"QA {insights.pct(qa_share)}, other {insights.pct(insights.ratio(hours['other'], total_h))}",
             formula="hours logged by people with a developer role ÷ all hours logged in the window (team totals, never per person)",
             inputs={"developer_h": round(hours["developer"], 1), "qa_h": round(hours["qa"], 1), "other_h": round(hours["other"], 1)}),
        Tile(key="qa_effort_share", label="QA effort", value=qa_share, format="pct",
             formula="hours logged by people with a tester or QA role ÷ all hours logged in the window", inputs={"qa_h": round(hours["qa"], 1), "all_h": round(total_h, 1)}),
        Tile(key="build_failure_rate", label="Build failure rate", value=fail_rate, format="pct",
             tone="" if fail_rate is None else "bad" if fail_rate > BUILD_LIMIT else "good",
             hint=f"{len(failed)} of {len(builds)} finished builds",
             formula="failed ÷ (succeeded + failed) builds started in the window; cancelled and running left out (1 − CI/CD's build success rate)",
             inputs={"failed": len(failed), "finished": len(builds)}),
        Tile(key="defect_introduction", label="Defects per 10 stories", value=intro, format="num",
             tone="" if intro is None else "warn" if trend_of["defect_intro"]["direction"] == "rising" else "",
             hint=f"{len(bugs)} bug(s), {len(stories_done)} stor(y/ies) done",
             formula="bugs created in the window ÷ stories done in the window × 10", inputs={"bugs": len(bugs), "stories_done": len(stories_done)}),
        Tile(key="escaped_defects", label="Escaped defects", value=len(escaped), tone="bad" if escaped else "good" if bugs else "",
             formula="bugs created in the window found in production: a production incident points to them, or their environment / found_in is production",
             inputs={"production_incidents": sum(1 for x in incidents if week(x.started_at) is not None)}),
        Tile(key="debt_net", label="Debt items opened − closed", value=len(debt_opened) - len(debt_closed) if (debt_opened or debt_closed) else None,
             tone="warn" if len(debt_opened) > len(debt_closed) else "good" if debt_closed else "",
             formula="debt items (kind, label or title, as technical debt intelligence finds them) created in the window − those done in it",
             inputs={"opened": len(debt_opened), "closed": len(debt_closed)}),
    ]

    # ---- findings and advice, about the process only
    findings: list[Note] = []
    proposals: list[Proposal] = []
    rw, lr = trend_of["review_wait"], trend_of["late_reviews"]
    if rw["direction"] == "rising" or (late_share or 0) > LATE_LIMIT:
        findings.append(Note(statement=f"Review delay is {'rising' if rw['direction'] == 'rising' else 'high'}: the median wait for a first review went from "
                                       f"{rw['first']} to {rw['second']}, and {insights.pct(late_share)} of reviews came after the agreed {sla:g} h.",
                             severity="warning"))
        proposals.append(Proposal(action="advice", title="Agree a review rota",
                                  summary=(f"{insights.pct(late_share)} of first reviews came after {sla:g} h (median wait {med_wait} h, {lr['direction']}). "
                                           "Agree a daily review slot or a rota so that pull requests are picked up within the agreed time, and keep "
                                           "pull requests small enough to review in one sitting."),
                                  payload={"late_share": late_share, "median_wait_h": med_wait, "sla_hours": sla},
                                  evidence=[Evidence(ref=f"code_change:{x.id}", text=f"PR {x.ref} waited {insights.hours_between(x.opened_at, x.first_review_at):g} h")
                                            for x in late[:10]], risk="low"))
    worst = max((v for v in (rework_a, rework_b) if v is not None), default=None)
    if worst is not None and worst > REWORK_LIMIT:
        findings.append(Note(statement=f"Rework is above {round(REWORK_LIMIT * 100)}%: {insights.pct(rework_a)} of merged pull requests needed changes"
                                       + (f" and {insights.pct(rework_b)} of merged lines changed files changed again within {CHURN_DAYS} days." if rework_b is not None else "."),
                             severity="warning"))
        proposals.append(Proposal(action="advice", title="Split large PRs and agree the approach before coding",
                                  summary=("Much of the work comes back after review. Agree the approach (design note or a short pairing session) before "
                                           "coding, keep acceptance criteria clear on the story, and split large pull requests."),
                                  payload={"rework_share": rework_a, "churn_share": rework_b}, risk="low",
                                  evidence=[Evidence(ref=f"code_change:{x.id}", text=f"PR {x.ref}: {x.changes_requested} change request(s)") for x in needed_changes[:10]]))
    if fail_rate is not None and fail_rate > BUILD_LIMIT:
        findings.append(Note(statement=f"The build failure rate is {insights.pct(fail_rate)} ({len(failed)} of {len(builds)}), above {round(BUILD_LIMIT * 100)}%.",
                             severity="warning"))
        proposals.append(Proposal(action="advice", title="Make a red build the team's first job",
                                  summary=("Builds fail often. Run the checks locally before pushing, fix or quarantine flaky tests, and agree that a "
                                           "failing main build is fixed before new work is merged."),
                                  payload={"failure_rate": fail_rate}, risk="low",
                                  evidence=[Evidence(ref=f"build:{b.id}", text=f"{b.pipeline} failed {cc._utc(b.started_at).date()}") for b in failed[:10]]))
    if trend_of["defect_intro"]["direction"] == "rising":
        findings.append(Note(statement=f"Defect introduction is rising: {trend_of['defect_intro']['first']} → {trend_of['defect_intro']['second']} bugs per 10 stories.",
                             severity="warning"))
        proposals.append(Proposal(action="advice", title="Strengthen checks before merge",
                                  summary=("More bugs come in per story done. Add tests with each story (unit and API), review against the acceptance "
                                           "criteria, and run the regression suite before merging."),
                                  payload={"first_half": trend_of["defect_intro"]["first"], "second_half": trend_of["defect_intro"]["second"]}, risk="low"))
    if escaped:
        findings.append(Note(statement=f"{len(escaped)} defect(s) created in the window were found in production.", severity="warning"))
    if trend_of["dev_cycle"]["direction"] == "rising":
        findings.append(Note(statement=f"Development cycle time is rising: {trend_of['dev_cycle']['first']} → {trend_of['dev_cycle']['second']} (median).", severity="info"))
    if len(debt_opened) > len(debt_closed):
        findings.append(Note(statement=f"More debt items were opened ({len(debt_opened)}) than closed ({len(debt_closed)}) in the window.", severity="info"))
        proposals.append(Proposal(action="advice", title="Keep a share of each sprint for technical debt",
                                  summary=f"{len(debt_opened)} debt item(s) opened and {len(debt_closed)} closed. Plan debt work into each sprint "
                                          "(the share set in tech_debt.capacity_share) so that it does not keep growing.",
                                  payload={"opened": len(debt_opened), "closed": len(debt_closed)}, risk="low"))

    # ---- sections
    num, pct, hrs = "num", "pct", "hours"
    week_cols = [Col(key="week", label="Week from", format="date"), Col(key="prs_opened", label="PRs opened", format=num),
                 Col(key="prs_merged", label="Merged", format=num), Col(key="pr_cycle_h", label="PR cycle", format=hrs),
                 Col(key="review_wait_h", label="Review wait", format=hrs), Col(key="rework", label="Rework", format=pct),
                 Col(key="dev_cycle_d", label="Dev cycle", format="days"), Col(key="builds", label="Builds", format=num),
                 Col(key="build_failure", label="Build failures", format=pct), Col(key="dev_h", label="Dev hours", format=num),
                 Col(key="qa_h", label="QA hours", format=num), Col(key="other_h", label="Other hours", format=num),
                 Col(key="stories_done", label="Stories done", format=num), Col(key="bugs", label="Bugs", format=num),
                 Col(key="debt_opened", label="Debt opened", format=num), Col(key="debt_closed", label="Debt closed", format=num)]
    group_cols = [Col(key="prs_opened", label="PRs opened", format=num), Col(key="prs_merged", label="Merged", format=num),
                  Col(key="pr_cycle_h", label="PR cycle (median)", format=hrs), Col(key="review_wait_h", label="Review wait (median)", format=hrs),
                  Col(key="rework", label="Rework", format=pct), Col(key="lines", label="Lines merged", format=num)]
    sections = [
        Section(key="trend", title="First half against second half of the window",
                description="Each figure over the first half of the window and over the second half; rising by more than 10% is a change.",
                columns=[Col(key="figure", label="Figure"), Col(key="first", label="First half"), Col(key="second", label="Second half"),
                         Col(key="change", label="Change", format=pct), Col(key="direction", label="Direction", format="status"),
                         Col(key="reading", label="Reading", format="status")],
                rows=[{k: v for k, v in r.items() if k != "key"} for r in halves_rows], empty="Nothing to compare.",
                ask=r"\b(trends?|rising|falling|better|worse|improv\w*|half)\b"),
        Section(key="weeks", title="Week by week", description="The process figures of each week of the window (oldest first).",
                columns=week_cols, rows=week_rows, empty="No weeks.", ask=r"\b(week\w*|weekly|over time)\b"),
        Section(key="cycle", title="Cycle times", description="Development cycle time per story (days), PR cycle time split into the wait for review and review to merge (hours).",
                columns=[Col(key="figure", label="Figure"), Col(key="median", label="Median", format=num), Col(key="p75", label="75th percentile", format=num),
                         Col(key="unit", label="Unit"), Col(key="count", label="Counted", format=num)],
                rows=[{"figure": "Development cycle time (first code → last merge)", "median": med_cycle, "p75": p75(cycle_days), "unit": "days", "count": len(cycle_days)},
                      {"figure": "PR cycle time (opened → merged)", "median": med_pr, "p75": p75(pr_cycle), "unit": "hours", "count": len(pr_cycle)},
                      {"figure": "Waiting for first review (opened → first review)", "median": med_wait, "p75": p75(wait), "unit": "hours", "count": len(wait)},
                      {"figure": "Review to merge (first review → merged)", "median": insights.median(to_merge), "p75": p75(to_merge), "unit": "hours", "count": len(to_merge)}],
                ask=r"\b(cycle time|lead time|how long|review delays?|wait\w*)\b"),
        Section(key="effort", title="Development and QA effort", description="Hours logged by role in the window (team totals; never per person).",
                columns=[Col(key="role", label="Role"), Col(key="hours", label="Hours", format=num), Col(key="share", label="Share", format=pct)],
                rows=[{"role": {"developer": "Development", "qa": "Testing and QA", "other": "Other or unknown role"}[c], "hours": round(h, 1),
                       "share": insights.ratio(h, total_h)} for c, h in hours.items()] if total_h else [],
                empty="No hours are logged in the window.", ask=r"\b(effort|hours|qa|testing|vs|versus)\b"),
        Section(key="repos", title="By repository", description="Pull requests opened in the window and builds, per repository.",
                columns=[Col(key="repo", label="Repository"), *group_cols, Col(key="builds", label="Builds", format=num),
                         Col(key="build_failure", label="Build failure rate", format=pct)],
                rows=repo_rows, empty="No pull requests or builds in the window.", ask=r"\b(repo\w*|repositor\w*)\b"),
        Section(key="services", title="By service", description="Pull requests opened in the window, per service they touch (a pull request touching two services counts in both).",
                columns=[Col(key="service", label="Service"), *group_cols], rows=service_rows, empty="No pull requests in the window.",
                ask=r"\b(services?|modules?|components?)\b"),
        Section(key="teams", title="By team", description=f"Teams of at least {MIN_TEAM} people; smaller teams and people without a team are counted together as \"other\".",
                columns=[Col(key="team", label="Team"), Col(key="size", label="Size", format=num), *group_cols,
                         Col(key="dev_h", label="Dev hours", format=num), Col(key="qa_h", label="QA hours", format=num)],
                rows=team_rows, empty=f"No team on the team list has {MIN_TEAM} or more people.", ask=r"\b(teams?|squads?)\b"),
        Section(key="pipelines", title="Build failures by pipeline", description="Finished builds of the window per pipeline and repository.",
                columns=[Col(key="pipeline", label="Pipeline"), Col(key="repo", label="Repository"), Col(key="finished", label="Finished", format=num),
                         Col(key="failed", label="Failed", format=num), Col(key="failure_rate", label="Failure rate", format=pct)],
                rows=pipe_rows, empty="No finished builds in the window.", ask=r"\b(builds?|pipelines?)\b"),
        Section(key="debt", title="Technical debt over time", description="Debt items opened and closed per week, with the last SonarQube figures recorded in the week.",
                columns=[Col(key="week", label="Week from", format="date"), Col(key="debt_opened", label="Opened", format=num), Col(key="debt_closed", label="Closed", format=num),
                         Col(key="code_smells", label="Code smells", format=num), Col(key="debt_min", label="SonarQube debt (min)", format=num),
                         Col(key="duplicated", label="Duplicated lines %", format=num)],
                rows=[{k: r[k] for k in ("week", "debt_opened", "debt_closed", "code_smells", "debt_min", "duplicated")} for r in week_rows
                      if r["debt_opened"] or r["debt_closed"] or r["code_smells"] is not None or r["debt_min"] is not None],
                empty="No debt items opened or closed and no SonarQube figures in the window.", ask=r"\b(debt|sonar\w*|smells?)\b"),
    ]

    # ---- notes about the data
    notes = [PRINCIPLE]
    if not prs_all:
        notes.append("No pull requests are recorded, so cycle times, review delays and rework are empty. Bring code in with Import → Connectors → GitHub code.")
    if merged and not with_paths:
        notes.append("The pull requests carry no changed files, so code churn rework (b) cannot be worked out.")
    notes.append("Stories reopened (rework c) are not counted: the status history of a work item is not kept.")
    if done_undated:
        notes.append(f"{done_undated} done stor(y/ies) have no done date and are left out of the cycle time and the defect introduction rate.")
    if no_merge:
        notes.append(f"{no_merge} stor(y/ies) done in the window have no merged pull request naming them and are left out of the development cycle time.")
    if not builds:
        notes.append("No finished builds in the window: the build failure rate is empty (CI/CD connectors or POST …/builds bring them).")
    if logs and not any(role_of.get((w.person or "").strip().lower()) in ("developer", "qa") for w in logs):
        notes.append("No hours were logged by people with a developer or QA role on the team list: give people a role under Team.")
    if p.repo:
        notes.append("The repository filter applies to pull requests and builds; hours, stories, bugs and debt are for the whole project.")
    if want_team:
        notes.append("The team filter applies to pull requests (by author), stories and bugs (by assignee) and hours; builds and SonarQube figures are for the whole project.")
    if other_dropped:
        notes.append(f"People without a team or in a team smaller than {MIN_TEAM} are fewer than {MIN_TEAM} together, so they are not shown as a group (\"other\").")

    records = len(window_prs) + len(builds) + len(logs) + len(stories_done) + len(bugs) + len(debt_opened) + len(debt_closed) + len(measures)
    summary = (f"Last {p.weeks} weeks{' in ' + p.repo if p.repo else ''}{', team ' + p.team if p.team else ''}: development cycle time "
               f"{insights.show(med_cycle, 'days')} (median), PR cycle {insights.show(med_pr, 'hours')}, first review after {insights.show(med_wait, 'hours')}; "
               f"rework {insights.pct(rework_a)}, build failure rate {insights.pct(fail_rate)}, "
               f"{insights.show(intro, 'num')} defect(s) per 10 stories. These describe the process, not any one person."
               if records else f"Nothing to go on in the last {p.weeks} weeks: no pull requests, builds, hours, stories or bugs. {PRINCIPLE}")
    return _process_only(Report(summary=summary, scope=scope, tiles=tiles, sections=sections, findings=findings, notes=notes, records=records,
                                options=options, proposals=proposals))


INSIGHT = insights.register(insights.Insight(
    key=KEY, title="Engineering productivity", module="productivity", tab="engineering", group="productivity", order=80,
    description=("Engineering Productivity Intelligence: development and PR cycle time, review delays, rework, development vs QA effort, build "
                 "failures, defect introduction and the technical debt trend. It measures the process, never an individual developer."),
    Params=Params, compute=compute,
    how=["Reads the pull requests, commits and branches (Code intelligence), builds (CI/CD), hours logged, stories, bugs, production incidents, "
         "debt items and SonarQube figures of the last weeks (12 by default).",
         "Development cycle time per story done: first code naming it → last pull request naming it merged. PR cycle time: opened → merged, split "
         "into the wait for the first review and review to merge. Medians and 75th percentiles.",
         "Review delays: reviews later than code.review_sla_hours. Rework: pull requests that needed changes, and lines touching files changed again "
         f"within {CHURN_DAYS} days.",
         "Development vs QA effort from the roles on the team list; build failure rate as CI/CD intelligence counts it; bugs per 10 stories done "
         "and defects found in production; debt items opened against closed.",
         "Compares the first half of the window with the second, breaks the figures down by week, repository, service and team (teams of at least "
         f"{MIN_TEAM}) — never by person — and advises on the process."],
    runs=["By hand on Engineering → Engineering productivity.", "From the assistant (\"what is our PR cycle time?\", \"how much rework do we have?\").",
          "As an agent in workflows (for example before a retrospective) and through MCP (delivery_engineering_productivity)."],
    proposes="Advice about the process (into Decisions with propose=true): a review rota, smaller pull requests, fixing red builds first, checks before merge, debt capacity. Never about a person.",
    phrases=(r"\bengineering (productivity|process|efficiency|metrics)\b", r"\b(team|process|delivery) productivity\b",
             r"\bproductivity (metrics|figures|trends?|report|intelligence)\b", r"\b(development|dev) cycle times?\b", r"\b(prs?|pull requests?) cycle times?\b",
             r"\bcycle times?\b", r"\brework( percentage| rate| share)?\b", r"\bcode churn\b(?! (by|per) )",
             r"\b(dev|development) (vs|versus) (qa|testing|test) effort\b", r"\bdefect (introduction|injection)( rate)?\b", r"\bdefects? per (10 |ten )?stor(y|ies)\b",
             r"\bescaped defects?\b", r"\bprocess (metrics|health|figures)\b", r"\btech(nical)?[ -]debt trends?\b", r"\b(code )?review delays?\b"),
    examples=("What is our engineering productivity?", "What is our PR cycle time?", "What is the development cycle time?", "How much rework do we have?",
              "Compare development vs QA effort.", "What is our defect introduction rate?", "Show the technical debt trend.", "Are code review delays rising?",
              "Show the process metrics by repository."),
    suggestions=("What is our PR cycle time?", "How much rework do we have?"), weight=1.8))


# ------------------------------------------------------------------ ranking people: a polite refusal

DEVS = r"(developers?|engineers?|programmers?|coders?|contributors?|committers?|devs|performers?)"
PEOPLE = r"(developers?|engineers?|programmers?|coders?|contributors?|committers?|devs|team members?|individuals?|people|persons?)"
MOST = r"(most|least|more|less|fewest|fastest|slowest|best|worst)\b(?! (recent|recently|latest|important|urgent|common|often))"
RANKING = (
    rf"\b(rank|ranking|ranked|league tables?|leaderboards?|scoreboard)\b.*\b{DEVS}\b",
    rf"\b{DEVS}\b.*\b(rank|ranking|ranked|league tables?|leaderboards?)\b",
    r"\bwho (commits?|committed|codes?|coded|writes?|wrote|push|pushes|pushed|ships?|shipped|merges?|merged|contributes?|contributed|delivers?|delivered)"
    rf"\b.*\b(the )?{MOST}",
    rf"\b(most|least|top|bottom|best|worst|slowest|fastest|weakest|strongest)( \w+)? {DEVS}\b",
    rf"\b(most|least|top|bottom|best|worst) (productive|performing|active|efficient)( \w+)? {PEOPLE}\b",
    rf"\bwhich {DEVS}\b.*\b(is|are|was|were) (the )?(best|worst|fastest|slowest|most productive|least productive|weakest|strongest)\b",
    r"\b(lines? of code|loc|commits?|commit counts?|prs?|pull requests?|story points)\b.*\b(per|by|for each|of each|for every) "
    r"(developer|engineer|programmer|contributor|author|committer|person|individual|team member|member)\b",
    r"\b(individual|personal|per[- ]developer|each developer'?s?) (developer )?(productivity|performance|output)\b",
    rf"\b(under-?perform\w*|low performers?)\b.*\b{PEOPLE}\b",
    rf"\b{PEOPLE}\b.*\b(under-?perform\w*|not pulling their weight)\b",
)
REFUSAL = ("I don't rank developers or break engineering figures down by person. Engineering productivity measures the process (how long "
           "work waits for review, how often it comes back, how often builds break, how many defects get in), not any one person: commit "
           "counts and lines of code say little about the value of someone's work, and ranking people on them invites gaming and hides "
           "the real bottlenecks.")


def _refuse(a):
    """The answer to "who commits the most", "rank the developers", "lines of code per developer": the principle, then the figures of the
    whole project (the team-level view) when Engineering productivity is on."""
    from app.assistant.capabilities import Result
    from app.delivery import modules
    link = {"title": "Engineering productivity", "link": f"#ws-{a.project_id}/delivery/engineering", "kind": "screen"}
    on = bool(a.project_id) and modules.state(a.db, a.settings, a.tenant_id or "", a.project_id, "productivity").on
    if not on:
        return Result(REFUSAL + " Switch on Engineering productivity to see the process figures of the whole team.", outcome="answered",
                      limitations=[PRINCIPLE], sources=[link])
    r = insights.run(INSIGHT, Ctx(a.db, a.settings, a.tenant_id or "", a.project_id, a.user or "assistant"), {})
    rows = [{"Figure": t.label, "Value": insights.show(t.value, t.format), "How it is worked out": t.formula} for t in r.tiles]
    return Result(REFUSAL + " Here are the figures of the whole team instead. " + r.summary, rows=rows, columns=["Figure", "Value", "How it is worked out"],
                  as_of=r.as_of, sources=[link], definition=PRINCIPLE, limitations=r.notes[:4], outcome="answered",
                  confidence={"insufficient": "low"}.get(insights.confidence(r), insights.confidence(r)))


def _register_refusal() -> None:
    from app.assistant.capabilities import CAPABILITIES, Capability, register as register_cap
    if "engineering.no_ranking" in CAPABILITIES:
        return
    register_cap(Capability("engineering.no_ranking", "Ranking developers (not done)", "delivery", None, None, "internal", "read", RANKING, _refuse,
                            weight=2.6, pages=("delivery/engineering",),
                            description="Questions that ask to rank or compare individual developers get the principle and the team's process figures.",
                            examples=("Who commits the most?", "Rank the developers by lines of code.", "Who is the least productive developer?")))


_register_refusal()
