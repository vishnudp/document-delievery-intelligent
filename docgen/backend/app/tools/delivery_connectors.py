"""Connectors of delivery intelligence: SonarQube, CI/CD (GitHub Actions, Jenkins, GitLab), Azure DevOps Boards, GitHub Issues,
ServiceNow and an HR system for leave (BambooHR-style time-off API).

All of them only read, except azdo.update_item, which writes approved changes back to Azure DevOps (two-way sync; it needs
allow_write, which only the register action sync.write_back passes after a person approved it). Each one is a live adapter when its credentials exist (settings), otherwise a labelled mock with fixed
demonstration data (FIXTURES below), exactly like Jira and Confluence. Delivery pulls (app/delivery/connectors.py) call them through
the tool registry, so caching, redaction and the mock label apply the same way.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

from app.tools.base import HealthResult, Integration, Tool, ToolResult, ToolSpec
from app.tools.http import HttpClient
from app.tools.jira import obj

REPO = {"type": "string", "pattern": "^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$"}
NAME = {"type": "string", "minLength": 1, "maxLength": 200}
LIMIT = {"type": "integer", "minimum": 1, "maximum": 500}
SONAR_METRICS = "coverage,bugs,vulnerabilities,code_smells,duplicated_lines_density,security_hotspots"


class SonarIntegration(Integration):
    name = "sonarqube"

    def __init__(self, base_url: str, token: str):
        self.http = HttpClient(base_url, auth=(token, ""))

    async def health(self) -> HealthResult:
        d = (await self.http.get("/api/system/status")).json()
        return HealthResult(integration=self.name, ok=True, mode="live", detail=f"SonarQube {d.get('version', '')} {d.get('status', '')}".strip())

    async def measures(self, component: str) -> ToolResult:
        m = (await self.http.get("/api/measures/component", params={"component": component, "metricKeys": SONAR_METRICS})).json()
        g = (await self.http.get("/api/qualitygates/project_status", params={"projectKey": component})).json()
        return ToolResult(ok=True, source_ref=f"SONAR:{component}", data={"component": m.get("component") or {}, "projectStatus": g.get("projectStatus") or {}})

    def tools(self) -> list[Tool]:
        return [Tool(ToolSpec(name="sonar.measures", integration=self.name, description="Coverage, bugs, vulnerabilities and quality gate of a project.",
                              input_schema=obj(["component"], component=NAME)), self.measures, cache_ttl=60)]


class CicdIntegration(Integration):
    """GitHub Actions: each finished deployment workflow run is a deployment."""

    name = "cicd"

    def __init__(self, token: str):
        self.http = HttpClient("https://api.github.com", headers={"Authorization": f"Bearer {token}", "X-GitHub-Api-Version": "2022-11-28"})

    async def health(self) -> HealthResult:
        r = await self.http.get("/user")
        return HealthResult(integration=self.name, ok=True, mode="live", detail=f"GitHub Actions as {r.json().get('login', 'token user')}")

    async def list_runs(self, repo: str, workflow: str | None = None, limit: int = 50) -> ToolResult:
        path = f"/repos/{repo}/actions/workflows/{workflow}/runs" if workflow else f"/repos/{repo}/actions/runs"
        d = (await self.http.get(path, params={"per_page": min(limit, 100), "status": "completed"})).json()
        runs = [{"id": r.get("id"), "name": r.get("name"), "branch": r.get("head_branch"), "sha": r.get("head_sha"), "conclusion": r.get("conclusion"),
                 "event": r.get("event"), "run_number": r.get("run_number"), "url": r.get("html_url"), "at": r.get("updated_at")}
                for r in d.get("workflow_runs") or []]
        return ToolResult(ok=True, source_ref=f"ACTIONS:{repo}", data={"runs": runs[:limit]})

    def tools(self) -> list[Tool]:
        return [Tool(ToolSpec(name="cicd.list_runs", integration=self.name, description="Finished workflow runs (GitHub Actions) of a repository.",
                              input_schema=obj(["repo"], repo=REPO, workflow=NAME, limit=LIMIT)), self.list_runs, cache_ttl=60)]


class GitHubIssuesIntegration(Integration):
    name = "github_issues"

    def __init__(self, token: str):
        self.http = HttpClient("https://api.github.com", headers={"Authorization": f"Bearer {token}", "X-GitHub-Api-Version": "2022-11-28"})

    async def health(self) -> HealthResult:
        r = await self.http.get("/user")
        return HealthResult(integration=self.name, ok=True, mode="live", detail=f"GitHub Issues as {r.json().get('login', 'token user')}")

    async def list_issues(self, repo: str, state: str = "all", labels: str | None = None, limit: int = 200) -> ToolResult:
        out, page = [], 1
        while len(out) < limit and page <= 10:
            rows = (await self.http.get(f"/repos/{repo}/issues", params={"state": state, "per_page": 100, "page": page, **({"labels": labels} if labels else {})})).json()
            out += [i for i in rows if "pull_request" not in i]
            if len(rows) < 100:
                break
            page += 1
        return ToolResult(ok=True, source_ref=f"GIT:{repo}/issues", data={"issues": [{
            "number": i.get("number"), "title": i.get("title"), "state": i.get("state"), "labels": [x.get("name") for x in i.get("labels") or []],
            "assignee": (i.get("assignee") or {}).get("login"), "milestone": (i.get("milestone") or {}).get("title"),
            "body": (i.get("body") or "")[:20_000], "created_at": i.get("created_at"), "closed_at": i.get("closed_at")} for i in out[:limit]]})

    def tools(self) -> list[Tool]:
        return [Tool(ToolSpec(name="github_issues.list", integration=self.name, description="Issues of a repository (pull requests left out).",
                              input_schema=obj(["repo"], repo=REPO, state={"enum": ["open", "closed", "all"]}, labels=NAME, limit=LIMIT)),
                     self.list_issues, cache_ttl=60)]


class AzureDevOpsIntegration(Integration):
    name = "azure_devops"

    def __init__(self, org_url: str, token: str):
        self.http = HttpClient(org_url, auth=("", token))

    async def health(self) -> HealthResult:
        d = (await self.http.get("/_apis/projects", params={"api-version": "7.0", "$top": 1})).json()
        return HealthResult(integration=self.name, ok=True, mode="live", detail=f"{d.get('count', 0)} project(s) visible")

    async def query(self, project: str, wiql: str, limit: int = 200) -> ToolResult:
        ids = (await self.http.query(f"/{project}/_apis/wit/wiql?api-version=7.0&$top={limit}", {"query": wiql})).json()
        refs = [w["id"] for w in ids.get("workItems") or []][:limit]
        items = []
        for i in range(0, len(refs), 200):
            chunk = ",".join(str(x) for x in refs[i:i + 200])
            items += (await self.http.get(f"/{project}/_apis/wit/workitems", params={"ids": chunk, "api-version": "7.0"})).json().get("value") or []
        return ToolResult(ok=True, source_ref=f"AZDO:{project}", data={"items": [{"id": w.get("id"), "fields": w.get("fields") or {}} for w in items]})

    async def update_item(self, project: str, id: int, fields: dict) -> ToolResult:
        ops = [{"op": "add", "path": f"/fields/{k}", "value": v} for k, v in fields.items()]
        r = await self.http.send("PATCH", f"/{project}/_apis/wit/workitems/{id}?api-version=7.0", ops, content_type="application/json-patch+json")
        d = r.json()
        return ToolResult(ok=True, source_ref=f"AZDO:{project}/{id}", data={"id": d.get("id", id), "rev": d.get("rev"), "fields": sorted(fields)})

    def tools(self) -> list[Tool]:
        return [Tool(ToolSpec(name="azdo.query", integration=self.name, description="Work items of an Azure DevOps project by WIQL query.",
                              input_schema=obj(["project", "wiql"], project=NAME, wiql={"type": "string", "minLength": 6, "maxLength": 4000}, limit=LIMIT)),
                     self.query, cache_ttl=60),
                Tool(ToolSpec(name="azdo.update_item", integration=self.name, read_only=False,
                              description="Change fields of an Azure DevOps work item (two-way sync, after approval).",
                              input_schema=obj(["project", "id", "fields"], project=NAME, id={"type": "integer", "minimum": 1}, fields={"type": "object"})),
                     self.update_item, cache_ttl=0)]


class ServiceNowIntegration(Integration):
    name = "servicenow"

    def __init__(self, base_url: str, user: str, password: str):
        self.http = HttpClient(base_url, auth=(user, password))

    async def health(self) -> HealthResult:
        await self.http.get("/api/now/table/sys_user", params={"sysparm_limit": 1})
        return HealthResult(integration=self.name, ok=True, mode="live", detail="ServiceNow table API answers")

    async def records(self, table: str, query: str = "", limit: int = 200) -> ToolResult:
        d = (await self.http.get(f"/api/now/table/{table}", params={"sysparm_query": query, "sysparm_limit": limit, "sysparm_display_value": "true"})).json()
        return ToolResult(ok=True, source_ref=f"SNOW:{table}", data={"records": d.get("result") or []})

    def tools(self) -> list[Tool]:
        return [Tool(ToolSpec(name="servicenow.records", integration=self.name, description="Incidents, changes or problems from ServiceNow.",
                              input_schema=obj(["table"], table={"enum": ["incident", "change_request", "problem"]}, query={"type": "string", "maxLength": 2000},
                                               limit=LIMIT)), self.records, cache_ttl=60)]


class JenkinsIntegration(Integration):
    """Jenkins: each finished build of a deployment job is a deployment."""

    name = "jenkins"

    def __init__(self, base_url: str, user: str, token: str):
        self.http = HttpClient(base_url, auth=(user, token))

    async def health(self) -> HealthResult:
        d = (await self.http.get("/api/json", params={"tree": "mode,nodeDescription"})).json()
        return HealthResult(integration=self.name, ok=True, mode="live", detail=f"Jenkins answers ({d.get('mode', '')})".strip())

    async def builds(self, job: str, limit: int = 50) -> ToolResult:
        path = "/" + "/".join(f"job/{part}" for part in job.strip("/").split("/"))
        d = (await self.http.get(f"{path}/api/json", params={"tree": f"name,builds[number,result,timestamp,url,displayName,actions[parameters[name,value]]]{{0,{min(limit, 100)}}}"})).json()
        runs = []
        for b in d.get("builds") or []:
            params = {p.get("name"): p.get("value") for a in b.get("actions") or [] if isinstance(a, dict) for p in a.get("parameters") or []}
            runs.append({"id": b.get("number"), "name": f"{d.get('name') or job} {params.get('ENVIRONMENT') or params.get('ENV') or ''}".strip(),
                         "branch": params.get("BRANCH") or params.get("GIT_BRANCH") or b.get("displayName") or "",
                         "conclusion": {"SUCCESS": "success", "FAILURE": "failure", "UNSTABLE": "failure", "ABORTED": "cancelled"}.get(b.get("result") or "", None),
                         "url": b.get("url"),
                         "at": datetime.fromtimestamp(b["timestamp"] / 1000, tz=timezone.utc).isoformat() if b.get("timestamp") else None})
        return ToolResult(ok=True, source_ref=f"JENKINS:{job}", data={"runs": [r for r in runs if r["conclusion"]][:limit]})

    def tools(self) -> list[Tool]:
        return [Tool(ToolSpec(name="jenkins.builds", integration=self.name, description="Finished builds of a Jenkins job (folders as a/b).",
                              input_schema=obj(["job"], job={"type": "string", "pattern": "^[A-Za-z0-9_.\\- /]{1,200}$"}, limit=LIMIT)), self.builds, cache_ttl=60)]


class GitLabIntegration(Integration):
    """GitLab: deployments of a project, each with its environment."""

    name = "gitlab"

    def __init__(self, base_url: str, token: str):
        self.http = HttpClient(base_url.rstrip("/"), headers={"PRIVATE-TOKEN": token})

    async def health(self) -> HealthResult:
        r = (await self.http.get("/api/v4/user")).json()
        return HealthResult(integration=self.name, ok=True, mode="live", detail=f"GitLab as {r.get('username', 'token user')}")

    async def deployments(self, project: str, limit: int = 50) -> ToolResult:
        pid = project.replace("/", "%2F")
        rows = (await self.http.get(f"/api/v4/projects/{pid}/deployments", params={"order_by": "created_at", "sort": "desc", "per_page": min(limit, 100)})).json()
        runs = [{"id": d.get("id"), "name": (d.get("environment") or {}).get("name") or "", "environment": (d.get("environment") or {}).get("name") or "",
                 "branch": d.get("ref") or "", "sha": d.get("sha"),
                 "conclusion": {"success": "success", "failed": "failure", "canceled": "cancelled"}.get(d.get("status") or "", None),
                 "url": (d.get("deployable") or {}).get("web_url") or f"gitlab:{project}:deployment:{d.get('id')}", "at": d.get("updated_at") or d.get("created_at")}
                for d in rows if isinstance(d, dict)]
        return ToolResult(ok=True, source_ref=f"GITLAB:{project}", data={"runs": [r for r in runs if r["conclusion"]][:limit]})

    def tools(self) -> list[Tool]:
        return [Tool(ToolSpec(name="gitlab.deployments", integration=self.name, description="Deployments of a GitLab project, with their environment.",
                              input_schema=obj(["project"], project={"type": "string", "pattern": "^[A-Za-z0-9_.\\-/]{1,200}$"}, limit=LIMIT)),
                     self.deployments, cache_ttl=60)]


class HrLeaveIntegration(Integration):
    """Approved time off from an HR system with a BambooHR-style API (GET /v1/time_off/requests). Other HR systems: CSV upload."""

    name = "hr_leave"

    def __init__(self, base_url: str, token: str):
        self.http = HttpClient(base_url.rstrip("/"), auth=(token, "x"), headers={"Accept": "application/json"})

    async def health(self) -> HealthResult:
        await self.http.get("/v1/meta/time_off/types")
        return HealthResult(integration=self.name, ok=True, mode="live", detail="HR time-off API answers")

    async def time_off(self, start: str, end: str) -> ToolResult:
        rows = (await self.http.get("/v1/time_off/requests/", params={"start": start, "end": end, "status": "approved"})).json()
        leave = [{"id": str(r.get("id")), "person": r.get("name") or "", "employee_id": str(r.get("employeeId") or ""), "starts_on": r.get("start"),
                  "ends_on": r.get("end"), "days": float((r.get("amount") or {}).get("amount") or 0) if (r.get("amount") or {}).get("unit", "days") == "days" else None,
                  "kind": (r.get("type") or {}).get("name") or "leave"} for r in rows if isinstance(r, dict)]
        return ToolResult(ok=True, source_ref="HR:time_off", data={"leave": leave})

    def tools(self) -> list[Tool]:
        day = {"type": "string", "pattern": "^\\d{4}-\\d{2}-\\d{2}$"}
        return [Tool(ToolSpec(name="hr.time_off", integration=self.name, description="Approved time off of people between two dates.",
                              input_schema=obj(["start", "end"], start=day, end=day)), self.time_off, cache_ttl=300)]


DELIVERY_CONNECTORS = ["sonarqube", "cicd", "github_issues", "azure_devops", "servicenow", "jenkins", "gitlab", "hr_leave"]


def live(name: str, s) -> Integration | None:
    if name == "sonarqube" and s.sonar_base_url and s.sonar_token:
        return SonarIntegration(s.sonar_base_url, s.sonar_token)
    if name == "cicd" and s.github_token:
        return CicdIntegration(s.github_token)
    if name == "github_issues" and s.github_token:
        return GitHubIssuesIntegration(s.github_token)
    if name == "azure_devops" and s.azure_devops_url and s.azure_devops_token:
        return AzureDevOpsIntegration(s.azure_devops_url, s.azure_devops_token)
    if name == "servicenow" and s.servicenow_base_url and s.servicenow_user and s.servicenow_password:
        return ServiceNowIntegration(s.servicenow_base_url, s.servicenow_user, s.servicenow_password)
    if name == "jenkins" and s.jenkins_base_url and s.jenkins_user and s.jenkins_token:
        return JenkinsIntegration(s.jenkins_base_url, s.jenkins_user, s.jenkins_token)
    if name == "gitlab" and s.gitlab_token:
        return GitLabIntegration(s.gitlab_base_url or "https://gitlab.com", s.gitlab_token)
    if name == "hr_leave" and s.hr_base_url and s.hr_token:
        return HrLeaveIntegration(s.hr_base_url, s.hr_token)
    return None


SPECS = {
    "sonarqube": lambda: SonarIntegration("https://example.invalid", "x").tools(),
    "cicd": lambda: CicdIntegration("x").tools(),
    "github_issues": lambda: GitHubIssuesIntegration("x").tools(),
    "azure_devops": lambda: AzureDevOpsIntegration("https://example.invalid", "x").tools(),
    "servicenow": lambda: ServiceNowIntegration("https://example.invalid", "x", "x").tools(),
    "jenkins": lambda: JenkinsIntegration("https://example.invalid", "x", "x").tools(),
    "gitlab": lambda: GitLabIntegration("https://example.invalid", "x").tools(),
    "hr_leave": lambda: HrLeaveIntegration("https://example.invalid", "x").tools(),
}


# ---------------------------------------------------------------------------------------------------------------- demonstration data

def _day(n: int) -> str:
    return (date(2026, 12, 1) + timedelta(days=n)).isoformat() + "T10:00:00Z"


def _sonar(a: dict) -> dict:
    seed = sum(map(ord, a["component"])) % 7
    vals = {"coverage": 78.4 + seed, "bugs": 3 + seed, "vulnerabilities": seed % 3, "code_smells": 140 + 9 * seed, "duplicated_lines_density": 2.1 + seed / 10,
            "security_hotspots": 2}
    return {"component": {"key": a["component"], "measures": [{"metric": k, "value": f"{v:g}"} for k, v in vals.items()]},
            "projectStatus": {"status": "OK" if seed % 4 else "ERROR"}, "mock": True}


def _runs(a: dict) -> dict:
    rows = [("deploy-dev", "develop", "success", 0), ("deploy-qa", "release/2.4", "success", 2), ("deploy-uat", "release/2.4", "failure", 4),
            ("deploy-uat", "release/2.4", "success", 5), ("deploy-prod", "main", "success", 8)]
    return {"runs": [{"id": 9000 + n, "name": name, "branch": br, "sha": f"{n:040x}", "conclusion": c, "event": "workflow_dispatch", "run_number": 40 + n,
                      "url": f"https://github.com/{a['repo']}/actions/runs/{9000 + n}", "at": _day(d)} for n, (name, br, c, d) in enumerate(rows)][: a.get("limit", 50)],
            "mock": True}


def _issues(a: dict) -> dict:
    rows = [(1, "Sign-in with one-time code", "open", ["story", "size:M"], "anya", "Sprint 12"), (2, "Export of the learner report", "closed", ["story", "size:S"], "ben", "Sprint 11"),
            (3, "Crash when the certificate has no date", "open", ["bug", "priority:high"], "anya", "Sprint 12"),
            (4, "Notifications for new courses", "open", ["epic"], None, None)]
    return {"issues": [{"number": n, "title": t, "state": s, "labels": lb, "assignee": who, "milestone": ms, "body": f"Demonstration issue {n}.",
                        "created_at": _day(n), "closed_at": _day(n + 5) if s == "closed" else None} for n, t, s, lb, who, ms in rows], "mock": True}


def _azdo(a: dict) -> dict:
    rows = [(501, "Epic", "Learner analytics", "Active", None, None, None), (502, "User Story", "Weekly progress mail", "Active", 501, 5, "Sprint 12"),
            (503, "User Story", "Course completion chart", "Closed", 501, 3, "Sprint 11"), (504, "Bug", "Chart labels overlap", "New", 503, 1, "Sprint 12")]
    return {"items": [{"id": i, "fields": {"System.WorkItemType": k, "System.Title": t, "System.State": st, "System.Parent": p,
                                         "Microsoft.VSTS.Scheduling.StoryPoints": sp, "System.IterationPath": f"{a['project']}\\{it}" if it else a["project"],
                                         "System.AssignedTo": {"displayName": "Anya"} if k != "Epic" else None,
                                         "Microsoft.VSTS.Common.Priority": 2}} for i, k, t, st, p, sp, it in rows], "mock": True}


def _snow(a: dict) -> dict:
    if a["table"] != "incident":
        return {"records": [{"number": "CHG0010001", "short_description": "Release 2.4 to production", "state": "Scheduled", "priority": "3 - Moderate",
                             "assigned_to": "ben", "opened_at": "2026-12-08 09:00:00"}], "mock": True}
    rows = [("INC0012001", "Login page slow in the morning", "In Progress", "2 - High"), ("INC0012002", "Certificate mail not sent", "Resolved", "3 - Moderate"),
            ("INC0012003", "Report export times out", "New", "1 - Critical")]
    return {"records": [{"number": n, "short_description": t, "state": st, "priority": p, "assigned_to": "anya", "opened_at": "2026-12-0%d 09:00:00" % (i + 2),
                         "description": f"Demonstration incident {n}."} for i, (n, t, st, p) in enumerate(rows)], "mock": True}


def _jenkins(a: dict) -> dict:
    rows = [("deploy-qa", "release/2.5", "success", 1), ("deploy-staging", "release/2.5", "failure", 3), ("deploy-staging", "release/2.5", "success", 4),
            ("deploy-prod", "main", "success", 9)]
    job = a["job"].strip("/")
    return {"runs": [{"id": 300 + n, "name": f"{job} {env}", "branch": br, "conclusion": c, "url": f"https://jenkins.example.invalid/job/{job}/{300 + n}/",
                      "at": _day(d)} for n, (env, br, c, d) in enumerate(rows)][: a.get("limit", 50)], "mock": True}


def _gitlab(a: dict) -> dict:
    rows = [("dev", "develop", "success", 2), ("uat", "release/2.5", "success", 6), ("production", "main", "failure", 10), ("production", "main", "success", 11)]
    return {"runs": [{"id": 700 + n, "name": env, "environment": env, "branch": br, "conclusion": c,
                      "url": f"https://gitlab.example.invalid/{a['project']}/-/jobs/{700 + n}", "at": _day(d)} for n, (env, br, c, d) in enumerate(rows)][: a.get("limit", 50)],
            "mock": True}


def _leave(a: dict) -> dict:
    """Approved leave a few days after the start of the window asked for (the window starts 30 days back, so these fall in the coming weeks)."""
    base = date.fromisoformat(a["start"]) + timedelta(days=31)
    monday = base + timedelta(days=(7 - base.weekday()) % 7)
    rows = [("L-1", "Anya", 0, 2, 3, "Vacation"), ("L-2", "Ben", 7, 7, 1, "Sick"), ("L-3", "Someone else", 1, 1, 1, "Vacation")]
    return {"leave": [{"id": i, "person": who, "employee_id": "", "starts_on": (monday + timedelta(days=s)).isoformat(),
                       "ends_on": (monday + timedelta(days=e)).isoformat(), "days": d, "kind": k} for i, who, s, e, d, k in rows], "mock": True}


WRITES: list[dict] = []          # what the mocks were asked to write (two-way sync), newest last


def _write(system: str):
    def record(a: dict) -> dict:
        WRITES.append({"system": system, **a})
        return {**{k: a[k] for k in ("key", "id", "project") if k in a}, "fields": sorted(a.get("fields") or {}), "status": a.get("status"), "written": True}
    return record


FIXTURES: dict[str, Any] = {"jira.update_issue": _write("jira"), "azdo.update_item": _write("azure_devops"), "sonar.measures": _sonar, "cicd.list_runs": _runs, "github_issues.list": _issues, "azdo.query": _azdo, "servicenow.records": _snow,
                            "jenkins.builds": _jenkins, "gitlab.deployments": _gitlab, "hr.time_off": _leave}

