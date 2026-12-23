"""DevOps and release, Release intelligence: the release dossier with its release notes, and feature flags (LaunchDarkly).

Nothing here calls a model, switches a flag, approves a release or deploys: every figure and every line of the release notes is written
by rules from the records of the Project Data Hub, and advice goes to the Decision register as proposals (action "advice") that a
person decides. The risk score and rollback targets are those of Release intelligence (operations.py release_intelligence): this file
refers to them and does not work them out a second time.

1. release_dossier ("Release readiness and notes"): one page about one release (default: the running one, else the next planned, as
   Release intelligence picks it) and a target environment (default: the production environment):
   * scope: items by kind and status; included items with status, assignee and done or not;
   * pull requests, commits and branches that name the release's items (DDMD-12 in their title, branch or message), merged or not, repos;
   * builds and artifacts of those commits and branches (di_builds by commit sha or branch, di_build_artifacts by build or commit sha);
   * test execution: the latest run of each test case of the release (runs with its release_id, or of cases of its items), manual and
     automated apart: pass rate = passed ÷ (run − skipped); failing = latest failed or blocked; not run = cases of its items without a run;
   * UAT: each stakeholder's verdict; security: the security gate (pipeline_security.release_gate) and its open findings;
   * code quality: SonarQube's latest quality gate and coverage (release first, else project) and the gates of the release's pull requests;
   * deployment readiness: the gates of Release readiness (qa.gates), whether the release has a successful deployment in each environment
     before the target, and the deployment approvals for the target (di_deployment_approvals);
   * feature flags of the release's items, per environment; an item whose flag is off (or missing) in the target is a "dark launch";
   * verdict: ready when there is no reason against it. Reasons: a gate not met; a pull request naming an item still open or draft; a test
     whose latest run failed or was blocked; a UAT verdict pending or rejected; SonarQube's latest quality gate failed; no successful
     deployment of the release in the environment just before the target; an approval for the target pending or rejected.
     Open items, dark launches and earlier environments further back are findings, not reasons.
2. Release notes: GET …/delivery/releases/{release_id}/notes.md (and the section "Release notes" of the dossier): new features (stories
   done), fixes (bugs done), improvements (tasks and other kinds done), known issues (open bugs of the release), not finished, API changes
   (only when the Documentation Pipeline's impact checks or proposals of this workspace name a pull request or item of the release),
   feature flags, deployment (versions per environment) and rollback (the last good version, from Release intelligence), and the number of
   contributors (a count only: assignees of done items and authors of merged pull requests and commits).
3. feature_flags ("Feature flags"): the matrix flag × environment (on, off, rollout share), stale temporary flags, inconsistent flags,
   flags whose items are all done (candidates for removal), flags that name no item, and flags changed in the last 7 days.
   * stale: temporary and (on at 100% in production for longer than flags.stale_days — counted from the production state's last change —
     or off in every environment for that long, counted from the latest change in any environment);
   * inconsistent: on in production but off in an environment that comes before it in the promotion order (operations_common.environments)
     and where the flag exists.
4. Connector "launchdarkly" (Import → Connectors): settings project_key, and optionally environments, a comma-separated list of
   "<environment here>=<LaunchDarkly environment key>" pairs (e.g. "production=prod, staging=stg") or bare LaunchDarkly keys to read only
   those. Without a pair, a LaunchDarkly environment keeps its key when the project has an environment of that name, else becomes the one
   project environment of the same kind (development → dev), else keeps its key. Each flag × environment is one di_feature_flags row
   (unique per project, key and environment), updated in place: a second pull of the same answer changes nothing. Item keys are found in
   the flag's key, name, description and tags (case-insensitive: ddmd-3-otp-sign-in names DDMD-3), only with the prefixes of the project's
   items. A flag recorded by an earlier pull of the same LaunchDarkly project (tag launchdarkly:<project>) that is no longer in the answer
   is marked removed: it is switched off in the record, its rollout set to 0 and the tag "removed-upstream" added; it is never deleted, and
   nothing is marked when the answer was cut at 100 flags, or for environments the pull did not read. It comes back when it reappears.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

from fastapi import Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import case, or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_actor, get_container, get_db
from app.container import Container
from app.delivery import config, connectors, qa
from app.delivery import insights as I
from app.delivery.agents.base import Evidence, Proposal
from app.delivery.api import project
from app.delivery.api_more import _see
from app.delivery.intel import code_common as cc
from app.delivery.intel import operations_common as oc
from app.delivery.intel.operations import GROUP, ReleaseParams, pick_release, release_intelligence
from app.delivery.models import (DiBuild, DiBuildArtifact, DiCodeChange, DiDeployment, DiDeploymentApproval, DiFeatureFlag, DiPeriod, DiQualityMeasure,
                                 DiTestCase, DiTestRun, DiUatSignoff, DiWorkItem, utcnow)
from app.pipeline.engine import audit

C = I.Col
_L = ("platform", "tenant", "business_unit", "project")
config.register(config.Key("flags.stale_days", "A temporary feature flag is stale after this many days unchanged", "int", 30, _L, "Feature flags",
                           minimum=1, maximum=3650,
                           help="Stale: on at 100% in production, or off in every environment, for longer than this. Such a flag can be removed from the code."))

REMOVED = "removed-upstream"
LD_TAG = "launchdarkly:"
RECENT_DAYS = 7
FEATURE_KINDS = ("story", "feature", "requirement", "user_story")
FIX_KINDS = ("bug", "defect")


# ============================================================================ helpers

def _envs(db: Session, tenant_id: str, project_id: str, more: list[str] = ()) -> list[str]:
    """Environment names in promotion order: the project's (oc.environments), then any other name met in the records, placed by its kind."""
    known = [(e.position, e.name) for e in oc.environments(db, tenant_id, project_id)]
    have = {n for _, n in known}
    extra = [(oc.guess_position(n, 0), n) for n in dict.fromkeys(more) if n and n not in have]
    return [n for _, n in sorted(known + extra)]


def _target(db: Session, tenant_id: str, project_id: str, asked: str) -> str:
    """The environment asked for, else the project's production environment, else "production"."""
    if asked:
        return asked
    envs = oc.environments(db, tenant_id, project_id)
    return next((e.name for e in envs if e.kind == "production"), "production")


def _removed(f: DiFeatureFlag) -> bool:
    return REMOVED in (f.tags or [])


def _state(f: DiFeatureFlag | None) -> str:
    """on, on 25%, off, removed, or – when the flag does not exist in that environment."""
    if f is None:
        return "–"
    if _removed(f):
        return "removed"
    if not f.on:
        return "off"
    return "on" if f.rollout is None or f.rollout >= 1 else f"on {round(f.rollout * 100)}%"


def _full_on(f: DiFeatureFlag) -> bool:
    return f.on and not _removed(f) and (f.rollout is None or f.rollout >= 1)


def _changed(f: DiFeatureFlag) -> datetime:
    return oc.aware(f.changed_at or f.created_at_source or f.observed_at)


def _same_sha(a: str, b: str) -> bool:
    a, b = (a or "").lower(), (b or "").lower()
    return len(a) >= 7 and len(b) >= 7 and (a.startswith(b) or b.startswith(a))


def _shown_tags(tags: list) -> list[str]:
    return [t for t in tags or [] if not str(t).startswith(LD_TAG) and t != REMOVED]


# ============================================================================ the facts of a release (shared by the dossier and the notes)

