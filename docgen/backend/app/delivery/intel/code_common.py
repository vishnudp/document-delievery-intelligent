"""What the code insights share: their settings, the record of a code change and how one is read from any Git host, merge readiness."""
from __future__ import annotations

import re
from datetime import date, datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.delivery import config, insights
from app.delivery.models import DiCodeChange, DiPerson, DiWorkItem

_L = ("platform", "tenant", "business_unit", "project")
config.register(config.Key("code.stale_days", "Days a story may be in progress without a branch or pull request", "int", 3, _L, "Engineering",
                           minimum=0, maximum=60, help="Code intelligence flags a story in progress for longer than this with no code change naming it."))
config.register(config.Key("code.large_pr_lines", "Lines changed above which a pull request is large", "int", 400, _L, "Engineering",
                           minimum=10, maximum=100_000, help="Additions plus deletions. Large pull requests are slower and harder to review well."))
config.register(config.Key("code.review_sla_hours", "Hours a pull request may wait for its first review", "int", 24, _L, "Engineering",
                           minimum=1, maximum=720, help="An open pull request with no review after this many hours is overdue."))
config.register(config.Key("code.required_approvals", "Approvals a pull request needs before it is merged", "int", 1, _L, "Engineering",
                           minimum=0, maximum=10, help="Used for merge readiness."))
config.register(config.Key("tech_debt.capacity_share", "Share of a sprint's capacity to spend on technical debt", "float", 0.15, _L, "Engineering",
                           minimum=0, maximum=1, help="0.15: technical debt intelligence proposes debt items worth about 15% of the next sprint's capacity."))

OPEN_ITEM = ("todo", "in_progress", "in_review", "qa", "uat", "blocked")
CLOSED_ITEM = ("done", "cancelled")
KINDS = ("pull_request", "commit", "branch")
STATES = ("open", "draft", "merged", "closed", "pushed")
MAX_PATHS = 300
QUALITY_KEYS = ("gate", "bugs", "vulnerabilities", "security_hotspots", "code_smells", "duplicated_lines_density", "coverage", "url", "analysed_at")


def setting(ctx: insights.Ctx, key: str) -> Any:
    return config.value(ctx.db, ctx.tenant_id, ctx.project_id, key)


# ------------------------------------------------------------------ one code change

class ChangeIn(BaseModel):
    """A pull request, commit or branch, as recorded by hand, uploaded or pulled."""
    kind: Literal["pull_request", "commit", "branch"] = "pull_request"
    repo: str = Field(default="", max_length=200)
    ref: str = Field(min_length=1, max_length=200)                 # PR number, commit sha or branch name
    title: str = Field(default="", max_length=500)
    message: str = Field(default="", max_length=5000)              # of a commit: searched for keys, its first line is the title
    author: str = Field(default="", max_length=120)
    branch: str = Field(default="", max_length=200)
    base_branch: str = Field(default="", max_length=200)
    status: str = ""                                               # open | draft | merged | closed | pushed (default: open, pushed for a commit)
    item_keys: list[str] = Field(default_factory=list, max_length=50)    # empty: found in the title, branch and message
    services: list[str] = Field(default_factory=list, max_length=50)
    reviewers: list[str] = Field(default_factory=list, max_length=50)
    approvals: int = Field(default=0, ge=0, le=100)
    changes_requested: int = Field(default=0, ge=0, le=100)
    comments: int = Field(default=0, ge=0, le=100_000)
    additions: int = Field(default=0, ge=0, le=10_000_000)
    deletions: int = Field(default=0, ge=0, le=10_000_000)
    files_changed: int = Field(default=0, ge=0, le=1_000_000)
    checks: Literal["passed", "failed", "pending", ""] = ""
    mergeable: bool | None = None
    opened_at: datetime | None = None                              # of a commit: its date
    first_review_at: datetime | None = None
    merged_at: datetime | None = None
    closed_at: datetime | None = None
    url: str = Field(default="", max_length=500)
    paths: list[str] = Field(default_factory=list, max_length=MAX_PATHS)   # files it changes, when the host says; empty: not said
    quality: dict | None = None                                    # SonarQube analysis of a pull request (QUALITY_KEYS); None: not said

    @field_validator("paths")
    @classmethod
    def _paths(cls, v: list[str]) -> list[str]:
        if any(len(x) > 400 for x in v):
            raise ValueError("a path is at most 400 characters")
        return list(dict.fromkeys(x.strip() for x in v if x and x.strip()))

    @field_validator("quality")
    @classmethod
    def _quality(cls, v: dict | None) -> dict | None:
        """Only the figures the insights read are kept: the gate (OK or ERROR), counts, percentages, the link and the date."""
        if v is None:
            return None
        out: dict[str, Any] = {}
        for k in QUALITY_KEYS:
            x = v.get(k)
            if x is None or x == "":
                continue
            if k == "gate":
                out[k] = str(x).upper()[:10]
            elif k in ("url", "analysed_at"):
                out[k] = str(x)[:500]
            else:
                try:
                    out[k] = float(x) if k in ("duplicated_lines_density", "coverage") else int(float(x))
                except (TypeError, ValueError):
                    raise ValueError(f"quality.{k} must be a number") from None
        return out

    @field_validator("status")
    @classmethod
    def _status(cls, v: str) -> str:
        v = (v or "").strip().lower()
        if v and v not in STATES:
            raise ValueError(f"status is one of {', '.join(STATES)}")
        return v

    @field_validator("url")
    @classmethod
    def _url(cls, v: str) -> str:
        if v and not re.match(r"^https?://", v):
            raise ValueError("url must start with http:// or https://")
        return v

    def checked(self) -> ChangeIn:
        if self.opened_at and self.merged_at and _utc(self.merged_at) < _utc(self.opened_at):
            raise ValueError("merged_at is before opened_at")
        if self.opened_at and self.first_review_at and _utc(self.first_review_at) < _utc(self.opened_at):
            raise ValueError("first_review_at is before opened_at")
        return self


