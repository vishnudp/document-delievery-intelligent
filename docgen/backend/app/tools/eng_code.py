"""Code host of the code insights (app/delivery/intel/code.py): pull requests and commits of a GitHub repository, read only.

Tools of the integration "github_code":
* github.pulls (repo, state, base, limit, with_commits, with_branches): pull requests, newest first, with their reviews, size, checks,
  the files they change (paths) and the top-level folders of those files (the services). with_commits=true also brings the latest commits
  of the base branch and with_branches=true the branches (name, head sha), so one connector pull records them all.
* github.commits (repo, since, sha, limit): commits of a branch.

Live with settings.github_token (GitHub REST). Calls are bounded: at most 100 pull requests a call, and the details (reviews, files,
checks) only for the 50 most recent; files at most 100 a pull request; branches at most 100. Without a token: fixed demonstration data, marked mock.
"""
from __future__ import annotations

from typing import Any

from app.tools.base import HealthResult, Integration, Tool, ToolResult, ToolSpec
from app.tools.engineering import Engineering, add
from app.tools.http import HttpClient
from app.tools.jira import obj

NAME = "github_code"
REPO = {"type": "string", "pattern": "^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$"}
REF = {"type": "string", "pattern": "^[A-Za-z0-9_./-]{1,200}$"}
DAY = {"type": "string", "pattern": "^\\d{4}-\\d{2}-\\d{2}(T[0-9:.]+Z?)?$"}
DETAILS = 50                    # pull requests whose reviews, files and checks are read
MONO = ("services", "apps", "packages", "modules", "libs", "components")


def services_of(paths: list[str]) -> list[str]:
    """The top-level folders changed: "payments/api/x.py" → payments; in a monorepo "services/payments/…" → payments."""
    out: list[str] = []
    for p in paths:
        parts = [x for x in (p or "").split("/") if x]
        if len(parts) < 2:
            continue
        name = parts[1] if parts[0] in MONO and len(parts) > 2 else parts[0]
        if not name.startswith(".") and name not in out:
            out.append(name)
    return out


def _checks(status: dict, runs: list[dict]) -> str:
    states = [status.get("state")] if status.get("statuses") else []
    states += [("success" if r.get("conclusion") in ("success", "neutral", "skipped") else "failure" if r.get("conclusion") else "pending")
               for r in runs]
    if not states:
        return ""
    return "failed" if any(s in ("failure", "error") for s in states) else "pending" if "pending" in states else "passed"