def facts(ctx: I.Ctx, rel: DiPeriod, target: str) -> dict:
    """Everything the dossier and the release notes say about a release, read once."""
    db, pid, tid = ctx.db, ctx.project_id, ctx.tenant_id
    items = list(db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == pid, DiWorkItem.release_id == rel.id, DiWorkItem.archived.is_(False))
                            .order_by(DiWorkItem.key)))
    work = [i for i in items if i.kind != "epic"]
    ids = {i.id for i in items}
    keys = {i.key.upper(): i for i in items}

    # code: pull requests, commits and branches naming an item of the release
    code = [x for x in db.scalars(select(DiCodeChange).where(DiCodeChange.project_id == pid).order_by(DiCodeChange.opened_at))
            if keys.keys() & {k.upper() for k in x.item_keys or []}]
    prs = [x for x in code if x.kind == "pull_request" and x.status != "closed"]
    commits = [x for x in code if x.kind == "commit"]
    branches = {x.branch for x in prs if x.branch} | {x.ref for x in code if x.kind == "branch"}

    # builds and artifacts of those commits and branches
    builds = [b for b in db.scalars(select(DiBuild).where(DiBuild.project_id == pid).order_by(DiBuild.started_at))
              if any(_same_sha(b.commit_sha, c.ref) for c in commits) or (b.branch and b.branch in branches)]
    bids = {b.id for b in builds}
    artifacts = [a for a in db.scalars(select(DiBuildArtifact).where(DiBuildArtifact.project_id == pid).order_by(DiBuildArtifact.built_at))
                 if a.build_id in bids or any(_same_sha(a.commit_sha, c.ref) for c in commits) or any(_same_sha(a.commit_sha, b.commit_sha) for b in builds)]

    # tests: the latest run of each case of the release
    cases = {c.id: c for c in db.scalars(select(DiTestCase).where(DiTestCase.project_id == pid, DiTestCase.item_id.in_(ids), DiTestCase.archived.is_(False)))} if ids else {}
    q = select(DiTestRun).where(DiTestRun.project_id == pid)
    q = q.where(or_(DiTestRun.release_id == rel.id, (DiTestRun.case_id.in_(list(cases)) & DiTestRun.release_id.is_(None)))) if cases else q.where(DiTestRun.release_id == rel.id)
    last: dict[str, DiTestRun] = {}
    for r in db.scalars(q.order_by(DiTestRun.executed_on, DiTestRun.created_at)):
        last[r.case_id] = r
    missing = [cid for cid in last if cid not in cases]
    if missing:
        cases.update({c.id: c for c in db.scalars(select(DiTestCase).where(DiTestCase.id.in_(missing)))})
    not_run = [c for c in cases.values() if c.id not in last]

    signs = list(db.scalars(select(DiUatSignoff).where(DiUatSignoff.release_id == rel.id).order_by(DiUatSignoff.stakeholder)))

    # security
    from app.delivery.intel import pipeline_security as ps
    try:
        sec_gate = ps.release_gate(db, tid, pid, rel)
    except Exception:          # noqa: BLE001  a missing setting must not stop the dossier
        sec_gate = None
    sec_open = [f for f in ps._scope(db, pid, rel) if f.status == "open"]

    # code quality
    def measure(metric: str):
        m = db.scalar(select(DiQualityMeasure).where(DiQualityMeasure.project_id == pid, DiQualityMeasure.release_id == rel.id, DiQualityMeasure.metric == metric)
                      .order_by(DiQualityMeasure.measured_at.desc()).limit(1))
        return m or db.scalar(select(DiQualityMeasure).where(DiQualityMeasure.project_id == pid, DiQualityMeasure.metric == metric)
                              .order_by(DiQualityMeasure.measured_at.desc()).limit(1))
    sonar_gate, coverage = measure("quality_gate"), measure("coverage")

    # deployments and approvals
    deps = list(db.scalars(select(DiDeployment).where(DiDeployment.project_id == pid).order_by(DiDeployment.deployed_at, DiDeployment.id)))
    mine = [d for d in deps if d.release_id == rel.id]
    ok_mine = [d for d in mine if d.status == "succeeded"]
    version = (ok_mine[-1].version if ok_mine else mine[-1].version if mine else "") or ""
    approvals = list(db.scalars(select(DiDeploymentApproval).where(DiDeploymentApproval.project_id == pid, DiDeploymentApproval.release_id == rel.id)
                                .order_by(DiDeploymentApproval.requested_at)))

    # flags of the release's items
    flags = [f for f in db.scalars(select(DiFeatureFlag).where(DiFeatureFlag.project_id == pid).order_by(DiFeatureFlag.key, DiFeatureFlag.environment))
             if keys.keys() & {k.upper() for k in f.item_keys or []}]
    env_order = _envs(db, tid, pid, [d.environment for d in deps] + [f.environment for f in flags] + [target])
    return {"rel": rel, "items": items, "work": work, "ids": ids, "keys": keys, "code": code, "prs": prs, "commits": commits, "builds": builds,
            "artifacts": artifacts, "cases": cases, "last": last, "not_run": not_run, "signs": signs, "sec_gate": sec_gate, "sec_open": sec_open,
            "sonar_gate": sonar_gate, "coverage": coverage, "deps": deps, "mine": mine, "version": version, "approvals": approvals, "flags": flags,
            "envs": env_order, "target": target}


def _kind_part(kind: str) -> str:
    k = kind.lower()
    return "features" if k in FEATURE_KINDS else "fixes" if k in FIX_KINDS else "improvements"


def _dark(fx: dict) -> dict[str, list[DiFeatureFlag]]:
    """Items of the release with a flag that is off, removed or missing in the target environment: item key → those flags."""
    by_key: dict[str, dict[str, DiFeatureFlag]] = defaultdict(dict)
    for f in fx["flags"]:
        by_key[f.key][f.environment] = f
    out: dict[str, list[DiFeatureFlag]] = defaultdict(list)
    for envs in by_key.values():
        t = envs.get(fx["target"])
        if t is not None and t.on and not _removed(t):
            continue
        anyone = t or next(iter(envs.values()))
        for k in anyone.item_keys or []:
            if k.upper() in fx["keys"]:
                out[k.upper()].append(anyone)
    return out


def _rollback_rows(ctx: I.Ctx, rel: DiPeriod) -> list[dict]:
    """The rollback targets of Release intelligence (not worked out again here)."""
    try:
        r = release_intelligence(ctx, ReleaseParams(release_id=rel.id))
    except HTTPException:
        return []
    return next((s.rows for s in r.sections if s.key == "rollback"), [])


def _api_changes(db: Session, pid: str, keys: set[str], prs: list[DiCodeChange]) -> list[list] | None:
    """API changes the Documentation Pipeline found (impact checks and update proposals of this workspace) for a pull request or item of the
    release: [[api, change, found in]]. None when continuous documentation is not installed or cannot be read."""
    try:
        from app.docops.models import DocCheck, DocProposal
    except ImportError:
        return None
    refs = {f"{x.repo}#{x.ref}".lower() for x in prs} | {k.lower() for k in keys}

    def names(text: str) -> bool:
        t = (text or "").lower()
        return any(r in t for r in refs)
    got: dict[tuple[str, str], set[str]] = defaultdict(set)
    try:
        for c in db.scalars(select(DocCheck).where(DocCheck.workspace_id == pid, DocCheck.kind == "impact").order_by(DocCheck.created_at.desc()).limit(500)):
            if names(c.target) or names(c.summary):
                for a in (c.result or {}).get("apis", []) or []:
                    got[(str(a.get("api", "")), str(a.get("change", "changed")))].add(c.target or "impact check")
        for p in db.scalars(select(DocProposal).where(DocProposal.workspace_id == pid).order_by(DocProposal.created_at.desc()).limit(500)):
            if names(p.source_ref) or names(p.title):
                for a in (p.impact or {}).get("apis", []) or []:
                    got[(str(a.get("api", "")), str(a.get("change", "changed")))].add(p.source_ref or p.title)
    except Exception:          # noqa: BLE001  the optional part must never break the notes
        db.rollback()
        return None
    return [[api, ch, sorted(src)] for (api, ch), src in sorted(got.items()) if api]


# ============================================================================ release notes

def _cell(v) -> str:
    if isinstance(v, list):
        v = ", ".join(str(x) for x in v if x) or "–"
    return str(v if v not in (None, "") else "–").replace("|", "/").replace("\n", " ")


def _table(head: list[str], rows: list[list]) -> list[str]:
    return ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(_cell(c) for c in r) + " |" for r in rows] + [""]


def notes_lines(ctx: I.Ctx, fx: dict) -> list[tuple[str, str]]:
    """The release notes as (part, entry) pairs, by rule: the same content as the Markdown, for the dossier's table."""
    out: list[tuple[str, str]] = []
    done = [i for i in fx["work"] if i.status == "done"]
    for part, title in (("features", "New feature"), ("fixes", "Fix"), ("improvements", "Improvement")):
        out += [(title, f"{i.key} {i.title}") for i in done if _kind_part(i.kind) == part]
    out += [("Known issue", f"{i.key} {i.title} ({i.priority or 'no priority'}, {GROUP.get(i.status, i.status)})")
            for i in fx["work"] if i.kind.lower() in FIX_KINDS and i.status not in ("done", "cancelled")]
    for k, fl in sorted(_dark(fx).items()):
        out.append(("Feature flag", f"{k} is behind {fl[0].key}, off in {fx['target']} (dark launch)"))
    return out