def _utc(x: datetime) -> datetime:
    return x if x.tzinfo else x.replace(tzinfo=timezone.utc)


def _login(v: Any) -> str:
    """A user name from GitHub (login), GitLab (username, name) or Bitbucket (nickname, display_name; a commit's author has user and raw)."""
    if isinstance(v, dict):
        got = v.get("login") or v.get("username") or v.get("name") or v.get("nickname") or v.get("display_name")
        if not got and isinstance(v.get("user"), dict):
            got = _login(v["user"])
        if not got and v.get("raw"):
            got = str(v["raw"]).split("<", 1)[0].strip()
        return str(got or "")
    return str(v or "")


def _path_list(r: dict) -> list[str]:
    """The changed files: paths (ours), files (GitHub: filename), changes (GitLab: new_path) or diffstat (Bitbucket: new.path)."""
    raw = r.get("paths")
    if raw is None:
        raw = r.get("files") if isinstance(r.get("files"), list) else r.get("changes") if isinstance(r.get("changes"), list) else r.get("diffstat")
    out: list[str] = []
    for f in raw if isinstance(raw, list) else []:
        if isinstance(f, dict):
            new, old = f.get("new"), f.get("old")
            f = (f.get("filename") or f.get("new_path") or f.get("path") or (new.get("path") if isinstance(new, dict) else "")
                 or (old.get("path") if isinstance(old, dict) else "") or f.get("old_path") or "")
        f = str(f or "").strip()
        if f and f not in out:
            out.append(f[:400])
    return out[:MAX_PATHS]


def _branch_name(v: Any) -> str:
    """head / base (GitHub: ref), source / destination (Bitbucket: branch.name) or a plain name."""
    if isinstance(v, dict):
        b = v.get("branch")
        return str(v.get("ref") or (b.get("name") if isinstance(b, dict) else b) or v.get("name") or "")
    return str(v or "")


def _is_branch(r: dict) -> bool:
    """A branch: kind or type says so, or a name with its head commit (GitHub commit, Bitbucket target) and no number."""
    if r.get("kind") == "branch" or r.get("type") == "branch":
        return True
    return bool(r.get("name")) and isinstance(r.get("commit") or r.get("target"), dict) and not any(k in r for k in ("number", "iid", "sha", "hash", "kind"))