class GitHubCodeIntegration(Integration):
    name = NAME

    def __init__(self, token: str, base_url: str = "https://api.github.com"):
        self.http = HttpClient(base_url, headers={"Authorization": f"Bearer {token}", "X-GitHub-Api-Version": "2022-11-28"})

    async def health(self) -> HealthResult:
        r = await self.http.get("/user")
        return HealthResult(integration=self.name, ok=True, mode="live", detail=f"GitHub code as {r.json().get('login', 'token user')}")

    async def _detail(self, repo: str, pr: dict) -> dict:
        n = pr["number"]
        full = (await self.http.get(f"/repos/{repo}/pulls/{n}")).json()
        reviews = (await self.http.get(f"/repos/{repo}/pulls/{n}/reviews", params={"per_page": 100})).json()
        files = (await self.http.get(f"/repos/{repo}/pulls/{n}/files", params={"per_page": 100})).json()
        paths = [f.get("filename") or "" for f in files if isinstance(f, dict) and f.get("filename")] if isinstance(files, list) else []
        author = (pr.get("user") or {}).get("login") or ""
        by_reviewer: dict[str, str] = {}
        first = None
        rounds = 0
        for r in reviews if isinstance(reviews, list) else []:
            who = (r.get("user") or {}).get("login") or ""
            if not who or who == author or r.get("state") == "PENDING":
                continue
            at = r.get("submitted_at")
            if at and (first is None or at < first):
                first = at
            if r.get("state") in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
                by_reviewer[who] = r["state"]
            rounds += r.get("state") == "CHANGES_REQUESTED"
        checks = ""
        if pr.get("state") == "open":
            sha = (pr.get("head") or {}).get("sha")
            status = (await self.http.get(f"/repos/{repo}/commits/{sha}/status")).json()
            runs = (await self.http.get(f"/repos/{repo}/commits/{sha}/check-runs", params={"per_page": 100})).json().get("check_runs") or []
            checks = _checks(status, runs)
        requested = [u.get("login") for u in full.get("requested_reviewers") or [] if u.get("login")]
        return {"first_review_at": first, "reviewers": sorted(set(requested) | set(by_reviewer)),
                "approvals": sum(1 for s in by_reviewer.values() if s == "APPROVED"),
                "changes_requested": rounds,
                "comments": int(full.get("comments") or 0) + int(full.get("review_comments") or 0),
                "additions": full.get("additions") or 0, "deletions": full.get("deletions") or 0, "changed_files": full.get("changed_files") or 0,
                "mergeable": full.get("mergeable"), "checks": checks,
                "paths": paths[:100], "services": services_of(paths)}

    async def pulls(self, repo: str, state: str = "all", base: str | None = None, limit: int = 100, with_commits: bool = False,
                    with_branches: bool = False) -> ToolResult:
        rows = (await self.http.get(f"/repos/{repo}/pulls", params={"state": state, "per_page": min(limit, 100), "sort": "created",
                                                                     "direction": "desc", **({"base": base} if base else {})})).json()
        out = []
        for i, pr in enumerate(rows[:min(limit, 100)]):
            one: dict[str, Any] = {
                "number": pr.get("number"), "title": pr.get("title") or "", "author": (pr.get("user") or {}).get("login") or "",
                "branch": (pr.get("head") or {}).get("ref") or "", "base_branch": (pr.get("base") or {}).get("ref") or "",
                "state": pr.get("state"), "merged": bool(pr.get("merged_at")), "draft": bool(pr.get("draft")),
                "created_at": pr.get("created_at"), "merged_at": pr.get("merged_at"), "closed_at": pr.get("closed_at"), "url": pr.get("html_url") or "",
                "reviewers": [u.get("login") for u in pr.get("requested_reviewers") or [] if u.get("login")]}
            if i < DETAILS:
                one.update(await self._detail(repo, pr))
            out.append(one)
        data: dict[str, Any] = {"repo": repo, "pulls": out}
        if with_commits:
            data["commits"] = (await self.commits(repo, sha=base, limit=100)).data["commits"]
        if with_branches:
            data["branches"] = await self.branches(repo)
        return ToolResult(ok=True, source_ref=f"GIT:{repo}/pulls", data=data)

    async def branches(self, repo: str) -> list[dict]:
        """The branches (at most 100): name and head sha. GitHub does not say when a branch was made, so no date."""
        rows = (await self.http.get(f"/repos/{repo}/branches", params={"per_page": 100})).json()
        return [{"name": b.get("name"), "sha": (b.get("commit") or {}).get("sha") or "", "protected": bool(b.get("protected")),
                 "url": f"https://github.com/{repo}/tree/{b.get('name')}"} for b in (rows if isinstance(rows, list) else [])[:100] if b.get("name")]

    async def commits(self, repo: str, since: str | None = None, sha: str | None = None, limit: int = 100) -> ToolResult:
        rows = (await self.http.get(f"/repos/{repo}/commits", params={"per_page": min(limit, 100), **({"since": since} if since else {}),
                                                                       **({"sha": sha} if sha else {})})).json()
        return ToolResult(ok=True, source_ref=f"GIT:{repo}/commits", data={"repo": repo, "commits": [{
            "sha": c.get("sha"), "message": ((c.get("commit") or {}).get("message") or "")[:2000],
            "author": (c.get("author") or {}).get("login") or ((c.get("commit") or {}).get("author") or {}).get("name") or "",
            "date": ((c.get("commit") or {}).get("author") or {}).get("date"), "url": c.get("html_url") or ""} for c in rows[:min(limit, 100)]]})

    def tools(self) -> list[Tool]:
        return [Tool(ToolSpec(name="github.pulls", integration=self.name,
                              description="Pull requests of a repository with reviews, size, checks and changed files (with_commits: also its latest "
                                          "commits; with_branches: also its branches).",
                              input_schema=obj(["repo"], repo=REPO, state={"enum": ["open", "closed", "all"]}, base=REF,
                                               limit={"type": "integer", "minimum": 1, "maximum": 100}, with_commits={"type": "boolean"},
                                               with_branches={"type": "boolean"})),
                     self.pulls, cache_ttl=60),
                Tool(ToolSpec(name="github.commits", integration=self.name, description="Commits of a branch of a repository, newest first.",
                              input_schema=obj(["repo"], repo=REPO, since=DAY, sha=REF, limit={"type": "integer", "minimum": 1, "maximum": 100})),
                     self.commits, cache_ttl=60)]


