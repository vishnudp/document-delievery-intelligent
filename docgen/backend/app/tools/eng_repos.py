"""More code hosts for repository intelligence (app/delivery/intel/eng_repo.py), and SonarQube's analysis of pull requests. Read only.

Integrations and their tools; the code hosts answer in the shape of github.pulls ({repo, pulls, commits, branches}), so one recorder
(app/delivery/intel/code.py `_apply`) serves them all:
* "gitlab_code": gitlab.merge_requests (project, state, base, limit, with_commits, with_branches): merge requests with approvals, the
  files they change, the number of notes, the status of their head pipeline, and the project's commits and branches. GitLab REST v4 with
  settings.gitlab_token (gitlab_base_url, default https://gitlab.com).
* "bitbucket_code": bitbucket.pulls (repo, state, base, limit, with_commits, with_branches): pull requests with the approvals of their
  participants, the files of their diffstat, build statuses, and the repository's commits and branches. Bitbucket Cloud REST 2.0 with
  settings.bitbucket_username and settings.bitbucket_app_password.
* "sonar_prs": sonar.pull_requests (project): SonarQube's analysis of each pull request of a project: quality gate, bugs,
  vulnerabilities, code smells, security hotspots, duplication and coverage of the new code. settings.sonar_base_url and sonar_token.

Calls are bounded as in eng_code.py: at most 100 pull requests, commits and branches a call, and the details only for the 50 most recent
pull requests. Only GET requests are made. Without credentials each integration answers with fixed demonstration data, marked mock.
"""
from __future__ import annotations

from typing import Any

from app.tools.base import HealthResult, Integration, Tool, ToolResult, ToolSpec
from app.tools.eng_code import DETAILS, REF, REPO, services_of
from app.tools.engineering import Engineering, add
from app.tools.http import HttpClient
from app.tools.jira import obj

PROJECT = {"type": "string", "pattern": "^[A-Za-z0-9_.\\-/]{1,200}$"}
SONAR_KEY = {"type": "string", "pattern": "^[A-Za-z0-9_.:\\-]{1,400}$"}
LIMIT = {"type": "integer", "minimum": 1, "maximum": 100}
STATE = {"enum": ["open", "closed", "all"]}
MAX = 100


def _lines(diff: str) -> tuple[int, int]:
    """Additions and deletions counted in a unified diff."""
    add_, del_ = 0, 0
    for line in (diff or "").splitlines():
        if line.startswith("+") and not line.startswith("+++"):
            add_ += 1
        elif line.startswith("-") and not line.startswith("---"):
            del_ += 1
    return add_, del_


def _checks(states: list[str]) -> str:
    """passed, failed or pending from the build states of a host; "" when there is none."""
    states = [s.lower() for s in states if s]
    if not states:
        return ""
    if any(s in ("failed", "failure", "error", "stopped", "canceled") for s in states):
        return "failed"
    if any(s in ("running", "pending", "created", "inprogress", "waiting_for_resource", "preparing", "scheduled", "manual") for s in states):
        return "pending"
    return "passed"


# ------------------------------------------------------------------ GitLab

