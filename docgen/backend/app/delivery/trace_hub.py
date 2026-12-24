"""The shared traceability hub: one line per story (and bug) of a project, from its requirement to production. Read only, no model.

For each work item it follows the records that already exist, by the same rules the rest of the platform uses:

    requirement   the requirement id the story was made from (custom req_id, or the link Requirement Intelligence wrote), with its
                  statement and requirement run when that run's requirements are approved; its BRD, PRD and FRS documents
    design        Figma frames and Miro board items that name the story or its requirement (app/delivery/intel/design.py)
    code          pull requests and commits that name the story's key (di_code_changes.item_keys)
    builds        builds of those commits (commit sha)
    tests         the story's test cases and the result of each case's latest run (manual, JUnit, Jira, Xray, Zephyr, automation)
    deployments   deployments of those commits, by environment, the latest first
    incidents     production incidents that name the story, or whose defect is the story

`reached` is the furthest step with evidence; `gaps` says what is missing on the way. Nothing is guessed: a link exists only when a
record names the other one.
"""
from __future__ import annotations

from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.delivery.models import DiBuild, DiCodeChange, DiDeployment, DiIncident, DiPeriod, DiSourceLink, DiTestCase, DiTestRun, DiWorkItem

KINDS = ("story", "bug", "requirement")
STEPS = ["requirement", "design", "code", "build", "test", "deployed", "production"]
DONE = ("done", "cancelled")


def _latest_runs(db: Session, case_ids: list[str]) -> dict[str, DiTestRun]:
    out: dict[str, DiTestRun] = {}
    if not case_ids:
        return out
    for r in db.scalars(select(DiTestRun).where(DiTestRun.case_id.in_(case_ids)).order_by(DiTestRun.executed_on, DiTestRun.created_at)):
        out[r.case_id] = r
    return out


def _requirements(db: Session, project_id: str) -> tuple[dict[str, dict], dict[str, str]]:
    """req_id → {statement, type, run_id, documents} from the latest requirement run approved at Gate B; and work item id → req_id."""
    from app.models import PipelineRun
    from app.pipeline import engine
    from app.requirements import backlog
    reqs: dict[str, dict] = {}
    for run in db.scalars(select(PipelineRun).where(PipelineRun.workspace_id == project_id, PipelineRun.kind == engine.REQUIREMENTS)
                          .order_by(PipelineRun.created_at.desc()).limit(10)):
        b = backlog.gate_b(db, run.id)
        if b is None:
            continue
        docs = [{"code": d["code"], "title": d["title"], "approved": d["approved"]} for d in backlog.run_view(db, run)["documents"]]
        for r in backlog.accepted(b.snapshot):
            reqs.setdefault(r["req_id"], {"statement": r.get("statement", ""), "type": r.get("type", ""), "run_id": run.id, "documents": docs})
        break
    by_item = {i.id: rid for rid, i in backlog.traced(db, project_id).items()}
    return reqs, by_item