# ------------------------------------------------------------------ demonstration data (December 2026, keys of the demo project DDMD)

PULLS = [
    {"number": 101, "title": "DDMD-3 Learner sign-in with one-time code", "author": "asha", "branch": "feature/DDMD-3-otp-sign-in", "base_branch": "main",
     "state": "open", "merged": False, "draft": False, "created_at": "2026-12-14T09:20:00Z", "merged_at": None, "closed_at": None,
     "first_review_at": None, "reviewers": ["ravi"], "approvals": 0, "changes_requested": 0, "comments": 0, "additions": 214, "deletions": 31,
     "changed_files": 9, "checks": "passed", "mergeable": True, "services": ["auth", "web"]},
    {"number": 102, "title": "DDMD-5: course progress API", "author": "ravi", "branch": "feature/DDMD-5-progress-api", "base_branch": "main",
     "state": "open", "merged": False, "draft": False, "created_at": "2026-12-17T11:05:00Z", "merged_at": None, "closed_at": None,
     "first_review_at": "2026-12-17T15:40:00Z", "reviewers": ["asha", "meera"], "approvals": 2, "changes_requested": 0, "comments": 4, "additions": 180,
     "deletions": 42, "changed_files": 6, "checks": "passed", "mergeable": True, "services": ["progress"]},
    {"number": 103, "title": "DDMD-7 Certificate download", "author": "meera", "branch": "feature/DDMD-7-certificates", "base_branch": "main",
     "state": "open", "merged": False, "draft": False, "created_at": "2026-12-15T08:30:00Z", "merged_at": None, "closed_at": None,
     "first_review_at": "2026-12-16T10:00:00Z", "reviewers": ["ravi"], "approvals": 0, "changes_requested": 2, "comments": 11, "additions": 320,
     "deletions": 60, "changed_files": 12, "checks": "failed", "mergeable": True, "services": ["certificates", "web"]},
    {"number": 104, "title": "DDMD-2 Course catalogue search", "author": "asha", "branch": "feature/DDMD-2-search", "base_branch": "main",
     "state": "closed", "merged": True, "draft": False, "created_at": "2026-12-08T10:00:00Z", "merged_at": "2026-12-09T16:30:00Z",
     "closed_at": "2026-12-09T16:30:00Z", "first_review_at": "2026-12-08T14:10:00Z", "reviewers": ["meera"], "approvals": 1, "changes_requested": 1,
     "comments": 6, "additions": 260, "deletions": 75, "changed_files": 10, "checks": "passed", "mergeable": None, "services": ["catalogue", "web"]},
    {"number": 105, "title": "Refactor notification templates (DDMD-11)", "author": "kiran", "branch": "chore/DDMD-11-templates", "base_branch": "main",
     "state": "open", "merged": False, "draft": False, "created_at": "2026-12-11T13:00:00Z", "merged_at": None, "closed_at": None,
     "first_review_at": "2026-12-12T09:00:00Z", "reviewers": ["asha", "ravi"], "approvals": 1, "changes_requested": 0, "comments": 15, "additions": 780,
     "deletions": 190, "changed_files": 41, "checks": "passed", "mergeable": False, "services": ["notifications"]},
    {"number": 106, "title": "Bump logging library", "author": "kiran", "branch": "deps/logging-2-4", "base_branch": "main",
     "state": "closed", "merged": True, "draft": False, "created_at": "2026-12-10T07:45:00Z", "merged_at": "2026-12-10T08:05:00Z",
     "closed_at": "2026-12-10T08:05:00Z", "first_review_at": None, "reviewers": [], "approvals": 0, "changes_requested": 0, "comments": 0,
     "additions": 12, "deletions": 12, "changed_files": 2, "checks": "passed", "mergeable": None, "services": ["platform"]},
    {"number": 107, "title": "DDMD-9 Quiz results page (work in progress)", "author": "meera", "branch": "feature/DDMD-9-quiz-results", "base_branch": "main",
     "state": "open", "merged": False, "draft": True, "created_at": "2026-12-18T12:00:00Z", "merged_at": None, "closed_at": None,
     "first_review_at": None, "reviewers": [], "approvals": 0, "changes_requested": 0, "comments": 1, "additions": 95, "deletions": 3,
     "changed_files": 4, "checks": "pending", "mergeable": True, "services": ["quiz", "web"]},
    {"number": 108, "title": "Speed up dashboard queries", "author": "ravi", "branch": "perf/dashboard", "base_branch": "main",
     "state": "closed", "merged": True, "draft": False, "created_at": "2026-12-03T09:00:00Z", "merged_at": "2026-12-04T17:20:00Z",
     "closed_at": "2026-12-04T17:20:00Z", "first_review_at": "2026-12-04T09:30:00Z", "reviewers": ["asha"], "approvals": 1, "changes_requested": 0,
     "comments": 3, "additions": 140, "deletions": 88, "changed_files": 5, "checks": "passed", "mergeable": None, "services": ["dashboard"]},
]