def notes_markdown(ctx: I.Ctx, fx: dict) -> str:
    """Rule-based release notes in Markdown. Every line comes from a record; nothing is written by a model."""
    rel, target = fx["rel"], fx["target"]
    work = fx["work"]
    done = [i for i in work if i.status == "done"]
    when = " to ".join(d.isoformat() for d in (rel.starts_on, rel.ends_on) if d)
    md = [f"# Release notes: {rel.name}", "",
          f"Status {rel.status}" + (f", {when}" if when else "") + (f", version {fx['version']}" if fx["version"] else "") + f"; target environment {target}.",
          "", "Written by rules from the records of Delivery Intelligence; nothing here is written by a model.", ""]

    def items_part(title: str, rows: list[DiWorkItem], empty: str) -> None:
        nonlocal md
        md += [f"## {title}", ""]
        md += [f"- **{i.key}** {i.title}" + (f" ({i.module})" if i.module else "") for i in rows] or [empty]
        md.append("")
    items_part("New features", [i for i in done if _kind_part(i.kind) == "features"], "No new feature is done in this release.")
    items_part("Fixes", [i for i in done if _kind_part(i.kind) == "fixes"], "No fix is done in this release.")
    items_part("Improvements", [i for i in done if _kind_part(i.kind) == "improvements"], "No other change is done in this release.")

    known = [i for i in work if i.kind.lower() in FIX_KINDS and i.status not in ("done", "cancelled")]
    md += ["## Known issues", ""]
    md += _table(["Bug", "Title", "Priority", "Status"], [[i.key, i.title, i.priority, GROUP.get(i.status, i.status)] for i in known]) if known else \
        ["No open bug is in this release.", ""]
    rest = [i for i in work if i.kind.lower() not in FIX_KINDS and i.status not in ("done", "cancelled")]
    if rest:
        md += ["## Not finished", "", "In the release but not done; they are not part of these notes until they are.", ""]
        md += _table(["Item", "Kind", "Title", "Status"], [[i.key, i.kind, i.title, GROUP.get(i.status, i.status)] for i in rest])

    api = _api_changes(ctx.db, ctx.project_id, set(fx["keys"]), fx["prs"])
    if api:
        md += ["## API changes", "", "Found by the Documentation Pipeline's impact checks and update proposals for pull requests or items of this release.", ""]
        md += _table(["API", "Change", "Found in"], [[f"`{a}`", ch, src] for a, ch, src in api])

    md += ["## Feature flags", ""]
    by_key: dict[str, dict[str, DiFeatureFlag]] = defaultdict(dict)
    for f in fx["flags"]:
        by_key[f.key][f.environment] = f
    if by_key:
        envs = [e for e in fx["envs"] if any(e in v for v in by_key.values())]
        dark = _dark(fx)
        md += _table(["Flag", "Items", *envs], [[k, sorted({x.upper() for f in v.values() for x in f.item_keys or []} & set(fx["keys"])),
                                                  *[_state(v.get(e)) for e in envs]] for k, v in sorted(by_key.items())])
        if dark:
            md += [f"Dark launch in {target}: " + "; ".join(f"{k} (flag {fl[0].key})" for k, fl in sorted(dark.items())) +
                   ". The code is deployed but the flag is off there; switching it on is a decision of the product owner, made in LaunchDarkly.", ""]
    else:
        md += ["No feature flag names an item of this release.", ""]

    md += ["## Deployment", ""]
    per_env = []
    for e in fx["envs"]:
        ds = [d for d in fx["mine"] if d.environment == e]
        if ds:
            d = ds[-1]
            per_env.append([e, d.version, {"rolled_back": "rolled back"}.get(d.status, d.status), oc.iso(d.deployed_at)])
    if per_env:
        md += _table(["Environment", "Version of this release", "Last deployment", "When"], per_env)
    else:
        md += ["No deployment of this release is recorded yet.", ""]
    version = fx["version"] or "the release's version"
    appr = [a for a in fx["approvals"] if a.environment == target]
    md += [f"1. Check the verdict of the release dossier for {target} (DevOps and release → Release readiness and notes).",
           f"2. Deploy {version} to {target} through the pipeline only after its deployment approval"
           + (f" (latest: {appr[-1].status} by {appr[-1].decided_by or appr[-1].requested_by})" if appr else "") + "; the platform itself never deploys.",
           "3. Switch on the flags of dark-launched items in LaunchDarkly when the product owner decides." if _dark(fx) else
           "3. No item of this release waits behind a flag that is off in the target.", ""]

    md += ["## Rollback", ""]
    rb = _rollback_rows(ctx, rel)
    if rb:
        md += _table(["Environment", "Release version", "Status", "Roll back to (last good version)"],
                     [[r["environment"], r["version"], r["status"], r["target"] or "no earlier good version recorded"] for r in rb])
        md += ["Redeploy the last good version through the pipeline; feature flags of the release can be switched off first. "
               "The rollback targets are those of Release intelligence.", ""]
    else:
        cur = [d for d in fx["deps"] if d.environment == target and d.status == "succeeded" and d.release_id != rel.id]
        md += [f"Nothing of this release is deployed yet. The last good version in {target} is {cur[-1].version}: roll back to it if a deployment fails."
               if cur else f"No deployment of this release is recorded and no earlier good version is known in {target}.", ""]

    people = {i.assignee for i in done if i.assignee} | {x.author for x in fx["code"] if x.author and (x.kind == "commit" or x.status == "merged")}
    md += ["## Contributors", "", f"{len(people)} contributor(s): people assigned to done items and authors of merged pull requests and commits "
           "(a count only).", ""]
    return "\n".join(md)


# ============================================================================ 1. release dossier

class DossierParams(BaseModel):
    release_id: str = Field(default="", max_length=36, description="The release; empty: the running one, else the next planned")
    environment: str = Field(default="", max_length=40, description="The target environment; empty: production")