class GitLabCodeIntegration(Integration):
    name = "gitlab_code"

    def __init__(self, base_url: str, token: str):
        self.http = HttpClient(base_url.rstrip("/"), headers={"PRIVATE-TOKEN": token})

    async def health(self) -> HealthResult:
        r = (await self.http.get("/api/v4/user")).json()
        return HealthResult(integration=self.name, ok=True, mode="live", detail=f"GitLab code as {r.get('username', 'token user')}")

    def _p(self, project: str) -> str:
        return f"/api/v4/projects/{project.replace('/', '%2F')}"

    async def _detail(self, project: str, mr: dict) -> dict:
        """Approvals, changed files (with lines added and removed), the first note by someone else and the head pipeline of one merge request."""
        base, iid = f"{self._p(project)}/merge_requests/{mr['iid']}", mr["iid"]
        full = (await self.http.get(base)).json()
        appr = (await self.http.get(f"{base}/approvals")).json()
        changes = (await self.http.get(f"{base}/changes")).json()
        notes = (await self.http.get(f"{base}/notes", params={"sort": "asc", "order_by": "created_at", "per_page": 100})).json()
        author = (mr.get("author") or {}).get("username") or ""
        files = [c for c in (changes.get("changes") or []) if isinstance(c, dict)][:MAX]
        add_ = del_ = 0
        for c in files:
            a, d = _lines(c.get("diff") or "")
            add_, del_ = add_ + a, del_ + d
        first = next((n.get("created_at") for n in (notes if isinstance(notes, list) else [])
                      if not n.get("system") and (n.get("author") or {}).get("username") not in ("", None, author)), None)
        approved = [(u.get("user") or {}).get("username") for u in appr.get("approved_by") or []]
        reviewers = [u.get("username") for u in mr.get("reviewers") or [] if u.get("username")]
        paths = [c.get("new_path") or c.get("old_path") for c in files if c.get("new_path") or c.get("old_path")]
        status = full.get("detailed_merge_status") or full.get("merge_status") or ""
        return {"first_review_at": first, "reviewers": sorted({*reviewers, *(a for a in approved if a)}), "approvals": len([a for a in approved if a]),
                "comments": int(mr.get("user_notes_count") or 0), "additions": add_, "deletions": del_,
                "changed_files": int(str(changes.get("changes_count") or len(files)).rstrip("+") or 0),
                "checks": _checks([(full.get("head_pipeline") or {}).get("status") or ""]),
                "mergeable": False if status in ("cannot_be_merged", "conflict", "broken_status") else True if status in ("can_be_merged", "mergeable") else None,
                "paths": paths, "services": services_of(paths), "iid": iid}

    async def merge_requests(self, project: str, state: str = "all", base: str | None = None, limit: int = 100, with_commits: bool = False,
                             with_branches: bool = False) -> ToolResult:
        st = {"open": "opened", "closed": "closed"}.get(state, "all")
        rows = (await self.http.get(f"{self._p(project)}/merge_requests", params={"state": st, "order_by": "created_at", "sort": "desc",
                                                                                   "per_page": min(limit, MAX), **({"target_branch": base} if base else {})})).json()
        out = []
        for i, mr in enumerate(rows[:min(limit, MAX)] if isinstance(rows, list) else []):
            state_ = {"opened": "open", "locked": "open"}.get(mr.get("state") or "", mr.get("state") or "open")
            one: dict[str, Any] = {
                "number": mr.get("iid"), "title": mr.get("title") or "", "author": (mr.get("author") or {}).get("username") or "",
                "branch": mr.get("source_branch") or "", "base_branch": mr.get("target_branch") or "", "state": "closed" if state_ == "merged" else state_,
                "merged": state_ == "merged", "draft": bool(mr.get("draft") or mr.get("work_in_progress")), "created_at": mr.get("created_at"),
                "merged_at": mr.get("merged_at"), "closed_at": mr.get("closed_at") or mr.get("merged_at"), "url": mr.get("web_url") or "",
                "reviewers": [u.get("username") for u in mr.get("reviewers") or [] if u.get("username")], "comments": int(mr.get("user_notes_count") or 0)}
            if i < DETAILS:
                d = await self._detail(project, mr)
                d.pop("iid", None)
                one.update(d)
            out.append(one)
        data: dict[str, Any] = {"repo": project, "pulls": out}
        if with_commits:
            commits = (await self.http.get(f"{self._p(project)}/repository/commits", params={"per_page": MAX, **({"ref_name": base} if base else {})})).json()
            data["commits"] = [{"sha": c.get("id"), "message": (c.get("message") or c.get("title") or "")[:2000], "author": c.get("author_name") or "",
                                "date": c.get("committed_date") or c.get("authored_date"), "url": c.get("web_url") or ""}
                               for c in (commits if isinstance(commits, list) else [])[:MAX]]
        if with_branches:
            rows = (await self.http.get(f"{self._p(project)}/repository/branches", params={"per_page": MAX})).json()
            data["branches"] = [{"name": b.get("name"), "sha": (b.get("commit") or {}).get("id") or "", "date": (b.get("commit") or {}).get("committed_date"),
                                 "author": (b.get("commit") or {}).get("author_name") or "", "merged": bool(b.get("merged")), "default": bool(b.get("default")),
                                 "url": b.get("web_url") or ""} for b in (rows if isinstance(rows, list) else [])[:MAX] if b.get("name")]
        return ToolResult(ok=True, source_ref=f"GITLAB:{project}/merge_requests", data=data)

    def tools(self) -> list[Tool]:
        return [Tool(ToolSpec(name="gitlab.merge_requests", integration=self.name,
                              description="Merge requests of a GitLab project with approvals, changed files, notes and pipeline status "
                                          "(with_commits: also its latest commits; with_branches: also its branches).",
                              input_schema=obj(["project"], project=PROJECT, state=STATE, base=REF, limit=LIMIT, with_commits={"type": "boolean"},
                                               with_branches={"type": "boolean"})),
                     self.merge_requests, cache_ttl=60)]


