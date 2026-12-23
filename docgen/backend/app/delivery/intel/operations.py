"""Insights of operations (phase 7): environment management, release intelligence, production monitoring and root cause intelligence.

Each is one Insight (app/delivery/insights.py): an agent, an HTTP endpoint, a Markdown report, an assistant capability and an MCP tool at
once. Everything is counted from the records of the Project Data Hub; no model is used and nothing is written to another system. What an
insight advises goes into proposals (action "advice"), which a person decides in the Decision register.

Records they read: di_environments, di_deployments, di_incidents, di_service_measures, di_code_changes, di_work_items, di_dependencies,
di_security_findings, di_test_cases / di_test_runs and the release gates of app/delivery/qa.py. The routes that write the operations
records and the connectors Sentry and ServiceNow incidents are in operations_api.py.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.delivery import config, qa
from app.delivery import insights as I
from app.delivery.agents.base import Evidence, Proposal
from app.delivery.intel import operations_api  # noqa: F401  (routes and connectors)
from app.delivery.intel import operations_common as oc
from app.delivery.models import (DiCodeChange, DiDependency, DiDeployment, DiEnvironment, DiIncident, DiPeriod, DiPerson, DiSecurityFinding,
                                 DiServiceMeasure, DiTestCase, DiTestRun, DiWorkItem)

C = I.Col


def _deployments(db: Session, project_id: str) -> list[DiDeployment]:
    return list(db.scalars(select(DiDeployment).where(DiDeployment.project_id == project_id).order_by(DiDeployment.deployed_at, DiDeployment.id)))


def _status_word(s: str) -> str:
    return {"rolled_back": "rolled back"}.get(s, s)


def _days(a: datetime | None, b: datetime) -> float | None:
    return None if a is None else round((oc.aware(b) - oc.aware(a)).total_seconds() / 86400, 1)


class _Versions:
    """Which of two versions is newer: by their numbers (2.10 after 2.9), else by when each first succeeded anywhere."""

    def __init__(self, deps: list[DiDeployment]):
        self.first: dict[str, datetime] = {}
        for d in deps:
            if d.status == "succeeded" and d.version:
                self.first.setdefault(d.version, oc.aware(d.deployed_at))

    def newer(self, a: str, b: str) -> bool:
        if a == b:
            return False
        ka, kb = oc.version_key(a), oc.version_key(b)
        if ka is not None and kb is not None and ka != kb:
            return ka > kb
        ta, tb = self.first.get(a), self.first.get(b)
        return bool(ta and tb and ta > tb)


# ============================================================================ 1. environment management

class EnvParams(BaseModel):
    pass


def environment_management(ctx: I.Ctx, p: EnvParams) -> I.Report:
    db, pid = ctx.db, ctx.project_id
    envs = oc.environments(db, ctx.tenant_id, pid)
    deps = _deployments(db, pid)
    now = I.now()
    stale_days = config.value(db, ctx.tenant_id, pid, "environments.stale_days")
    drift_days = config.value(db, ctx.tenant_id, pid, "environments.drift_days")
    incidents = list(db.execute(select(DiIncident.id, DiIncident.key, DiIncident.environment, DiIncident.severity)
                                .where(DiIncident.project_id == pid, DiIncident.status.in_(oc.OPEN_INCIDENT))))
    rels = dict(db.execute(select(DiPeriod.id, DiPeriod.name).where(DiPeriod.project_id == pid, DiPeriod.kind == "release")).all())
    by_env: dict[str, list[DiDeployment]] = defaultdict(list)
    for d in deps:
        by_env[d.environment].append(d)
    first_ok: dict[tuple[str, str], datetime] = {}
    for d in deps:
        if d.status == "succeeded" and d.version:
            first_ok.setdefault((d.environment, d.version), oc.aware(d.deployed_at))
    V = _Versions(deps)
    cur = {e.name: next((d for d in reversed(by_env[e.name]) if d.status == "succeeded"), None) for e in envs}
    open_by_env = Counter(r.environment for r in incidents)
    bad_by_env = Counter(r.environment for r in incidents if r.severity in ("sev1", "sev2"))

    rows, findings, proposals, waiting = [], [], [], []
    n_down = n_deg = n_drift = n_res = n_stale = 0
    for i, e in enumerate(envs):
        mine, c = by_env[e.name], cur[e.name]
        last = mine[-1] if mine else None
        row_status = e.row.status if e.row else "not added"
        # drift against the environment before it
        drift, drift_age, behind = "", None, 0
        if i > 0:
            prev = envs[i - 1]
            pc = cur[prev.name]
            if pc and c:
                if pc.version == c.version:
                    drift = "in step"
                elif V.newer(pc.version, c.version):
                    newer = {d.version for d in by_env[prev.name] if d.status == "succeeded" and d.version and V.newer(d.version, c.version)
                             and not V.newer(d.version, pc.version)}
                    behind = max(1, len(newer))
                    since = min((first_ok[(prev.name, v)] for v in newer if (prev.name, v) in first_ok), default=None)
                    drift_age = _days(since, now)
                    drift = f"behind by {behind} version{'s' if behind > 1 else ''} of {prev.name}"
                elif V.newer(c.version, pc.version):
                    drift = f"ahead of {prev.name}"
                else:
                    drift = f"differs from {prev.name}"
            elif pc and not c:
                drift = f"nothing deployed yet ({prev.name} has {pc.version or 'a version'})"
        # a version of this environment that the next one does not have yet
        pending = ""
        if i + 1 < len(envs) and c and c.version:
            nxt = envs[i + 1]
            nc = cur[nxt.name]
            if (nxt.name, c.version) not in first_ok and (nc is None or V.newer(c.version, nc.version)):
                age = _days(first_ok.get((e.name, c.version)), now)
                pending = f"{c.version} → {nxt.name}"
                waiting.append({"version": c.version, "from": e.name, "to": nxt.name, "since": oc.iso(first_ok.get((e.name, c.version))), "days": age})
        # reservation
        res = ""
        if e.row and e.row.reserved_by:
            until = oc.aware(e.row.reserved_until)
            if until is None or until > now:
                n_res += 1
                res = f"{e.row.reserved_by}" + (f" until {until:%d %b %H:%M}" if until else "") + (f" for {e.row.reserved_for}" if e.row.reserved_for else "")
            else:
                res = f"expired ({e.row.reserved_by}, {until:%d %b})"
                findings.append(I.Note(statement=f"{e.name}: the reservation of {e.row.reserved_by} expired on {until:%Y-%m-%d}; release it so others see it is free.",
                                       ref=f"environment:{e.row.id}", ref_text=e.name))
        # stale
        idle = _days(last.deployed_at, now) if last else None
        stale = (idle is not None and idle >= stale_days) or (last is None and bool(deps))
        n_stale += stale
        if row_status == "down":
            n_down += 1
        if row_status == "degraded":
            n_deg += 1
        if behind:
            n_drift += 1
        rows.append({"environment": e.name, "kind": e.kind, "status": row_status, "checked_at": oc.iso(e.row.checked_at) if e.row else None,
                     "version": c.version if c else None, "deployed_at": oc.iso(c.deployed_at) if c else None, "deployed_by": c.created_by if c else None,
                     "release": rels.get(c.release_id) if c and c.release_id else None,
                     "last_deployment": _status_word(last.status) if last else "none", "drift": drift or "–", "pending": pending or None,
                     "reservation": res or None, "stale": ("stale" if stale else "ok") if (last or deps) else None,
                     "idle_days": idle, "incidents": open_by_env.get(e.name, 0), "url": e.row.url if e.row else None, "owner": e.row.owner if e.row else None,
                     "id": e.row.id if e.row else None})
        ref = f"environment:{e.row.id}" if e.row else ""
        if row_status == "down":
            findings.append(I.Note(statement=f"{e.name} is down" + (f" (checked {e.row.checked_at:%Y-%m-%d %H:%M})" if e.row and e.row.checked_at else "") + ".",
                                   severity="problem", ref=ref, ref_text=e.name))
            proposals.append(Proposal(action="advice", title=f"Restore {e.name}", risk="low",
                                      summary=f"{e.name} is marked down. Find who owns it ({(e.row.owner if e.row else '') or 'no owner named'}), restore it, "
                                              "and check it again so the status is current.",
                                      payload={"environment": e.name, "status": row_status}, evidence=[Evidence(ref=ref, text=e.name)]))
        elif row_status == "degraded":
            findings.append(I.Note(statement=f"{e.name} is degraded.", severity="warning", ref=ref, ref_text=e.name))
        if last and last.status == "failed":
            findings.append(I.Note(statement=f"The last deployment to {e.name} ({last.version or 'no version'}, {last.deployed_at:%Y-%m-%d %H:%M}) failed; "
                                             f"it still runs {c.version if c else 'nothing recorded'}.", severity="warning",
                                   ref=f"deployment:{last.id}", ref_text=f"{e.name} {last.version}"))
        if behind:
            findings.append(I.Note(statement=f"{e.name} runs {c.version}, {drift}" + (f" for {drift_age:g} days" if drift_age is not None else "") + ".",
                                   severity="warning", ref=f"deployment:{c.id}", ref_text=f"{e.name} {c.version}"))
            if drift_age is not None and drift_age >= drift_days:
                pc = cur[envs[i - 1].name]
                proposals.append(Proposal(action="advice", title=f"Promote {pc.version} to {e.name}", risk="low",
                                          summary=f"{e.name} has been behind {envs[i - 1].name} for {drift_age:g} days (more than {drift_days}). Promote "
                                                  f"{pc.version} or record why it waits.",
                                          payload={"environment": e.name, "version": pc.version, "days": drift_age},
                                          evidence=[Evidence(ref=f"deployment:{pc.id}", text=f"{envs[i - 1].name} {pc.version}"),
                                                    Evidence(ref=f"deployment:{c.id}", text=f"{e.name} {c.version}")]))
        if c is not None and i > 0 and drift.startswith("ahead"):
            findings.append(I.Note(statement=f"{e.name} runs {c.version}, newer than {envs[i - 1].name}: it skipped a stage of promotion.", severity="warning",
                                   ref=f"deployment:{c.id}", ref_text=f"{e.name} {c.version}"))
        if stale and last:
            findings.append(I.Note(statement=f"{e.name} has had no deployment for {idle:g} days (stale after {stale_days}).", ref=ref, ref_text=e.name))
        if bad_by_env.get(e.name):
            findings.append(I.Note(statement=f"{e.name} has {bad_by_env[e.name]} open sev1 or sev2 incident(s).", severity="problem", ref=ref, ref_text=e.name))

    added = sum(1 for e in envs if e.row)
    recent = [{"at": oc.iso(d.deployed_at), "environment": d.environment, "version": d.version, "status": _status_word(d.status), "by": d.created_by,
               "release": rels.get(d.release_id) if d.release_id else None, "build": d.build_ref or None} for d in reversed(deps[-20:])]
    notes = []
    if not added:
        notes.append("No environments are added yet, so these are the names of the setting qa.environments with a guessed kind and order. "
                     "Use 'Add the environments from settings' to record addresses, owners, health and reservations.")
    if not deps:
        notes.append("No deployments are recorded: record them on DevOps and release, or pull a CI/CD connector (GitHub Actions, Jenkins, GitLab).")
    unknown = sorted({d.environment for d in deps} - {e.name for e in envs})
    if unknown:
        notes.append(f"Deployments name environments that are not in the list: {', '.join(unknown)}.")
    records = added + len(deps)
    summary = (f"{len(envs)} environment(s): {n_down} down, {n_deg} degraded, {n_drift} behind the stage before, {n_res} reserved, {n_stale} stale."
               if records else "No environments or deployments are recorded yet.")
    return I.Report(
        summary=summary, records=records, scope={"environments": len(envs)},
        tiles=[I.Tile(key="environments", label="Environments", value=len(envs), hint=f"{added} added, {len(envs) - added} only named in the settings",
                      formula="environments added for the project, else the names of the setting qa.environments"),
               I.Tile(key="down_degraded", label="Down or degraded", value=n_down + n_deg, tone="bad" if n_down else "warn" if n_deg else "good",
                      hint=f"{n_down} down, {n_deg} degraded", formula="environments whose status (set by hand or by the last health check) is down or degraded",
                      inputs={"down": n_down, "degraded": n_deg}),
               I.Tile(key="drift", label="Behind the stage before", value=n_drift, tone="warn" if n_drift else "good",
                      formula="environments whose current version (latest successful deployment) is older than that of the environment before it in promotion order"),
               I.Tile(key="reserved", label="Reserved", value=n_res, formula="environments held by someone whose reservation has not expired"),
               I.Tile(key="stale", label="Stale", value=n_stale, tone="warn" if n_stale else "",
                      formula=f"environments with no deployment for {stale_days} days or more (setting environments.stale_days), or none at all",
                      inputs={"stale_days": stale_days})],
        sections=[I.Section(key="environments", title="Environments", description="In order of promotion. Version: the latest successful deployment.",
                            columns=[C(key="environment", label="Environment"), C(key="kind", label="Kind"), C(key="status", label="Status", format="status"),
                                     C(key="checked_at", label="Checked", format="datetime"), C(key="version", label="Version"),
                                     C(key="deployed_at", label="Deployed", format="datetime"), C(key="deployed_by", label="By"),
                                     C(key="last_deployment", label="Last deployment", format="status"), C(key="drift", label="Drift"),
                                     C(key="pending", label="Waiting to promote"), C(key="reservation", label="Reserved by"),
                                     C(key="stale", label="Stale", format="status"), C(key="incidents", label="Open incidents", format="num")],
                            rows=rows, empty="No environments.", ask=r"environment|drift|version|reserv|stale|status|health"),
                  I.Section(key="promotions", title="Promotions waiting", description="A version that succeeded in an environment but not yet in the next one.",
                            columns=[C(key="version", label="Version"), C(key="from", label="In"), C(key="to", label="Waiting for"),
                                     C(key="since", label="Since", format="datetime"), C(key="days", label="Days", format="days")],
                            rows=waiting, empty="Nothing is waiting to be promoted.", ask=r"promot|waiting|pending"),
                  I.Section(key="deployments", title="Recent deployments", columns=[C(key="at", label="When", format="datetime"), C(key="environment", label="Environment"),
                            C(key="version", label="Version"), C(key="status", label="Status", format="status"), C(key="by", label="By"),
                            C(key="release", label="Release"), C(key="build", label="Build")], rows=recent, empty="No deployments recorded.",
                            ask=r"deploy|history|recent")],
        findings=findings, notes=notes, proposals=proposals)


# ============================================================================ 2. release intelligence

class ReleaseParams(BaseModel):
    release_id: str = ""


GROUP = {"todo": "to do", "in_progress": "in progress", "in_review": "in progress", "qa": "in progress", "uat": "in progress", "blocked": "blocked",
         "done": "done", "cancelled": "cancelled"}
CRITICAL = ("critical", "blocker", "highest")


def pick_release(db: Session, project_id: str, release_id: str, today: date) -> DiPeriod:
    if release_id:
        r = db.get(DiPeriod, release_id)
        if r is None or r.project_id != project_id or r.kind != "release":
            raise HTTPException(404, "Release not found.")
        return r
    rels = list(db.scalars(select(DiPeriod).where(DiPeriod.project_id == project_id, DiPeriod.kind == "release")))
    if not rels:
        raise HTTPException(409, "There is no release yet. Add one on Plan.")
    far = date.max
    active = sorted((r for r in rels if r.status == "active"), key=lambda r: (r.ends_on or far, r.name))
    planned = sorted((r for r in rels if r.status == "planned"), key=lambda r: (r.starts_on or r.ends_on or far, r.name))
    closed = sorted((r for r in rels if r.status == "closed"), key=lambda r: (r.ends_on or date.min, r.name))
    return (active or planned or closed[::-1])[0]


def _workdays(a: date, b: date) -> int:
    return sum(1 for i in range((b - a).days + 1) if (a + timedelta(days=i)).weekday() < 5) if b >= a else 0


def release_intelligence(ctx: I.Ctx, p: ReleaseParams) -> I.Report:
    db, pid = ctx.db, ctx.project_id
    rel = pick_release(db, pid, p.release_id, ctx.today)
    items = list(db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == pid, DiWorkItem.release_id == rel.id, DiWorkItem.archived.is_(False))))
    ids = {i.id for i in items}
    keys = {i.key: i for i in items}
    live = [i for i in items if i.status != "cancelled"]
    done = [i for i in live if i.status == "done"]
    open_ = [i for i in live if i.status != "done"]

    # plan
    by_kind: dict[str, Counter] = defaultdict(Counter)
    for i in items:
        by_kind[i.kind][GROUP.get(i.status, "in progress")] += 1
    plan = [{"kind": k, "items": sum(c.values()), "todo": c["to do"], "progress": c["in progress"], "blocked": c["blocked"], "done": c["done"],
             "cancelled": c["cancelled"], "share": I.ratio(c["done"], sum(c.values()) - c["cancelled"])} for k, c in sorted(by_kind.items())]
    remaining = round(sum((i.remaining_hours if i.remaining_hours is not None else i.estimate_hours or 0) for i in open_), 1)
    unestimated = [i.key for i in open_ if i.remaining_hours is None and i.estimate_hours is None]
    days_left = (rel.ends_on - ctx.today).days if rel.ends_on else None
    wd_left = _workdays(max(ctx.today, rel.starts_on or ctx.today), rel.ends_on) if rel.ends_on else None
    per_day = round(remaining / wd_left, 1) if wd_left else None

    # change impact
    prs = [x for x in db.scalars(select(DiCodeChange).where(DiCodeChange.project_id == pid, DiCodeChange.kind == "pull_request", DiCodeChange.status != "closed"))
           if keys.keys() & set(x.item_keys or [])]
    services = sorted({i.module for i in items if i.module} | {s for x in prs for s in (x.services or []) if s})
    lines = sum((x.additions or 0) + (x.deletions or 0) for x in prs)
    deps = list(db.scalars(select(DiDependency).where(DiDependency.project_id == pid, DiDependency.kind.in_(("blocks", "depends_on")),
                                                     or_(DiDependency.from_item_id.in_(ids), DiDependency.to_item_id.in_(ids))))) if ids else []
    other_ids = {d.from_item_id for d in deps} | {d.to_item_id for d in deps}
    st = {r.id: r for r in db.execute(select(DiWorkItem.id, DiWorkItem.key, DiWorkItem.status, DiWorkItem.title).where(DiWorkItem.id.in_(other_ids)))} if other_ids else {}
    open_deps = []
    for d in deps:
        blocker, waiting = (d.from_item_id, d.to_item_id) if d.kind == "blocks" else (d.to_item_id, d.from_item_id)
        b, w = st.get(blocker), st.get(waiting)
        if b and w and waiting in ids and b.status not in ("done", "cancelled") and w.status not in ("done", "cancelled"):
            open_deps.append({"item": w.key, "waits_for": b.key, "title": b.title, "status": GROUP.get(b.status, b.status),
                              "outside": "yes" if blocker not in ids else "no", "id": b.id})
    sec = list(db.scalars(select(DiSecurityFinding).where(DiSecurityFinding.project_id == pid, DiSecurityFinding.status == "open",
                                                         or_(DiSecurityFinding.release_id == rel.id, DiSecurityFinding.severity.in_(("critical", "high"))))))
    sec_bad = [s for s in sec if s.severity in ("critical", "high")]
    cases = list(db.scalars(select(DiTestCase).where(DiTestCase.project_id == pid, DiTestCase.item_id.in_(ids), DiTestCase.archived.is_(False)))) if ids else []
    last: dict[str, DiTestRun] = {}
    if cases:
        for r in db.scalars(select(DiTestRun).where(DiTestRun.case_id.in_([c.id for c in cases])).order_by(DiTestRun.executed_on, DiTestRun.created_at)):
            last[r.case_id] = r
    failing = [c for c in cases if c.id in last and last[c.id].result in ("failed", "blocked")]
    crit = [i for i in open_ if i.priority.lower() in CRITICAL or (i.kind == "bug" and i.priority.lower() == "high")]

    # risk score
    factors = [
        ("Size: items", len(live), 2 if len(live) > 20 else 1 if len(live) > 10 else 0, "over 10 items: 1, over 20: 2"),
        ("Size: lines changed", lines, 2 if lines > 5000 else 1 if lines > 1000 else 0, "over 1,000 lines: 1, over 5,000: 2"),
        ("Services or modules touched", len(services), 2 if len(services) >= 5 else 1 if len(services) >= 3 else 0, "3 or more: 1, 5 or more: 2"),
        ("Open critical items and high bugs", len(crit), min(4, 2 * len(crit)), "2 each, at most 4"),
        ("Open critical or high security findings", len(sec_bad), min(4, 2 * len(sec_bad)), "2 each, at most 4"),
        ("Failing or blocked tests", len(failing), min(3, len(failing)), "1 each, at most 3"),
        ("Open dependencies", len(open_deps), min(2, len(open_deps)), "1 each, at most 2"),
    ]
    score = sum(f[2] for f in factors)
    risk = "high" if score >= 6 else "medium" if score >= 3 else "low"

    # readiness: the gates of the release readiness agent
    g = qa.gates(db, ctx.tenant_id, pid, rel)
    gates = [{"gate": x["title"], "value": x["value"] if not isinstance(x["value"], float) else round(x["value"], 3), "need": x["need"],
              "status": "passed" if x["passed"] else "failed", "how": x["how"]} for x in g["gates"]]
    n_pass = sum(1 for x in g["gates"] if x["passed"])

    # deployments: rollback targets and history
    alld = _deployments(db, pid)
    mine = [d for d in alld if d.release_id == rel.id]
    by_env: dict[str, list[DiDeployment]] = defaultdict(list)
    for d in alld:
        by_env[d.environment].append(d)
    rollback = []
    for env in dict.fromkeys(d.environment for d in mine):
        latest = [d for d in mine if d.environment == env][-1]
        target = next((d for d in reversed(by_env[env]) if oc.aware(d.deployed_at) < oc.aware(latest.deployed_at) and d.status == "succeeded"
                       and d.version != latest.version), None)
        before = any(d.status == "rolled_back" for d in mine if d.environment == env)
        rollback.append({"environment": env, "version": latest.version, "status": _status_word(latest.status), "at": oc.iso(latest.deployed_at),
                         "target": target.version if target else None, "target_at": oc.iso(target.deployed_at) if target else None,
                         "rolled_back": "yes" if before else "no", "target_id": target.id if target else None})
    history = [{"at": oc.iso(d.deployed_at), "environment": d.environment, "version": d.version, "status": _status_word(d.status), "by": d.created_by,
                "build": d.build_ref or None} for d in reversed(mine)]

    findings: list[I.Note] = []
    for x in g["gates"]:
        if not x["passed"]:
            findings.append(I.Note(statement=f"Gate not met: {x['title']} ({x['how']}).", severity="warning", ref=f"period:{rel.id}", ref_text=rel.name))
    for i in crit[:5]:
        findings.append(I.Note(statement=f"{i.key} ({i.kind}, {i.priority}) is still {GROUP.get(i.status, i.status)}.", severity="problem",
                               ref=f"work_item:{i.id}", ref_text=i.key))
    for s in sec_bad[:5]:
        findings.append(I.Note(statement=f"Open {s.severity} security finding: {s.identifier or s.title} in {s.package or s.component or 'the code'}.",
                               severity="problem", ref=f"security_finding:{s.id}", ref_text=s.identifier or s.title[:60]))
    for c in failing[:5]:
        r = last[c.id]
        findings.append(I.Note(statement=f"Test {c.key} ({c.title}) last {r.result} on {r.executed_on:%Y-%m-%d}.", severity="warning",
                               ref=f"test_case:{c.id}", ref_text=c.key))
    for d in open_deps[:5]:
        findings.append(I.Note(statement=f"{d['item']} waits for {d['waits_for']} ({d['status']})" + (", outside this release" if d["outside"] == "yes" else "") + ".",
                               severity="warning", ref=f"work_item:{d['id']}", ref_text=d["waits_for"]))
    for d in mine:
        if d.status in ("failed", "rolled_back"):
            findings.append(I.Note(statement=f"The deployment of {d.version or 'the release'} to {d.environment} on {d.deployed_at:%Y-%m-%d} {_status_word(d.status)}.",
                                   severity="warning", ref=f"deployment:{d.id}", ref_text=f"{d.environment} {d.version}"))
    if per_day is not None and remaining and wd_left is not None and wd_left <= 5:
        findings.append(I.Note(statement=f"{remaining:g} hours of work remain with {wd_left} working day(s) left.", severity="warning",
                               ref=f"period:{rel.id}", ref_text=rel.name))
    proposals = []
    if risk == "high":
        top = [f"{f[0].lower()}: {f[1]}" for f in factors if f[2] >= 2]
        proposals.append(Proposal(action="advice", title=f"Lower the risk of {rel.name}", risk="low",
                                  summary=f"Risk score {score} (high). The main factors: {'; '.join(top)}. Resolve these, or split the release, before it goes "
                                          "to production; keep the rollback target ready.",
                                  payload={"release_id": rel.id, "score": score, "factors": {f[0]: f[1] for f in factors}},
                                  evidence=[Evidence(ref=f"period:{rel.id}", text=rel.name)] + [Evidence(ref=n.ref, text=n.ref_text) for n in findings if n.ref][:8]))
    notes = [f"{len(unestimated)} open item(s) have no estimate, so remaining work counts them as 0 hours: {', '.join(unestimated[:10])}."] if unestimated else []
    if not prs:
        notes.append("No pull requests name the release's items, so the change impact counts only the items' modules. Bring code changes in with "
                     "Code intelligence (GitHub or GitLab connector).")
    if not alld:
        notes.append("No deployments are recorded, so there is no rollback target or deployment history.")
    records = len(items) + len(prs) + len(mine) + len(sec) + len(last)
    summary = (f"{rel.name}: {len(done)} of {len(live)} items done ({I.pct(I.ratio(len(done), len(live)))}), {remaining:g} h remaining"
               + (f", {days_left} day(s) left" if days_left is not None else "") + f"; risk {risk} (score {score}); {n_pass} of {len(gates)} gates met.")
    return I.Report(
        summary=summary, records=records, scope={"release": rel.name, "status": rel.status, "ends_on": rel.ends_on.isoformat() if rel.ends_on else None},
        options={"release_id": I.period_options(db, pid, ("release",))},
        tiles=[I.Tile(key="done_share", label="Items done", value=I.ratio(len(done), len(live)), format="pct", hint=f"{len(done)} of {len(live)}",
                      formula="items of the release that are done ÷ items of the release not cancelled", inputs={"done": len(done), "items": len(live)}),
               I.Tile(key="remaining_hours", label="Remaining work", value=remaining, format="hours",
                      hint=(f"{wd_left} working day(s) left, {per_day:g} h a day" if per_day is not None else "no end date") if wd_left else "no working days left",
                      formula="sum of remaining hours (else the estimate) of the open items; per day: ÷ working days (Mon–Fri) to the release end",
                      tone="warn" if wd_left is not None and wd_left <= 5 and remaining else ""),
               I.Tile(key="risk_score", label="Risk", value=score, hint=risk, tone="bad" if risk == "high" else "warn" if risk == "medium" else "good",
                      formula="points for size, services touched, open critical items and bugs, security findings, failing tests and open dependencies; "
                              "0–2 low, 3–5 medium, 6 or more high", inputs={f[0]: f[1] for f in factors}),
               I.Tile(key="gates_met", label="Gates met", value=n_pass, hint=f"of {len(gates)}", tone="good" if g["all_passed"] else "warn",
                      formula="the quality gates of Release readiness (settings qa.gate_*)"),
               I.Tile(key="services", label="Services touched", value=len(services), hint=", ".join(services[:4]),
                      formula="modules of the release's items plus services of the pull requests that name them"),
               I.Tile(key="pull_requests", label="Pull requests", value=len(prs), hint=f"{lines:,} lines changed", formula="pull requests (not closed unmerged) naming an item of the release")],
        sections=[I.Section(key="plan", title="Plan by kind", columns=[C(key="kind", label="Kind"), C(key="items", label="Items", format="num"),
                            C(key="todo", label="To do", format="num"), C(key="progress", label="In progress", format="num"), C(key="blocked", label="Blocked", format="num"),
                            C(key="done", label="Done", format="num"), C(key="cancelled", label="Cancelled", format="num"), C(key="share", label="Done share", format="pct")],
                            rows=plan, empty="No items are in this release.", ask=r"plan|scope|items|progress|done"),
                  I.Section(key="risk", title="Risk score", description=f"Score {score}: {risk}.",
                            columns=[C(key="factor", label="Factor"), C(key="value", label="Value", format="num"), C(key="points", label="Points", format="num"),
                                     C(key="rule", label="Rule")],
                            rows=[{"factor": f[0], "value": f[1], "points": f[2], "rule": f[3]} for f in factors], ask=r"risk|impact"),
                  I.Section(key="impact", title="Change impact", columns=[C(key="what", label="What"), C(key="value", label="Value")],
                            rows=[{"what": "Services or modules touched", "value": ", ".join(services) or "–"}, {"what": "Pull requests", "value": str(len(prs))},
                                  {"what": "Lines changed", "value": f"{lines:,}"}, {"what": "Open dependencies", "value": str(len(open_deps))},
                                  {"what": "Open security findings", "value": f"{len(sec)} ({len(sec_bad)} critical or high)"},
                                  {"what": "Failing or blocked tests", "value": str(len(failing))}], ask=r"impact|services|touched|change"),
                  I.Section(key="dependencies", title="Open dependencies", columns=[C(key="item", label="Item"), C(key="waits_for", label="Waits for"),
                            C(key="title", label="Title"), C(key="status", label="Status", format="status"), C(key="outside", label="Outside the release")],
                            rows=open_deps, empty="No open dependencies.", ask=r"depend|waits|blocked by"),
                  I.Section(key="gates", title="Readiness gates", description="The same gates as Release readiness.",
                            columns=[C(key="gate", label="Gate"), C(key="value", label="Value"), C(key="need", label="Needed"),
                                     C(key="status", label="Status", format="status"), C(key="how", label="How")],
                            rows=gates, ask=r"gate|ready|readiness"),
                  I.Section(key="rollback", title="Rollback", description="Per environment: the last good version before the release's latest deployment.",
                            columns=[C(key="environment", label="Environment"), C(key="version", label="Release version"), C(key="status", label="Status", format="status"),
                                     C(key="at", label="Deployed", format="datetime"), C(key="target", label="Roll back to"),
                                     C(key="target_at", label="Deployed then", format="datetime"), C(key="rolled_back", label="Rolled back before")],
                            rows=rollback, empty="No deployment of this release is recorded yet.", ask=r"roll ?back|revert|last good"),
                  I.Section(key="history", title="Deployment history", columns=[C(key="at", label="When", format="datetime"), C(key="environment", label="Environment"),
                            C(key="version", label="Version"), C(key="status", label="Status", format="status"), C(key="by", label="By"), C(key="build", label="Build")],
                            rows=history, empty="No deployment of this release is recorded yet.", ask=r"deploy|history")],
        findings=findings, notes=notes, proposals=proposals)


# ============================================================================ 3. production monitoring

class MonitorParams(BaseModel):
    days: int = Field(default=14, ge=1, le=365)
    service: str = Field(default="", max_length=200)


TARGET_DEFAULT = {"availability": 0.995, "p95_ms": 800, "error_rate": 0.01}


def _mean(xs: list[float]) -> float | None:
    return round(sum(xs) / len(xs), 4) if xs else None


def production_monitoring(ctx: I.Ctx, p: MonitorParams) -> I.Report:
    db, pid = ctx.db, ctx.project_id
    now = I.now()
    since = now - timedelta(days=p.days)
    envs = oc.environments(db, ctx.tenant_id, pid)
    prod = oc.production_names(envs)
    slo = {**TARGET_DEFAULT, **(config.value(db, ctx.tenant_id, pid, "monitoring.slo") or {})}
    svc = p.service.strip().lower()
    q = select(DiIncident).where(DiIncident.project_id == pid, or_(DiIncident.started_at >= since, DiIncident.status.in_(oc.OPEN_INCIDENT),
                                                                    DiIncident.resolved_at >= since))
    allinc = list(db.scalars(q))
    other_env = [i for i in allinc if i.environment not in prod]
    inc = [i for i in allinc if i.environment in prod and (not svc or i.service.lower() == svc)]
    opened = [i for i in inc if i.status in oc.OPEN_INCIDENT]
    bysev = Counter(i.severity for i in opened)
    bad = [i for i in opened if i.severity in ("sev1", "sev2")]
    in_window = [i for i in inc if oc.aware(i.started_at) >= since]
    resolved = [i for i in inc if i.resolved_at and oc.aware(i.resolved_at) >= since]
    mttr = I.median([I.hours_between(i.started_at, i.resolved_at) for i in resolved])

    # trend per week (Monday)
    weeks: dict[date, Counter] = {}
    first = (since.date() - timedelta(days=since.date().weekday()))
    d0 = first
    while d0 <= now.date():
        weeks[d0] = Counter()
        d0 += timedelta(days=7)
    for i in in_window:
        w = oc.aware(i.started_at).date()
        weeks.setdefault(w - timedelta(days=w.weekday()), Counter())["opened"] += 1
        if i.severity in ("sev1", "sev2"):
            weeks[w - timedelta(days=w.weekday())]["bad"] += 1
        if i.kind == "error":
            weeks[w - timedelta(days=w.weekday())]["errors"] += 1
    for i in resolved:
        w = oc.aware(i.resolved_at).date()
        weeks.setdefault(w - timedelta(days=w.weekday()), Counter())["resolved"] += 1
    trend = [{"week": k.isoformat(), "opened": c["opened"], "bad": c["bad"], "errors": c["errors"], "resolved": c["resolved"]} for k, c in sorted(weeks.items())]

    errors = sorted((i for i in inc if i.kind == "error"), key=lambda i: (-(i.occurrences or 0), -(i.users_affected or 0)))[:10]
    top_errors = [{"key": i.key, "title": i.title, "service": i.service, "severity": i.severity, "status": i.status, "occurrences": i.occurrences,
                   "users": i.users_affected, "first_seen": oc.iso(i.started_at), "version": i.version or None} for i in errors]

    # service figures against the targets
    ms = list(db.scalars(select(DiServiceMeasure).where(DiServiceMeasure.project_id == pid, DiServiceMeasure.environment.in_(prod),
                                                        DiServiceMeasure.measured_at >= since - timedelta(days=1)).order_by(DiServiceMeasure.measured_at)))
    if svc:
        ms = [m for m in ms if m.service.lower() == svc]
    window: dict[tuple[str, str], list[float]] = defaultdict(list)
    for m in ms:
        if oc.aware(m.measured_at) >= since:
            window[(m.service, m.metric)].append(m.value)
    open_by_svc = Counter(i.service for i in opened)
    services = sorted({s for s, _ in window})
    svc_rows, breached = [], []
    worst_budget = None
    for s in services:
        av, p95, er = _mean(window.get((s, "availability"), [])), _mean(window.get((s, "p95_ms"), [])), _mean(window.get((s, "error_rate"), []))
        av_ok = None if av is None else av >= slo["availability"]
        p95_ok = None if p95 is None else p95 <= slo["p95_ms"]
        er_ok = None if er is None else er <= slo["error_rate"]
        budget = None
        if av is not None and slo["availability"] < 1:
            allowed = 1 - slo["availability"]
            budget = round((allowed - max(0.0, 1 - av)) / allowed, 3)
            worst_budget = budget if worst_budget is None else min(worst_budget, budget)
        miss = [n for n, ok in (("availability", av_ok), ("p95 response time", p95_ok), ("error rate", er_ok)) if ok is False]
        if miss:
            breached.append((s, miss))
        word = lambda ok: None if ok is None else "met" if ok else "breached"  # noqa: E731
        svc_rows.append({"service": s, "availability": av, "availability_status": word(av_ok), "p95_ms": p95, "p95_status": word(p95_ok), "error_rate": er,
                         "error_status": word(er_ok), "budget": budget, "status": "breached" if miss else "met", "incidents": open_by_svc.get(s, 0),
                         "throughput": _mean(window.get((s, "throughput"), []))})

    # before and after the last production deployment in the window
    dep = db.scalars(select(DiDeployment).where(DiDeployment.project_id == pid, DiDeployment.environment.in_(prod), DiDeployment.status == "succeeded",
                                                DiDeployment.deployed_at >= since).order_by(DiDeployment.deployed_at.desc()).limit(1)).first()
    change = []
    if dep is not None:
        t = oc.aware(dep.deployed_at)
        bef, aft = defaultdict(list), defaultdict(list)
        for m in ms:
            at = oc.aware(m.measured_at)
            if t - timedelta(hours=24) <= at < t:
                bef[(m.service, m.metric)].append(m.value)
            elif t <= at < t + timedelta(hours=24):
                aft[(m.service, m.metric)].append(m.value)
        for k in sorted(bef.keys() & aft.keys()):
            b, a = _mean(bef[k]), _mean(aft[k])
            worse = (a < b) if k[1] in ("availability", "throughput") else (a > b)
            rel_change = I.ratio(a - b, b) if b else None
            big = rel_change is not None and abs(rel_change) >= 0.1
            change.append({"service": k[0], "metric": k[1], "before": b, "after": a, "change": rel_change,
                           "status": "degraded" if worse and big else "ok"})

    findings: list[I.Note] = []
    for i in sorted(bad, key=lambda i: (i.severity, oc.aware(i.started_at))):
        findings.append(I.Note(statement=f"{i.key} ({i.severity}, {i.service or 'no service'}) is {i.status} since {i.started_at:%Y-%m-%d %H:%M}: {i.title}.",
                               severity="problem", ref=f"incident:{i.id}", ref_text=i.key))
    for s, miss in breached:
        findings.append(I.Note(statement=f"{s} misses its target for {', '.join(miss)} over the last {p.days} days.", severity="warning", ref=f"service:{s}", ref_text=s))
    for c in change:
        if c["status"] == "degraded":
            findings.append(I.Note(statement=f"{c['service']}: {c['metric']} went from {c['before']:g} to {c['after']:g} in the 24 h after {dep.version or 'the'} "
                                             f"deployment to {dep.environment}.", severity="warning", ref=f"deployment:{dep.id}", ref_text=f"{dep.environment} {dep.version}"))
    proposals = []
    if bad:
        proposals.append(Proposal(action="advice", title=f"Handle {len(bad)} open sev1/sev2 incident(s)", risk="low",
                                  summary="Open high-severity incidents: " + ", ".join(f"{i.key} ({i.service or 'no service'})" for i in bad[:6])
                                          + ". Name an owner for each, and look at Root cause intelligence for the likely cause.",
                                  payload={"incidents": [i.key for i in bad]}, evidence=[Evidence(ref=f"incident:{i.id}", text=i.key) for i in bad[:8]]))
    if breached:
        proposals.append(Proposal(action="advice", title=f"Bring {len(breached)} service(s) back within target", risk="low",
                                  summary="; ".join(f"{s}: {', '.join(m)}" for s, m in breached[:6]) + ". Plan the work, or agree different targets (setting monitoring.slo).",
                                  payload={"services": {s: m for s, m in breached}, "targets": slo},
                                  evidence=[Evidence(ref=f"service:{s}", text=s) for s, _ in breached[:8]]))
    notes = ["MTTA (time to acknowledge) is not worked out: the incidents carry no acknowledgement time."]
    if not ms:
        notes.append("No service figures in the window: push error rate, p95 response time and availability to POST …/delivery/service-measures.")
    if not inc:
        notes.append("No production incidents: record them here, or pull them from Sentry or ServiceNow (Import → Connectors).")
    if other_env:
        notes.append(f"{len(other_env)} incident(s) of other environments are left out ({', '.join(sorted({i.environment for i in other_env}))}).")
    records = len(inc) + len(ms)
    summary = (f"{len(opened)} open production incident(s) ({len(bad)} sev1/sev2), {len(in_window)} in the last {p.days} days"
               + (f", MTTR {mttr:g} h" if mttr is not None else "") + f"; {len(breached)} of {len(services)} service(s) miss a target.")
    return I.Report(
        summary=summary if records else "No production incidents or service figures are recorded yet.", records=records,
        scope={"days": p.days, "service": p.service or None, "environments": ", ".join(sorted(prod))},
        options={"service": [{"value": s, "label": s} for s in sorted({*services, *(i.service for i in inc if i.service)})]},
        tiles=[I.Tile(key="open", label="Open incidents", value=len(opened), hint=", ".join(f"{k}: {bysev[k]}" for k in oc.SEVERITIES if bysev[k]) or "none",
                      formula="production incidents and error groups that are open or being investigated", inputs=dict(bysev)),
               I.Tile(key="open_bad", label="Open sev1/sev2", value=len(bad), tone="bad" if bad else "good", formula="open incidents of severity sev1 or sev2"),
               I.Tile(key="mttr_hours", label="MTTR", value=mttr, format="hours", hint=f"{len(resolved)} resolved",
                      formula=f"median of (resolved − started) of the incidents resolved in the last {p.days} days"),
               I.Tile(key="incidents", label=f"Incidents, {p.days} days", value=len(in_window), formula="production incidents that started in the window"),
               I.Tile(key="breached", label="Services missing a target", value=len(breached), hint=f"of {len(services)} with figures",
                      tone="bad" if breached else "good" if services else "",
                      formula=f"average of the window against monitoring.slo: availability ≥ {slo['availability']:g}, p95 ≤ {slo['p95_ms']:g} ms, "
                              f"error rate ≤ {slo['error_rate']:g}", inputs=slo),
               I.Tile(key="error_budget", label="Error budget left (lowest)", value=worst_budget, format="pct",
                      tone="bad" if worst_budget is not None and worst_budget <= 0 else "warn" if worst_budget is not None and worst_budget < 0.25 else "",
                      formula="(allowed downtime − downtime) ÷ allowed downtime; allowed = 1 − availability target, downtime = 1 − average availability")],
        sections=[I.Section(key="open", title="Open incidents", columns=[C(key="key", label="Key"), C(key="title", label="Title"), C(key="severity", label="Severity", format="status"),
                            C(key="status", label="Status", format="status"), C(key="service", label="Service"), C(key="started_at", label="Started", format="datetime"),
                            C(key="hours", label="Open for", format="hours")],
                            rows=[{"key": i.key, "title": i.title, "severity": i.severity, "status": i.status, "service": i.service,
                                   "started_at": oc.iso(i.started_at), "hours": I.hours_between(i.started_at, now)}
                                  for i in sorted(opened, key=lambda i: (i.severity, oc.aware(i.started_at)))],
                            empty="No open production incidents.", ask=r"open|incident|outage|sev"),
                  I.Section(key="services", title="Services against targets", description="Averages of the window.",
                            columns=[C(key="service", label="Service"), C(key="availability", label="Availability", format="pct"),
                                     C(key="availability_status", label="", format="status"), C(key="p95_ms", label="p95 (ms)", format="num"),
                                     C(key="p95_status", label="", format="status"), C(key="error_rate", label="Error rate", format="pct"),
                                     C(key="error_status", label="", format="status"), C(key="budget", label="Error budget left", format="pct"),
                                     C(key="incidents", label="Open incidents", format="num"), C(key="status", label="Targets", format="status")],
                            rows=svc_rows, empty="No service figures in the window.", ask=r"slo|target|availability|uptime|p95|latency|response time|error rate|budget|service"),
                  I.Section(key="errors", title="Top error groups", columns=[C(key="key", label="Key"), C(key="title", label="Title"), C(key="service", label="Service"),
                            C(key="severity", label="Severity", format="status"), C(key="status", label="Status", format="status"),
                            C(key="occurrences", label="Events", format="num"), C(key="users", label="Users", format="num"),
                            C(key="first_seen", label="First seen", format="datetime"), C(key="version", label="Version")],
                            rows=top_errors, empty="No error groups. Pull them from Sentry (Import → Connectors).", ask=r"error|exception|crash|sentry"),
                  I.Section(key="trend", title="Incidents per week", columns=[C(key="week", label="Week of", format="date"), C(key="opened", label="Opened", format="num"),
                            C(key="bad", label="sev1/sev2", format="num"), C(key="errors", label="Error groups", format="num"), C(key="resolved", label="Resolved", format="num")],
                            rows=trend, ask=r"trend|week|over time"),
                  I.Section(key="after_deployment", title="After the last production deployment",
                            description=(f"{dep.version or 'Deployment'} to {dep.environment} at {dep.deployed_at:%Y-%m-%d %H:%M}: averages of 24 h before and after."
                                         if dep is not None else "No production deployment in the window."),
                            columns=[C(key="service", label="Service"), C(key="metric", label="Figure"), C(key="before", label="Before", format="num"),
                                     C(key="after", label="After", format="num"), C(key="change", label="Change", format="pct"), C(key="status", label="", format="status")],
                            rows=change, empty="No figures on both sides of the deployment.", ask=r"after|deploy|release|change")],
        findings=findings, notes=notes, proposals=proposals)


# ============================================================================ 4. root cause intelligence

class CauseParams(BaseModel):
    incident_key: str = Field(default="", max_length=60)
    days: int = Field(default=30, ge=1, le=365)


def _norm(s: str) -> str:
    return re.sub(r"[-_ ]?(service|svc|api|app)$", "", (s or "").strip().lower())


def _touches(service: str, names: list[str]) -> bool:
    a = _norm(service)
    return bool(a) and any(b and (a == b or a in b or b in a) for b in (_norm(n) for n in names))


def root_cause(ctx: I.Ctx, p: CauseParams) -> I.Report:
    db, pid = ctx.db, ctx.project_id
    now = I.now()
    since = now - timedelta(days=p.days)
    wh = config.value(db, ctx.tenant_id, pid, "root_cause.window_hours")
    allinc = list(db.scalars(select(DiIncident).where(DiIncident.project_id == pid).order_by(DiIncident.started_at.desc()).limit(2000)))
    if p.incident_key:
        target = [i for i in allinc if i.key.lower() == p.incident_key.strip().lower()]
        if not target:
            raise HTTPException(404, f"There is no incident {p.incident_key}.")
    else:
        target = [i for i in allinc if oc.aware(i.started_at) >= since and (i.status in oc.OPEN_INCIDENT or not i.cause)]
    window_inc = [i for i in allinc if oc.aware(i.started_at) >= since]
    deps = _deployments(db, pid)
    rels = dict(db.execute(select(DiPeriod.id, DiPeriod.name).where(DiPeriod.project_id == pid, DiPeriod.kind == "release")).all())
    by_env: dict[str, list[DiDeployment]] = defaultdict(list)
    for d in deps:
        by_env[d.environment].append(d)
    earliest = min((oc.aware(i.started_at) for i in target), default=now) - timedelta(hours=wh) - timedelta(days=60)
    changes = list(db.scalars(select(DiCodeChange).where(DiCodeChange.project_id == pid, DiCodeChange.merged_at.is_not(None), DiCodeChange.merged_at >= earliest)))
    named = {k for x in changes for k in (x.item_keys or [])}
    items = {w.key: w for w in db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == pid, DiWorkItem.key.in_(named)))} if named else {}

    rows, cand_rows, findings, proposals = [], [], [], []
    with_suspect = confirmed = linked = 0
    for inc in target:
        t = oc.aware(inc.started_at)
        cands: dict[tuple[str, str], dict] = {}

        def add(kind: str, ref: str, what: str, score: float, why: str, release: str | None = None) -> None:
            score = max(0.0, min(100.0, score))
            k = (kind, ref)
            if k not in cands or cands[k]["score"] < score:
                cands[k] = {**cands.get(k, {}), "kind": kind, "ref": ref, "what": what, "score": round(score), "release": release,
                            "why": "; ".join(x for x in (cands.get(k, {}).get("why"), why) if x)}
            elif why not in cands[k]["why"]:
                cands[k]["why"] += "; " + why

        envd = by_env.get(inc.environment, [])
        for n, d in enumerate(envd):
            at = oc.aware(d.deployed_at)
            if not (t - timedelta(hours=wh) <= at <= t):
                continue
            h = round((t - at).total_seconds() / 3600, 1)
            s = 10 + 50 * (1 - h / wh)
            why = [f"deployed to {d.environment} {h:g} h before the incident started"]
            if inc.version and d.version == inc.version:
                s += 15
                why.append("the incident names this version")
            if inc.release_id and d.release_id == inc.release_id:
                s += 10
                why.append("same release")
            if d.status != "succeeded":
                why.append(f"the deployment {_status_word(d.status)}")
            add("deployment", d.id, f"Deployment of {d.version or 'a version'} to {d.environment} ({at:%d %b %H:%M})", s, ", ".join(why),
                rels.get(d.release_id) if d.release_id else None)
            prev = next((x for x in reversed(envd[:n]) if x.status == "succeeded"), None)
            lo = oc.aware(prev.deployed_at) if prev else at - timedelta(days=30)
            for ch in changes:
                m = oc.aware(ch.merged_at)
                if not (lo < m <= at):
                    continue
                mods = [w.module for k in (ch.item_keys or []) if (w := items.get(k)) and w.module]
                hit = _touches(inc.service, list(ch.services or []) + mods) if inc.service else False
                if inc.service and not hit:
                    continue
                cs = s * 0.8 + (20 if hit else 0)
                cwhy = f"merged {'after ' + (prev.version or 'the deployment before') if prev else 'in the 30 days before'} and before {d.version or 'this deployment'}" \
                       + (f", touches {inc.service}" if hit else "")
                add("code_change", ch.id, f"{'PR' if ch.kind == 'pull_request' else ch.kind.replace('_', ' ')} {ch.ref}: {ch.title}".strip(), cs, cwhy)
                for k in ch.item_keys or []:
                    w = items.get(k)
                    if w is None:
                        continue
                    bonus = 5 if inc.service and _touches(inc.service, [w.module]) else 0
                    add("work_item", w.id, f"{w.key} {w.title}" + (f" ({w.module})" if w.module else ""), cs - 5 + bonus, f"named by {ch.ref}")
        # similar incidents before and their confirmed causes
        mine = oc.words(inc.title)
        similar = []
        for o in allinc:
            if o.id == inc.id or oc.aware(o.started_at) >= t or not inc.service or _norm(o.service) != _norm(inc.service):
                continue
            ow = oc.words(o.title)
            overlap = len(mine & ow) / len(mine | ow) if (mine | ow) else 0
            if overlap >= 0.2 or o.cause:
                similar.append(o.key)
                c = o.cause or {}
                if c.get("kind") and (c.get("ref") or c.get("kind") == "other"):
                    add(c["kind"], c.get("ref") or f"other:{o.id}", c.get("title") or "Another cause", 25 + 30 * overlap,
                        f"confirmed cause of the similar incident {o.key}")
        ranked = sorted(cands.values(), key=lambda x: -x["score"])
        top = ranked[0] if ranked else None
        if top:
            with_suspect += 1
        if inc.cause:
            confirmed += 1
        rel_name = rels.get(inc.release_id) if inc.release_id else (top or {}).get("release") if top and top["kind"] == "deployment" else None
        if rel_name:
            linked += 1
        rows.append({"key": inc.key, "title": inc.title, "service": inc.service or None, "severity": inc.severity, "status": inc.status,
                     "started_at": oc.iso(inc.started_at), "suspect": top["what"] if top else None, "score": top["score"] if top else None,
                     "confirmed": (inc.cause or {}).get("title") or None, "release": rel_name, "similar": similar[:5], "id": inc.id})
        for n, c in enumerate(ranked[:5], 1):
            cand_rows.append({"incident": inc.key, "rank": n, "kind": c["kind"].replace("_", " "), "what": c["what"], "score": c["score"], "why": c["why"],
                              "incident_id": inc.id, "cause_kind": c["kind"] if not c["ref"].startswith("other:") else "other",
                              "ref": "" if c["ref"].startswith("other:") else c["ref"]})
        if inc.cause:
            continue
        if top:
            findings.append(I.Note(statement=f"{inc.key}: the top suspect is {top['what']} (score {top['score']}).", severity="warning",
                                   ref=f"{top['kind']}:{top['ref']}" if not top["ref"].startswith("other:") else f"incident:{inc.id}", ref_text=inc.key))
            if len(proposals) < 5:
                ev = [Evidence(ref=f"incident:{inc.id}", text=inc.key)] + [Evidence(ref=f"{c['kind']}:{c['ref']}", text=c["what"][:80])
                                                                         for c in ranked[:3] if not c["ref"].startswith("other:")]
                proposals.append(Proposal(action="advice", title=f"Confirm the cause of {inc.key}", risk="low",
                                          summary=f"{inc.title}. Top suspect: {top['what']} (score {top['score']}: {top['why']}). Check it, confirm the cause on "
                                                  "Root cause intelligence, and raise a bug if a fix is needed.",
                                          payload={"incident_id": inc.id, "incident": inc.key, "kind": top["kind"], "ref": top["ref"], "score": top["score"]},
                                          evidence=ev))
        else:
            findings.append(I.Note(statement=f"{inc.key}: no deployment to {inc.environment} in the {wh} h before it started and no similar incident with a "
                                             "known cause.", ref=f"incident:{inc.id}", ref_text=inc.key))

    groups: dict[str, list[DiIncident]] = defaultdict(list)
    for i in window_inc:
        groups[i.service or "(no service)"].append(i)
    recurring = []
    for s, xs in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        if len(xs) < 2:
            continue
        kinds = Counter((x.cause or {}).get("kind") for x in xs if x.cause)
        recurring.append({"service": s, "incidents": len(xs), "open": sum(1 for x in xs if x.status in oc.OPEN_INCIDENT),
                          "bad": sum(1 for x in xs if x.severity in ("sev1", "sev2")), "causes": ", ".join(f"{k.replace('_', ' ')} ×{n}" for k, n in kinds.items()) or None,
                          "last": oc.iso(max(oc.aware(x.started_at) for x in xs))})
        if len(xs) >= 3:
            findings.append(I.Note(statement=f"{s} had {len(xs)} incidents in {p.days} days: look for a common cause.", severity="warning",
                                   ref=f"service:{s}", ref_text=s))
    notes = ["Feature flags are not recorded in the hub, so a flag switched on is never a suspect.",
             f"A deployment is a suspect when it reached the incident's environment up to {wh} h before it started (setting root_cause.window_hours); "
             "score = 10 + 50 × (1 − hours before ÷ window), +15 when the incident names the version, +10 for the same release. A code change merged "
             "between the deployment before and that one scores 0.8 × the deployment's score, +20 when it touches the incident's service; a work item it names "
             "scores 5 less (+5 for the same module). A confirmed cause of a similar earlier incident of the same service scores 25 + 30 × the share of "
             "title words in common."]
    if not changes:
        notes.append("No merged code changes are recorded, so only deployments and similar incidents are suspects. Bring them in with Code intelligence.")
    if not deps:
        notes.append("No deployments are recorded: record them on DevOps and release or pull a CI/CD connector.")
    if not p.incident_key:
        notes.append(f"Incidents of the last {p.days} days that are open, or resolved without a confirmed cause.")
    records = len(target) + len(deps) + len(changes)
    summary = (f"{len(target)} incident(s): {with_suspect} with a suspect, {confirmed} with a confirmed cause, {linked} linked to a release."
               if target else f"No incidents to look into in the last {p.days} days.")
    return I.Report(
        summary=summary, records=records if target else 0, scope={"incident": p.incident_key or None, "days": p.days, "window_hours": wh},
        options={"incident_key": [{"value": i.key, "label": f"{i.key} {i.title[:60]}"} for i in allinc[:100]]},
        tiles=[I.Tile(key="incidents", label="Incidents", value=len(target), formula="the incident asked for, else those of the window that are open or have no confirmed cause"),
               I.Tile(key="with_suspect", label="With a suspect", value=with_suspect, formula="incidents with at least one candidate cause"),
               I.Tile(key="confirmed", label="Cause confirmed", value=confirmed, tone="good" if target and confirmed == len(target) else "",
                      formula="incidents whose root cause a person confirmed"),
               I.Tile(key="linked_release", label="Linked to a release", value=linked,
                      formula="incidents with a release, or whose top suspect is a deployment of a release")],
        sections=[I.Section(key="incidents", title="Incidents and their top suspect",
                            columns=[C(key="key", label="Incident"), C(key="title", label="Title"), C(key="service", label="Service"),
                                     C(key="severity", label="Severity", format="status"), C(key="status", label="Status", format="status"),
                                     C(key="started_at", label="Started", format="datetime"), C(key="suspect", label="Top suspect"), C(key="score", label="Score", format="num"),
                                     C(key="confirmed", label="Confirmed cause"), C(key="release", label="Release"), C(key="similar", label="Similar before", format="list")],
                            rows=rows, empty="No incidents to look into.", ask=r"incident|suspect|cause|why"),
                  I.Section(key="candidates", title="Candidate causes", description="Up to five per incident, highest score first.",
                            columns=[C(key="incident", label="Incident"), C(key="rank", label="#", format="num"), C(key="kind", label="Kind"),
                                     C(key="what", label="What"), C(key="score", label="Score", format="num"), C(key="why", label="Why")],
                            rows=cand_rows, empty="No candidates: no deployment, code change or similar incident lines up.",
                            ask=r"candidate|suspect|deploy|commit|code|pull request|story|stories"),
                  I.Section(key="recurring", title="Recurring", description=f"Services with two or more incidents in the last {p.days} days.",
                            columns=[C(key="service", label="Service or module"), C(key="incidents", label="Incidents", format="num"), C(key="open", label="Open", format="num"),
                                     C(key="bad", label="sev1/sev2", format="num"), C(key="causes", label="Confirmed causes"), C(key="last", label="Last", format="datetime")],
                            rows=recurring, empty="No service had more than one incident.", ask=r"recurr|repeat|again|pattern")],
        findings=findings, notes=notes, proposals=proposals)


# ============================================================================ registration

I.register(I.Insight(
    key="environment_management", title="Environment management", module="environments",
    description="Track development, QA, UAT, staging and production environments: versions, drift, health and reservations",
    Params=EnvParams, compute=environment_management, tab="devops", order=60,
    how=["Takes the project's environments in order of promotion (added ones, else the names of the setting qa.environments).",
         "For each, the current version is the latest successful deployment; the last deployment's outcome, the status and last health check, "
         "and who holds it are shown.",
         "Compares each version with the environment before it: behind, ahead (a stage skipped) or in step, and which versions wait to be promoted.",
         "Flags environments without a deployment for environments.stale_days, and open incidents in each.",
         "Advises restoring environments that are down and promoting versions that waited longer than environments.drift_days."],
    runs=["By hand on DevOps and release → Environment management", "From the assistant", "As an agent in workflows or on a schedule", "Through the MCP tool delivery_environment_management"],
    proposes="Advice: restore an environment that is down; promote a version that has waited too long.",
    phrases=(r"\benvironments?\b.*\b(behind|ahead|out of step|in step|lagging|promot\w*)\b", r"\benvironments?\b.*\b(status|state|health|drift|version|reserv|free|available|down|stale)", r"\b(status|state|health|drift|versions?) of (the )?environments?\b",
             r"\benvironment (management|drift)\b", r"\b(what|which) versions? (is|are) (on|in|running (in|on)|deployed (to|in|on)) (dev|qa|uat|staging|production|prod)\b",
             r"\bwho (has|holds|reserved) (the )?(dev|qa|uat|staging) (environment|env)\b", r"\b(is|are) (dev|qa|uat|staging) (free|reserved|down|up)\b",
             r"\bversion drift\b", r"\bpending promotions?\b"),
    examples=("What is the status of the environments?", "Which version is running in staging?", "Who holds the UAT environment?",
              "Is there version drift between environments?", "Which environments are down or stale?"),
    suggestions=("Show environment drift", "Which environments are reserved?"), weight=1.3))

I.register(I.Insight(
    key="release_intelligence", title="Release intelligence", module="release_insights",
    description="Release planning, change impact, risk, rollback and deployment history of a release",
    Params=ReleaseParams, compute=release_intelligence, tab="devops", order=40,
    how=["Takes the release asked for, else the running one, else the next planned one.",
         "Plan: its items by kind and status, the done share, remaining hours against the working days left.",
         "Change impact: modules of the items and services of the pull requests that name them, lines changed, open dependencies, open security "
         "findings and failing tests of the items.",
         "Risk score: points for size, services touched, open critical items, security, failing tests and dependencies → low, medium or high.",
         "Readiness: the quality gates of Release readiness. Rollback: per environment, the last good version before the release's latest deployment."],
    runs=["By hand on DevOps and release → Release intelligence", "From the assistant", "As an agent in workflows (for example before a release meeting)",
          "Through the MCP tool delivery_release_intelligence"],
    proposes="Advice when the risk score is high: what to resolve before production.",
    phrases=(r"\brelease (risk|impact|intelligence|history)\b", r"\bchange impact\b", r"\brisk (score )?of (the |this )?release\b",
             r"\broll ?back (target|plan|version)\b", r"\b(what|which version) (do|can|would) we roll ?back to\b", r"\broll ?back\b.*\brelease\b",
             r"\bdeployment history\b", r"\bhow risky is (the |this |our )?(next )?release\b", r"\bwhat does (the |this )?release (change|touch)\b", r"\bservices touched\b"),
    examples=("What is the change impact of this release?", "What would we roll back to if the release fails?", "Show the deployment history of the release",
              "How risky is this release?", "Which services does the release touch?"),
    suggestions=("Show the rollback targets", "What is the release risk score?"), weight=1.3))

I.register(I.Insight(
    key="production_monitoring", title="Production monitoring", module="monitoring",
    description="Production errors, incidents and performance against targets",
    Params=MonitorParams, compute=production_monitoring, tab="operations", order=30,
    how=["Reads the production incidents and error groups (recorded, or pulled from Sentry or ServiceNow) of the window, and those still open.",
         "Counts open incidents by severity, MTTR (median of resolved − started) and incidents per week; ranks error groups by events and users.",
         "Averages each service's figures (error rate, p95 response time, availability) over the window against monitoring.slo, with the error budget left.",
         "Compares the figures of 24 h before and after the last production deployment.",
         "Advises on open sev1/sev2 incidents and on services that miss a target."],
    runs=["By hand on Operations → Production monitoring", "From the assistant", "As an agent on a schedule (for example every morning)",
          "Through the MCP tool delivery_production_monitoring"],
    proposes="Advice: handle open sev1/sev2 incidents; bring services back within target.",
    phrases=(r"\bproduction (incidents?|errors?|monitoring|issues|health|performance)\b", r"\b(open|active) incidents?\b", r"\b(mttr|mean time to (recover|resolve|restore)) (of|for) (the |our )?(production )?(incidents|errors|outages)\b",
             r"\b(slo|slos|sla|error budget|uptime)\b", r"\bp95\b|\bresponse times?\b|\blatency\b", r"\berror rates?\b", r"\b(top|most common|biggest) errors?\b",
             r"\bsev ?[12]\b", r"\boutages?\b", r"\bincidents? (this|last|per) (week|month)\b"),
    examples=("How many production incidents are open?", "Are we meeting our SLOs?", "What is the MTTR of production incidents?", "What are the top errors in production?",
              "Did response times get worse after the last deployment?"),
    suggestions=("Show open sev1 and sev2 incidents", "Which services miss their targets?"), weight=1.3))

I.register(I.Insight(
    key="root_cause", title="Root cause intelligence", module="root_cause",
    description="Connects production incidents with the releases, deployments, code changes and stories behind them",
    Params=CauseParams, compute=root_cause, tab="operations", order=40,
    how=["Takes the incident asked for, else the incidents of the window that are open or have no confirmed cause.",
         "Suspects: deployments to the same environment up to root_cause.window_hours before it started (closer scores higher).",
         "For each, the code changes merged since the deployment before that touch the incident's service, and the stories they name.",
         "Similar earlier incidents of the same service, and their confirmed causes. Feature flags are not recorded.",
         "Ranks the candidates by a stated score with the reasons, and lists services with repeated incidents."],
    runs=["By hand on Operations → Root cause intelligence", "From the assistant", "As an agent in an incident workflow", "Through the MCP tool delivery_root_cause"],
    proposes="Advice: confirm the top suspect as the cause of an incident, and raise a bug for the fix.",
    phrases=(r"\broot ?causes?\b", r"\bwhat caused (the |this |that )?(incident|outage|error|inc-?\d+)", r"\bwhy did (production|prod|the service|it) (fail|break|go down)\b",
             r"\b(which|what) (deployment|release|(code )?change|commit|pull request|story) (caused|broke|introduced)\b", r"\bcause of (the |this )?(incident|outage)\b",
             r"\bsuspects?\b.*\bincident", r"\brecurring incidents?\b", r"\bincident.*\b(caused|cause)\b"),
    examples=("What caused the incident in production?", "Which deployment caused the outage?", "Which code change introduced the login errors?",
              "Show recurring incidents by service", "What is the root cause of INC-3?"),
    suggestions=("Show suspects for open incidents", "Show recurring incidents"), weight=1.35))


# ============================================================================ demonstration data

SERVICES = ("auth-service", "payment-service", "report-service", "catalogue-service")


def demo(db: Session, tenant_id: str, project_id: str, actor: str = "demo") -> dict:
    """Adds environments, incidents and service figures to a project, lined up with its deployments when there are any (no deployments
    are added). Does nothing when the project has environments or incidents already. Flushes; the caller commits."""
    if db.scalar(select(DiEnvironment.id).where(DiEnvironment.project_id == project_id).limit(1)) or \
       db.scalar(select(DiIncident.id).where(DiIncident.project_id == project_id).limit(1)):
        return {"added": False, "environments": 0, "incidents": 0, "measures": 0}
    now = I.now().replace(minute=0, second=0, microsecond=0)
    people = list(db.scalars(select(DiPerson.person).where(DiPerson.project_id == project_id, DiPerson.active.is_(True)).limit(5)))
    modules = [m for m in db.scalars(select(DiWorkItem.module).where(DiWorkItem.project_id == project_id, DiWorkItem.module != "").distinct().limit(4)) if m]
    services = (modules + [s for s in SERVICES if s not in modules])[:4]
    names = oc.names(db, tenant_id, project_id)
    envs = []
    for i, n in enumerate(names):
        e = DiEnvironment(tenant_id=tenant_id, project_id=project_id, name=n, kind=oc.guess_kind(n), position=oc.guess_position(n, i),
                          url=f"https://{re.sub(r'[^a-z0-9-]', '-', n.lower())}.example.invalid", owner=people[i % len(people)] if people else "",
                          status="available", checked_at=now - timedelta(hours=1), created_by=actor)
        if e.kind == "staging":
            e.status, e.note = "degraded", "Slow database since the last refresh."
        if e.kind == "qa":
            e.reserved_by = people[0] if people else "quinn"
            e.reserved_until, e.reserved_for = now + timedelta(days=1), "regression run of the next release"
        db.add(e)
        envs.append(e)
    prod = next((e.name for e in envs if e.kind == "production"), names[-1] if names else "production")
    rels = list(db.scalars(select(DiPeriod).where(DiPeriod.project_id == project_id, DiPeriod.kind == "release").order_by(DiPeriod.starts_on)))
    last = db.scalars(select(DiDeployment).where(DiDeployment.project_id == project_id, DiDeployment.environment == prod, DiDeployment.status == "succeeded")
                      .order_by(DiDeployment.deployed_at.desc()).limit(1)).first()
    t0 = oc.aware(last.deployed_at) if last and oc.aware(last.deployed_at) > now - timedelta(days=12) else now - timedelta(days=3)
    version = last.version if last else ""
    rel_id = last.release_id if last and last.release_id else (rels[-1].id if rels else None)
    rows = [  # key, title, kind, severity, status, service index, start offset (h from t0), resolved after (h), occurrences, users
        ("INC-1", "Sign-in fails with 'token expired' after the update", "incident", "sev2", "investigating", 0, 3, None, 420, 180),
        ("INC-2", "Learner report export times out", "performance", "sev3", "open", 2, 20, None, 64, 40),
        ("INC-3", "Payment gateway timeouts at peak hours", "incident", "sev1", "resolved", 1, -150, 5, 310, 97),
        ("INC-4", "Course search slower than 3 seconds", "performance", "sev3", "resolved", 3, -60, 30, 900, 300),
        ("INC-5", "Payment confirmation page shows a timeout", "incident", "sev2", "resolved", 1, -40, 3, 75, 30),
    ]
    added = 0
    for key, title, kind, sev, status, si, off, fix, occ, users in rows:
        start = t0 + timedelta(hours=off)
        if start > now:
            start = now - timedelta(hours=1)
        inc = DiIncident(tenant_id=tenant_id, project_id=project_id, key=key, title=title, kind=kind, severity=sev, status=status, environment=prod,
                         service=services[si], version=version if off > 0 else "", release_id=rel_id if off > 0 else None, started_at=start,
                         resolved_at=start + timedelta(hours=fix) if fix else None, occurrences=occ, users_affected=users, source="demo", created_by=actor,
                         description="Demonstration incident.")
        if key == "INC-3":
            inc.cause = {"kind": "other", "ref": "", "title": "Gateway connection pool too small for peak load", "by": actor,
                         "at": (start + timedelta(hours=6)).isoformat(timespec="seconds"), "note": "Pool raised from 20 to 80."}
        db.add(inc)
        added += 1
    n = 0
    for si, s in enumerate(services[:3]):
        for h in range(0, 14 * 24, 6):
            at = now - timedelta(hours=h)
            after = at >= t0 and si == 0          # the first service got slower after the last production deployment; the third is slow
            vals = {"availability": 0.9990 - (0.008 if after else 0) - 0.0002 * si, "p95_ms": 420 + 60 * si + (650 if after else 0) + (500 if si == 2 else 0) + (h % 24),
                    "error_rate": 0.002 + (0.02 if after else 0) + 0.001 * si}
            for metric, v in vals.items():
                db.add(DiServiceMeasure(tenant_id=tenant_id, project_id=project_id, service=s, environment=prod, metric=metric, value=round(v, 4),
                                        measured_at=at, source="demo"))
                n += 1
    db.flush()
    return {"added": True, "environments": len(envs), "incidents": added, "measures": n}