def release_dossier(ctx: I.Ctx, p: DossierParams) -> I.Report:
    db, pid = ctx.db, ctx.project_id
    rel = pick_release(db, pid, p.release_id, ctx.today)
    target = _target(db, ctx.tenant_id, pid, p.environment)
    fx = facts(ctx, rel, target)
    work, keys, prs, last = fx["work"], fx["keys"], fx["prs"], fx["last"]
    live = [i for i in work if i.status != "cancelled"]
    done = [i for i in live if i.status == "done"]
    open_items = [i for i in live if i.status != "done"]
    reasons: list[str] = []
    findings: list[I.Note] = []

    # scope
    by_kind: dict[str, Counter] = defaultdict(Counter)
    for i in fx["items"]:
        by_kind[i.kind][GROUP.get(i.status, "in progress")] += 1
    scope_rows = [{"kind": k, "items": sum(c.values()), "todo": c["to do"], "progress": c["in progress"], "blocked": c["blocked"], "done": c["done"],
                   "cancelled": c["cancelled"]} for k, c in sorted(by_kind.items())]
    item_rows = [{"key": i.key, "kind": i.kind, "title": i.title, "status": GROUP.get(i.status, i.status), "assignee": i.assignee or None,
                  "done": "yes" if i.status == "done" else "no"} for i in work]

    # code
    open_prs = [x for x in prs if x.status in ("open", "draft")]
    merged = [x for x in prs if x.status == "merged"]
    code_rows = [{"kind": x.kind.replace("_", " "), "repo": x.repo, "ref": x.ref[:12] if x.kind == "commit" else x.ref, "title": x.title,
                  "items": sorted({k.upper() for k in x.item_keys or []} & set(keys)), "status": x.status,
                  "merged": "yes" if x.status == "merged" or x.kind == "commit" else "no", "url": x.url or None}
                 for x in fx["code"] if x.kind == "commit" or (x.kind == "pull_request" and x.status != "closed")]
    repos = sorted({x.repo for x in fx["code"] if x.repo})
    for x in open_prs:
        reasons.append(f"Pull request {x.repo}#{x.ref} ({', '.join(x.item_keys or [])}) is {x.status}, not merged.")

    # builds and artifacts
    build_rows = [{"pipeline": b.pipeline, "repo": b.repo, "branch": b.branch, "commit": b.commit_sha[:12], "status": b.status,
                   "at": oc.iso(b.started_at), "url": b.url or None} for b in reversed(fx["builds"])]
    art_rows = [{"name": a.name, "version": a.version, "service": a.service or None, "commit": a.commit_sha[:12] or None, "digest": a.digest[:19] or None,
                 "at": oc.iso(a.built_at)} for a in reversed(fx["artifacts"])]

    # tests
    counts: dict[str, Counter] = {"manual": Counter(), "automated": Counter()}
    for r in last.values():
        counts["manual" if r.source == "manual" else "automated"][r.result] += 1
    test_rows = []
    for kind, c in counts.items():
        ran = sum(c.values())
        if ran:
            test_rows.append({"kind": kind, "cases": ran, "passed": c["passed"], "failed": c["failed"], "blocked": c["blocked"], "skipped": c["skipped"],
                              "rate": I.ratio(c["passed"], ran - c["skipped"])})
    if fx["not_run"]:
        test_rows.append({"kind": "not run", "cases": len(fx["not_run"]), "passed": 0, "failed": 0, "blocked": 0, "skipped": 0, "rate": None})
    counted = [r for r in last.values() if r.result != "skipped"]
    rate = I.ratio(sum(1 for r in counted if r.result == "passed"), len(counted))
    failing = [(fx["cases"][cid], r) for cid, r in last.items() if r.result in ("failed", "blocked") and cid in fx["cases"]]
    item_of = {i.id: i.key for i in fx["items"]}
    fail_rows = [{"case": c.key, "title": c.title, "item": item_of.get(c.item_id or "", None), "result": r.result, "on": r.executed_on.isoformat(),
                  "source": r.source, "env": r.environment} for c, r in failing]
    for c, r in failing:
        reasons.append(f"Test {c.key} ({c.title}) last {r.result} on {r.executed_on:%Y-%m-%d} ({r.source}).")
    if fx["not_run"]:
        findings.append(I.Note(statement=f"{len(fx['not_run'])} test case(s) of the release's items have not been run: "
                                         + ", ".join(c.key for c in fx["not_run"][:10]) + ".", severity="warning", ref=f"period:{rel.id}", ref_text=rel.name))

    # UAT
    uat_rows = [{"stakeholder": s.stakeholder, "status": s.status, "by": s.decided_by, "at": oc.iso(s.decided_at), "note": s.note or None} for s in fx["signs"]]
    for s in fx["signs"]:
        if s.status != "approved":
            reasons.append(f"UAT of {s.stakeholder} is {s.status}.")

    # security
    sg = fx["sec_gate"]
    sec_rows = [{"id": f.identifier or f.title[:60], "severity": f.severity, "title": f.title, "where": f.package or f.component or None,
                 "found": f.found_on.isoformat(), "tool": f.tool} for f in sorted(fx["sec_open"], key=lambda f: (["critical", "high", "medium", "low"].index(f.severity)
                                                                                                                 if f.severity in ("critical", "high", "medium", "low") else 9, f.found_on))]

    # code quality
    sq = fx["sonar_gate"]
    pr_gates = Counter(str((x.quality or {}).get("gate") or "not analysed") for x in prs)
    quality_rows = [{"what": "SonarQube quality gate (latest)", "value": ("passed" if sq.value >= 1 else "failed") if sq else "no figure",
                     "source": f"{sq.source}, {oc.iso(sq.measured_at)}" + (", this release" if sq.release_id == rel.id else ", the project") if sq else None},
                    {"what": "Coverage (latest)", "value": f"{fx['coverage'].value:g}%" if fx["coverage"] else "no figure",
                     "source": f"{fx['coverage'].source}, {oc.iso(fx['coverage'].measured_at)}" if fx["coverage"] else None},
                    {"what": "Quality gates of the release's pull requests", "value": ", ".join(f"{k}: {n}" for k, n in sorted(pr_gates.items())) or "no pull requests",
                     "source": "SonarQube pull request analysis"}]
    if sq is not None and sq.value < 1:
        reasons.append("SonarQube's latest quality gate failed.")

    # deployment readiness
    g = qa.gates(db, ctx.tenant_id, pid, rel)
    gate_rows = [{"gate": x["title"], "value": x["value"] if not isinstance(x["value"], float) else round(x["value"], 3), "need": x["need"],
                  "status": "passed" if x["passed"] else "failed", "how": x["how"]} for x in g["gates"]]
    for x in g["gates"]:
        if not x["passed"]:
            reasons.append(f"Gate not met: {x['title']} ({x['how']}).")
    if sg is not None and not sg["passed"] and not any(x["key"] == "security" for x in g["gates"]):
        reasons.append(f"Security gate not met: {sg['how']}.")
    envs = fx["envs"]
    before = envs[:envs.index(target)] if target in envs else []
    env_rows = []
    for e in envs:
        ds = [d for d in fx["mine"] if d.environment == e]
        ok = [d for d in ds if d.status == "succeeded"]
        role = "target" if e == target else "before the target" if e in before else "after the target"
        env_rows.append({"environment": e, "role": role, "succeeded": "yes" if ok else "no", "version": ok[-1].version if ok else (ds[-1].version if ds else None),
                         "last": {"rolled_back": "rolled back"}.get(ds[-1].status, ds[-1].status) if ds else None, "at": oc.iso(ds[-1].deployed_at) if ds else None})
    no_ok = [r["environment"] for r in env_rows if r["role"] == "before the target" and r["succeeded"] == "no"]
    if before and before[-1] in no_ok:
        reasons.append(f"The release has no successful deployment in {before[-1]}, the environment before {target}.")
    if [e for e in no_ok if e != (before[-1] if before else None)]:
        findings.append(I.Note(statement=f"No successful deployment of {rel.name} in: {', '.join(e for e in no_ok if e != before[-1])}.", severity="info",
                               ref=f"period:{rel.id}", ref_text=rel.name))
    appr_rows = [{"environment": a.environment, "service": a.service or None, "version": a.version, "status": a.status, "by": a.decided_by or a.requested_by,
                  "at": oc.iso(a.decided_at or a.requested_at), "target": "yes" if a.environment == target else "no"} for a in fx["approvals"]]
    t_appr = [a for a in fx["approvals"] if a.environment == target]
    if t_appr and t_appr[-1].status in ("requested", "rejected"):
        reasons.append(f"The deployment approval for {target} is {t_appr[-1].status}.")

    # feature flags
    by_key: dict[str, dict[str, DiFeatureFlag]] = defaultdict(dict)
    for f in fx["flags"]:
        by_key[f.key][f.environment] = f
    f_envs = [e for e in envs if any(e in v for v in by_key.values())]
    dark = _dark(fx)
    flag_rows = []
    for k, v in sorted(by_key.items()):
        row = {"flag": k, "items": sorted({x.upper() for f in v.values() for x in f.item_keys or []} & set(keys)), "target": _state(v.get(target)),
               "dark": "yes" if any(k == fl.key for fls in dark.values() for fl in fls) else "no"}
        row.update({f"env_{n}": _state(v.get(e)) for n, e in enumerate(f_envs)})
        flag_rows.append(row)

    # findings, verdict
    for i in open_items[:10]:
        findings.append(I.Note(statement=f"{i.key} ({i.kind}) is {GROUP.get(i.status, i.status)}, not done.", severity="warning", ref=f"work_item:{i.id}", ref_text=i.key))
    for x in open_prs[:10]:
        findings.append(I.Note(statement=f"Pull request {x.repo}#{x.ref} is {x.status}, not merged.", severity="warning", ref=f"code_change:{x.id}", ref_text=f"{x.repo}#{x.ref}"))
    for k, fl in sorted(dark.items()):
        findings.append(I.Note(statement=f"{k} is a dark launch: its flag {fl[0].key} is {_state(by_key[fl[0].key].get(target)) if by_key[fl[0].key].get(target) else 'missing'} in {target}.",
                               severity="info", ref=f"feature_flag:{fl[0].id}", ref_text=fl[0].key))
    ready = not reasons
    for r in reasons:
        findings.insert(0, I.Note(statement=r, severity="problem", ref=f"period:{rel.id}", ref_text=rel.name))

    proposals: list[Proposal] = []

    def advise(title: str, summary: str, payload: dict, ev: list[Evidence]) -> None:
        proposals.append(Proposal(action="advice", title=title, summary=summary, risk="low", payload={"release_id": rel.id, **payload},
                                  evidence=[Evidence(ref=f"period:{rel.id}", text=rel.name)] + ev[:8]))
    if open_items:
        advise(f"Finish or move the open items of {rel.name}", f"{len(open_items)} item(s) are not done: {', '.join(i.key for i in open_items[:10])}. "
               "Finish them before the release, or move them to a later release.", {"items": [i.key for i in open_items]},
               [Evidence(ref=f"work_item:{i.id}", text=i.key) for i in open_items])
    if open_prs:
        advise(f"Review and merge the open pull requests of {rel.name}", "Not merged: " + ", ".join(f"{x.repo}#{x.ref}" for x in open_prs[:10]) +
               ". Merging stays a developer's decision.", {"pull_requests": [f"{x.repo}#{x.ref}" for x in open_prs]},
               [Evidence(ref=f"code_change:{x.id}", text=f"{x.repo}#{x.ref}") for x in open_prs])
    pending = [s for s in fx["signs"] if s.status != "approved"]
    if pending:
        advise(f"Ask for the UAT sign-off of {rel.name}", "Waiting: " + ", ".join(f"{s.stakeholder} ({s.status})" for s in pending) + ".",
               {"stakeholders": [s.stakeholder for s in pending]}, [])
    if failing:
        advise(f"Fix or retest the failing tests of {rel.name}", "Latest run failed or blocked: " + ", ".join(c.key for c, _ in failing[:10]) + ".",
               {"cases": [c.key for c, _ in failing]}, [Evidence(ref=f"test_case:{c.id}", text=c.key) for c, _ in failing])
    if dark:
        advise(f"Decide when to switch on the flags of {rel.name} in {target}", "Dark launches: " + "; ".join(f"{k} behind {fl[0].key}" for k, fl in sorted(dark.items())) +
               ". Switching a flag on is done by a person in LaunchDarkly; the platform never switches flags.",
               {"flags": sorted({fl[0].key for fl in dark.values()}), "environment": target},
               [Evidence(ref=f"feature_flag:{fl[0].id}", text=fl[0].key) for fl in dark.values()])

    # the notes, as a table
    note_rows = [{"part": a, "entry": b} for a, b in notes_lines(ctx, fx)]
    n_merged = len(merged)
    n_uat_ok = sum(1 for s in fx["signs"] if s.status == "approved")
    notes = ["The risk score and the rollback targets are those of Release intelligence (release_intelligence); they are not repeated here.",
             f"The full release notes: GET …/delivery/releases/{rel.id}/notes.md (Download release notes)."]
    if not fx["code"]:
        notes.append("No pull request, commit or branch names an item of this release: bring code in with a code connector (GitHub, GitLab or Bitbucket code).")
    if not fx["flags"]:
        notes.append("No feature flag names an item of this release (connector LaunchDarkly, or none of the flags name a story).")
    if not fx["builds"]:
        notes.append("No build is recorded for the release's commits or branches.")
    records = len(fx["items"]) + len(fx["code"]) + len(last) + len(fx["signs"]) + len(fx["mine"]) + len(fx["flags"]) + len(fx["builds"])
    verdict = "ready" if ready else "not ready"
    summary = (f"{rel.name} for {target}: {verdict}" + (f" ({len(reasons)} reason(s))" if reasons else "") + f". {len(done)} of {len(live)} items done, "
               f"{n_merged} of {len(prs)} pull requests merged, tests {I.pct(rate)} passed, UAT {n_uat_ok} of {len(fx['signs'])} approved"
               + (f", {len(dark)} dark launch(es)" if dark else "") + ".")
    sev_cols = [C(key="id", label="Finding"), C(key="severity", label="Severity", format="status"), C(key="title", label="Title"), C(key="where", label="Package or component"),
                C(key="found", label="Found", format="date"), C(key="tool", label="Tool")]
    return I.Report(
        summary=summary, records=records,
        scope={"release": rel.name, "release_id": rel.id, "environment": target, "version": fx["version"] or None, "status": rel.status},
        options={"release_id": I.period_options(db, pid, ("release",)), "environment": [{"value": e, "label": e} for e in envs]},
        tiles=[I.Tile(key="verdict", label="Verdict", value=verdict, format="status", tone="good" if ready else "bad",
                      hint=f"{len(reasons)} reason(s) against" if reasons else f"for {target}",
                      formula="ready when no gate fails, every pull request naming an item is merged, no latest test run failed, every UAT verdict is "
                              "approved, SonarQube's gate passes, the release succeeded in the environment before the target and no approval for it waits or was rejected"),
               I.Tile(key="done_share", label="Items done", value=I.ratio(len(done), len(live)), format="pct", hint=f"{len(done)} of {len(live)}",
                      formula="items of the release (not epics) that are done ÷ those not cancelled"),
               I.Tile(key="prs_merged", label="Pull requests merged", value=n_merged, hint=f"of {len(prs)}", tone="good" if prs and not open_prs else "warn" if open_prs else "",
                      formula="pull requests naming an item of the release that are merged; closed unmerged ones are left out"),
               I.Tile(key="test_pass_rate", label="Tests passed", value=rate, format="pct", hint=f"{len(failing)} failing, {len(fx['not_run'])} not run",
                      formula="latest run of each case of the release: passed ÷ (run − skipped)", tone="bad" if failing else "good" if rate else ""),
               I.Tile(key="uat_approved", label="UAT approved", value=n_uat_ok, hint=f"of {len(fx['signs'])}", tone="good" if fx["signs"] and not pending else "warn" if pending else "",
                      formula="stakeholders whose UAT verdict is approved"),
               I.Tile(key="dark_launches", label="Dark launches", value=len(dark), hint=f"flag off in {target}",
                      formula="items of the release with a flag that is off, removed or missing in the target environment")],
        sections=[
            I.Section(key="scope", title="Scope by kind", columns=[C(key="kind", label="Kind"), C(key="items", label="Items", format="num"), C(key="todo", label="To do", format="num"),
                      C(key="progress", label="In progress", format="num"), C(key="blocked", label="Blocked", format="num"), C(key="done", label="Done", format="num"),
                      C(key="cancelled", label="Cancelled", format="num")], rows=scope_rows, empty="No items are in this release.", ask=r"scope|kind|what('s| is) in"),
            I.Section(key="items", title="Included items", columns=[C(key="key", label="Item"), C(key="kind", label="Kind"), C(key="title", label="Title"),
                      C(key="status", label="Status", format="status"), C(key="assignee", label="Assignee"), C(key="done", label="Done")],
                      rows=item_rows, empty="No items are in this release.", ask=r"\b(stor(y|ies)|items?|included)\b(?!.*\b(dark|flags?)\b)"),
            I.Section(key="code", title="Pull requests and commits", description=f"Repositories: {', '.join(repos) or 'none'}.",
                      columns=[C(key="kind", label="Kind"), C(key="repo", label="Repository"), C(key="ref", label="Ref"), C(key="title", label="Title"),
                               C(key="items", label="Items", format="list"), C(key="status", label="Status", format="status"), C(key="merged", label="Merged"),
                               C(key="url", label="Link", format="link")],
                      rows=code_rows, empty="No pull request or commit names an item of this release.", ask=r"pull requests?|\bprs?\b|commits?|merged|repos?"),
            I.Section(key="builds", title="Builds", columns=[C(key="pipeline", label="Pipeline"), C(key="repo", label="Repository"), C(key="branch", label="Branch"),
                      C(key="commit", label="Commit"), C(key="status", label="Status", format="status"), C(key="at", label="Started", format="datetime"), C(key="url", label="Link", format="link")],
                      rows=build_rows, empty="No build is recorded for the release's commits or branches.", ask=r"builds?"),
            I.Section(key="artifacts", title="Artifacts", columns=[C(key="name", label="Artifact"), C(key="version", label="Version"), C(key="service", label="Service"),
                      C(key="commit", label="Commit"), C(key="digest", label="Digest"), C(key="at", label="Built", format="datetime")],
                      rows=art_rows, empty="No artifact is recorded for the release's builds or commits.", ask=r"artifacts?|images?"),
            I.Section(key="tests", title="Test execution", description="The latest run of each test case of the release or of its items.",
                      columns=[C(key="kind", label="Runs"), C(key="cases", label="Cases", format="num"), C(key="passed", label="Passed", format="num"),
                               C(key="failed", label="Failed", format="num"), C(key="blocked", label="Blocked", format="num"), C(key="skipped", label="Skipped", format="num"),
                               C(key="rate", label="Pass rate", format="pct")], rows=test_rows, empty="No test results for this release.", ask=r"tests?|pass rate|automat"),
            I.Section(key="failing", title="Failing tests", columns=[C(key="case", label="Case"), C(key="title", label="Title"), C(key="item", label="Item"),
                      C(key="result", label="Result", format="status"), C(key="on", label="On", format="date"), C(key="source", label="Source"), C(key="env", label="Environment")],
                      rows=fail_rows, empty="No latest run failed or was blocked.", ask=r"fail"),
            I.Section(key="uat", title="UAT approvals", columns=[C(key="stakeholder", label="Stakeholder"), C(key="status", label="Verdict", format="status"),
                      C(key="by", label="Decided by"), C(key="at", label="When", format="datetime"), C(key="note", label="Note")],
                      rows=uat_rows, empty="No UAT stakeholder is named for this release.", ask=r"uat|sign-?off|accept"),
            I.Section(key="security", title="Security checks",
                      description=(f"Security gate: {'passed' if sg['passed'] else 'failed'} ({sg['how']})." if sg else "The security gate could not be worked out."),
                      columns=sev_cols, rows=sec_rows, empty="No open security finding for this release.", ask=r"secur|vulnerab|cve"),
            I.Section(key="quality", title="Code quality", columns=[C(key="what", label="What"), C(key="value", label="Value"), C(key="source", label="Source")],
                      rows=quality_rows, ask=r"quality|sonar|coverage"),
            I.Section(key="gates", title="Readiness gates", description="The same gates as Release readiness.",
                      columns=[C(key="gate", label="Gate"), C(key="value", label="Value"), C(key="need", label="Needed"), C(key="status", label="Status", format="status"),
                               C(key="how", label="How")], rows=gate_rows, ask=r"gates?|ready|readiness"),
            I.Section(key="environments", title="Deployment readiness by environment",
                      description=f"Successful deployments of {rel.name} in each environment, in promotion order; the target is {target}.",
                      columns=[C(key="environment", label="Environment"), C(key="role", label="Role"), C(key="succeeded", label="Succeeded"), C(key="version", label="Version"),
                               C(key="last", label="Last deployment", format="status"), C(key="at", label="When", format="datetime")],
                      rows=env_rows, empty="No environments are known.", ask=r"deploy|environment|staging|production"),
            I.Section(key="approvals", title="Deployment approvals", columns=[C(key="environment", label="Environment"), C(key="service", label="Service"),
                      C(key="version", label="Version"), C(key="status", label="Status", format="status"), C(key="by", label="By"), C(key="at", label="When", format="datetime"),
                      C(key="target", label="Target")], rows=appr_rows, empty="No deployment approval is asked for this release.", ask=r"approv"),
            I.Section(key="flags", title="Feature flags", description=f"Flags naming an item of the release; dark launch: off, removed or missing in {target}.",
                      columns=[C(key="flag", label="Flag"), C(key="items", label="Items", format="list"), *[C(key=f"env_{n}", label=e) for n, e in enumerate(f_envs)],
                               C(key="dark", label="Dark launch")],
                      rows=flag_rows, empty="No feature flag names an item of this release.", ask=r"flags?|dark launch|launchdarkly|toggle"),
            I.Section(key="release_notes", title="Release notes", description="By rule from the records; download the whole notes as Markdown.",
                      columns=[C(key="part", label="Part"), C(key="entry", label="Entry")], rows=note_rows, empty="Nothing is done in this release yet.",
                      ask=r"release notes|notes|changelog|what('s| is) new")],
        findings=findings, notes=notes, proposals=proposals)