# ------------------------------------------------------------------ Bitbucket Cloud

class BitbucketCodeIntegration(Integration):
    name = "bitbucket_code"

    def __init__(self, username: str, app_password: str, base_url: str = "https://api.bitbucket.org/2.0"):
        self.http = HttpClient(base_url, auth=(username, app_password))

    async def health(self) -> HealthResult:
        r = (await self.http.get("/user")).json()
        return HealthResult(integration=self.name, ok=True, mode="live", detail=f"Bitbucket as {r.get('nickname') or r.get('username') or 'app password user'}")

    async def _pages(self, path: str, params: Any, limit: int) -> list[dict]:
        """Up to `limit` values, following Bitbucket's `next` links (50 a page for pull requests, 100 otherwise)."""
        out: list[dict] = []
        page = 1
        while len(out) < limit and page <= 3:
            d = (await self.http.get(path, params=[*params, ("page", page)] if isinstance(params, list) else {**params, "page": page})).json()
            out += [x for x in d.get("values") or [] if isinstance(x, dict)]
            if not d.get("next"):
                break
            page += 1
        return out[:limit]

    async def _detail(self, repo: str, pr: dict) -> dict:
        base = f"/repositories/{repo}/pullrequests/{pr['id']}"
        full = (await self.http.get(base)).json()
        stat = (await self.http.get(f"{base}/diffstat", params={"pagelen": MAX})).json().get("values") or []
        builds = (await self.http.get(f"{base}/statuses", params={"pagelen": MAX})).json().get("values") or []
        author = ((pr.get("author") or {}).get("nickname") or (pr.get("author") or {}).get("display_name") or "")
        people = [p for p in full.get("participants") or [] if isinstance(p, dict)]
        def who(p: dict) -> str:
            u = p.get("user") or {}
            return u.get("nickname") or u.get("display_name") or ""
        others = [p for p in people if who(p) and who(p) != author]
        acted = sorted(p.get("participated_on") for p in others if p.get("participated_on") and (p.get("approved") or p.get("state")))
        paths = [((s.get("new") or {}).get("path") or (s.get("old") or {}).get("path")) for s in stat[:MAX] if (s.get("new") or s.get("old"))]
        paths = [p for p in paths if p]
        return {"first_review_at": acted[0] if acted else None,
                "reviewers": sorted({who(p) for p in others if p.get("role") == "REVIEWER" or p.get("approved")}),
                "approvals": sum(1 for p in others if p.get("approved")), "changes_requested": sum(1 for p in others if p.get("state") == "changes_requested"),
                "comments": int(full.get("comment_count") or pr.get("comment_count") or 0),
                "additions": sum(int(s.get("lines_added") or 0) for s in stat), "deletions": sum(int(s.get("lines_removed") or 0) for s in stat),
                "changed_files": len(stat), "checks": _checks([b.get("state") or "" for b in builds]),
                "paths": paths, "services": services_of(paths)}

    async def pulls(self, repo: str, state: str = "all", base: str | None = None, limit: int = 100, with_commits: bool = False,
                    with_branches: bool = False) -> ToolResult:
        states = {"open": ["OPEN"], "closed": ["MERGED", "DECLINED", "SUPERSEDED"]}.get(state, ["OPEN", "MERGED", "DECLINED", "SUPERSEDED"])
        params: list = [("state", s) for s in states] + [("pagelen", 50), ("sort", "-created_on")]
        if base:
            params.append(("q", f'destination.branch.name="{base}"'))
        rows = await self._pages(f"/repositories/{repo}/pullrequests", params, min(limit, MAX))
        out = []
        for i, pr in enumerate(rows):
            st = (pr.get("state") or "OPEN").upper()
            one: dict[str, Any] = {
                "number": pr.get("id"), "title": pr.get("title") or "",
                "author": (pr.get("author") or {}).get("nickname") or (pr.get("author") or {}).get("display_name") or "",
                "branch": ((pr.get("source") or {}).get("branch") or {}).get("name") or "",
                "base_branch": ((pr.get("destination") or {}).get("branch") or {}).get("name") or "",
                "state": "open" if st == "OPEN" else "closed", "merged": st == "MERGED", "draft": bool(pr.get("draft")),
                "created_at": pr.get("created_on"), "merged_at": pr.get("updated_on") if st == "MERGED" else None,
                "closed_at": pr.get("updated_on") if st != "OPEN" else None, "url": ((pr.get("links") or {}).get("html") or {}).get("href") or "",
                "comments": int(pr.get("comment_count") or 0)}
            if i < DETAILS:
                one.update(await self._detail(repo, pr))
            out.append(one)
        data: dict[str, Any] = {"repo": repo, "pulls": out}
        if with_commits:
            path = f"/repositories/{repo}/commits/{base}" if base else f"/repositories/{repo}/commits"
            rows = await self._pages(path, {"pagelen": MAX}, MAX)
            data["commits"] = [{"sha": c.get("hash"), "message": (c.get("message") or "")[:2000],
                                "author": ((c.get("author") or {}).get("user") or {}).get("nickname") or str((c.get("author") or {}).get("raw") or "").split("<", 1)[0].strip(),
                                "date": c.get("date"), "url": ((c.get("links") or {}).get("html") or {}).get("href") or ""} for c in rows]
        if with_branches:
            rows = await self._pages(f"/repositories/{repo}/refs/branches", {"pagelen": MAX}, MAX)
            data["branches"] = [{"name": b.get("name"), "sha": (b.get("target") or {}).get("hash") or "", "date": (b.get("target") or {}).get("date"),
                                 "author": (((b.get("target") or {}).get("author") or {}).get("user") or {}).get("nickname") or "",
                                 "url": ((b.get("links") or {}).get("html") or {}).get("href") or ""} for b in rows if b.get("name")]
        return ToolResult(ok=True, source_ref=f"BITBUCKET:{repo}/pullrequests", data=data)

    def tools(self) -> list[Tool]:
        return [Tool(ToolSpec(name="bitbucket.pulls", integration=self.name,
                              description="Pull requests of a Bitbucket repository with approvals, changed files and build status "
                                          "(with_commits: also its latest commits; with_branches: also its branches).",
                              input_schema=obj(["repo"], repo=REPO, state=STATE, base=REF, limit=LIMIT, with_commits={"type": "boolean"},
                                               with_branches={"type": "boolean"})),
                     self.pulls, cache_ttl=60)]