PATHS = {   # files each demonstration pull request changes (the services are their top-level folders)
    101: ["auth/otp.py", "auth/routes.py", "auth/tests/test_otp.py", "web/src/SignIn.tsx", "web/src/api.ts"],
    102: ["progress/api.py", "progress/models.py", "progress/tests/test_api.py"],
    103: ["certificates/render.py", "certificates/templates/certificate.html", "web/src/Certificates.tsx"],
    104: ["catalogue/search.py", "catalogue/index.py", "web/src/Search.tsx"],
    105: ["notifications/templates/welcome.html", "notifications/templates/reminder.html", "notifications/render.py"],
    106: ["platform/requirements.txt", "platform/logging.cfg"],
    107: ["quiz/results.py", "web/src/QuizResults.tsx"],
    108: ["dashboard/queries.py", "dashboard/tests/test_queries.py"],
}
for _p in PULLS:
    _p["paths"] = PATHS.get(_p["number"], [])

# Branches: those of the open pull requests, and two story branches with no pull request yet (DDMD-15 has a commit, DDMD-13 none).
BRANCHES = [
    {"name": "main", "sha": "3d0e1f0", "protected": True},
    {"name": "feature/DDMD-3-otp-sign-in", "sha": "c3d8a51", "date": "2026-12-14T08:55:00Z", "author": "asha"},
    {"name": "feature/DDMD-5-progress-api", "sha": "d4e0b77", "date": "2026-12-17T10:20:00Z", "author": "ravi"},
    {"name": "feature/DDMD-7-certificates", "sha": "f61a2bc", "date": "2026-12-16T16:45:00Z", "author": "meera"},
    {"name": "chore/DDMD-11-templates", "sha": "1b8c9de", "date": "2026-12-11T12:30:00Z", "author": "kiran"},
    {"name": "feature/DDMD-9-quiz-results", "sha": "4e1f2a1", "date": "2026-12-18T11:30:00Z", "author": "meera"},
    {"name": "feature/DDMD-15-feedback", "sha": "2c9d0ef", "date": "2026-12-18T14:00:00Z", "author": "ravi"},
    {"name": "feature/DDMD-13-notification-settings", "sha": "3d0e1f0", "date": "2026-12-19T09:00:00Z", "author": "kiran"},
]