def _branch(r: dict, out: dict) -> dict:
    """A branch: its name is the ref; its date, author and sha are those of its head commit; merged when the host says so."""
    head = r.get("commit") if isinstance(r.get("commit"), dict) else r.get("target") if isinstance(r.get("target"), dict) else {}
    name = str(r.get("ref") or r.get("name") or r.get("branch") or "")[:200]
    links = r.get("links") if isinstance(r.get("links"), dict) else {}
    html = links.get("html") if isinstance(links.get("html"), dict) else {}
    out.update(kind="branch", ref=name, branch=name, title=str(r.get("title") or name)[:500],
               author=_login(r.get("author")) or _login(head.get("author")) or str(head.get("author_name") or ""),
               url=str(r.get("url") or r.get("web_url") or html.get("href") or ""),
               status=r.get("status") or ("merged" if r.get("merged") else "open"))
    out["opened_at"] = (r.get("opened_at") or r.get("date") or head.get("committed_date") or head.get("date")
                        or ((head.get("author") or {}).get("date") if isinstance(head.get("author"), dict) else None))
    return out


def _names(v: Any) -> list[str]:
    if isinstance(v, str):
        return [x.strip() for x in v.split(",") if x.strip()]
    return [n for n in (_login(x) for x in v or []) if n]


def normalise(raw: dict, repo: str = "") -> dict:
    """A change in the shape of ChangeIn, from the tools github.pulls, gitlab.merge_requests and bitbucket.pulls, an export of GitHub, GitLab
    or Bitbucket, or ChangeIn itself. A branch is a name with its head commit; a commit has a sha (Bitbucket: hash); the rest are pull
    requests (GitHub number, GitLab iid, Bitbucket id). Changed files come from paths, files, changes (GitLab) or diffstat (Bitbucket)."""
    if not isinstance(raw, dict):
        raise ValueError("each change is an object")
    r = dict(raw)
    commit = r.get("commit") if isinstance(r.get("commit"), dict) else {}
    out: dict[str, Any] = {k: r[k] for k in ChangeIn.model_fields if k in r and r[k] is not None}
    out["repo"] = str(r.get("repo") or repo or "")[:200]
    out["paths"] = _path_list(r)
    if isinstance(r.get("quality"), dict):
        out["quality"] = r["quality"]
    if _is_branch(r):
        return _branch(r, out)
    is_commit = r.get("kind") == "commit" or (("sha" in r or "hash" in r) and "number" not in r and "iid" not in r) or (bool(commit) and "number" not in r)
    if is_commit:
        msg = str(r.get("message") or commit.get("message") or "")
        out.update(kind="commit", ref=str(r.get("ref") or r.get("sha") or r.get("hash") or r.get("id") or ""), message=msg[:5000],
                   title=str(r.get("title") or msg.split("\n", 1)[0])[:500],
                   author=_login(r.get("author")) or _login((commit.get("author") or {})) or str(r.get("author_name") or ""),
                   status=r.get("status") or "pushed", url=str(r.get("url") or r.get("html_url") or r.get("web_url") or ""))
        out["opened_at"] = r.get("opened_at") or r.get("date") or r.get("committed_date") or r.get("authored_date") or (commit.get("author") or {}).get("date")
        return out
    out["kind"] = r.get("kind") or "pull_request"
    out["ref"] = str(r.get("ref") or r.get("number") or r.get("iid") or r.get("id") or "")
    out["author"] = _login(r.get("author") or r.get("user"))
    out["branch"] = _branch_name(r.get("branch") or r.get("head") or r.get("source_branch") or r.get("source"))[:200]
    out["base_branch"] = _branch_name(r.get("base_branch") or r.get("base") or r.get("target_branch") or r.get("destination"))[:200]
    links = r.get("links") if isinstance(r.get("links"), dict) else {}
    html = links.get("html") if isinstance(links.get("html"), dict) else {}
    out["url"] = str(r.get("url") or r.get("html_url") or r.get("web_url") or html.get("href") or "")
    out["opened_at"] = r.get("opened_at") or r.get("created_at") or r.get("created_on")
    participants = [x for x in r.get("participants") or [] if isinstance(x, dict)]          # Bitbucket
    out["reviewers"] = _names(r.get("reviewers") or r.get("requested_reviewers")
                              or [x.get("user") for x in participants if x.get("role") == "REVIEWER" or x.get("approved")] or [])
    if "approvals" not in out and participants:
        out["approvals"] = sum(1 for x in participants if x.get("approved"))
    if "changes_requested" not in out and participants:
        out["changes_requested"] = sum(1 for x in participants if x.get("state") == "changes_requested")
    for a, b in (("files_changed", "changed_files"), ("comments", "user_notes_count"), ("comments", "comment_count")):
        if a not in out and r.get(b) is not None:
            out[a] = r[b]
    if "files_changed" not in out and out["paths"]:
        out["files_changed"] = len(out["paths"])
    if not r.get("status"):
        state = str(r.get("state") or "open").lower()
        merged = bool(r.get("merged") or r.get("merged_at")) or state == "merged"
        closed = state in ("closed", "declined", "superseded")
        out["status"] = "merged" if merged else "closed" if closed else "draft" if (r.get("draft") or r.get("work_in_progress")) else "open"
    if out["kind"] == "branch" and not out["branch"]:
        out["branch"] = out["ref"]
    return out