# ------------------------------------------------------------------ SonarQube: analysis of pull requests

SONAR_PR_METRICS = "new_bugs,new_vulnerabilities,new_code_smells,new_security_hotspots,new_duplicated_lines_density,new_coverage,bugs,vulnerabilities,code_smells,duplicated_lines_density,coverage"


def sonar_quality(status: dict, measures: list[dict], url: str = "", at: str | None = None) -> dict:
    """The quality of one pull request: the gate from its status, and the figures of its new code (falling back to the overall ones)."""
    m = {x.get("metric"): (x.get("value") if x.get("value") is not None else (x.get("period") or {}).get("value")) for x in measures if isinstance(x, dict)}
    def pick(k: str, fallback: Any = None) -> Any:
        v = m.get(f"new_{k}")
        return v if v not in (None, "") else m.get(k, fallback)
    q = {"gate": status.get("qualityGateStatus") or "", "bugs": pick("bugs", status.get("bugs")),
         "vulnerabilities": pick("vulnerabilities", status.get("vulnerabilities")), "code_smells": pick("code_smells", status.get("codeSmells")),
         "security_hotspots": pick("security_hotspots"), "duplicated_lines_density": pick("duplicated_lines_density"), "coverage": pick("coverage"),
         "url": url, "analysed_at": at}
    return {k: v for k, v in q.items() if v not in (None, "")}