# ============================================================================ 2. feature flags

class FlagParams(BaseModel):
    environment: str = Field(default="", max_length=40, description="The production environment to judge stale and inconsistent flags by; empty: production")
    days_stale: int | None = Field(default=None, ge=1, le=3650, description="Days unchanged before a temporary flag is stale; empty: the setting flags.stale_days")


def feature_flags(ctx: I.Ctx, p: FlagParams) -> I.Report:
    db, pid = ctx.db, ctx.project_id
    days = p.days_stale or int(config.value(db, ctx.tenant_id, pid, "flags.stale_days") or 30)
    prod = _target(db, ctx.tenant_id, pid, p.environment)
    rows_all = list(db.scalars(select(DiFeatureFlag).where(DiFeatureFlag.project_id == pid).order_by(DiFeatureFlag.key, DiFeatureFlag.environment)))
    options = {"environment": [{"value": e, "label": e} for e in _envs(db, ctx.tenant_id, pid, [f.environment for f in rows_all])]}
    if not rows_all:
        return I.Report(summary="No feature flags are recorded. Add the LaunchDarkly connector (Import → Connectors → LaunchDarkly, setting project_key) "
                                "to read the flags and their state in each environment.", records=0, scope={"production": prod, "stale_days": days}, options=options,
                        notes=["Nothing to go on: no feature flags."])
    removed = [f for f in rows_all if _removed(f)]
    rows = [f for f in rows_all if not _removed(f)]
    by_key: dict[str, dict[str, DiFeatureFlag]] = defaultdict(dict)
    for f in rows:
        by_key[f.key][f.environment] = f
    envs = _envs(db, ctx.tenant_id, pid, [f.environment for f in rows] + [prod])
    envs_shown = [e for e in envs if any(e in v for v in by_key.values())]
    now = I.now()
    items = {i.key.upper(): i for i in db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == pid))}

    def keys_of(v: dict[str, DiFeatureFlag]) -> list[str]:
        return sorted({k.upper() for f in v.values() for k in f.item_keys or []})

    matrix, stale, inconsistent, done_rows, orphan, recent = [], [], [], [], [], []
    stale_ids, ev_stale, ev_orphan, ev_done = [], [], [], []
    for k, v in sorted(by_key.items()):
        any_f = next(iter(v.values()))
        ks = keys_of(v)
        temporary = any(f.temporary for f in v.values())
        row = {"flag": k, "name": any_f.name or None, "items": ks, "temporary": "yes" if temporary else "no", "tags": _shown_tags(any_f.tags)}
        row.update({f"env_{n}": _state(v.get(e)) for n, e in enumerate(envs_shown)})
        matrix.append(row)
        pf = v.get(prod)
        # stale
        why = ""
        if temporary and pf is not None and _full_on(pf):
            age = (now - _changed(pf)).days
            if age > days:
                why = f"on at 100% in {prod} for {age} days"
        if temporary and not why and all(not f.on for f in v.values()):
            age = (now - max(_changed(f) for f in v.values())).days
            if age > days:
                why = f"off everywhere for {age} days"
        if why:
            stale.append({"flag": k, "items": ks, "why": why, "since": oc.iso(_changed(pf) if pf is not None and pf.on else max(_changed(f) for f in v.values()))})
            stale_ids.append(k)
            ev_stale.append(Evidence(ref=f"feature_flag:{any_f.id}", text=k))
        # inconsistent: on in production, off in an earlier environment where it exists
        if pf is not None and pf.on:
            pos = envs.index(prod) if prod in envs else len(envs)
            off_before = [e for e in envs[:pos] if e in v and not v[e].on]
            if off_before:
                inconsistent.append({"flag": k, "items": ks, "production": _state(pf), "off_in": off_before})
        # items all done
        known = [items[x] for x in ks if x in items]
        if known and all(i.status == "done" for i in known):
            done_rows.append({"flag": k, "items": ks, "production": _state(pf), "temporary": "yes" if temporary else "no"})
            ev_done.append(Evidence(ref=f"feature_flag:{any_f.id}", text=k))
        if not ks:
            orphan.append({"flag": k, "name": any_f.name or None, "tags": _shown_tags(any_f.tags), "production": _state(pf)})
            ev_orphan.append(Evidence(ref=f"feature_flag:{any_f.id}", text=k))
        for f in v.values():
            if f.changed_at and (now - oc.aware(f.changed_at)).days < RECENT_DAYS:
                recent.append({"flag": k, "environment": f.environment, "state": _state(f), "at": oc.iso(f.changed_at), "items": ks})
    recent.sort(key=lambda r: r["at"] or "", reverse=True)

    findings: list[I.Note] = []
    for r in stale[:10]:
        findings.append(I.Note(statement=f"Flag {r['flag']} is stale: temporary and {r['why']} (more than {days}).", severity="warning",
                               ref=f"feature_flag:{by_key[r['flag']][next(iter(by_key[r['flag']]))].id}", ref_text=r["flag"]))
    for r in inconsistent[:10]:
        findings.append(I.Note(statement=f"Flag {r['flag']} is {r['production']} in {prod} but off in {', '.join(r['off_in'])}: what is tested before production differs.",
                               severity="warning", ref=f"feature_flag:{by_key[r['flag']][prod].id}", ref_text=r["flag"]))
    if orphan:
        findings.append(I.Note(statement=f"{len(orphan)} flag(s) name no item: {', '.join(r['flag'] for r in orphan[:10])}.", severity="info"))
    proposals: list[Proposal] = []
    if stale:
        proposals.append(Proposal(action="advice", title=f"Remove {len(stale)} stale feature flag(s)", risk="low",
                                  summary="Temporary flags unchanged for more than " + f"{days} days: " + "; ".join(f"{r['flag']} ({r['why']})" for r in stale[:10]) +
                                          ". Remove them from the code, then archive them in LaunchDarkly; the platform changes no flag.",
                                  payload={"flags": stale_ids, "stale_days": days}, evidence=ev_stale[:8]))
    if done_rows:
        proposals.append(Proposal(action="advice", title=f"Plan the removal of {len(done_rows)} flag(s) whose items are done", risk="low",
                                  summary="All items they name are done: " + ", ".join(r["flag"] for r in done_rows[:10]) + ".",
                                  payload={"flags": [r["flag"] for r in done_rows]}, evidence=ev_done[:8]))
    if orphan:
        proposals.append(Proposal(action="advice", title=f"Link {len(orphan)} feature flag(s) to their stories", risk="low",
                                  summary="Put the story key in the flag's key, name, description or tags in LaunchDarkly (e.g. DDMD-12): " +
                                          ", ".join(r["flag"] for r in orphan[:10]) + ".", payload={"flags": [r["flag"] for r in orphan]}, evidence=ev_orphan[:8]))
    notes = [f"Stale: temporary and on at 100% in {prod}, or off everywhere, for more than {days} days (setting flags.stale_days); "
             f"recently changed: in the last {RECENT_DAYS} days."]
    if removed:
        notes.append(f"{len({f.key for f in removed})} flag(s) are no longer in LaunchDarkly (marked removed-upstream) and are left out: "
                     + ", ".join(sorted({f.key for f in removed})[:10]) + ".")
    if prod not in envs_shown:
        notes.append(f"No flag is recorded in {prod}: check the connector's environments mapping.")
    flag_cols = [C(key="flag", label="Flag"), C(key="items", label="Items", format="list")]
    n = len(by_key)
    summary = (f"{n} flag(s) in {len(envs_shown)} environment(s): {len(stale)} stale, {len(inconsistent)} inconsistent, {len(done_rows)} with every item done, "
               f"{len(orphan)} naming no item, {len({r['flag'] for r in recent})} changed in the last {RECENT_DAYS} days.")
    return I.Report(
        summary=summary, records=len(rows_all), scope={"production": prod, "stale_days": days}, options=options,
        tiles=[I.Tile(key="flags", label="Flags", value=n, hint=f"{len(envs_shown)} environment(s)", formula="distinct flag keys recorded (not removed upstream)"),
               I.Tile(key="stale", label="Stale flags", value=len(stale), tone="warn" if stale else "good", hint=f"more than {days} days",
                      formula=f"temporary and on at 100% in {prod}, or off everywhere, unchanged for more than flags.stale_days"),
               I.Tile(key="inconsistent", label="Inconsistent", value=len(inconsistent), tone="warn" if inconsistent else "good",
                      formula=f"on in {prod} but off in an earlier environment of the promotion order"),
               I.Tile(key="removal_candidates", label="Items done", value=len(done_rows), hint="candidates for removal", formula="flags whose named items are all done"),
               I.Tile(key="no_story", label="Name no item", value=len(orphan), tone="warn" if orphan else "", formula="flags with no item key in key, name, description or tags"),
               I.Tile(key="recent", label="Recently changed", value=len({r['flag'] for r in recent}), hint=f"last {RECENT_DAYS} days",
                      formula="flags with a change of state in some environment in the last 7 days")],
        sections=[
            I.Section(key="matrix", title="Flags by environment", description="on, on with the rollout share, off, or – when the flag is not in that environment.",
                      columns=[*flag_cols, C(key="name", label="Name"), C(key="temporary", label="Temporary"), *[C(key=f"env_{n}", label=e) for n, e in enumerate(envs_shown)],
                               C(key="tags", label="Tags", format="list")], rows=matrix, ask=r"\b(matrix|environments?|states?|rollouts?|all)\b"),
            I.Section(key="stale", title="Stale flags", columns=[*flag_cols, C(key="why", label="Why"), C(key="since", label="Since", format="datetime")],
                      rows=stale, empty=f"No temporary flag is stale (more than {days} days).", ask=r"stale|old|remove|clean"),
            I.Section(key="inconsistent", title="Inconsistent flags", columns=[*flag_cols, C(key="production", label=prod), C(key="off_in", label="Off in", format="list")],
                      rows=inconsistent, empty="No flag is on in production and off before it.", ask=r"inconsisten|differ|mismatch|staging"),
            I.Section(key="done", title="Flags whose items are done", columns=[*flag_cols, C(key="production", label=prod), C(key="temporary", label="Temporary")],
                      rows=done_rows, empty="No flag has all its items done.", ask=r"done|finished|removal"),
            I.Section(key="no_story", title="Flags naming no item", columns=[C(key="flag", label="Flag"), C(key="name", label="Name"), C(key="tags", label="Tags", format="list"),
                      C(key="production", label=prod)], rows=orphan, empty="Every flag names an item.", ask=r"no stor|without|unlinked|link"),
            I.Section(key="recent", title="Recently changed", columns=[C(key="flag", label="Flag"), C(key="environment", label="Environment"), C(key="state", label="State"),
                      C(key="at", label="Changed", format="datetime"), C(key="items", label="Items", format="list")],
                      rows=recent, empty=f"No flag changed in the last {RECENT_DAYS} days.", ask=r"recent|changed|switched|toggled")],
        findings=findings, notes=notes, proposals=proposals)