def parse(raw: dict, repo: str = "") -> ChangeIn:
    return ChangeIn.model_validate(normalise(raw, repo)).checked()


def problem(e: Exception) -> str:
    if isinstance(e, ValidationError):
        return "; ".join(f"{'.'.join(map(str, x['loc'])) or 'change'}: {x['msg']}" for x in e.errors())[:300]
    return str(e)[:300]


def keys_of(body: ChangeIn) -> list[str]:
    branch = body.branch or (body.ref if body.kind == "branch" else "")         # a branch's name is its ref
    keys = [k.strip().upper() for k in body.item_keys if k.strip()] or insights.item_keys(body.title, branch, body.message)
    return list(dict.fromkeys(keys))[:50]


FIELDS = ("title", "author", "branch", "base_branch", "status", "item_keys", "services", "reviewers", "approvals", "changes_requested", "comments",
          "additions", "deletions", "files_changed", "checks", "mergeable", "opened_at", "first_review_at", "merged_at", "closed_at", "url",
          "paths", "quality")
# paths and quality: a pull that does not say them (no file list, no SonarQube) keeps what an earlier one said


def values(body: ChangeIn) -> dict:
    """The columns to write. paths and quality are left out when the change does not say them, so another source's answer stays."""
    v = body.model_dump()
    v["status"] = body.status or ("pushed" if body.kind == "commit" else "open")
    v["item_keys"] = keys_of(body)
    if body.kind == "branch" and not v["branch"]:
        v["branch"] = body.ref
    v["services"] = list(dict.fromkeys(s.strip() for s in body.services if s.strip()))
    if not v["services"] and body.paths:                                   # the top-level folders of the files it changes
        from app.tools.eng_code import services_of
        v["services"] = services_of(body.paths)
    v["opened_at"] = _utc(body.opened_at) if body.opened_at else insights.now()
    for k in ("first_review_at", "merged_at", "closed_at"):
        v[k] = _utc(v[k]) if v[k] else None
    if v["status"] == "merged" and not v["merged_at"]:
        v["merged_at"] = v["closed_at"]
    if not body.paths:
        v.pop("paths")
    if body.quality is None:
        v.pop("quality")
    return {k: v[k] for k in FIELDS if k in v}


def _same(a: Any, b: Any) -> bool:
    if isinstance(a, datetime) and isinstance(b, datetime):
        return _utc(a) == _utc(b)
    return a == b


def upsert(db: Session, tenant_id: str, project_id: str, actor: str, body: ChangeIn, source: str, write: bool = True) -> tuple[DiCodeChange | None, str]:
    """Adds or updates the change with this kind, repository and ref. Returns it and "new", "changed" or "unchanged".
    A change that does not say when (a branch whose head commit date is unknown) keeps the date it was first recorded with."""
    x = db.scalar(select(DiCodeChange).where(DiCodeChange.project_id == project_id, DiCodeChange.kind == body.kind,
                                             DiCodeChange.repo == body.repo, DiCodeChange.ref == body.ref))
    v = values(body)
    if x is not None and body.opened_at is None:
        v["opened_at"] = x.opened_at
    if x is not None and all(_same(getattr(x, k), v[k]) for k in v):
        return x, "unchanged"
    state = "new" if x is None else "changed"
    if not write:
        return x, state
    if x is None:
        x = DiCodeChange(tenant_id=tenant_id, project_id=project_id, kind=body.kind, repo=body.repo, ref=body.ref)
        db.add(x)
    for k, val in v.items():
        setattr(x, k, val)
    x.source = source
    db.flush()
    return x, state