class SonarPrIntegration(Integration):
    name = "sonar_prs"

    def __init__(self, base_url: str, token: str):
        self.http = HttpClient(base_url, auth=(token, ""))

    async def health(self) -> HealthResult:
        d = (await self.http.get("/api/system/status")).json()
        return HealthResult(integration=self.name, ok=True, mode="live", detail=f"SonarQube {d.get('version', '')} {d.get('status', '')}".strip())

    async def pull_requests(self, project: str) -> ToolResult:
        rows = (await self.http.get("/api/project_pull_requests/list", params={"project": project})).json().get("pullRequests") or []
        out = []
        for i, pr in enumerate(rows[:MAX]):
            measures: list[dict] = []
            if i < DETAILS:
                measures = ((await self.http.get("/api/measures/component", params={"component": project, "pullRequest": pr.get("key"),
                                                                                    "metricKeys": SONAR_PR_METRICS})).json().get("component") or {}).get("measures") or []
            out.append({"key": str(pr.get("key") or ""), "title": pr.get("title") or "", "branch": pr.get("branch") or "", "base": pr.get("base") or "",
                        "quality": sonar_quality(pr.get("status") or {}, measures, pr.get("url") or "", pr.get("analysisDate"))})
        return ToolResult(ok=True, source_ref=f"SONAR:{project}/pull_requests", data={"project": project, "pull_requests": out})

    def tools(self) -> list[Tool]:
        return [Tool(ToolSpec(name="sonar.pull_requests", integration=self.name,
                              description="SonarQube's analysis of each pull request of a project: quality gate, bugs, vulnerabilities, smells, duplication, coverage.",
                              input_schema=obj(["project"], project=SONAR_KEY)), self.pull_requests, cache_ttl=60)]


# ------------------------------------------------------------------ demonstration data (December 2026, keys of the demo project DDMD)
# Other repositories than the GitHub one (example/learning-portal): the API on GitLab, the mobile app on Bitbucket. DDMD-3, DDMD-5, DDMD-7
# and DDMD-9 have code in more than one repository, so cross-repository work shows.