# ============================================================================ the release notes route

@project.get("/releases/{release_id}/notes.md")
def release_notes(ws_id: str, release_id: str, environment: str = "", db: Session = Depends(get_db), c: Container = Depends(get_container),
                  actor: str = Depends(get_actor)):
    """The release notes of a release in Markdown, written by rules from the records (no model): new features, fixes, improvements, known
    issues, API changes when the Documentation Pipeline knows them, feature flags, deployment and rollback (the last good version), and the
    number of contributors. environment: the target (default production). Needs the module release_insights; anyone who may see the project."""
    _see(db, c, ws_id, "delivery")
    ws = _see(db, c, ws_id, "release_insights")
    rel = pick_release(db, ws.id, release_id, date.today())
    ctx = I.Ctx(db, c.settings, ws.tenant_id, ws.id, actor)
    text = notes_markdown(ctx, facts(ctx, rel, _target(db, ws.tenant_id, ws.id, environment)))
    name = re.sub(r"[^A-Za-z0-9_.-]+", "-", rel.name.lower()).strip("-") or "release"
    return Response(text, media_type="text/markdown; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="release-notes-{name}.md"'})


# ============================================================================ connector: LaunchDarkly

def env_pairs(text: str) -> tuple[dict[str, str], list[str]]:
    """"production=prod, staging=stg, qa" → ({"prod": "production", "stg": "staging"}, ["prod", "stg", "qa"]): LaunchDarkly key → name here,
    and the LaunchDarkly environments to read (empty: all)."""
    pairs: dict[str, str] = {}
    wanted: list[str] = []
    for part in re.split(r"[,;\n]", text or ""):
        part = part.strip()
        if not part:
            continue
        here, _, ld = part.partition("=")
        here, ld = here.strip(), (ld.strip() or here.strip())
        if ld and here:
            pairs[ld] = here
            wanted.append(ld)
    return pairs, wanted


def map_env(ld: str, pairs: dict[str, str], here: list[oc.Env]) -> str:
    if ld in pairs:
        return pairs[ld]
    if any(e.name == ld for e in here):
        return ld
    kind = oc.guess_kind(ld)
    same = [e.name for e in here if e.kind == kind]
    return same[0] if kind != "other" and len(same) == 1 else ld


def _flags_apply(db: Session, tenant_id: str, project_id: str, actor: str, source, data: dict, mock: bool) -> dict:
    """Upserts one di_feature_flags row per flag and environment; marks flags gone from LaunchDarkly as removed (see the module's rules)."""
    cfg = (source.defaults or {}).get("connector") or {}
    pairs, wanted = env_pairs(cfg.get("environments", ""))
    here = oc.environments(db, tenant_id, project_id)
    _, prefixes = cc.project_keys(db, project_id)
    tag = LD_TAG + str(data.get("project_key") or cfg.get("project_key") or "")
    existing = {(f.key, f.environment): f for f in db.scalars(select(DiFeatureFlag).where(DiFeatureFlag.project_id == project_id))}
    seen: set[tuple[str, str]] = set()
    counts: Counter = Counter()
    now = utcnow()
    for raw in (data.get("flags") or [])[:200]:
        key = str(raw.get("key") or "")[:200]
        if not key:
            continue
        found = I.item_keys(key, raw.get("name") or "", raw.get("description") or "", *[str(t) for t in raw.get("tags") or []])
        ks = [k for k in found if k.rsplit("-", 1)[0] in prefixes] if prefixes else found
        tags = [str(t)[:100] for t in raw.get("tags") or []][:30] + [tag]
        for ld_env, st in (raw.get("environments") or {}).items():
            env = map_env(str(ld_env), pairs, here)[:40]
            vals = {"name": str(raw.get("name") or "")[:300], "on": bool(st.get("on")),
                    "rollout": None if st.get("rollout") is None else round(float(st["rollout"]), 4), "temporary": bool(raw.get("temporary", True)),
                    "item_keys": ks, "tags": tags, "changed_at": oc.parse_time(st.get("changed_at")), "created_at_source": oc.parse_time(raw.get("created_at")),
                    "source": "launchdarkly"}
            if (key, env) in seen:
                counts["duplicate"] += 1
                continue
            seen.add((key, env))
            row = existing.get((key, env))
            if row is None:
                row = DiFeatureFlag(tenant_id=tenant_id, project_id=project_id, key=key, environment=env, observed_at=now, **vals)
                db.add(row)
                existing[(key, env)] = row
                counts["new"] += 1
                continue
            diff = [k for k, v in vals.items() if (oc.aware(getattr(row, k)) if isinstance(v, datetime) else getattr(row, k)) != v]
            if diff:
                for k in diff:
                    setattr(row, k, vals[k])
                row.observed_at = now
                counts["changed"] += 1
            else:
                counts["unchanged"] += 1
    if not data.get("truncated"):
        covered = {map_env(w, pairs, here) for w in wanted} if wanted else None
        for (k, e), row in existing.items():
            if (k, e) in seen or row.source != "launchdarkly" or tag not in (row.tags or []) or _removed(row):
                continue
            if covered is not None and e not in covered:
                continue
            row.on, row.rollout, row.tags, row.observed_at = False, 0.0, [*(row.tags or []), REMOVED], now
            counts["removed"] += 1
    db.flush()
    audit(db, "di.feature_flag.pulled", tenant_id=tenant_id, workspace_id=project_id, actor=actor, source=source.id, mock=mock, **counts)
    n = len({k for k, _ in seen})
    notes = ["LaunchDarkly has more flags than one pull reads (100): nothing was marked removed."] if data.get("truncated") else []
    return {"summary": f"{n} flag(s) in {len({e for _, e in seen})} environment(s): {counts['new']} new, {counts['changed']} changed, "
                       f"{counts['unchanged']} unchanged, {counts['removed']} removed upstream.", "counts": dict(counts), "notes": notes}


connectors.register_kind(connectors.Kind(
    kind="launchdarkly", title="LaunchDarkly", tool="launchdarkly.flags", needs=("project_key",), brings="feature flags", integration="launchdarkly",
    args=lambda cfg: {"project_key": cfg["project_key"].strip(), **({"environments": env_pairs(cfg["environments"])[1]} if env_pairs(cfg.get("environments", ""))[1] else {})},
    count=lambda d: len(d.get("flags") or []), apply=_flags_apply,
    hint="Feature flags of a LaunchDarkly project and their state in each environment (on, rollout share, last change), linked to the stories they "
         "name. Uses the server's LaunchDarkly token (Reader role); read only: the platform never switches a flag.",
    fields={"project_key": "LaunchDarkly project key, e.g. default",
            "environments": "optional: environment here=LaunchDarkly key, comma-separated, e.g. production=prod, staging=stg"}))


# ============================================================================ registration

I.register(I.Insight(
    key="release_dossier", title="Release readiness and notes", module="release_insights",
    description="One page per release: scope, stories, pull requests and commits, builds, tests, UAT, security, quality, deployment readiness, feature flags, "
                "a ready or not ready verdict with its reasons, and the release notes",
    Params=DossierParams, compute=release_dossier, tab="devops", group="release", order=45,
    how=["Takes the release asked for, else the running one, else the next planned one, and the target environment (default production).",
         "Collects its items, the pull requests and commits that name them, their builds and artifacts, the latest test run of each case (manual and "
         "automated), the UAT verdicts, the security gate and open findings, SonarQube's quality gate and the feature flags of its items.",
         "Deployment readiness: the gates of Release readiness, the release's successful deployments in the environments before the target, and the "
         "deployment approvals for the target.",
         "Verdict: ready when no reason stands against it (a failed gate, an unmerged pull request, a failing test, a pending UAT verdict, a failed "
         "SonarQube gate, no success in the environment before the target, an approval pending or rejected).",
         "Writes the release notes by rule; the risk score and rollback targets are those of Release intelligence."],
    runs=["By hand on DevOps and release → Release readiness and notes", "From the assistant", "As an agent before a release meeting or a deployment",
          "Through the MCP tool delivery_release_dossier"],
    proposes="Advice: finish or move open items, merge open pull requests, ask for the UAT sign-off, fix failing tests, decide when to switch on flags.",
    phrases=(r"\brelease dossier\b", r"\bis (the |this |our )?(next |current )?release\b.*\bready to (deploy|go( live)?|ship)\b",
             r"\bwhat('s| is) (included )?in (the |this |our )?(next |current )?release\b", r"\brelease notes (for|of) (the |this |our )?(current |next )?(release|delivery)\b",
             r"\b(write|generate|draft|download|create) (the )?release notes (for|of) (the |this )?(release|delivery)\b",
             r"\b(which|what) (stories|items|pull requests|prs|commits|builds) (are )?(in|of|included in) (the |this )?release\b",
             r"\bdeployment readiness\b", r"\bdark launch(ed|es)?\b"),
    examples=("Show the release dossier", "Is the release ready to deploy?", "What is in this release?", "Write the release notes for the release",
              "Which stories are dark launched?"),
    suggestions=("Show the release dossier", "Is the release ready to deploy?"), weight=1.5))

I.register(I.Insight(
    key="feature_flags", title="Feature flags", module="feature_flags",
    description="LaunchDarkly flags per environment: stale, inconsistent, done and unlinked flags, and recent changes",
    Params=FlagParams, compute=feature_flags, tab="devops", group="release", order=50,
    how=["Reads the flags recorded per environment (connector LaunchDarkly), leaving out those removed upstream.",
         "Shows each flag in each environment of the promotion order: on, on with its rollout share, off, or not there.",
         "Stale: temporary and on at 100% in production, or off everywhere, unchanged for longer than flags.stale_days.",
         "Inconsistent: on in production but off in an earlier environment. Also flags whose items are all done, flags naming no item, recent changes.",
         "Advises removing stale flags and linking flags to stories; it never switches a flag."],
    runs=["By hand on DevOps and release → Feature flags", "From the assistant", "As an agent on a schedule (for example weekly)", "Through the MCP tool delivery_feature_flags"],
    proposes="Advice: remove stale flags; plan the removal of flags whose items are done; link flags to their stories.",
    phrases=(r"\bfeature (flags?|toggles?)\b", r"\bstale (feature )?flags?\b", r"\blaunch ?darkly\b", r"\bflags?\b.*\b(on|off|enabled|disabled|switched)\b.*\b(production|prod|staging|uat|qa|dev)\b",
             r"\b(which|what|show|list) (the )?flags?\b", r"\bflags? (without|with no) (a )?(story|stories|item)\b", r"\binconsistent flags?\b"),
    examples=("Which feature flags are stale?", "Show the feature flags by environment", "Which flags are on in production but off in staging?",
              "Which flags name no story?", "What changed in LaunchDarkly this week?"),
    suggestions=("Which feature flags are stale?", "Show the feature flags by environment"), weight=1.5))


# ============================================================================ demonstration data

def demo(db: Session, tenant_id: str, project_id: str, actor: str = "demo") -> dict:
    """Adds the demonstration flags (app/tools/devops_flags.py), with their DDMD-n keys swapped for the items of the demo release, and a
    small UAT and test picture for that release when it has none. Does nothing a second time. Flushes; the caller commits."""
    from app.tools import devops_flags
    out = {"flags": 0, "uat": 0, "tests": 0}
    try:
        rel = pick_release(db, project_id, "", date.today())
    except HTTPException:
        return {**out, "note": "There is no release."}
    items = list(db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == project_id, DiWorkItem.archived.is_(False), DiWorkItem.kind != "epic")
                            .order_by(case((DiWorkItem.release_id == rel.id, 0), else_=1), DiWorkItem.created_at, DiWorkItem.key)))
    if not items:
        return {**out, "note": "There are no items."}
    if not db.scalar(select(DiFeatureFlag.id).where(DiFeatureFlag.project_id == project_id).limit(1)):
        keymap = {f"DDMD-{n}": items[(n - 1) % len(items)].key for n in range(1, 16)}

        def swap(text: str) -> str:
            return re.sub(r"(?i)\bddmd-(\d+)", lambda m: keymap.get(f"DDMD-{m.group(1)}", m.group(0)).lower(), text)
        flags = [{**f, "key": swap(f["key"])} for f in devops_flags.demo_flags()]

        class _Src:
            id, defaults = "demo", {"connector": {"project_key": "demo"}}
        got = _flags_apply(db, tenant_id, project_id, actor, _Src(), {"project_key": "demo", "flags": flags}, True)
        out["flags"] = got["counts"].get("new", 0)
    if not db.scalar(select(DiUatSignoff.id).where(DiUatSignoff.release_id == rel.id).limit(1)):
        for who, status in (("product.owner", "approved"), ("business.lead", "pending")):
            db.add(DiUatSignoff(tenant_id=tenant_id, project_id=project_id, release_id=rel.id, stakeholder=who, status=status,
                                decided_by=who if status == "approved" else None, decided_at=utcnow() if status == "approved" else None))
            out["uat"] += 1
    if not db.scalar(select(DiTestRun.id).where(DiTestRun.release_id == rel.id).limit(1)):
        mine = [i for i in items if i.release_id == rel.id][:3] or items[:3]
        today = date.today()
        for n, (i, result, src) in enumerate(zip(mine, ("passed", "failed", "passed"), ("manual", "playwright", "playwright"))):
            key = f"TC-DR-{n + 1}"
            tc = db.scalar(select(DiTestCase).where(DiTestCase.project_id == project_id, DiTestCase.key == key))
            if tc is None:
                tc = DiTestCase(tenant_id=tenant_id, project_id=project_id, key=key, title=f"Check {i.title}"[:500], item_id=i.id,
                                  kind="manual" if src == "manual" else "automated", created_by=actor)
                db.add(tc)
                db.flush()
            db.add(DiTestRun(tenant_id=tenant_id, project_id=project_id, case_id=tc.id, release_id=rel.id, environment="qa", result=result,
                             executed_by=actor, executed_on=today - timedelta(days=1), source=src))
            out["tests"] += 1
    db.flush()
    return out