def view(x: DiCodeChange) -> dict:
    return {"id": x.id, "kind": x.kind, "repo": x.repo, "ref": x.ref, "title": x.title, "author": x.author, "branch": x.branch,
            "base_branch": x.base_branch, "status": x.status, "item_keys": x.item_keys or [], "services": x.services or [],
            "reviewers": x.reviewers or [], "approvals": x.approvals, "changes_requested": x.changes_requested, "comments": x.comments,
            "additions": x.additions, "deletions": x.deletions, "files_changed": x.files_changed, "checks": x.checks, "mergeable": x.mergeable,
            "opened_at": _iso(x.opened_at), "first_review_at": _iso(x.first_review_at), "merged_at": _iso(x.merged_at),
            "closed_at": _iso(x.closed_at), "url": x.url, "source": x.source, "paths": x.paths or [], "quality": x.quality}


def _iso(x: datetime | None) -> str | None:
    return _utc(x).isoformat(timespec="seconds") if x else None


# ------------------------------------------------------------------ reading for the insights

def changes(db: Session, project_id: str, repo: str = "", kinds: tuple[str, ...] = KINDS) -> list[DiCodeChange]:
    q = select(DiCodeChange).where(DiCodeChange.project_id == project_id, DiCodeChange.kind.in_(kinds))
    if repo:
        q = q.where(DiCodeChange.repo == repo)
    return list(db.scalars(q.order_by(DiCodeChange.opened_at)))


def project_keys(db: Session, project_id: str) -> tuple[set[str], set[str]]:
    """The keys of the project's work items, and their prefixes (DDMD). A key with another prefix (UTF-8, ISO-9001) names no story."""
    keys = {k.upper() for k in db.scalars(select(DiWorkItem.key).where(DiWorkItem.project_id == project_id))}
    return keys, {k.rsplit("-", 1)[0] for k in keys}


def story_keys(x: DiCodeChange, prefixes: set[str]) -> list[str]:
    return [k for k in (x.item_keys or []) if k.rsplit("-", 1)[0] in prefixes]


def lines(x: DiCodeChange) -> int:
    return int(x.additions or 0) + int(x.deletions or 0)


def when(x: DiCodeChange) -> datetime:
    return _utc(x.merged_at or x.opened_at or x.created_at)


def day_start(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, tzinfo=timezone.utc)


def on(x: datetime | None) -> date | None:
    return _utc(x).date() if x else None


def readiness(x: DiCodeChange, required: int, sla_hours: float, large: int, prefixes: set[str], now: datetime | None = None) -> tuple[str, str]:
    """Merge readiness of an open pull request: (state, why). The first thing in the way wins."""
    now = now or insights.now()
    if x.status == "draft":
        return "draft", "still a draft"
    if x.mergeable is False:
        return "conflicts", "has conflicts with its base branch"
    if x.checks == "failed":
        return "checks failing", "its checks fail"
    if x.changes_requested and x.approvals < required:
        return "changes requested", f"{x.changes_requested} review(s) asked for changes"
    if x.approvals < required:
        waited = insights.hours_between(x.opened_at, now) or 0
        if not x.first_review_at and waited > sla_hours:
            return "overdue for review", f"no review after {waited:g} h (limit {sla_hours:g} h)"
        return "waiting for review", f"{x.approvals} of {required} approval(s)"
    if not story_keys(x, prefixes):
        return "not linked", "names no story"
    if x.checks == "pending":
        return "waiting for checks", "its checks are still running"
    return "ready", "approved, checks passed" + (f"; large ({lines(x)} lines)" if lines(x) > large else "")


def people(db: Session, project_id: str) -> list[DiPerson]:
    return list(db.scalars(select(DiPerson).where(DiPerson.project_id == project_id)))


def aliases(db: Session, project_id: str, person: str) -> set[str]:
    """The names one person goes by in the records: the user name and the display name of the team list."""
    p = person.strip().lower()
    out = {p}
    for x in people(db, project_id):
        names = {(x.person or "").lower(), (x.display_name or "").lower()} - {""}
        if p in names:
            out |= names
    return out