def hub(db: Session, project_id: str) -> dict:
    items = list(db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == project_id, DiWorkItem.archived.is_(False),
                                                     DiWorkItem.kind.in_(KINDS)).order_by(DiWorkItem.key)))
    periods = {p.id: p for p in db.scalars(select(DiPeriod).where(DiPeriod.project_id == project_id))}
    reqs, req_of = _requirements(db, project_id)

    designs: dict[str, list[dict]] = defaultdict(list)
    for link in db.scalars(select(DiSourceLink).where(DiSourceLink.project_id == project_id, DiSourceLink.entity == "work_item",
                                                      DiSourceLink.source_system.in_(("figma", "miro")))):
        designs[link.entity_id].append({"tool": link.source_system, "name": (link.original or {}).get("name", ""), "url": (link.original or {}).get("url", "")})

    code: dict[str, list[DiCodeChange]] = defaultdict(list)
    for ch in db.scalars(select(DiCodeChange).where(DiCodeChange.project_id == project_id)):
        for k in ch.item_keys or []:
            code[str(k).upper()].append(ch)
    builds: dict[str, list[DiBuild]] = defaultdict(list)
    for b in db.scalars(select(DiBuild).where(DiBuild.project_id == project_id).order_by(DiBuild.started_at)):
        if b.commit_sha:
            builds[b.commit_sha].append(b)
    deploys: dict[str, list[DiDeployment]] = defaultdict(list)
    for d in db.scalars(select(DiDeployment).where(DiDeployment.project_id == project_id).order_by(DiDeployment.deployed_at)):
        if d.commit_sha:
            deploys[d.commit_sha].append(d)
    cases: dict[str, list[DiTestCase]] = defaultdict(list)
    all_cases = list(db.scalars(select(DiTestCase).where(DiTestCase.project_id == project_id, DiTestCase.archived.is_(False))))
    for c in all_cases:
        if c.item_id:
            cases[c.item_id].append(c)
    last = _latest_runs(db, [c.id for c in all_cases])
    incidents: dict[str, dict[str, DiIncident]] = defaultdict(dict)        # work item id → incidents that name it or whose defect it is
    by_key = {i.key.upper(): i.id for i in items}
    for inc in db.scalars(select(DiIncident).where(DiIncident.project_id == project_id)):
        for k in inc.item_keys or []:
            if str(k).upper() in by_key:
                incidents[by_key[str(k).upper()]][inc.id] = inc
        if inc.bug_id:
            incidents[inc.bug_id][inc.id] = inc

    rows = []
    for it in items:
        key = it.key.upper()
        rid = (it.custom or {}).get("req_id") or req_of.get(it.id)
        req = reqs.get(rid) if rid else None
        changes = code.get(key, [])
        prs = [c for c in changes if c.kind == "pull_request"]
        shas = {c.ref for c in changes if c.kind == "commit" and c.ref}
        bs = [b for s in shas for b in builds.get(s, [])]
        ds = sorted((d for s in shas for d in deploys.get(s, [])), key=lambda d: d.deployed_at, reverse=True)
        tc = cases.get(it.id, [])
        results = defaultdict(int)
        for c in tc:
            r = last.get(c.id)
            results[r.result if r else "not run"] += 1
        inc = list(incidents.get(it.id, {}).values())
        envs: dict[str, dict] = {}
        for d in ds:
            envs.setdefault(d.environment, {"environment": d.environment, "status": d.status, "version": d.version, "at": d.deployed_at.isoformat()})
        prod = any(e.lower() in ("production", "prod") and v["status"] == "succeeded" for e, v in envs.items())
        have = {"requirement": bool(rid), "design": bool(designs.get(it.id)), "code": bool(changes),
                "build": any(b.status == "succeeded" for b in bs), "test": bool(tc) and results.get("passed", 0) > 0,
                "deployed": any(v["status"] == "succeeded" for v in envs.values()), "production": prod}
        reached = next((s for s in reversed(STEPS) if have[s]), None)
        gaps = []
        if it.kind != "bug" and not rid:
            gaps.append("no requirement")
        if it.status in ("in_progress", "in_review", "qa", "uat", "done") and not changes and it.kind != "requirement":
            gaps.append("no code names it")
        if not tc:
            gaps.append("no test case")
        elif results.get("failed") or results.get("blocked"):
            gaps.append("failing or blocked tests")
        if it.status == "done" and not have["deployed"] and changes:
            gaps.append("done but not deployed")
        if any(i.status in ("open", "investigating") for i in inc):
            gaps.append("open incident")
        sprint = periods.get(it.period_id)
        rows.append({
            "id": it.id, "key": it.key, "title": it.title, "kind": it.kind, "status": it.status, "sprint": sprint.name if sprint else None,
            "requirement": {"id": rid, **({k: req[k] for k in ("statement", "type", "run_id")} if req else {}),
                            "documents": req["documents"] if req else []} if rid else None,
            "designs": designs.get(it.id, []),
            "code": {"pull_requests": len(prs), "merged": sum(1 for p in prs if p.status == "merged"), "commits": len(shas),
                     "latest": [{"kind": c.kind, "ref": c.ref, "title": c.title, "status": c.status, "repo": c.repo} for c in changes[-3:]]},
            "builds": {"total": len(bs), "succeeded": sum(1 for b in bs if b.status == "succeeded"), "failed": sum(1 for b in bs if b.status == "failed"),
                       "latest": ({"status": bs[-1].status, "url": bs[-1].url, "pipeline": bs[-1].pipeline} if bs else None)},
            "tests": {"cases": len(tc), **dict(results)},
            "deployments": list(envs.values()),
            "incidents": [{"key": i.key, "title": i.title, "severity": i.severity, "status": i.status} for i in inc],
            "reached": reached, "gaps": gaps})
    traced_reqs = {r["requirement"]["id"] for r in rows if r["requirement"]}
    summary = {"items": len(rows), **{f"with_{s}": sum(1 for r in rows if _has(r, s)) for s in STEPS},
               "with_gaps": sum(1 for r in rows if r["gaps"]), "requirements": len(reqs),
               "requirements_without_story": sorted(rid for rid in reqs if rid not in traced_reqs)}
    return {"steps": STEPS, "summary": summary, "rows": rows,
            "requirements_without_story": [{"id": rid, "statement": reqs[rid]["statement"], "type": reqs[rid]["type"]}
                                           for rid in summary["requirements_without_story"]]}


def _has(row: dict, step: str) -> bool:
    return {"requirement": bool(row["requirement"]), "design": bool(row["designs"]), "code": bool(row["code"]["pull_requests"] or row["code"]["commits"]),
            "build": bool(row["builds"]["succeeded"]), "test": bool(row["tests"].get("passed")),
            "deployed": any(d["status"] == "succeeded" for d in row["deployments"]),
            "production": any(d["environment"].lower() in ("production", "prod") and d["status"] == "succeeded" for d in row["deployments"])}[step]
