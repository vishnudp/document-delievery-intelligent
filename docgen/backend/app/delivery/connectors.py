"""Connectors of delivery intelligence: pulls from SonarQube, CI/CD (GitHub Actions, Jenkins, GitLab), GitHub Issues, Azure DevOps Boards,
ServiceNow and an HR system (leave).

* SonarQube: the measures and the quality gate become quality measures (source "sonarqube"), as the upload of an export does.
* CI/CD: each finished workflow run, Jenkins build or GitLab deployment whose name points to an environment becomes a deployment
  (source "cicd"), once. GitLab says the environment itself; the setting "environment" fixes one for every run of a job.
* HR system: approved leave from 30 days back to the weeks ahead (setting weeks_ahead, 13) is added, updated or removed (app/delivery/capacity.py).
* GitHub Issues, Azure DevOps, ServiceNow: the records become rows with the same columns as a Jira pull and are staged like an
  uploaded sheet: preview, differences, errors, then applied only after approval (import.apply). Nothing changes work items directly.

A connector is a DiSource of its own kind. Its settings live in defaults["connector"]; defaults["schedule_minutes"] > 0 pulls it on a
schedule (app/delivery/connectors.loop); last_pulled_at keeps the time of its last pull.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
from datetime import date, timedelta
from typing import Any

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.delivery import config, imports, jira_source, qa
from app.delivery.models import DiDeployment, DiSource, utcnow
from app.delivery.sheets import Table
from app.pipeline.engine import audit

log = logging.getLogger("docgen.delivery.connectors")

KINDS = {
    # kind: (title, tool, settings it needs, what it brings)
    "sonarqube": ("SonarQube", "sonar.measures", ("component",), "quality"),
    "cicd": ("CI/CD (GitHub Actions)", "cicd.list_runs", ("repo",), "deployments"),
    "github_issues": ("GitHub Issues", "github_issues.list", ("repo",), "items"),
    "azure_devops": ("Azure DevOps Boards", "azdo.query", ("project",), "items"),
    "servicenow": ("ServiceNow", "servicenow.records", ("table",), "items"),
    "jenkins": ("CI/CD (Jenkins)", "jenkins.builds", ("job",), "deployments"),
    "gitlab": ("CI/CD (GitLab)", "gitlab.deployments", ("project",), "deployments"),
    "hr_leave": ("HR system (leave)", "hr.time_off", (), "leave"),
    "jira_tests": ("Jira test cases", "jira.search", ("jql",), "tests"),
}
SCHEDULABLE = (*KINDS, "jira")


class Kind(BaseModel):
    """A connector kind added by another module (phase 7, app/delivery/intel/): what it calls and what it does with the answer."""
    model_config = {"arbitrary_types_allowed": True}
    kind: str
    title: str
    tool: str
    needs: tuple[str, ...] = ()
    brings: str                                   # a word for the screen: code, builds, security, incidents…
    args: Any                                     # (settings of the connector: dict) -> arguments of the tool
    count: Any                                    # (answer of the tool: dict) -> how many records it holds
    apply: Any                                    # (db, tenant_id, project_id, actor, source, data, mock) -> what it brought (a dict)
    hint: str = ""                                # one line about it, for the screen
    fields: dict[str, str] = {}                   # its settings and what to put in each, for the screen
    integration: str = ""                         # the tool's integration (for live or mock); default: the kind


EXTRA: dict[str, Kind] = {}
# Called with (db, tenant_id, project_id, actor, source, data, mock) after every successful pull, whatever the kind; for example the
# CI/CD runs of a deployments connector also become builds (app/delivery/intel/pipeline.py).
AFTER_PULL: list = []


def register_kind(k: Kind) -> Kind:
    global SCHEDULABLE
    KINDS[k.kind] = (k.title, k.tool, k.needs, k.brings)
    COUNTS[k.kind] = k.count
    EXTRA[k.kind] = k
    SCHEDULABLE = (*KINDS, "jira")
    return k


class ConnectorIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    kind: str
    settings: dict[str, str] = Field(default_factory=dict)       # component | repo, workflow, labels | project, wiql | table, query
    schedule_minutes: int = Field(default=0, ge=0, le=10_080)    # 0: only by hand
    missing_policy: str = "keep"
    active: bool = True


def _check(body: ConnectorIn) -> None:
    if body.kind not in KINDS:
        raise HTTPException(422, f"A connector is one of {', '.join(KINDS)}.")
    need = [k for k in KINDS[body.kind][2] if not (body.settings.get(k) or "").strip()]
    if need:
        raise HTTPException(422, f"{KINDS[body.kind][0]} needs: {', '.join(need)}.")
    if body.schedule_minutes and body.schedule_minutes < 15:
        raise HTTPException(422, "Pull at most every 15 minutes, or 0 for by hand only.")
    if any(len(v) > 4000 for v in body.settings.values()) or len(body.settings) > 10:
        raise HTTPException(422, "The settings are too long.")


def save(db: Session, tenant_id: str, project_id: str, actor: str, body: ConnectorIn, s: DiSource | None = None) -> DiSource:
    _check(body)
    if s is not None and s.kind != body.kind:
        raise HTTPException(422, "The kind of a connector cannot change. Add a new one.")
    clash = db.scalar(select(DiSource.id).where(DiSource.project_id == project_id, DiSource.name == body.name.strip()))
    if clash and (s is None or clash != s.id):
        raise HTTPException(409, f"There is a source called {body.name} already.")
    if s is None:
        s = DiSource(tenant_id=tenant_id, project_id=project_id, kind=body.kind, created_by=actor)
        db.add(s)
    items = KINDS[body.kind][3] == "items"
    s.name, s.active, s.missing_policy = body.name.strip(), body.active, body.missing_policy if body.missing_policy in imports.MISSING else "keep"
    s.mapping, s.key_column = (jira_source.MAPPING, "Key") if items else ({}, "")
    s.defaults = {"connector": {k: v.strip() for k, v in body.settings.items() if v and v.strip()}, "schedule_minutes": body.schedule_minutes}
    s.updated_by = actor
    db.flush()
    audit(db, "di.connector.saved", tenant_id=tenant_id, workspace_id=project_id, actor=actor, source=s.id, kind=s.kind, name=s.name)
    return s


def schedule(db: Session, s: DiSource, minutes: int, actor: str) -> DiSource:
    if s.kind not in SCHEDULABLE:
        raise HTTPException(422, "Only connectors and Jira sources can be pulled on a schedule.")
    if minutes and minutes < 15:
        raise HTTPException(422, "Pull at most every 15 minutes, or 0 for by hand only.")
    s.defaults = {**(s.defaults or {}), "schedule_minutes": minutes}
    s.updated_by = actor
    db.flush()
    return s


def view(s: DiSource) -> dict:
    d = s.defaults or {}
    every = int(d.get("schedule_minutes") or 0)
    nxt = (s.last_pulled_at + timedelta(minutes=every)).isoformat() if every and s.last_pulled_at else None
    return {**imports.source_view(s), "title": KINDS.get(s.kind, ("Jira",))[0], "settings": d.get("connector") or {}, "schedule_minutes": every,
            "last_pulled_at": s.last_pulled_at.isoformat() if s.last_pulled_at else None, "next_pull_at": nxt,
            "brings": KINDS[s.kind][3] if s.kind in KINDS else "items", "hint": EXTRA[s.kind].hint if s.kind in EXTRA else ""}


def listing(db: Session, project_id: str) -> list[DiSource]:
    return list(db.scalars(select(DiSource).where(DiSource.project_id == project_id, DiSource.kind.in_(SCHEDULABLE)).order_by(DiSource.name)))


# ------------------------------------------------------------------ rows with the columns of a Jira pull

def _level(p) -> str:
    t = str(p or "").lower()
    for word, lvl in (("critical", "critical"), ("1", "critical"), ("high", "high"), ("2", "high"), ("moderate", "medium"), ("medium", "medium"),
                      ("3", "medium"), ("low", "low"), ("4", "low"), ("5", "low")):
        if word in t:
            return lvl
    return ""


def _blank() -> dict:
    return {c: "" for c in jira_source.COLUMNS}


def github_rows(data: dict) -> list[dict]:
    out = []
    for i in data.get("issues") or []:
        labels = [str(x).lower() for x in i.get("labels") or []]
        kind = "Bug" if "bug" in labels else "Epic" if "epic" in labels else "Story"
        size = next((x.split(":", 1)[1].upper() for x in labels if x.startswith("size:")), "")
        r = _blank() | {"Key": f"GH-{i.get('number')}", "Summary": i.get("title") or "", "Issue Type": kind,
                        "Status": "Done" if i.get("state") == "closed" else "To Do", "Sprint": i.get("milestone") or "", "Assignee": i.get("assignee") or "",
                        "Priority": next((x.split(":", 1)[1] for x in labels if x.startswith("priority:")), ""), "Description": i.get("body") or ""}
        if size:
            r["Description"] = (r["Description"] + f"\n\nSize label: {size}").strip()
        out.append(r)
    return out


def azdo_rows(data: dict) -> list[dict]:
    out = []
    for w in data.get("items") or []:
        f = w.get("fields") or {}
        it = str(f.get("System.IterationPath") or "")
        out.append(_blank() | {"Key": f"AB-{w.get('id')}", "Summary": f.get("System.Title") or "", "Issue Type": str(f.get("System.WorkItemType") or "").replace("User ", ""),
                               "Status": f.get("System.State") or "", "Parent": f"AB-{f['System.Parent']}" if f.get("System.Parent") else "",
                               "Sprint": it.split("\\")[-1] if "\\" in it else "",
                               "Story Points": "" if f.get("Microsoft.VSTS.Scheduling.StoryPoints") is None else f"{float(f['Microsoft.VSTS.Scheduling.StoryPoints']):g}",
                               "Original Estimate (h)": "" if f.get("Microsoft.VSTS.Scheduling.OriginalEstimate") is None else f"{float(f['Microsoft.VSTS.Scheduling.OriginalEstimate']):g}",
                               "Remaining (h)": "" if f.get("Microsoft.VSTS.Scheduling.RemainingWork") is None else f"{float(f['Microsoft.VSTS.Scheduling.RemainingWork']):g}",
                               "Assignee": (f.get("System.AssignedTo") or {}).get("displayName", "") if isinstance(f.get("System.AssignedTo"), dict) else str(f.get("System.AssignedTo") or ""),
                               "Priority": _level(f.get("Microsoft.VSTS.Common.Priority")), "Description": re.sub(r"<[^>]+>", " ", str(f.get("System.Description") or ""))[:50_000]})
    return out


def snow_rows(data: dict, table: str) -> list[dict]:
    kind = {"incident": "Bug", "problem": "Bug", "change_request": "Task"}.get(table, "Task")
    status = {"new": "To Do", "in progress": "In Progress", "on hold": "In Progress", "scheduled": "To Do", "implement": "In Progress",
              "resolved": "Done", "closed": "Done", "canceled": "Cancelled", "cancelled": "Cancelled"}
    out = []
    for r in data.get("records") or []:
        assigned = r.get("assigned_to")
        assigned = assigned.get("display_value", "") if isinstance(assigned, dict) else str(assigned or "")
        out.append(_blank() | {"Key": str(r.get("number") or ""), "Summary": r.get("short_description") or "", "Issue Type": kind,
                               "Status": status.get(str(r.get("state") or "").lower(), str(r.get("state") or "")), "Assignee": assigned,
                               "Priority": _level(r.get("priority")), "Start date": str(r.get("opened_at") or "")[:10], "Description": str(r.get("description") or "")})
    return out


# ------------------------------------------------------------------ pulling

def _leave_window(cfg: dict) -> dict:
    try:
        weeks = max(1, min(int(cfg.get("weeks_ahead") or 13), 104))
    except ValueError:
        weeks = 13
    today = date.today()
    return {"start": (today - timedelta(days=30)).isoformat(), "end": (today + timedelta(weeks=weeks)).isoformat()}


def _environment(name: str, branch: str, envs: list[str], mapping: dict) -> str | None:
    for k, v in (mapping or {}).items():
        if k.lower() in name.lower() and v in envs:
            return v
    words = set(re.split(r"[^a-z0-9]+", f"{name} {branch}".lower()))
    canon = {"prod": "production", "prd": "production", "live": "production", "stage": "staging", "stg": "staging", "test": "qa", "development": "dev"}
    said = {canon.get(w, w) for w in words}
    for e in envs:
        if canon.get(e.lower(), e.lower()) in said:
            return e
    return None


def _args(s: DiSource) -> dict:
    """The arguments of the connector's tool, from its settings."""
    cfg = (s.defaults or {}).get("connector") or {}
    if s.kind in EXTRA:
        return EXTRA[s.kind].args(cfg)
    return {"sonarqube": lambda: {"component": cfg["component"]},
            "cicd": lambda: {"repo": cfg["repo"], **({"workflow": cfg["workflow"]} if cfg.get("workflow") else {})},
            "github_issues": lambda: {"repo": cfg["repo"], "state": cfg.get("state") or "all", **({"labels": cfg["labels"]} if cfg.get("labels") else {})},
            "azure_devops": lambda: {"project": cfg["project"], "wiql": cfg.get("wiql") or f"SELECT [System.Id] FROM WorkItems WHERE [System.TeamProject] = '{cfg['project']}'"},
            "servicenow": lambda: {"table": cfg["table"], "query": cfg.get("query") or ""},
            "jenkins": lambda: {"job": cfg["job"]},
            "gitlab": lambda: {"project": cfg["project"]},
            "hr_leave": lambda: _leave_window(cfg),
            "jira_tests": lambda: {"jql": cfg["jql"], "max_results": 100, "fields": TEST_FIELDS}}[s.kind]()