COMMITS = [
    {"sha": "a1c9e02", "message": "DDMD-2 index course titles for search", "author": "asha", "date": "2026-12-08T09:40:00Z"},
    {"sha": "b27f1d4", "message": "DDMD-2: highlight matches", "author": "asha", "date": "2026-12-09T11:15:00Z"},
    {"sha": "c3d8a51", "message": "DDMD-3 send one-time code by mail", "author": "asha", "date": "2026-12-14T08:55:00Z"},
    {"sha": "d4e0b77", "message": "DDMD-5 progress endpoint and tests", "author": "ravi", "date": "2026-12-17T10:20:00Z"},
    {"sha": "e59c3aa", "message": "DDMD-7 render certificate as PDF", "author": "meera", "date": "2026-12-15T08:10:00Z"},
    {"sha": "f61a2bc", "message": "DDMD-7 fix page size", "author": "meera", "date": "2026-12-16T16:45:00Z"},
    {"sha": "0a7b8cd", "message": "Fix typo in footer", "author": "kiran", "date": "2026-12-12T10:00:00Z"},
    {"sha": "1b8c9de", "message": "DDMD-11 move templates to one folder", "author": "kiran", "date": "2026-12-11T12:30:00Z"},
    {"sha": "2c9d0ef", "message": "DDMD-15 wire up feedback form", "author": "ravi", "date": "2026-12-18T14:00:00Z"},
    {"sha": "3d0e1f0", "message": "Bump logging library to 2.4", "author": "kiran", "date": "2026-12-10T07:40:00Z"},
    {"sha": "4e1f2a1", "message": "DDMD-9 quiz results layout", "author": "meera", "date": "2026-12-18T11:30:00Z"},
    {"sha": "5f2a3b2", "message": "DDMD-1 enrolment confirmation mail", "author": "asha", "date": "2026-12-05T15:20:00Z"},
]


def _repo(a: dict) -> str:
    return a.get("repo") or "example/learning-portal"


def _pulls(a: dict) -> dict:
    repo = _repo(a)
    rows = [{**p, "url": f"https://github.com/{repo}/pull/{p['number']}"} for p in PULLS]
    if a.get("state") in ("open", "closed"):
        rows = [p for p in rows if p["state"] == a["state"]]
    out: dict[str, Any] = {"repo": repo, "pulls": rows[: int(a.get("limit") or 100)], "mock": True}
    if a.get("with_commits"):
        out["commits"] = _commits(a)["commits"]
    if a.get("with_branches"):
        out["branches"] = [{**b, "url": f"https://github.com/{repo}/tree/{b['name']}"} for b in BRANCHES]
    return out


def _commits(a: dict) -> dict:
    repo = _repo(a)
    rows = [{**c, "url": f"https://github.com/{repo}/commit/{c['sha']}"} for c in COMMITS if not a.get("since") or c["date"] >= a["since"]]
    return {"repo": repo, "commits": rows[: int(a.get("limit") or 100)], "mock": True}


add(Engineering(NAME, lambda s: GitHubCodeIntegration(s.github_token) if getattr(s, "github_token", None) else None,
                lambda: GitHubCodeIntegration("x").tools(), {"github.pulls": _pulls, "github.commits": _commits}))