MERGE_REQUESTS = [
    {"number": 41, "title": "DDMD-3 One-time code endpoint", "author": "ravi", "branch": "feature/DDMD-3-otp-endpoint", "base_branch": "main",
     "state": "closed", "merged": True, "draft": False, "created_at": "2026-12-12T09:00:00Z", "merged_at": "2026-12-13T15:00:00Z",
     "closed_at": "2026-12-13T15:00:00Z", "first_review_at": "2026-12-12T13:30:00Z", "reviewers": ["asha"], "approvals": 1, "changes_requested": 0,
     "comments": 5, "additions": 190, "deletions": 20, "changed_files": 5, "checks": "passed", "mergeable": None,
     "paths": ["auth/otp_service.py", "auth/routes/otp.py", "auth/tests/test_otp_service.py", "gateway/routes.yaml"]},
    {"number": 42, "title": "DDMD-5 Progress events consumer", "author": "ravi", "branch": "feature/DDMD-5-progress-events", "base_branch": "main",
     "state": "open", "merged": False, "draft": False, "created_at": "2026-12-16T10:00:00Z", "merged_at": None, "closed_at": None,
     "first_review_at": "2026-12-16T16:00:00Z", "reviewers": ["meera"], "approvals": 1, "changes_requested": 0, "comments": 3, "additions": 140,
     "deletions": 15, "changed_files": 4, "checks": "passed", "mergeable": True,
     "paths": ["progress/consumer.py", "progress/events.py", "progress/tests/test_consumer.py"]},
    {"number": 43, "title": "DDMD-7 Certificate signing service", "author": "meera", "branch": "feature/DDMD-7-signing", "base_branch": "main",
     "state": "open", "merged": False, "draft": False, "created_at": "2026-12-17T08:00:00Z", "merged_at": None, "closed_at": None,
     "first_review_at": None, "reviewers": ["kiran"], "approvals": 0, "changes_requested": 0, "comments": 0, "additions": 230, "deletions": 10,
     "changed_files": 6, "checks": "failed", "mergeable": True,
     "paths": ["certificates/signing.py", "certificates/keys.py", "certificates/tests/test_signing.py"]},
    {"number": 44, "title": "Rotate API gateway certificates", "author": "kiran", "branch": "ops/rotate-certs", "base_branch": "main",
     "state": "closed", "merged": True, "draft": False, "created_at": "2026-12-10T09:00:00Z", "merged_at": "2026-12-10T12:00:00Z",
     "closed_at": "2026-12-10T12:00:00Z", "first_review_at": "2026-12-10T10:00:00Z", "reviewers": ["ravi"], "approvals": 1, "changes_requested": 0,
     "comments": 1, "additions": 8, "deletions": 8, "changed_files": 1, "checks": "passed", "mergeable": None, "paths": ["gateway/certs.yaml"]},
]
GITLAB_COMMITS = [
    {"sha": "9a1b2c3", "message": "DDMD-3 otp service and tests", "author": "ravi", "date": "2026-12-12T08:30:00Z"},
    {"sha": "8b2c3d4", "message": "DDMD-5 consume progress events", "author": "ravi", "date": "2026-12-16T09:40:00Z"},
    {"sha": "7c3d4e5", "message": "DDMD-7 sign certificates", "author": "meera", "date": "2026-12-17T07:50:00Z"},
    {"sha": "6d4e5f6", "message": "DDMD-14 rate limit sign-in attempts", "author": "kiran", "date": "2026-12-19T10:10:00Z"},
    {"sha": "5e5f6a7", "message": "Rotate gateway certificates", "author": "kiran", "date": "2026-12-10T08:50:00Z"},
]
GITLAB_BRANCHES = [
    {"name": "main", "sha": "5e5f6a7", "default": True},
    {"name": "feature/DDMD-5-progress-events", "sha": "8b2c3d4", "date": "2026-12-16T09:40:00Z", "author": "ravi"},
    {"name": "feature/DDMD-7-signing", "sha": "7c3d4e5", "date": "2026-12-17T07:50:00Z", "author": "meera"},
    {"name": "feature/DDMD-14-rate-limit", "sha": "6d4e5f6", "date": "2026-12-19T10:10:00Z", "author": "kiran"},
]