COUNTS = {"sonarqube": lambda d: len(qa.sonar_values(d)), "cicd": lambda d: len(d.get("runs") or []), "jenkins": lambda d: len(d.get("runs") or []),
          "gitlab": lambda d: len(d.get("runs") or []), "github_issues": lambda d: len(github_rows(d)), "azure_devops": lambda d: len(azdo_rows(d)),
          "servicenow": lambda d: len(d.get("result") or d.get("records") or []), "hr_leave": lambda d: len(d.get("leave") or d.get("requests") or []),
          "jira_tests": lambda d: len(d.get("issues") or [])}


async def test(c, s: DiSource) -> dict:
    """Test a connector without changing anything: can the system be reached with the server's credentials (its health check),
    and does one read with this connector's settings work. Live or mock is said; no token or address is shown."""
    import time
    if s.kind not in KINDS:
        raise HTTPException(422, "Jira sources are tested with Pull: the preview shows what would come, and nothing changes before approval.")
    title, tool, _, _ = KINDS[s.kind]
    registered = c.tools._tools.get(tool)
    if registered is None:
        return {"system": title, "mode": "disabled", "reachable": False, "read_ok": False, "records": 0, "detail": "This connector is not installed on the server."}
    h = await c.tools.health(registered.spec.integration)
    t0 = time.monotonic()
    try:
        r = await c.tools.call(tool, _args(s), allowed={tool}, refresh=True)
    except Exception as e:      # noqa: BLE001
        r = None
        err = type(e).__name__
    ms = int((time.monotonic() - t0) * 1000)
    mode = "mock" if (r is not None and r.mock) or h.mode == "mock" else h.mode
    ok = r is not None and r.ok
    try:
        n = COUNTS[s.kind](r.data or {}) if ok else 0
    except Exception:      # noqa: BLE001  an answer of an unexpected shape: reachable, but nothing readable
        n, ok = 0, False
    detail = ("Demonstration data: set the credentials of this system on the server to connect for real." if mode == "mock"
              else h.detail if ok else f"The read failed: {(r.error if r is not None else err) or 'no answer'}"[:300])
    return {"system": title, "mode": mode, "reachable": bool(h.ok) or mode == "mock", "read_ok": ok, "records": n, "ms": ms, "detail": detail}


