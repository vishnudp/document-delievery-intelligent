"""Automated retrospective: what went well in a sprint, what slowed it down and what to try next, from the records, compared with the
sprint before.

Figures of a sprint (items: those planned in it, epics left out):
  done share        done ÷ items not cancelled; carried over = open items at the end
  unplanned         items marked unplanned, and items added after the sprint started (moved in, or created in it)
  scope removed     items moved out of the sprint while it ran (audit log)
  estimate          logged hours ÷ estimate hours − 1, over done items with both
  time in status    from the audit log of item changes ("di.item.changed", before/after status): hours each item spent blocked, in review
                    and in QA inside the sprint's dates
  review wait       pull requests naming the sprint's items or opened in it: opened → first review, opened → merged (median)
  builds failed     failed ÷ (failed + succeeded) builds started in the sprint
  defects           bugs created in the sprint; escaped = production incidents of the sprint's releases or naming its items, after it ended
  test pass rate    passed ÷ (passed + failed) test runs in the sprint
  decisions waiting decisions proposed in the sprint and open (or decided) more than 3 days after
Rules then sort the figures into what went well, what slowed the team down (ranked by days lost) and actions to try next sprint.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone

from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select

from app.delivery import insights
from app.delivery.agents.base import Evidence
from app.delivery.insights import Col, Ctx, Insight, Note, Report, Section, Tile
from app.delivery.intel.planning_common import pick, sprints
from app.delivery.models import DiBuild, DiCodeChange, DiDecision, DiIncident, DiPeriod, DiTestRun, DiWorkItem, DiWorklog
from app.models import AuditEvent

FLOW = {"blocked": "blocked", "in_review": "in review", "qa": "in QA"}
OPEN_DECISION = ("proposed", "recommended", "deferred")


class Params(BaseModel):
    period_id: str | None = None


def _dt(d: date, end: bool = False) -> datetime:
    return datetime.combine(d + timedelta(days=1) if end else d, time.min, tzinfo=timezone.utc)


def _aware(x: datetime) -> datetime:
    return x if x.tzinfo else x.replace(tzinfo=timezone.utc)


def figures(db, pid: str, sp: DiPeriod, now: datetime) -> dict:
    """Every figure of one sprint, with the records behind them."""
    if not sp.starts_on or not sp.ends_on:
        raise HTTPException(409, f"{sp.name} has no start or end date, so there is nothing to compare it with.")
    a, b = _dt(sp.starts_on), min(_dt(sp.ends_on, end=True), now)
    items = [i for i in db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == pid, DiWorkItem.period_id == sp.id,
                                                            DiWorkItem.archived.is_(False))) if i.kind != "epic"]
    ids = {i.id for i in items}
    keys = {i.key.upper() for i in items}
    live = [i for i in items if i.status != "cancelled"]
    done = [i for i in live if i.status == "done"]
    carried = [i for i in live if i.status != "done"]
    f: dict = {"items": len(live), "done": len(done), "done_share": insights.ratio(len(done), len(live)), "carried": len(carried),
               "carried_items": carried, "carried_hours": round(sum((i.remaining_hours if i.remaining_hours is not None else i.estimate_hours or 0) for i in carried), 1)}
    # effort against estimate, on done items
    logged = dict(db.execute(select(DiWorklog.item_id, func.sum(DiWorklog.hours)).where(DiWorklog.project_id == pid, DiWorklog.item_id.in_(ids))
                             .group_by(DiWorklog.item_id)).all()) if ids else {}
    pairs = [(i.estimate_hours, logged[i.id]) for i in done if i.estimate_hours and logged.get(i.id)]
    est, act = sum(x for x, _ in pairs), sum(y for _, y in pairs)
    f["estimate_deviation"] = round(act / est - 1, 3) if est else None
    f["overrun_hours"] = round(max(act - est, 0), 1)
    # the audit log: scope changes and time in status
    events = list(db.scalars(select(AuditEvent).where(AuditEvent.workspace_id == pid, AuditEvent.action.in_(("di.item.changed", "di.item.created")),
                                                      AuditEvent.at < b, AuditEvent.at >= a - timedelta(days=120)).order_by(AuditEvent.at)))
    added, removed = set(), set()
    flow: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    by_item: dict[str, list] = defaultdict(list)
    for e in events:
        d = e.detail or {}
        it, at = d.get("item"), _aware(e.at)
        if e.action == "di.item.created":
            if it in ids and at >= a:
                added.add(it)
            continue
        before, after = d.get("before") or {}, d.get("after") or {}
        if at >= a and "period_id" in after:
            if after.get("period_id") == sp.id and before.get("period_id") != sp.id:
                added.add(it)
            elif before.get("period_id") == sp.id and after.get("period_id") != sp.id:
                removed.add(it)
        if it in ids and "status" in after:
            by_item[it].append((at, before.get("status"), after.get("status")))
    current = {i.id: i.status for i in items}
    for it, evs in by_item.items():
        pre, inside = [x for x in evs if x[0] < a], [x for x in evs if x[0] >= a]
        state = pre[-1][2] if pre else inside[0][1] if inside else None       # the status when the sprint started
        t = a
        for at, _, new in inside:
            if state in FLOW:
                flow[state][it] += (at - t).total_seconds() / 3600
            state, t = new, at
        if state in FLOW and current.get(it) == state:
            flow[state][it] += (b - t).total_seconds() / 3600
    f["flow"] = {k: {i: round(h, 1) for i, h in v.items() if h > 0} for k, v in flow.items()}
    for k in FLOW:
        f[f"{k}_days"] = round(sum(flow.get(k, {}).values()) / 24, 1)
    unplanned = {i.id for i in items if i.unplanned} | (added & ids)
    f["unplanned"] = len(unplanned)
    f["unplanned_items"] = [i for i in items if i.id in unplanned]
    f["unplanned_hours"] = round(sum(i.estimate_hours or 0 for i in f["unplanned_items"]), 1)
    f["removed"] = len(removed)
    f["audit_events"] = len(events)
    # pull requests
    prs = [c for c in db.scalars(select(DiCodeChange).where(DiCodeChange.project_id == pid, DiCodeChange.kind == "pull_request"))
           if ({k.upper() for k in (c.item_keys or [])} & keys) or (c.opened_at and a <= _aware(c.opened_at) < b)]
    waits = [insights.hours_between(c.opened_at, c.first_review_at) for c in prs if c.first_review_at]
    merges = [insights.hours_between(c.opened_at, c.merged_at) for c in prs if c.merged_at]
    f["prs"] = len(prs)
    f["review_wait_h"] = insights.median(waits)
    f["review_wait_total_h"] = round(sum(w for w in waits if w), 1)
    f["merge_h"] = insights.median(merges)
    # builds, tests, defects, incidents, decisions
    builds = list(db.execute(select(DiBuild.status, func.count()).where(DiBuild.project_id == pid, DiBuild.started_at >= a, DiBuild.started_at < b)
                             .group_by(DiBuild.status)).all())
    bc = dict(builds)
    f["builds"] = sum(bc.values())
    f["builds_failed"] = bc.get("failed", 0)
    f["build_fail_share"] = insights.ratio(bc.get("failed", 0), bc.get("failed", 0) + bc.get("succeeded", 0))
    tr = dict(db.execute(select(DiTestRun.result, func.count()).where(DiTestRun.project_id == pid, DiTestRun.executed_on >= sp.starts_on,
                                                                      DiTestRun.executed_on <= sp.ends_on).group_by(DiTestRun.result)).all())
    f["test_runs"] = sum(tr.values())
    f["pass_rate"] = insights.ratio(tr.get("passed", 0), tr.get("passed", 0) + tr.get("failed", 0))
    bugs = list(db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == pid, DiWorkItem.kind == "bug", DiWorkItem.created_at >= a,
                                                    DiWorkItem.created_at < b)))
    f["defects"] = len(bugs)
    rels = {i.release_id for i in items if i.release_id}
    inc = [x for x in db.scalars(select(DiIncident).where(DiIncident.project_id == pid, DiIncident.environment == "production",
                                                           DiIncident.started_at >= _dt(sp.ends_on, end=True)))
           if (x.release_id and x.release_id in rels) or ({k.upper() for k in (x.item_keys or [])} & keys)]
    f["escaped"] = len(inc)
    f["escaped_items"] = inc
    decs = list(db.scalars(select(DiDecision).where(DiDecision.project_id == pid, DiDecision.proposed_at >= a, DiDecision.proposed_at < b)))
    slow = []
    for x in decs:
        end = _aware(x.decided_at) if x.decided_at else now
        waited = (end - _aware(x.proposed_at)).total_seconds() / 86400
        if waited > 3 and (x.decided_at or x.status in OPEN_DECISION):
            slow.append((x, round(waited, 1)))
    f["decisions_slow"] = slow
    f["records"] = len(items) + len(prs) + f["builds"] + f["test_runs"] + len(decs)
    return f


def _trend(now, before, better_high: bool) -> str:
    if now is None or before is None:
        return "–"
    if abs(now - before) < 1e-9:
        return "same"
    return "better" if (now > before) == better_high else "worse"


def compute(ctx: Ctx, p: Params) -> Report:
    db, pid = ctx.db, ctx.project_id
    sp = pick(db, pid, p.period_id, ctx.today, ("closed", "running"))
    if sp is None:
        raise HTTPException(409, "The project has no sprint yet. Add one under Plan.")
    now = insights.now()
    f = figures(db, pid, sp, now)
    earlier = [x for x in sprints(db, pid) if x.status == "closed" and x.id != sp.id and x.ends_on and x.starts_on and x.ends_on < sp.starts_on]
    prev = max(earlier, key=lambda x: x.ends_on) if earlier else None
    g = figures(db, pid, prev, now) if prev else {}
    rep = Report(scope={"sprint": sp.name, "compared with": prev.name if prev else "no earlier closed sprint"}, records=f["records"],
                 options={"period_id": insights.period_options(db, pid)})
    if not f["items"]:
        rep.summary = f"{sp.name} has no items, so there is nothing to look back on."
        rep.records = 0
        rep.notes.append("Plan work into the sprint (Plan) or import it from Jira or a spreadsheet; status changes made here are kept in the audit log.")
        return rep

    figs = [
        ("Done share", "done_share", "pct", True), ("Carried over", "carried", "num", False), ("Unplanned items", "unplanned", "num", False),
        ("Removed from scope", "removed", "num", False), ("Estimate deviation", "estimate_deviation", "pct", False),
        ("Time blocked", "blocked_days", "days", False), ("Time in review", "in_review_days", "days", False), ("Time in QA", "qa_days", "days", False),
        ("Median review wait", "review_wait_h", "hours", False), ("Median time to merge", "merge_h", "hours", False),
        ("Builds failed", "build_fail_share", "pct", False), ("Test pass rate", "pass_rate", "pct", True), ("Defects found", "defects", "num", False),
        ("Escaped defects", "escaped", "num", False),
    ]
    table = []
    for label, k, fmt, hi in figs:
        v, w = f.get(k), g.get(k) if g else None
        if k == "estimate_deviation":
            t = _trend(abs(v) if v is not None else None, abs(w) if w is not None else None, False)
        else:
            t = _trend(v, w, hi)
        table.append({"figure": label, "now": v, "before": w, "trend": t, "_fmt": fmt})

    well, slow, actions = [], [], []
    ds, n = f["done_share"] or 0, f["items"]
    if ds >= 0.8:
        well.append({"what": f"{insights.pct(ds)} of the sprint was done", "evidence": f"{f['done']} of {n} items"})
    if f["unplanned"] <= max(1, n * 0.1):
        well.append({"what": "Little unplanned work", "evidence": f"{f['unplanned']} unplanned items of {n}"})
    if f["estimate_deviation"] is not None and abs(f["estimate_deviation"]) <= 0.15:
        well.append({"what": "Estimates held", "evidence": f"logged hours {insights.pct(f['estimate_deviation'])} off the estimates of done items"})
    if f["review_wait_h"] is not None and f["review_wait_h"] <= 24:
        well.append({"what": "Reviews came quickly", "evidence": f"median wait {f['review_wait_h']:g} h over {f['prs']} pull requests"})
    if f["build_fail_share"] is not None and f["build_fail_share"] <= 0.1:
        well.append({"what": "Builds were stable", "evidence": f"{f['builds_failed']} of {f['builds']} builds failed"})
    if f["pass_rate"] is not None and f["pass_rate"] >= 0.9:
        well.append({"what": "Tests mostly passed", "evidence": f"pass rate {insights.pct(f['pass_rate'])} over {f['test_runs']} runs"})
    if prev and not f["escaped"]:
        well.append({"what": "No escaped defects", "evidence": "no production incident traced to the sprint's work"})
    for r in table:
        if r["trend"] == "better" and r["figure"] not in {w["what"] for w in well}:
            well.append({"what": f"{r['figure']} improved", "evidence": f"{insights.show(r['now'], r['_fmt'])}, was {insights.show(r['before'], r['_fmt'])} in {prev.name}"})

    def keys_of(d: dict[str, float]) -> str:
        ids = sorted(d, key=lambda i: -d[i])[:5]
        k = {i.id: i.key for i in db.scalars(select(DiWorkItem).where(DiWorkItem.id.in_(ids)))} if ids else {}
        return ", ".join(f"{k.get(i, '?')} {d[i] / 24:.1f} d" for i in ids)

    if f["blocked_days"]:
        slow.append({"what": "Work was blocked", "lost": f["blocked_days"], "evidence": keys_of(f["flow"].get("blocked", {}))})
        actions.append(f"Time blocked {f['blocked_days']:g} d: raise blockers at the daily stand-up the day they appear and name an owner for each.")
    if f["in_review_days"]:
        slow.append({"what": "Work waited in review", "lost": f["in_review_days"], "evidence": keys_of(f["flow"].get("in_review", {}))})
    if f["qa_days"]:
        slow.append({"what": "Work waited in QA", "lost": f["qa_days"], "evidence": keys_of(f["flow"].get("qa", {}))})
        if f["qa_days"] > max(2, n * 0.5):
            actions.append(f"Time in QA {f['qa_days']:g} d: test stories as they finish rather than at the end, and agree test data early.")
    if f["review_wait_h"] is not None and f["review_wait_h"] > 24:
        slow.append({"what": "Pull requests waited for a first review", "lost": round(f["review_wait_total_h"] / 24, 1),
                     "evidence": f"median {f['review_wait_h']:g} h over {f['prs']} pull requests"})
        actions.append(f"Review time median {f['review_wait_h'] / 24:.1f} d: agree a first review within one working day.")
    if f["carried"]:
        slow.append({"what": "Work was carried over", "lost": round(f["carried_hours"] / 8, 1),
                     "evidence": ", ".join(i.key for i in f["carried_items"][:8]) + f" ({f['carried_hours']:g} h left)"})
        if ds < 0.8:
            actions.append(f"Done share {insights.pct(ds)}: commit to less next sprint, about the hours actually done this time.")
    if f["unplanned"] > max(1, n * 0.1):
        slow.append({"what": "Unplanned work came in", "lost": round(f["unplanned_hours"] / 8, 1),
                     "evidence": ", ".join(i.key for i in f["unplanned_items"][:8])})
        actions.append(f"{f['unplanned']} unplanned items: keep a buffer of about {insights.pct(f['unplanned'] / n)} of capacity, or route new work to the next sprint.")
    if f["estimate_deviation"] is not None and f["estimate_deviation"] > 0.15:
        slow.append({"what": "Work took longer than estimated", "lost": round(f["overrun_hours"] / 8, 1),
                     "evidence": f"{insights.pct(f['estimate_deviation'])} over the estimates of done items"})
        actions.append(f"Estimates were {insights.pct(f['estimate_deviation'])} low: split items above two days and re-estimate them at refinement.")
    if f["build_fail_share"] is not None and f["build_fail_share"] > 0.1:
        slow.append({"what": "Builds failed", "lost": None, "evidence": f"{f['builds_failed']} of {f['builds']} builds failed"})
        actions.append(f"{insights.pct(f['build_fail_share'])} of builds failed: run the tests before pushing and fix a red build first.")
    if f["pass_rate"] is not None and f["pass_rate"] < 0.9:
        slow.append({"what": "Tests failed", "lost": None, "evidence": f"pass rate {insights.pct(f['pass_rate'])} over {f['test_runs']} runs"})
        actions.append(f"Test pass rate {insights.pct(f['pass_rate'])}: review the acceptance criteria with QA before development starts.")
    if f["escaped"]:
        slow.append({"what": "Defects escaped to production", "lost": None, "evidence": ", ".join(x.key for x in f["escaped_items"][:8])})
        actions.append(f"{f['escaped']} escaped defects: add a regression test for each and check them in the release readiness review.")
    if f["decisions_slow"]:
        lost = round(sum(w - 3 for _, w in f["decisions_slow"]), 1)
        slow.append({"what": "Decisions waited", "lost": lost, "evidence": ", ".join(f"#{x.number} {w:g} d" for x, w in f["decisions_slow"][:6])})
        actions.append(f"{len(f['decisions_slow'])} decisions waited more than 3 days: review open decisions twice a week.")
    if f["removed"]:
        slow.append({"what": "Scope changed during the sprint", "lost": None, "evidence": f"{f['removed']} items moved out, {f['unplanned']} unplanned in"})
    slow.sort(key=lambda s: -(s["lost"] or 0))

    rep.summary = (f"{sp.name}: {f['done']} of {n} items done ({insights.pct(ds)}), {f['carried']} carried over, {f['unplanned']} unplanned. "
                   + (f"The biggest loss: {slow[0]['what'].lower()}" + (f" ({slow[0]['lost']:g} d)." if slow[0]["lost"] else ".") if slow else "Nothing slowed the team much."))
    tr = {r["figure"]: r["trend"] for r in table}
    rep.tiles = [
        Tile(key="done_share", label="Done", value=f["done_share"], format="pct", tone="good" if ds >= 0.8 else "warn" if ds >= 0.6 else "bad",
             hint=f"was {insights.pct(g.get('done_share'))}" if g else "", formula="done items ÷ items not cancelled", inputs={"done": f["done"], "items": n}),
        Tile(key="carried_over", label="Carried over", value=f["carried"], tone="good" if not f["carried"] else "warn",
             hint=f"{f['carried_hours']:g} h left", formula="items of the sprint not done at its end"),
        Tile(key="unplanned", label="Unplanned", value=f["unplanned"], hint=tr.get("Unplanned items", ""),
             formula="items marked unplanned, moved into the sprint or created after it started"),
        Tile(key="review_wait", label="Median review wait", value=f["review_wait_h"], format="hours",
             tone="" if f["review_wait_h"] is None else "good" if f["review_wait_h"] <= 24 else "warn", hint=f"{f['prs']} pull requests",
             formula="median of opened → first review over the sprint's pull requests"),
        Tile(key="time_blocked", label="Time blocked", value=f["blocked_days"], format="days", tone="good" if not f["blocked_days"] else "warn",
             formula="days items spent in the status blocked during the sprint (audit log)"),
        Tile(key="escaped_defects", label="Escaped defects", value=f["escaped"], tone="good" if not f["escaped"] else "bad",
             formula="production incidents after the sprint linked to its release or its items"),
    ]
    rep.sections = [
        Section(key="went_well", title="What went well", columns=[Col(key="what", label="What"), Col(key="evidence", label="Evidence")], rows=well,
                empty="Nothing stood out as good in the records.", ask=r"went well|good|positive|strengths?"),
        Section(key="slowed", title="What slowed us down", description="Ranked by days lost.",
                columns=[Col(key="what", label="Bottleneck"), Col(key="lost", label="Days lost", format="days"), Col(key="evidence", label="Evidence")],
                rows=slow, empty="No bottleneck found in the records.", ask=r"slow\w*|bottlenecks?|went wrong|problems?|blocked|lost"),
        Section(key="try_next", title="Try next sprint", columns=[Col(key="action", label="Action")], rows=[{"action": x} for x in actions],
                empty="No action needed from the records.", ask=r"try|next sprint|actions?|improve\w*|should we"),
        Section(key="figures", title="Figures and trend", description=f"Compared with {prev.name}." if prev else "There is no earlier closed sprint to compare with.",
                columns=[Col(key="figure", label="Figure"), Col(key="now_text", label=sp.name), Col(key="before_text", label=prev.name if prev else "Before"),
                         Col(key="trend", label="Trend", format="status")],
                rows=[{"figure": r["figure"], "now_text": insights.show(r["now"], r["_fmt"]), "before_text": insights.show(r["before"], r["_fmt"]), "trend": r["trend"]}
                      for r in table], ask=r"trend|compare\w*|previous|last sprint|figures"),
        Section(key="carried", title="Carried over", columns=[Col(key="key", label="Item"), Col(key="title", label="Title"), Col(key="status", label="Status", format="status"),
                                                             Col(key="assignee", label="Assignee"), Col(key="left", label="Left", format="hours")],
                rows=[{"key": i.key, "title": i.title, "status": i.status.replace("_", " "), "assignee": i.assignee or "–",
                       "left": i.remaining_hours if i.remaining_hours is not None else i.estimate_hours} for i in f["carried_items"]],
                empty="Everything was done.", ask=r"carried|spill\w*|not done|unfinished"),
    ]
    for s in slow[:5]:
        rep.findings.append(Note(statement=f"{s['what']}" + (f": {s['lost']:g} days lost" if s["lost"] else "") + f" ({s['evidence']}).", severity="warning"))
    if not f["audit_events"]:
        rep.notes.append("No status changes were recorded in the audit log for the sprint, so time blocked, in review and in QA are not known.")
    if not f["prs"]:
        rep.notes.append("No pull requests are recorded: bring them in with a code connector to see review waits.")
    if not f["builds"]:
        rep.notes.append("No builds are recorded: bring them in with a CI/CD connector to see failed builds.")
    if not f["test_runs"]:
        rep.notes.append("No test runs fall in the sprint's dates.")
    if actions:
        rep.proposals.append(insights.Proposal(
            action="advice", title=f"Actions for the sprint after {sp.name}", risk="low", summary=" ".join(actions[:6]),
            payload={"period_id": sp.id, "actions": actions}, evidence=[Evidence(ref=f"period:{sp.id}", text=s["what"]) for s in slow[:6]]))
    return rep


INSIGHT = insights.register(Insight(
    key="retrospective", title="Automated retrospective", module="retrospective", tab="agile", order=10,
    description="Process bottlenecks of a sprint and what to improve, from the records",
    Params=Params, compute=compute,
    how=["Takes the sprint asked for (by default the last closed one, else the running one) and the closed sprint before it.",
         "Counts committed, done, carried over and unplanned work, and logged hours against estimates.",
         "Reads the audit log of status changes to measure time blocked, in review and in QA, and the pull requests, builds, test runs, "
         "incidents and decisions of the sprint.",
         "Compares each figure with the sprint before.",
         "Sorts them by rules into what went well, what slowed the team down (ranked by days lost) and concrete actions for next sprint."],
    runs=["By hand on Agile process → Automated retrospective", "From the assistant (\"what slowed us down last sprint?\")",
          "As an agent in workflows, for example when a sprint closes", "Through MCP as delivery_retrospective"],
    proposes="Advice: the actions to try next sprint (a person decides; nothing is changed).",
    phrases=(r"\bretro(spective)?s?\b", r"\bwhat went (well|wrong)\b", r"\bwhat slowed (us|the team) down\b", r"\bprocess bottlenecks?\b",
             r"\b(improvement|improve) (opportunities|ideas)\b", r"\b(try|change|improve) next sprint\b",
             r"\bwhat (should|can) we (improve|do better)\b"),
    examples=("What went well in the last sprint?", "What slowed us down last sprint?", "Run the retrospective for the last sprint.",
              "What should we improve next sprint?", "Which process bottlenecks did the sprint have?"),
    suggestions=("What slowed us down last sprint?",), weight=1.6))