BITBUCKET_PULLS = [
    {"number": 12, "title": "DDMD-3 Sign in with one-time code on mobile", "author": "asha", "branch": "feature/DDMD-3-mobile-otp", "base_branch": "main",
     "state": "open", "merged": False, "draft": False, "created_at": "2026-12-15T10:00:00Z", "merged_at": None, "closed_at": None,
     "first_review_at": "2026-12-16T09:00:00Z", "reviewers": ["kiran"], "approvals": 1, "changes_requested": 0, "comments": 2, "additions": 160,
     "deletions": 12, "changed_files": 4, "checks": "passed", "mergeable": None,
     "paths": ["app/src/screens/SignIn.tsx", "app/src/api/otp.ts", "app/src/screens/__tests__/SignIn.test.tsx"]},
    {"number": 13, "title": "DDMD-2 Search courses on mobile", "author": "asha", "branch": "feature/DDMD-2-mobile-search", "base_branch": "main",
     "state": "closed", "merged": True, "draft": False, "created_at": "2026-12-09T09:00:00Z", "merged_at": "2026-12-10T11:00:00Z",
     "closed_at": "2026-12-10T11:00:00Z", "first_review_at": "2026-12-09T15:00:00Z", "reviewers": ["meera"], "approvals": 1, "changes_requested": 0,
     "comments": 3, "additions": 120, "deletions": 30, "changed_files": 3, "checks": "passed", "mergeable": None,
     "paths": ["app/src/screens/Search.tsx", "app/src/api/catalogue.ts"]},
    {"number": 14, "title": "DDMD-9 Quiz results on mobile", "author": "meera", "branch": "feature/DDMD-9-mobile-quiz", "base_branch": "main",
     "state": "open", "merged": False, "draft": True, "created_at": "2026-12-18T13:00:00Z", "merged_at": None, "closed_at": None,
     "first_review_at": None, "reviewers": [], "approvals": 0, "changes_requested": 0, "comments": 0, "additions": 70, "deletions": 0,
     "changed_files": 2, "checks": "pending", "mergeable": None, "paths": ["app/src/screens/QuizResults.tsx", "app/src/api/quiz.ts"]},
]
BITBUCKET_COMMITS = [
    {"sha": "aa11bb2", "message": "DDMD-3 otp screen", "author": "asha", "date": "2026-12-15T09:20:00Z"},
    {"sha": "bb22cc3", "message": "DDMD-2 mobile search list", "author": "asha", "date": "2026-12-09T08:40:00Z"},
    {"sha": "cc33dd4", "message": "DDMD-9 quiz results screen", "author": "meera", "date": "2026-12-18T12:40:00Z"},
    {"sha": "dd44ee5", "message": "Upgrade the navigation library", "author": "kiran", "date": "2026-12-14T10:00:00Z"},
]
BITBUCKET_BRANCHES = [
    {"name": "main", "sha": "bb22cc3"},
    {"name": "feature/DDMD-3-mobile-otp", "sha": "aa11bb2", "date": "2026-12-15T09:20:00Z", "author": "asha"},
    {"name": "feature/DDMD-9-mobile-quiz", "sha": "cc33dd4", "date": "2026-12-18T12:40:00Z", "author": "meera"},
]

# SonarQube's analysis of the open GitHub pull requests of example/learning-portal (eng_code.PULLS), matched by number and branch.
SONAR_PULLS = [
    {"key": "101", "branch": "feature/DDMD-3-otp-sign-in", "quality": {"gate": "OK", "bugs": 0, "vulnerabilities": 0, "security_hotspots": 1, "code_smells": 3,
                                                                       "duplicated_lines_density": 1.2, "coverage": 84.0}},
    {"key": "102", "branch": "feature/DDMD-5-progress-api", "quality": {"gate": "OK", "bugs": 0, "vulnerabilities": 0, "security_hotspots": 0, "code_smells": 1,
                                                                        "duplicated_lines_density": 0.0, "coverage": 91.5}},
    {"key": "103", "branch": "feature/DDMD-7-certificates", "quality": {"gate": "ERROR", "bugs": 2, "vulnerabilities": 1, "security_hotspots": 2, "code_smells": 9,
                                                                       "duplicated_lines_density": 4.8, "coverage": 52.0}},
    {"key": "105", "branch": "chore/DDMD-11-templates", "quality": {"gate": "ERROR", "bugs": 0, "vulnerabilities": 0, "security_hotspots": 0, "code_smells": 14,
                                                                    "duplicated_lines_density": 8.5, "coverage": 70.0}},
    {"key": "107", "branch": "feature/DDMD-9-quiz-results", "quality": {"gate": "OK", "bugs": 0, "vulnerabilities": 0, "security_hotspots": 0, "code_smells": 0,
                                                                        "duplicated_lines_density": 0.0, "coverage": 78.0}},
]