async def pull(db: Session, c, tenant_id: str, project_id: str, actor: str, s: DiSource) -> dict:
    """One pull of a connector. Returns what it brought: measures, deployments, or a staged run (to be proposed and approved)."""
    if s.kind == "jira":
        run = await jira_source.pull(db, c, tenant_id, project_id, actor, s)
        s.last_pulled_at = utcnow()
        return {"run": run}
    if s.kind not in KINDS:
        raise HTTPException(422, "This source is not a connector.")
    title, tool, _, brings = KINDS[s.kind]
    cfg = (s.defaults or {}).get("connector") or {}
    args = _args(s)
    if brings == "tests":
        return await _pull_tests(db, c, tenant_id, project_id, actor, s, title, args)
    r = await c.tools.call(tool, args, allowed={tool}, refresh=True)
    if not r.ok:
        raise HTTPException(502, f"{title} did not answer: {r.error}")
    data, mock = r.data or {}, bool(r.mock)
    s.last_pulled_at = utcnow()
    note = [f"{title} is in demonstration mode (mock data)."] if mock else []
    for hook in AFTER_PULL:
        hook(db, tenant_id, project_id, actor, s, data, mock)
    if s.kind in EXTRA:
        got = EXTRA[s.kind].apply(db, tenant_id, project_id, actor, s, data, mock)
        audit(db, "di.connector.pulled", tenant_id=tenant_id, workspace_id=project_id, actor=actor, source=s.id, kind=s.kind, mock=mock)
        return {**got, "mock": mock, "notes": note + list(got.get("notes") or [])}
    if brings == "quality":
        got = qa.sonar_values(data)
        if not got:
            raise HTTPException(422, f"{title} gave no known measures.")
        for k, v in got.items():
            qa.add_measure(db, tenant_id, project_id, actor, qa.MeasureIn(metric=k, value=v, release_id=cfg.get("release_id") or None), source="sonarqube")
        audit(db, "di.connector.pulled", tenant_id=tenant_id, workspace_id=project_id, actor=actor, source=s.id, measures=got, mock=mock)
        return {"measures": got, "mock": mock, "notes": note}
    if brings == "deployments":
        envs = config.value(db, tenant_id, project_id, "qa.environments")
        known = set(db.scalars(select(DiDeployment.build_ref).where(DiDeployment.project_id == project_id, DiDeployment.source == "cicd")))
        mapping = {}
        for part in (cfg.get("environments") or "").split(","):        # "deploy-uat=uat, release-prod=prod"
            if "=" in part:
                k, v = part.split("=", 1)
                mapping[k.strip()] = v.strip()
        added, skipped = [], 0
        for run in sorted(data.get("runs") or [], key=lambda x: x.get("at") or ""):
            fixed = cfg.get("environment") or run.get("environment") or ""
            env = next((e for e in envs if e.lower() == fixed.lower()), None) if fixed else None
            env = env or _environment(run.get("name") or "", run.get("branch") or "", envs, mapping)
            status = {"success": "succeeded", "failure": "failed", "cancelled": None}.get(run.get("conclusion"))
            ref = str(run.get("url") or run.get("id") or "")
            if not env or not status or not ref or ref in known:
                skipped += 1
                continue
            d = qa.add_deployment(db, tenant_id, project_id, actor, qa.DeploymentIn(environment=env, version=(run.get("branch") or "")[:80], status=status,
                                  build_ref=ref[:300], release_id=cfg.get("release_id") or None), source="cicd")
            known.add(ref)
            added.append(qa.deployment_view(d))
        return {"deployments": added, "skipped": skipped, "mock": mock, "notes": note}
    if brings == "leave":
        from app.delivery import capacity
        got = capacity.apply_hr(db, tenant_id, project_id, actor, data, date.fromisoformat(args["start"]), date.fromisoformat(args["end"]))
        audit(db, "di.connector.pulled", tenant_id=tenant_id, workspace_id=project_id, actor=actor, source=s.id, leave=got, mock=mock)
        return {"leave": got, "mock": mock, "notes": note + ([f"Not in the team, so left out: {', '.join(got['unmatched'][:10])}."] if got["unmatched"] else [])}
    rows = {"github_issues": lambda: github_rows(data), "azure_devops": lambda: azdo_rows(data), "servicenow": lambda: snow_rows(data, cfg["table"])}[s.kind]()
    notes = [f"{len(rows)} record(s) from {title}."] + note
    table = Table(columns=jira_source.COLUMNS, rows=rows, sheets=[title], sheet=title, notes=notes)
    run = imports.stage(db, tenant_id, project_id, actor, s, f"{title}: {s.name}", table, hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest())
    return {"run": imports.preview(db, run, s), "mock": mock, "notes": notes}


