from __future__ import annotations

import base64

from app.tools.base import HealthResult, Integration, Tool, ToolResult, ToolSpec
from app.tools.http import HttpClient
from app.tools.jira import obj

REPO_SCHEMA = {"type": "string", "pattern": "^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$"}
REF = {"type": "string", "minLength": 1, "maxLength": 250}
SHA = {"type": "string", "pattern": "^[0-9a-f]{40}$"}
MAX_FILE_BYTES = 400_000
MAX_HEAD_PAGES = 30
HEADS = """query($owner: String!, $name: String!, $after: String) { repository(owner: $owner, name: $name) {
  refs(refPrefix: "refs/heads/", first: 100, after: $after) { pageInfo { hasNextPage endCursor }
    nodes { name target { oid ... on Commit { committedDate } } } } } }"""


class GitHubIntegration(Integration):
    """GitHub REST. Read tools feed analysis and monitoring; write tools (marked read_only=False) can only be
    called with allow_write=True, which only the publish step passes after Gate E is approved."""

    name = "github"

    def __init__(self, token: str):
        self.http = HttpClient("https://api.github.com", headers={
            "Authorization": f"Bearer {token}", "X-GitHub-Api-Version": "2022-11-28"})

    async def health(self) -> HealthResult:
        r = await self.http.get("/user")
        return HealthResult(integration=self.name, ok=True, mode="live",
                            detail=f"connected as {r.json().get('login', 'token user')}", checked_scopes=["repo"])

    # ------------------------------------------------------------------ read
    async def get_repo(self, repo: str) -> ToolResult:
        d = (await self.http.get(f"/repos/{repo}")).json()
        return ToolResult(ok=True, source_ref=f"GIT:{repo}", data={
            "full_name": d.get("full_name"), "default_branch": d.get("default_branch"),
            "private": d.get("private"), "pushed_at": d.get("pushed_at"), "description": d.get("description")})

    async def list_branches(self, repo: str, per_page: int = 100, page: int = 1) -> ToolResult:
        r = await self.http.get(f"/repos/{repo}/branches", params={"per_page": per_page, "page": page})
        return ToolResult(ok=True, data=r.json(), source_ref=f"GIT:{repo}")

    async def branch_heads(self, repo: str) -> ToolResult:
        """Every branch with the commit it points to and that commit's date: 100 branches per request."""
        owner, name = repo.split("/")
        rows, after = [], None
        for _ in range(MAX_HEAD_PAGES):
            d = (await self.http.query("/graphql", {"query": HEADS, "variables": {"owner": owner, "name": name, "after": after}})).json()
            refs = ((d.get("data") or {}).get("repository") or {}).get("refs")
            if d.get("errors") or refs is None:
                return ToolResult(ok=False, error=((d.get("errors") or [{}])[0].get("message") or "The branches could not be read.")[:300])
            rows += [{"name": n["name"], "sha": n["target"]["oid"], "date": n["target"].get("committedDate")} for n in refs["nodes"] if n.get("target")]
            if not refs["pageInfo"]["hasNextPage"]:
                break
            after = refs["pageInfo"]["endCursor"]
        return ToolResult(ok=True, data=rows, source_ref=f"GIT:{repo}")

    async def get_commit(self, repo: str, ref: str) -> ToolResult:
        d = (await self.http.get(f"/repos/{repo}/commits/{ref}")).json()
        c = d.get("commit", {})
        return ToolResult(ok=True, source_ref=f"GIT:{repo}@{d.get('sha')}",
                          data={"sha": d.get("sha"), "date": c.get("committer", {}).get("date"),
                                "message": c.get("message"), "tree": (c.get("tree") or {}).get("sha")})

    async def list_dir(self, repo: str, path: str = "", ref: str | None = None) -> ToolResult:
        params = {"ref": ref} if ref else None
        d = (await self.http.get(f"/repos/{repo}/contents/{path.strip('/')}", params=params)).json()
        items = d if isinstance(d, list) else [d]
        return ToolResult(ok=True, source_ref=f"GIT:{repo}/{path}", data={"entries": [
            {"name": i.get("name"), "path": i.get("path"), "type": i.get("type"), "html_url": i.get("html_url")}
            for i in items]})

    async def last_commit_for_path(self, repo: str, path: str, ref: str | None = None) -> ToolResult:
        params = {"path": path, "per_page": 1, **({"sha": ref} if ref else {})}
        rows = (await self.http.get(f"/repos/{repo}/commits", params=params)).json()
        if not rows:
            return ToolResult(ok=True, data=None, source_ref=f"GIT:{repo}/{path}")
        c = rows[0]
        return ToolResult(ok=True, source_ref=f"GIT:{repo}@{c.get('sha')}/{path}",
                          data={"sha": c.get("sha"), "date": c.get("commit", {}).get("committer", {}).get("date")})

    async def get_tree(self, repo: str, ref: str) -> ToolResult:
        d = (await self.http.get(f"/repos/{repo}/git/trees/{ref}", params={"recursive": "1"})).json()
        files = [{"path": t["path"], "size": t.get("size", 0), "sha": t.get("sha")}
                 for t in d.get("tree", []) if t.get("type") == "blob"]
        return ToolResult(ok=True, source_ref=f"GIT:{repo}@{ref}",
                          data={"files": files, "truncated": bool(d.get("truncated"))})

    async def get_file(self, repo: str, path: str, ref: str | None = None) -> ToolResult:
        params = {"ref": ref} if ref else None
        d = (await self.http.get(f"/repos/{repo}/contents/{path}", params=params)).json()
        if d.get("size", 0) > MAX_FILE_BYTES or d.get("encoding") != "base64":
            return ToolResult(ok=False, error=f"{path} is larger than {MAX_FILE_BYTES // 1000} kB or not a file")
        text = base64.b64decode(d["content"]).decode("utf-8", errors="replace")
        return ToolResult(ok=True, source_ref=f"GIT:{repo}@{ref}/{path}",
                          data={"path": path, "text": text, "sha": d.get("sha"), "size": d.get("size")})

    async def compare(self, repo: str, base: str, head: str) -> ToolResult:
        d = (await self.http.get(f"/repos/{repo}/compare/{base}...{head}")).json()
        return ToolResult(ok=True, source_ref=f"GIT:{repo}@{base}...{head}", data={
            "status": d.get("status"), "ahead_by": d.get("ahead_by"), "behind_by": d.get("behind_by"),
            "files": [{"path": f["filename"], "status": f.get("status"), "additions": f.get("additions"),
                       "deletions": f.get("deletions")} for f in d.get("files", [])],
            "commits": [{"sha": c["sha"], "date": c.get("commit", {}).get("committer", {}).get("date"),
                         "message": (c.get("commit", {}).get("message") or "").split("\n")[0]}
                        for c in d.get("commits", [])]})

    async def list_commits(self, repo: str, sha: str, since: str | None = None, path: str | None = None) -> ToolResult:
        params = {"sha": sha, "per_page": 100, **({"since": since} if since else {}), **({"path": path} if path else {})}
        rows = (await self.http.get(f"/repos/{repo}/commits", params=params)).json()
        return ToolResult(ok=True, source_ref=f"GIT:{repo}@{sha}", data={"commits": [
            {"sha": c["sha"], "date": c.get("commit", {}).get("committer", {}).get("date"),
             "message": (c.get("commit", {}).get("message") or "").split("\n")[0]} for c in rows]})

    async def get_pull(self, repo: str, number: int) -> ToolResult:
        d = (await self.http.get(f"/repos/{repo}/pulls/{number}")).json()
        return ToolResult(ok=True, source_ref=f"GIT:{repo}#{number}", data={
            "number": d.get("number"), "state": "merged" if d.get("merged") else d.get("state"),
            "url": d.get("html_url"), "merge_sha": d.get("merge_commit_sha"),
            # None while GitHub is still working it out
            "conflict": None if d.get("mergeable") is None else not d["mergeable"]})

    async def pull_files(self, repo: str, number: int) -> ToolResult:
        d = (await self.http.get(f"/repos/{repo}/pulls/{number}")).json()
        rows = (await self.http.get(f"/repos/{repo}/pulls/{number}/files", params={"per_page": 100})).json()
        return ToolResult(ok=True, source_ref=f"GIT:{repo}#{number}", data={
            "number": d.get("number"), "title": d.get("title") or "", "author": (d.get("user") or {}).get("login", ""),
            "state": "merged" if d.get("merged") else d.get("state"), "url": d.get("html_url"),
            "merged_at": d.get("merged_at"), "merge_sha": d.get("merge_commit_sha"),
            "base": (d.get("base") or {}).get("ref"), "head": (d.get("head") or {}).get("ref"),
            "body": (d.get("body") or "")[:4000],
            "files": [{"path": f["filename"], "status": f.get("status"), "additions": f.get("additions"),
                       "deletions": f.get("deletions")} for f in rows]})

    # ------------------------------------------------------------------ write (publish step only)
    async def create_tree(self, repo: str, base_tree: str, files: list[dict]) -> ToolResult:
        tree = [{"path": f["path"], "mode": "100644", "type": "blob", "content": f["content"]} for f in files]
        d = (await self.http.send("POST", f"/repos/{repo}/git/trees", {"base_tree": base_tree, "tree": tree})).json()
        return ToolResult(ok=True, data={"sha": d["sha"]}, source_ref=f"GIT:{repo}")

    async def create_commit(self, repo: str, message: str, tree: str, parent: str) -> ToolResult:
        d = (await self.http.send("POST", f"/repos/{repo}/git/commits",
                                  {"message": message, "tree": tree, "parents": [parent]})).json()
        return ToolResult(ok=True, data={"sha": d["sha"]}, source_ref=f"GIT:{repo}@{d['sha']}")

    async def create_ref(self, repo: str, branch: str, sha: str) -> ToolResult:
        await self.http.send("POST", f"/repos/{repo}/git/refs", {"ref": f"refs/heads/{branch}", "sha": sha})
        return ToolResult(ok=True, data={"branch": branch, "sha": sha}, source_ref=f"GIT:{repo}:{branch}")

    async def create_pull(self, repo: str, title: str, head: str, base: str, body: str) -> ToolResult:
        d = (await self.http.send("POST", f"/repos/{repo}/pulls",
                                  {"title": title, "head": head, "base": base, "body": body})).json()
        return ToolResult(ok=True, data={"number": d["number"], "url": d["html_url"], "state": d["state"]},
                          source_ref=f"GIT:{repo}#{d['number']}")

    def tools(self) -> list[Tool]:
        R = lambda **p: obj(["repo", *[k for k in p if k != "_opt"]], repo=REPO_SCHEMA, **p)  # noqa: E731
        return [
            Tool(ToolSpec(name="git.get_repo", integration=self.name, description="Repository metadata and default branch.",
                          input_schema=R()), self.get_repo),
            Tool(ToolSpec(name="git.list_branches", integration=self.name, description="List branches.",
                          input_schema=obj(["repo"], repo=REPO_SCHEMA, per_page={"type": "integer", "minimum": 1, "maximum": 100},
                                           page={"type": "integer", "minimum": 1})),
                 self.list_branches),
            Tool(ToolSpec(name="git.branch_heads", integration=self.name, description="Every branch with its latest commit and date.",
                          input_schema=R()), self.branch_heads, cache_ttl=120),
            Tool(ToolSpec(name="git.get_commit", integration=self.name, description="Resolve a branch or ref to a commit.",
                          input_schema=R(ref=REF)), self.get_commit, cache_ttl=60),
            Tool(ToolSpec(name="git.list_dir", integration=self.name, description="List files in a folder.",
                          input_schema=obj(["repo"], repo=REPO_SCHEMA, path={"type": "string"}, ref=REF)), self.list_dir),
            Tool(ToolSpec(name="git.last_commit_for_path", integration=self.name, description="Last commit touching a path.",
                          input_schema=obj(["repo", "path"], repo=REPO_SCHEMA, path={"type": "string", "minLength": 1}, ref=REF)),
                 self.last_commit_for_path),
            Tool(ToolSpec(name="git.get_tree", integration=self.name, description="Every file path at a commit.",
                          input_schema=R(ref=REF)), self.get_tree, cache_ttl=3600),
            Tool(ToolSpec(name="git.get_file", integration=self.name, description="Text of one file at a ref (max 400 kB).",
                          input_schema=obj(["repo", "path"], repo=REPO_SCHEMA, path={"type": "string", "minLength": 1}, ref=REF)),
                 self.get_file, cache_ttl=3600),
            Tool(ToolSpec(name="git.compare", integration=self.name, description="Files and commits between two refs.",
                          input_schema=R(base=REF, head=REF)), self.compare, cache_ttl=60),
            Tool(ToolSpec(name="git.list_commits", integration=self.name, description="Commits on a ref, optionally since a date or for a path.",
                          input_schema=obj(["repo", "sha"], repo=REPO_SCHEMA, sha=REF, since={"type": "string"}, path={"type": "string"})),
                 self.list_commits, cache_ttl=60),
            Tool(ToolSpec(name="git.get_pull", integration=self.name, description="Pull request state.",
                          input_schema=obj(["repo", "number"], repo=REPO_SCHEMA, number={"type": "integer", "minimum": 1})),
                 self.get_pull, cache_ttl=0),
            Tool(ToolSpec(name="git.pull_files", integration=self.name,
                          description="A pull request: title, author, state, merge commit, and the files it changed.",
                          input_schema=obj(["repo", "number"], repo=REPO_SCHEMA, number={"type": "integer", "minimum": 1})),
                 self.pull_files, cache_ttl=60),
            Tool(ToolSpec(name="git.create_tree", integration=self.name, read_only=False,
                          description="Create a Git tree with file contents on top of a base tree.",
                          input_schema=obj(["repo", "base_tree", "files"], repo=REPO_SCHEMA, base_tree=SHA,
                                           files={"type": "array", "minItems": 1, "items": obj(
                                               ["path", "content"], path={"type": "string", "minLength": 1},
                                               content={"type": "string"})})), self.create_tree, cache_ttl=0),
            Tool(ToolSpec(name="git.create_commit", integration=self.name, read_only=False,
                          description="Create a commit from a tree with one parent.",
                          input_schema=obj(["repo", "message", "tree", "parent"], repo=REPO_SCHEMA,
                                           message={"type": "string", "minLength": 1}, tree=SHA, parent=SHA)),
                 self.create_commit, cache_ttl=0),
            Tool(ToolSpec(name="git.create_ref", integration=self.name, read_only=False,
                          description="Create a new branch pointing at a commit. Never moves an existing branch.",
                          input_schema=obj(["repo", "branch", "sha"], repo=REPO_SCHEMA,
                                           branch={"type": "string", "pattern": "^docs/[A-Za-z0-9._/-]+$"}, sha=SHA)),
                 self.create_ref, cache_ttl=0),
            Tool(ToolSpec(name="git.create_pull", integration=self.name, read_only=False,
                          description="Open a pull request from a docs/ branch.",
                          input_schema=obj(["repo", "title", "head", "base", "body"], repo=REPO_SCHEMA,
                                           title={"type": "string", "minLength": 1}, head={"type": "string", "pattern": "^docs/"},
                                           base=REF, body={"type": "string"})), self.create_pull, cache_ttl=0),
        ]
