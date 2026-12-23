"""Integrations of the pipeline insights (app/delivery/intel/pipeline*.py).

* security: Dependabot alerts of a GitHub repository (github.dependabot_alerts). It only reads.
* actions_dispatch, jenkins_trigger, gitlab_trigger: start an automated test suite in CI (cicd.dispatch, jenkins.trigger,
  gitlab.trigger). These are write tools (read_only=False): the registry refuses them unless the caller passes allow_write, and only
  the endpoint that starts a test suite does so, after it checked that the person may (permission qa_work) and audited it.

Each is live when its credentials exist on the server (GITHUB_TOKEN, JENKINS_*, GITLAB_TOKEN), otherwise a labelled mock that answers
with fixed demonstration data and starts nothing.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any
from urllib.parse import quote, urlencode

from app.tools.base import HealthResult, Integration, Tool, ToolResult, ToolSpec
from app.tools.engineering import Engineering, add
from app.tools.http import HttpClient
from app.tools.jira import obj

REPO = {"type": "string", "pattern": "^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$"}
LIMIT = {"type": "integer", "minimum": 1, "maximum": 500}
REF = {"type": "string", "pattern": "^[A-Za-z0-9_.\\-/]{1,200}$"}
WORKFLOW = {"type": "string", "pattern": "^[A-Za-z0-9_.\\-]{1,200}$"}
JOB = {"type": "string", "pattern": "^[A-Za-z0-9_.\\- /]{1,200}$"}
PROJECT = {"type": "string", "pattern": "^[A-Za-z0-9_.\\-/]{1,200}$"}
VALUES = {"type": "object", "maxProperties": 20, "additionalProperties": {"type": "string", "maxLength": 300}}
STATES = {"enum": ["open", "fixed", "dismissed", "auto_dismissed", "all"]}


def _github(token: str) -> HttpClient:
    return HttpClient("https://api.github.com", headers={"Authorization": f"Bearer {token}", "X-GitHub-Api-Version": "2022-11-28"})


# ------------------------------------------------------------------ security: Dependabot alerts

def alert(a: dict) -> dict:
    """One Dependabot alert in the shape the connector reads."""
    adv = a.get("security_advisory") or {}
    vuln = a.get("security_vulnerability") or {}
    dep = a.get("dependency") or {}
    cve = adv.get("cve_id") or next((i.get("value") for i in adv.get("identifiers") or [] if i.get("type") == "CVE"), None)
    return {"number": a.get("number"), "state": a.get("state"), "severity": vuln.get("severity") or adv.get("severity") or "",
            "cve": cve or "", "ghsa": adv.get("ghsa_id") or "", "summary": adv.get("summary") or "",
            "package": (dep.get("package") or vuln.get("package") or {}).get("name") or "", "ecosystem": (dep.get("package") or {}).get("ecosystem") or "",
            "manifest": dep.get("manifest_path") or "", "vulnerable_range": vuln.get("vulnerable_version_range") or "",
            "fixed_in": (vuln.get("first_patched_version") or {}).get("identifier") or "", "created_at": a.get("created_at"),
            "fixed_at": a.get("fixed_at"), "dismissed_at": a.get("dismissed_at"), "dismissed_reason": a.get("dismissed_reason") or "",
            "url": a.get("html_url") or ""}


class SecurityIntegration(Integration):
    name = "security"

    def __init__(self, token: str):
        self.http = _github(token)

    async def health(self) -> HealthResult:
        r = await self.http.get("/user")
        return HealthResult(integration=self.name, ok=True, mode="live", detail=f"GitHub (Dependabot) as {r.json().get('login', 'token user')}")

    async def dependabot_alerts(self, repo: str, state: str = "all", limit: int = 300) -> ToolResult:
        out, page = [], 1
        while len(out) < limit and page <= 10:
            params: dict[str, Any] = {"per_page": 100, "page": page}
            if state != "all":
                params["state"] = state
            rows = (await self.http.get(f"/repos/{repo}/dependabot/alerts", params=params)).json()
            out += [alert(a) for a in rows if isinstance(a, dict)]
            if len(rows) < 100:
                break
            page += 1
        return ToolResult(ok=True, source_ref=f"DEPENDABOT:{repo}", data={"repo": repo, "alerts": out[:limit]})

    def tools(self) -> list[Tool]:
        return [Tool(ToolSpec(name="github.dependabot_alerts", integration=self.name,
                              description="Dependabot alerts (vulnerable dependencies) of a GitHub repository.",
                              input_schema=obj(["repo"], repo=REPO, state=STATES, limit=LIMIT)), self.dependabot_alerts, cache_ttl=60)]


# ------------------------------------------------------------------ starting test suites in CI (write tools)

class ActionsDispatchIntegration(Integration):
    """GitHub Actions: workflow_dispatch of a workflow that runs the tests. The workflow must declare the inputs it is given."""

    name = "actions_dispatch"

    def __init__(self, token: str):
        self.http = _github(token)

    async def health(self) -> HealthResult:
        r = await self.http.get("/user")
        return HealthResult(integration=self.name, ok=True, mode="live", detail=f"GitHub Actions as {r.json().get('login', 'token user')}")

    async def dispatch(self, repo: str, workflow: str, ref: str = "main", inputs: dict | None = None) -> ToolResult:
        await self.http.send("POST", f"/repos/{repo}/actions/workflows/{quote(workflow, safe='')}/dispatches", {"ref": ref, "inputs": inputs or {}})
        return ToolResult(ok=True, source_ref=f"ACTIONS:{repo}:{workflow}",
                          data={"started": True, "url": f"https://github.com/{repo}/actions/workflows/{workflow}", "external_id": ""})

    def tools(self) -> list[Tool]:
        return [Tool(ToolSpec(name="cicd.dispatch", integration=self.name, read_only=False,
                              description="Start a GitHub Actions workflow (workflow_dispatch) with inputs, for example a test suite.",
                              input_schema=obj(["repo", "workflow"], repo=REPO, workflow=WORKFLOW, ref=REF, inputs=VALUES)), self.dispatch, cache_ttl=0)]


class JenkinsTriggerIntegration(Integration):
    name = "jenkins_trigger"

    def __init__(self, base_url: str, user: str, token: str):
        self.http = HttpClient(base_url, auth=(user, token))

    async def health(self) -> HealthResult:
        d = (await self.http.get("/api/json", params={"tree": "mode"})).json()
        return HealthResult(integration=self.name, ok=True, mode="live", detail=f"Jenkins answers ({d.get('mode', '')})".strip())

    async def trigger(self, job: str, parameters: dict | None = None) -> ToolResult:
        path = "/" + "/".join(f"job/{quote(part, safe='')}" for part in job.strip("/").split("/"))
        r = await self.http.send("POST", f"{path}/buildWithParameters" + (f"?{urlencode(parameters)}" if parameters else ""), None, follow=False)
        queue = r.headers.get("location", "")
        return ToolResult(ok=True, source_ref=f"JENKINS:{job}", data={"started": True, "url": f"{self.http.base_url}{path}/", "external_id": queue})

    def tools(self) -> list[Tool]:
        return [Tool(ToolSpec(name="jenkins.trigger", integration=self.name, read_only=False,
                              description="Start a Jenkins job with parameters (buildWithParameters), for example a test suite.",
                              input_schema=obj(["job"], job=JOB, parameters=VALUES)), self.trigger, cache_ttl=0)]


class GitLabTriggerIntegration(Integration):
    name = "gitlab_trigger"

    def __init__(self, base_url: str, token: str):
        self.http = HttpClient(base_url.rstrip("/"), headers={"PRIVATE-TOKEN": token})

    async def health(self) -> HealthResult:
        r = (await self.http.get("/api/v4/user")).json()
        return HealthResult(integration=self.name, ok=True, mode="live", detail=f"GitLab as {r.get('username', 'token user')}")

    async def trigger(self, project: str, ref: str = "main", variables: dict | None = None) -> ToolResult:
        pid = quote(project, safe="")
        d = (await self.http.send("POST", f"/api/v4/projects/{pid}/pipeline",
                                  {"ref": ref, "variables": [{"key": k, "value": v} for k, v in (variables or {}).items()]})).json()
        return ToolResult(ok=True, source_ref=f"GITLAB:{project}", data={"started": True, "url": d.get("web_url") or "", "external_id": str(d.get("id") or "")})

    def tools(self) -> list[Tool]:
        return [Tool(ToolSpec(name="gitlab.trigger", integration=self.name, read_only=False,
                              description="Start a GitLab pipeline on a branch with variables, for example a test suite.",
                              input_schema=obj(["project"], project=PROJECT, ref=REF, variables=VALUES)), self.trigger, cache_ttl=0)]


# ------------------------------------------------------------------ demonstration data

def _alerts(a: dict) -> dict:
    base = date(2026, 12, 21)
    rows = [  # number, state, severity, cve, ghsa, package, ecosystem, manifest, range, fixed in, days ago, fixed days ago, dismissed reason, summary
        (11, "open", "critical", "CVE-2021-44228", "GHSA-jfh8-c2jp-5v3q", "org.apache.logging.log4j:log4j-core", "maven", "pom.xml", "< 2.15.0", "2.15.0", 12, None, "",
         "Remote code execution in Log4j (Log4Shell)"),
        (12, "open", "high", "CVE-2020-36518", "GHSA-57j2-w4cx-62h2", "com.fasterxml.jackson.core:jackson-databind", "maven", "pom.xml", "< 2.12.6.1", "2.12.6.1", 41, None, "",
         "Deeply nested JSON can exhaust the stack in jackson-databind"),
        (13, "open", "high", "CVE-2021-23337", "GHSA-35jh-r3h4-6jhm", "lodash", "npm", "web/package-lock.json", "< 4.17.21", "4.17.21", 20, None, "",
         "Command injection in lodash template"),
        (14, "open", "medium", "CVE-2023-45857", "GHSA-wf5p-g6vw-rhxx", "axios", "npm", "web/package-lock.json", ">= 0.8.1, < 1.6.0", "1.6.0", 30, None, "",
         "Axios sends the XSRF-TOKEN to any host"),
        (15, "open", "medium", "CVE-2024-22243", "GHSA-ccgv-vj62-xf9h", "org.springframework:spring-web", "maven", "pom.xml", "< 6.1.4", "6.1.4", 9, None, "",
         "Open redirect in Spring Web UriComponentsBuilder"),
        (16, "open", "low", "CVE-2022-25883", "GHSA-c2qf-rxjj-qqgw", "semver", "npm", "web/package-lock.json", "< 7.5.2", "7.5.2", 5, None, "",
         "Regular expression denial of service in semver"),
        (17, "fixed", "high", "CVE-2022-22965", "GHSA-36p3-wjmg-h94x", "org.springframework:spring-beans", "maven", "pom.xml", "< 5.3.18", "5.3.18", 60, 48, "",
         "Remote code execution in Spring Framework (Spring4Shell)"),
        (18, "dismissed", "medium", "CVE-2022-24999", "GHSA-hrpp-h998-j3pp", "qs", "npm", "web/package-lock.json", "< 6.10.3", "6.10.3", 35, None, "tolerable_risk",
         "Prototype pollution in qs"),
    ]
    out = []
    for n, st, sev, cve, ghsa, pkg, eco, man, rng, fix, ago, fixed_ago, reason, summary in rows:
        if a.get("state", "all") not in ("all", st):
            continue
        out.append({"number": n, "state": st, "severity": sev, "cve": cve, "ghsa": ghsa, "summary": summary, "package": pkg, "ecosystem": eco, "manifest": man,
                    "vulnerable_range": rng, "fixed_in": fix, "created_at": f"{(base - timedelta(days=ago)).isoformat()}T09:00:00Z",
                    "fixed_at": f"{(base - timedelta(days=fixed_ago)).isoformat()}T09:00:00Z" if fixed_ago is not None else None,
                    "dismissed_at": f"{(base - timedelta(days=ago - 3)).isoformat()}T09:00:00Z" if reason else None, "dismissed_reason": reason,
                    "url": f"https://github.com/{a['repo']}/security/dependabot/{n}"})
    return {"repo": a["repo"], "alerts": out[: a.get("limit", 300)], "mock": True}


def _dispatch(a: dict) -> dict:
    return {"started": True, "url": f"https://github.com/{a['repo']}/actions/workflows/{a['workflow']}", "external_id": "", "mock": True}


def _jenkins(a: dict) -> dict:
    job = a["job"].strip("/")
    return {"started": True, "url": f"https://jenkins.example.invalid/job/{job}/", "external_id": "", "mock": True}


def _gitlab(a: dict) -> dict:
    return {"started": True, "url": f"https://gitlab.example.invalid/{a['project']}/-/pipelines", "external_id": "", "mock": True}


add(Engineering("security", lambda s: SecurityIntegration(s.github_token) if s.github_token else None,
                lambda: SecurityIntegration("x").tools(), {"github.dependabot_alerts": _alerts}))
add(Engineering("actions_dispatch", lambda s: ActionsDispatchIntegration(s.github_token) if s.github_token else None,
                lambda: ActionsDispatchIntegration("x").tools(), {"cicd.dispatch": _dispatch}))
add(Engineering("jenkins_trigger",
                lambda s: JenkinsTriggerIntegration(s.jenkins_base_url, s.jenkins_user, s.jenkins_token)
                if s.jenkins_base_url and s.jenkins_user and s.jenkins_token else None,
                lambda: JenkinsTriggerIntegration("https://example.invalid", "x", "x").tools(), {"jenkins.trigger": _jenkins}))
add(Engineering("gitlab_trigger", lambda s: GitLabTriggerIntegration(s.gitlab_base_url or "https://gitlab.com", s.gitlab_token) if s.gitlab_token else None,
                lambda: GitLabTriggerIntegration("https://example.invalid", "x").tools(), {"gitlab.trigger": _gitlab}))