TEST_FIELDS = "summary,status,issuetype,parent,issuelinks,updated,assignee"


async def _pull_tests(db: Session, c, tenant_id: str, project_id: str, actor: str, s: DiSource, title: str, args: dict) -> dict:
    """Jira test issues → test results (app/delivery/test_progress.py), recorded at once like a JUnit report: results are QA records,
    not changes to work items. A result is added only when a test's status or day changed since the last pull."""
    from app.delivery import test_progress
    issues, token, mock = [], None, False
    while len(issues) < 2000:
        r = await c.tools.call("jira.search", {**args, **({"page_token": token} if token else {})}, allowed={"jira.search"}, refresh=True)
        if not r.ok:
            raise HTTPException(502, f"Jira did not answer: {r.error}")
        data, mock = r.data or {}, mock or bool(r.mock)
        issues += data.get("issues") or []
        token = data.get("nextPageToken")
        if not token or not data.get("issues"):
            break
    s.last_pulled_at = utcnow()
    cfg = (s.defaults or {}).get("connector") or {}
    out = test_progress.apply_rows(db, tenant_id, project_id, actor, test_progress.jira_rows(issues), "jira", cfg.get("environment") or "qa",
                                   cfg.get("release_id") or None, test_progress.jira_mapping(db, tenant_id, project_id))
    errors = [x for x in out["rows"] if x["status"] == "error"]
    notes = [f"{len(issues)} test issue(s) from Jira."] + (["Jira is in demonstration mode (mock data)."] if mock else []) + \
            ([f"{len(errors)} could not be read, for example row {errors[0]['case']}: {errors[0]['problem']}"] if errors else [])
    return {"tests": out["counts"], "rows": out["rows"][:200], "mock": mock, "notes": notes}