def _host(pulls: list[dict], commits: list[dict], branches: list[dict], url: dict[str, str]):
    """A mock answer in the shape of github.pulls: (arguments) -> {repo, pulls, commits?, branches?, mock}."""
    def answer(a: dict) -> dict:
        repo = a.get("repo") or a.get("project") or ""
        rows = [{**p, "services": services_of(p.get("paths") or []), "url": url["pull"].format(repo=repo, ref=p["number"])} for p in pulls]
        if a.get("state") in ("open", "closed"):
            rows = [p for p in rows if p["state"] == a["state"]]
        out: dict[str, Any] = {"repo": repo, "pulls": rows[: int(a.get("limit") or MAX)], "mock": True}
        if a.get("with_commits"):
            out["commits"] = [{**c, "url": url["commit"].format(repo=repo, ref=c["sha"])} for c in commits]
        if a.get("with_branches"):
            out["branches"] = [{**b, "url": url["branch"].format(repo=repo, ref=b["name"])} for b in branches]
        return out
    return answer


GITLAB_URLS = {"pull": "https://gitlab.com/{repo}/-/merge_requests/{ref}", "commit": "https://gitlab.com/{repo}/-/commit/{ref}",
               "branch": "https://gitlab.com/{repo}/-/tree/{ref}"}
BITBUCKET_URLS = {"pull": "https://bitbucket.org/{repo}/pull-requests/{ref}", "commit": "https://bitbucket.org/{repo}/commits/{ref}",
                  "branch": "https://bitbucket.org/{repo}/branch/{ref}"}


def _gitlab(a: dict) -> dict:
    return _host(MERGE_REQUESTS, GITLAB_COMMITS, GITLAB_BRANCHES, GITLAB_URLS)({**a, "repo": a.get("project") or "example/learning-api"})


def _bitbucket(a: dict) -> dict:
    return _host(BITBUCKET_PULLS, BITBUCKET_COMMITS, BITBUCKET_BRANCHES, BITBUCKET_URLS)({**a, "repo": a.get("repo") or "example/mobile-app"})


def _sonar_prs(a: dict) -> dict:
    project = a.get("project") or "learning-portal"
    return {"project": project, "mock": True,
            "pull_requests": [{**p, "quality": {**p["quality"], "url": f"https://sonarqube.example.org/dashboard?id={project}&pullRequest={p['key']}"}}
                              for p in SONAR_PULLS]}


add(Engineering("gitlab_code", lambda s: GitLabCodeIntegration(getattr(s, "gitlab_base_url", None) or "https://gitlab.com", s.gitlab_token)
                if getattr(s, "gitlab_token", None) else None,
                lambda: GitLabCodeIntegration("https://gitlab.com", "x").tools(), {"gitlab.merge_requests": _gitlab}))
add(Engineering("bitbucket_code", lambda s: BitbucketCodeIntegration(s.bitbucket_username, s.bitbucket_app_password)
                if getattr(s, "bitbucket_username", None) and getattr(s, "bitbucket_app_password", None) else None,
                lambda: BitbucketCodeIntegration("x", "x").tools(), {"bitbucket.pulls": _bitbucket}))
add(Engineering("sonar_prs", lambda s: SonarPrIntegration(s.sonar_base_url, s.sonar_token)
                if getattr(s, "sonar_base_url", None) and getattr(s, "sonar_token", None) else None,
                lambda: SonarPrIntegration("https://sonarqube.example.org", "x").tools(), {"sonar.pull_requests": _sonar_prs}))