def due(db: Session, now=None) -> list[DiSource]:
    now = now or utcnow()
    out = []
    for s in db.scalars(select(DiSource).where(DiSource.kind.in_(SCHEDULABLE), DiSource.active.is_(True))):
        every = int((s.defaults or {}).get("schedule_minutes") or 0)
        if every and (s.last_pulled_at is None or s.last_pulled_at + timedelta(minutes=every) <= now):
            out.append(s)
    return out


async def run_due(container) -> int:
    """Pull every connector whose time has come. A scheduled pull of work items only stages a preview: people still propose and approve."""
    from app import tenancy
    from app.models import Workspace
    n = 0
    with container.session_factory() as db:
        for s in due(db):
            ws = db.get(Workspace, s.project_id)
            if ws is None:
                continue
            try:
                c = tenancy.container_of_project(container, ws)
                await pull(db, c, s.tenant_id, s.project_id, "schedule", s)
                if s.kind == "jira_tests":
                    from app.delivery import test_progress
                    test_progress.digest(db, s.tenant_id, s.project_id, ws.name)
                db.commit()
                n += 1
            except Exception as e:   # one failing connector must not stop the others
                db.rollback()
                s = db.get(DiSource, s.id)
                if s is not None:
                    s.last_pulled_at = utcnow()          # wait a full interval before trying again
                    db.commit()
                log.warning("scheduled pull of %s failed: %s", s.name if s else "?", getattr(e, "detail", e))
    return n


async def loop(container) -> None:
    while True:
        try:
            await run_due(container)
        except Exception:
            log.exception("the connector schedule failed")
        await asyncio.sleep(60)
