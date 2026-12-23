"""Build intelligence (DevOps and release → Build): what each build produced, what it carries and where it went.

The build figures themselves (history of runs, success rate, durations, flaky builds, broken pipelines, DORA) are those of CI/CD
intelligence (pipeline_cicd.py), and are not worked out twice here. This file adds the provenance of builds:

    build → commit → pull request → story        which stories a build carries
    build → artifact (image, package, binary)    what it produced, with version and digest
    artifact → deployment                         where each artifact runs now, and deployments nobody can trace to a build

Where artifacts come from (di_build_artifacts):
* the connector "Container registry" (kind docker_registry; Import → Connectors): the tags of an image repository with digest, date,
  size and the OCI label org.opencontainers.image.revision (the commit). app/tools/devops_registry.py reads it, only with GET;
* the CI connectors (GitHub Actions, Jenkins, GitLab), when their runs carry a list "artifacts": the AFTER_PULL hook below records them
  against the build of that run (the demonstration CI data carries none);
* POST …/builds/artifacts (one) and POST …/builds/artifacts/upload (a JSON array, previewed first).
An artifact is recorded once: the same source and source id, or the same image name and digest, update the one there is.

How things are matched (no model, only records):
* commit: two commit ids match when they are equal or, both being at least 7 characters long, one starts with the other
  (a1c9e02 matches a1c9e02f…);
* build of an artifact: the build named by the artifact (id, address or source id), otherwise the latest build of the same commit
  started before the artifact was made (a succeeded one first);
* pull requests of a build: those whose head branch is the build's branch, and the merged ones naming a story of the build's commit;
* stories of a build: the work item keys of the project named by its commit and those pull requests;
* deployment of an artifact: the deployment's artifact field names it (name:version or name@digest; the registry host may be left out),
  otherwise its build reference is the artifact's build, otherwise the same service and version, otherwise the same commit;
* deployed now: the latest successful deployment of each environment and service.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from typing import Any

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field, ValidationError, model_validator
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_actor, get_container, get_db
from app.container import Container
from app.delivery import connectors, insights
from app.delivery.api import project
from app.delivery.api_more import _gate, _see
from app.delivery.insights import Col, Ctx, Note, Report, Section, Tile
from app.delivery.intel import code_common as cc
from app.delivery.intel import pipeline_cicd
from app.delivery.intel.pipeline_base import aware, module_on, parse_time, production
from app.delivery.models import DiBuild, DiBuildArtifact, DiCodeChange, DiDeployment
from app.pipeline.engine import audit

MODULE = "builds"
ARTIFACT_KINDS = ("image", "package", "binary", "other")
MIN_SHA = 7
DEFAULT_BRANCHES = ("main", "master", "develop", "trunk")
FIELDS = ("kind", "name", "version", "digest", "size_bytes", "service", "repo", "commit_sha", "url", "built_at")


# ------------------------------------------------------------------ matching

def sha_match(a: str | None, b: str | None) -> bool:
    """Equal, or (both at least 7 characters) one starts with the other: a short and a full id of the same commit."""
    a, b = (a or "").strip().lower(), (b or "").strip().lower()
    if not a or not b:
        return False
    if a == b:
        return True
    return min(len(a), len(b)) >= MIN_SHA and (a.startswith(b) or b.startswith(a))


def short_name(name: str) -> str:
    """The image name without its registry host: registry.example.com/learning/api → learning/api; docker.io/library/x → library/x."""
    parts = (name or "").strip().lower().split("/")
    if len(parts) > 1 and ("." in parts[0] or ":" in parts[0] or parts[0] == "localhost"):
        parts = parts[1:]
    return "/".join(parts)


def split_ref(ref: str) -> tuple[str, str, str]:
    """An image reference → (name, tag, digest): reg/app:1.4 → (reg/app, 1.4, ""); reg/app@sha256:ab → (reg/app, "", sha256:ab)."""
    ref = (ref or "").strip()
    name, _, digest = ref.partition("@")
    tag = ""
    last = name.rsplit("/", 1)[-1]
    if ":" in last:
        name, tag = name.rsplit(":", 1)
    return name, tag, digest


def service_of(name: str) -> str:
    return short_name(split_ref(name)[0]).rsplit("/", 1)[-1]


def git_repo(source: str) -> str:
    """https://github.com/example/learning-portal(.git) → example/learning-portal."""
    m = re.match(r"^(?:https?://|git@)[^/:]+[/:](.+?)(?:\.git)?/?$", (source or "").strip())
    return (m.group(1) if m else (source or "").strip())[:200]


# ------------------------------------------------------------------ recording artifacts

class ArtifactIn(BaseModel):
    kind: str = Field(default="image", pattern="^(image|package|binary|other)$")
    name: str = Field(min_length=1, max_length=300)                 # registry.example.com/learning/api, or a package name
    version: str = Field(default="", max_length=120)               # tag or version
    digest: str = Field(default="", max_length=100)                # sha256:…
    size_bytes: int | None = Field(default=None, ge=0)
    service: str = Field(default="", max_length=120)               # empty: the last part of the name
    repo: str = Field(default="", max_length=200)                  # the Git repository it was built from
    commit_sha: str = Field(default="", max_length=64)
    url: str = Field(default="", max_length=500)
    build: str = Field(default="", max_length=500)                 # the build that made it: its id, address or source id
    built_at: datetime | None = None
    source: str = Field(default="api", pattern="^[a-z0-9_\\-]{1,60}$")
    source_id: str = Field(default="", max_length=300)

    @model_validator(mode="after")
    def _known(self) -> "ArtifactIn":
        if not self.version and not self.digest:
            raise ValueError("an artifact needs a version (tag) or a digest")
        return self

    def key(self) -> str:
        return (self.source_id or (f"{self.name}@{self.digest}" if self.digest else f"{self.name}:{self.version}"))[:300]


LABEL = "org.opencontainers.image."


def normalise(raw: dict) -> dict:
    """An artifact as other tools write it: tag, revision, sha, commit, created, size, image, type and the OCI labels are understood;
    a name with its tag or digest (reg/app:1.4, reg/app@sha256:…) is split."""
    r = dict(raw)
    labels = r.pop("labels", None) or {}
    for a, b in (("tag", "version"), ("revision", "commit_sha"), ("sha", "commit_sha"), ("commit", "commit_sha"), ("created", "built_at"),
                 ("created_at", "built_at"), ("size", "size_bytes"), ("image", "name"), ("type", "kind"), ("build_id", "build"),
                 ("build_url", "build"), ("repository", "repo")):
        if a in r and b not in r:
            r[b] = r.pop(a)
        else:
            r.pop(a, None)
    if isinstance(labels, dict):
        r.setdefault("commit_sha", labels.get(LABEL + "revision") or "")
        r.setdefault("version", labels.get(LABEL + "version") or "")
        if labels.get(LABEL + "source") and not r.get("repo"):
            r["repo"] = git_repo(labels[LABEL + "source"])
    if isinstance(r.get("name"), str) and not r.get("version") and not r.get("digest"):
        n, t, dg = split_ref(r["name"])
        r.update(name=n, version=t, digest=dg)
    if isinstance(r.get("repo"), str) and r["repo"].startswith(("http", "git@")):
        r["repo"] = git_repo(r["repo"])
    if isinstance(r.get("kind"), str):
        r["kind"] = r["kind"].strip().lower() if r["kind"].strip().lower() in ARTIFACT_KINDS else "other"
    for k in ("version", "commit_sha", "build", "source_id"):
        if r.get(k) is not None and not isinstance(r[k], str):
            r[k] = str(r[k])
    return {k: v for k, v in r.items() if v is not None}


def find_build(db: Session, project_id: str, ref: str = "", commit: str = "", at: datetime | None = None) -> DiBuild | None:
    """The build named by ref (id, address or source id); otherwise the latest build of the commit started before `at`
    (a succeeded one first), otherwise the latest build of the commit at all."""
    if ref:
        b = db.scalar(select(DiBuild).where(DiBuild.project_id == project_id, or_(DiBuild.id == ref, DiBuild.url == ref, DiBuild.source_id == ref)).limit(1))
        if b is not None:
            return b
    c = (commit or "").strip().lower()
    if not c:
        return None
    q = select(DiBuild).where(DiBuild.project_id == project_id)
    q = q.where(DiBuild.commit_sha.like(c[:MIN_SHA] + "%")) if len(c) >= MIN_SHA else q.where(DiBuild.commit_sha == c)
    cands = [b for b in db.scalars(q) if sha_match(b.commit_sha, c)]
    if not cands:
        return None
    at = aware(at)
    before = [b for b in cands if at is None or aware(b.started_at) <= at]
    pool = before or cands
    return max(pool, key=lambda b: (b.status == "succeeded", aware(b.started_at)))


def upsert(db: Session, tenant_id: str, project_id: str, body: ArtifactIn, write: bool = True) -> tuple[DiBuildArtifact | None, str, DiBuild | None]:
    """Adds an artifact, or updates the one with the same source and source id, or the same name and digest. Returns it, new | changed |
    unchanged, and the build it is linked to. An existing link to a build is never removed."""
    key = body.key()
    x = db.scalar(select(DiBuildArtifact).where(DiBuildArtifact.project_id == project_id, DiBuildArtifact.source == body.source,
                                                DiBuildArtifact.source_id == key))
    if x is None and body.digest:
        x = next((a for a in db.scalars(select(DiBuildArtifact).where(DiBuildArtifact.project_id == project_id, DiBuildArtifact.digest == body.digest))
                  if short_name(a.name) == short_name(body.name)), None)
    built_at = aware(body.built_at)
    build = find_build(db, project_id, body.build, body.commit_sha, built_at)
    vals: dict[str, Any] = {"kind": body.kind, "name": body.name, "version": body.version, "digest": body.digest, "size_bytes": body.size_bytes,
                            "service": body.service or service_of(body.name), "repo": body.repo or (build.repo if build else ""),
                            "commit_sha": body.commit_sha or (build.commit_sha if build else ""), "url": body.url,
                            "built_at": built_at or (aware(build.finished_at or build.started_at) if build else None)}
    if x is None:
        if not write:
            return None, "new", build
        x = DiBuildArtifact(tenant_id=tenant_id, project_id=project_id, source=body.source, source_id=key, build_id=build.id if build else None, **vals)
        db.add(x)
        db.flush()
        return x, "new", build
    changed = [f for f in FIELDS if vals[f] not in (None, "") and (aware(getattr(x, f)) if f == "built_at" else getattr(x, f)) != vals[f]]
    relink = build is not None and x.build_id != build.id and x.build_id is None
    if write:
        for f in changed:
            setattr(x, f, vals[f])
        if relink:
            x.build_id = build.id
    return x, "changed" if changed or relink else "unchanged", build if build else (db.get(DiBuild, x.build_id) if x.build_id else None)


def view(a: DiBuildArtifact, build: DiBuild | None = None) -> dict:
    return {"id": a.id, "kind": a.kind, "name": a.name, "version": a.version, "digest": a.digest, "size_bytes": a.size_bytes, "service": a.service,
            "repo": a.repo, "commit_sha": a.commit_sha, "url": a.url, "build_id": a.build_id, "built_at": a.built_at.isoformat() if a.built_at else None,
            "source": a.source, "source_id": a.source_id,
            "build": {"id": build.id, "pipeline": build.pipeline, "status": build.status, "url": build.url} if build else None}


# ------------------------------------------------------------------ the connector "Container registry"

def _apply(db: Session, tenant_id: str, project_id: str, actor: str, source, data: dict, mock: bool) -> dict:
    """Records the images of one pull of a container registry, one per digest (the most specific tag gives the version), linked to the
    build of their revision when there is one. Nothing is recorded twice."""
    cfg = (source.defaults or {}).get("connector") or {}
    repository = data.get("repository") or cfg.get("repository") or ""
    registry = data.get("registry") or ""
    name = f"{registry}/{repository}" if registry else repository
    service = cfg.get("service") or service_of(name)
    by_digest: dict[str, list[dict]] = defaultdict(list)
    for t in data.get("tags") or []:
        if isinstance(t, dict) and t.get("tag"):
            by_digest[t.get("digest") or f"tag:{t['tag']}"].append(t)
    counts = Counter({"new": 0, "changed": 0, "unchanged": 0, "error": 0})
    linked = unlabelled = 0
    for digest, tags in by_digest.items():
        best = max(tags, key=lambda t: (t["tag"] != "latest", bool(t.get("version")), t["tag"].count("."), t["tag"]))
        try:
            body = ArtifactIn(kind="image", name=name, version=best["tag"], digest="" if digest.startswith("tag:") else digest,
                              size_bytes=best.get("size_bytes"), service=service, repo=git_repo(best.get("source") or ""),
                              commit_sha=str(best.get("revision") or "")[:64], built_at=parse_time(best.get("created")), source="docker_registry")
        except ValidationError:
            counts["error"] += 1
            continue
        _, state, build = upsert(db, tenant_id, project_id, body)
        counts[state] += 1
        linked += build is not None
        unlabelled += not body.commit_sha
    audit(db, "di.build_artifact.pulled", tenant_id=tenant_id, workspace_id=project_id, actor=actor, source=source.id, repository=repository, mock=mock,
          **counts)
    n = sum(counts.values()) - counts["error"]
    return {"summary": f"{n} image(s) of {repository} read: {counts['new']} new, {counts['changed']} changed, {counts['unchanged']} unchanged; "
                       f"{linked} linked to a build, {unlabelled} without a commit label.", "counts": dict(counts),
            "notes": [f"{unlabelled} image(s) carry no org.opencontainers.image.revision label, so no build or commit can be found for them."] if unlabelled else []}


connectors.register_kind(connectors.Kind(
    kind="docker_registry", title="Container registry", tool="registry.tags", needs=("repository",), brings="artifacts", integration="docker_registry",
    args=lambda cfg: {"repository": cfg["repository"], "limit": 100},
    count=lambda d: len(d.get("tags") or []), apply=_apply,
    hint="The images of a repository in a container registry (Docker Hub, GHCR, Harbor, ECR-compatible or self-hosted): tag, digest, date, size "
         "and the commit label, linked to the build of that commit. Read only. Uses the server's DOCKER_REGISTRY_* settings.",
    fields={"repository": "image repository, e.g. learning/api", "service": "the service the image is for (optional; default: the last part of the name)"}))


def record_run_artifacts(db: Session, tenant_id: str, project_id: str, actor: str, s, data: dict, mock: bool) -> None:
    """connectors.AFTER_PULL: artifacts the runs of a CI connector name (a list "artifacts" on a run) are recorded against the build of
    that run (pipeline_cicd.record_runs has recorded it just before), once each."""
    if s.kind not in pipeline_cicd.SOURCES or not any(isinstance(r, dict) and r.get("artifacts") for r in data.get("runs") or []):
        return
    if not module_on(db, tenant_id, project_id, MODULE):
        return
    src = pipeline_cicd.SOURCES[s.kind]
    n = 0
    for run in data.get("runs") or []:
        sid = str(run.get("url") or run.get("id") or "")[:300]
        build = db.scalar(select(DiBuild).where(DiBuild.project_id == project_id, DiBuild.source == src, DiBuild.source_id == sid)) if sid else None
        for raw in run.get("artifacts") or []:
            if not isinstance(raw, dict):
                continue
            r = normalise(raw)
            r.setdefault("commit_sha", str(run.get("sha") or "")[:64])
            r.setdefault("built_at", run.get("at"))
            try:
                body = ArtifactIn.model_validate({**r, "source": src, "build": build.id if build else ""})
            except ValidationError:
                continue
            _, state, _ = upsert(db, tenant_id, project_id, body)
            n += state == "new"
    if n:
        audit(db, "di.build_artifact.pulled", tenant_id=tenant_id, workspace_id=project_id, actor=actor, source=s.id, new=n, mock=mock)


if record_run_artifacts not in connectors.AFTER_PULL:
    connectors.AFTER_PULL.append(record_run_artifacts)


# ------------------------------------------------------------------ routes

class UploadIn(BaseModel):
    artifacts: list[dict] = Field(min_length=1, max_length=2000)
    apply: bool = False


@project.post("/builds/artifacts", status_code=201)
def add_artifact(ws_id: str, body: ArtifactIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Records one artifact a build produced (an image, a package or a binary), or updates the one with the same source and source id
    or the same name and digest. Body: name, version and/or digest, and if known kind, size_bytes, service, repo, commit_sha, url, build
    (the build's id, address or source id), built_at, source, source_id. Without a build it is linked to the build of its commit.
    Returns the artifact, its build and whether it was new."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "record build artifacts", MODULE)
    x, state, build = upsert(db, ws.tenant_id, ws.id, body)
    audit(db, "di.build_artifact.recorded", tenant_id=ws.tenant_id, workspace_id=ws.id, actor=actor, artifact=x.id, name=x.name, version=x.version, state=state)
    db.commit()
    return {**view(x, build), "state": state}


@project.post("/builds/artifacts/upload")
def upload_artifacts(ws_id: str, body: UploadIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Reads a JSON array of artifacts (the fields of POST …/builds/artifacts; tag, revision, sha, created, size, image and OCI labels
    are understood too). With apply=false it only previews each row: new, changed, unchanged or error, with the build and commit it would
    be linked to. With apply=true they are recorded; the same file again adds nothing twice. Returns {rows, counts, applied}."""
    ws = _gate(db, c, ws_id, actor, "delivery_work", "upload build artifacts", MODULE)
    rows, counts = [], Counter({"new": 0, "changed": 0, "unchanged": 0, "error": 0})
    for n, raw in enumerate(body.artifacts, start=1):
        if not isinstance(raw, dict):
            counts["error"] += 1
            rows.append({"row": n, "status": "error", "problem": "not an object"})
            continue
        try:
            a = ArtifactIn.model_validate({"source": "upload", **normalise(raw)})
        except ValidationError as e:
            err = e.errors()[0]
            counts["error"] += 1
            rows.append({"row": n, "status": "error", "problem": (".".join(str(x) for x in err["loc"]) + ": " if err["loc"] else "") + err["msg"],
                         "name": str(raw.get("name") or raw.get("image") or "")[:300]})
            continue
        _, state, build = upsert(db, ws.tenant_id, ws.id, a, write=body.apply)
        counts[state] += 1
        rows.append({"row": n, "status": state, "problem": "", "name": a.name, "version": a.version, "digest": a.digest, "service": a.service or service_of(a.name),
                     "commit_sha": a.commit_sha or (build.commit_sha if build else ""), "build": build.pipeline if build else "",
                     "build_url": build.url if build else ""})
    if body.apply:
        audit(db, "di.build_artifact.uploaded", tenant_id=ws.tenant_id, workspace_id=ws.id, actor=actor, **counts)
        db.commit()
    else:
        db.rollback()
    return {"rows": rows[:2000], "counts": dict(counts), "applied": body.apply}


@project.get("/builds/artifacts")
def list_artifacts(ws_id: str, service: str = "", commit: str = "", limit: int = 200, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Lists the recorded artifacts, newest first, optionally of one service or one commit (a short id matches the full one).
    limit: at most 2000. Returns {artifacts: [...]}, each with its build."""
    ws = _see(db, c, ws_id, MODULE)
    q = select(DiBuildArtifact).where(DiBuildArtifact.project_id == ws.id)
    if service:
        q = q.where(DiBuildArtifact.service == service)
    rows = sorted((a for a in db.scalars(q) if not commit or sha_match(a.commit_sha, commit)), key=_when, reverse=True)[:max(1, min(limit, 2000))]
    builds = {b.id: b for b in db.scalars(select(DiBuild).where(DiBuild.id.in_({a.build_id for a in rows if a.build_id})))} if rows else {}
    return {"artifacts": [view(a, builds.get(a.build_id)) for a in rows]}


# ------------------------------------------------------------------ the insight

class Params(BaseModel):
    days: int = Field(default=30, ge=1, le=365, description="How many days back")
    repo: str = Field(default="", max_length=200, description="Only builds and artifacts of this Git repository")
    service: str = Field(default="", max_length=120, description="Only artifacts (and their builds) of this service")


def _when(a: DiBuildArtifact) -> datetime:
    return aware(a.built_at or a.created_at)


def _ref(a: DiBuildArtifact) -> str:
    return f"{a.name}:{a.version}" if a.version else f"{a.name}@{a.digest[:19]}"


def deploy_matches(d: DiDeployment, a: DiBuildArtifact, b: DiBuild | None) -> str:
    """How a deployment names this artifact ("" when it does not): artifact, build, version or commit (see the module docstring)."""
    if d.artifact:
        n, tag, dg = split_ref(d.artifact)
        if short_name(n) == short_name(a.name) or (not a.name.count("/") and n.rsplit("/", 1)[-1] == a.name):
            if (dg and a.digest and dg == a.digest) or (tag and tag == a.version):
                return "artifact"
        if dg and a.digest and dg == a.digest:
            return "artifact"
        return ""
    if d.service and a.service and d.service != a.service:
        return ""
    if d.build_ref and b is not None and d.build_ref in (b.id, b.url, b.source_id):
        return "build"
    if d.version and d.version == a.version:
        return "version"
    if d.commit_sha and sha_match(d.commit_sha, a.commit_sha):
        return "commit"
    return ""


def compute(ctx: Ctx, p: Params) -> Report:
    db, pid = ctx.db, ctx.project_id
    end = insights.now()
    since = end - timedelta(days=p.days)
    _, prefixes = cc.project_keys(db, pid)
    prod = production(db, ctx.tenant_id, pid)

    all_builds = {b.id: b for b in db.scalars(select(DiBuild).where(DiBuild.project_id == pid))}
    arts = list(db.scalars(select(DiBuildArtifact).where(DiBuildArtifact.project_id == pid).order_by(DiBuildArtifact.created_at).limit(5000)))
    if p.repo:
        arts = [a for a in arts if a.repo == p.repo or (a.build_id in all_builds and all_builds[a.build_id].repo == p.repo)]
    if p.service:
        arts = [a for a in arts if a.service == p.service]
    # an artifact recorded without a build is linked to the build of its commit when that build came later
    build_of: dict[str, DiBuild | None] = {}
    by_sha: dict[str, list[DiBuild]] = defaultdict(list)
    for b in all_builds.values():
        if b.commit_sha:
            by_sha[b.commit_sha.lower()[:MIN_SHA]].append(b)
    for a in arts:
        b = all_builds.get(a.build_id or "")
        if b is None and a.commit_sha:
            cands = [x for x in by_sha.get(a.commit_sha.lower()[:MIN_SHA], []) if sha_match(x.commit_sha, a.commit_sha)]
            b = max(cands, key=lambda x: (x.status == "succeeded", aware(x.started_at))) if cands else None
        build_of[a.id] = b
    arts_of_build: dict[str, list[DiBuildArtifact]] = defaultdict(list)
    for a in arts:
        if build_of[a.id] is not None:
            arts_of_build[build_of[a.id].id].append(a)

    builds = [b for b in all_builds.values() if aware(b.started_at) >= since and (not p.repo or b.repo == p.repo)]
    if p.service:
        builds = [b for b in builds if any(a.service == p.service for a in arts_of_build.get(b.id, []))]
    builds.sort(key=lambda b: aware(b.started_at), reverse=True)

    code = cc.changes(db, pid, kinds=("commit", "pull_request"))
    commits = [x for x in code if x.kind == "commit"]
    prs = [x for x in code if x.kind == "pull_request"]
    deps = list(db.scalars(select(DiDeployment).where(DiDeployment.project_id == pid).order_by(DiDeployment.deployed_at)))

    def trace(sha: str, branch: str, repo: str) -> dict:
        """The commit records, pull requests and stories behind one commit (and branch)."""
        cs = [x for x in commits if sha_match(x.ref, sha) and (not repo or not x.repo or x.repo == repo)] if sha else []
        keys = {k for x in cs for k in cc.story_keys(x, prefixes)}
        head = [x for x in prs if branch and branch not in DEFAULT_BRANCHES and x.branch == branch and (not repo or x.repo == repo)]
        merged = [x for x in prs if x.status == "merged" and keys & set(cc.story_keys(x, prefixes)) and x not in head]
        found = head + merged
        keys |= {k for x in found for k in cc.story_keys(x, prefixes)}
        basis = [w for w, ok in (("commit", cs), ("branch", head), ("stories of the commit", merged)) if ok]
        return {"commits": cs, "prs": found, "stories": sorted(keys), "basis": ", ".join(basis) or ("no record of this commit" if sha else "no commit")}

    traces: dict[str, dict] = {}
    for b in builds:
        traces[b.id] = trace(b.commit_sha, b.branch, b.repo)

    # ---- where artifacts are deployed: every deployment matched; "now" is the latest successful one per environment and service
    deployed_ever: dict[str, list[DiDeployment]] = defaultdict(list)
    dep_art: dict[str, DiBuildArtifact | None] = {}
    for d in deps:
        hit = None
        for a in sorted(arts, key=_when, reverse=True):
            if deploy_matches(d, a, build_of[a.id]):
                hit = a
                break
        dep_art[d.id] = hit
        if hit is not None:
            deployed_ever[hit.id].append(d)
    current: dict[tuple[str, str], DiDeployment] = {}
    for d in deps:
        if d.status == "succeeded":
            current[(d.environment.lower(), (d.service or "").lower())] = d
    now_in: dict[str, list[str]] = defaultdict(list)
    for (env, _), d in sorted(current.items()):
        a = dep_art.get(d.id)
        if a is not None:
            now_in[a.id].append(d.environment)

    # ---- build history
    build_rows = []
    for b in builds[:300]:
        t = traces[b.id]
        build_rows.append({"at": aware(b.started_at).isoformat(), "pipeline": b.pipeline, "status": b.status,
                           "minutes": None if pipeline_cicd.duration(b) is None else round(pipeline_cicd.duration(b) / 60, 1),
                           "branch": b.branch, "commit": b.commit_sha[:12], "artifacts": [_ref(a) for a in arts_of_build.get(b.id, [])],
                           "prs": [f"{x.repo.rsplit('/', 1)[-1]} #{x.ref}" for x in t["prs"]], "stories": t["stories"], "basis": t["basis"], "url": b.url})
    no_commit = [b for b in builds if not b.commit_sha]
    with_commit = [b for b in builds if b.commit_sha]
    to_story = [b for b in with_commit if traces[b.id]["stories"]]
    unknown_commit = [b for b in with_commit if not traces[b.id]["commits"] and not traces[b.id]["prs"]]

    # ---- artifacts
    win_arts = [a for a in arts if _when(a) >= since]
    art_rows = []
    for a in sorted(win_arts, key=_when, reverse=True)[:300]:
        b = build_of[a.id]
        t = trace(a.commit_sha or (b.commit_sha if b else ""), b.branch if b else "", a.repo or (b.repo if b else ""))
        art_rows.append({"service": a.service, "kind": a.kind, "name": a.name, "version": a.version, "digest": a.digest[:19], "built_at": _when(a).isoformat(),
                         "build": f"{b.pipeline} ({b.status})" if b else "", "build_url": b.url if b else "", "commit": (a.commit_sha or (b.commit_sha if b else ""))[:12],
                         "stories": t["stories"], "deployed_now": now_in.get(a.id, []), "deployments": len(deployed_ever.get(a.id, [])), "source": a.source})
    with_build = [a for a in win_arts if build_of[a.id] is not None]
    no_label = [a for a in win_arts if not a.commit_sha and build_of[a.id] is None]

    latest: dict[str, DiBuildArtifact] = {}
    for a in arts:
        if a.service not in latest or _when(a) > _when(latest[a.service]):
            latest[a.service] = a
    latest_rows = []
    for svc, a in sorted(latest.items()):
        b = build_of[a.id]
        prod_now = [d for (env, s), d in current.items() if env in prod and s == svc.lower()]
        running = dep_art.get(prod_now[0].id) if prod_now else None
        latest_rows.append({"service": svc, "version": a.version or a.digest[:19], "built_at": _when(a).isoformat(), "commit": (a.commit_sha or (b.commit_sha if b else ""))[:12],
                            "build": f"{b.pipeline} ({b.status})" if b else "", "deployed_now": now_in.get(a.id, []),
                            "production": (running.version or running.digest[:19]) if running is not None else (prod_now[0].version if prod_now else ""),
                            "behind": bool(prod_now) and (running is None or running.id != a.id)})

    never = [a for a in win_arts if not any(d.status == "succeeded" for d in deployed_ever.get(a.id, []))]
    never_rows = [{"service": a.service, "version": a.version or a.digest[:19], "built_at": _when(a).isoformat(), "age_days": insights.days_between(_when(a), end),
                   "build": build_of[a.id].pipeline if build_of[a.id] else "", "newer": any(x.service == a.service and _when(x) > _when(a) for x in arts)}
                  for a in sorted(never, key=_when, reverse=True)]

    win_deps = [d for d in deps if aware(d.deployed_at) >= since and (not p.service or (d.service or "") == p.service)]
    unknown = []
    for d in sorted(win_deps, key=lambda x: aware(x.deployed_at), reverse=True):
        if not (d.artifact or d.version or d.commit_sha or d.build_ref):
            continue
        a = dep_art.get(d.id)
        b = build_of.get(a.id) if a is not None else None
        if b is None and d.build_ref:
            b = next((x for x in all_builds.values() if d.build_ref in (x.id, x.url, x.source_id)), None)
        if b is None and d.commit_sha:
            b = find_build(db, pid, commit=d.commit_sha)
        if b is not None:
            continue
        unknown.append({"at": aware(d.deployed_at).isoformat(), "environment": d.environment, "service": d.service or "", "artifact": d.artifact or d.version,
                        "status": d.status, "production": d.environment.lower() in prod, "id": d.id,
                        "why": "the artifact has no known build" if a is not None else "no recorded artifact or build matches it"})
    unknown_prod = [u for u in unknown if u["production"]]

    # ---- builds by service
    per: dict[str, dict] = {}
    for b in builds:
        svcs = sorted({a.service for a in arts_of_build.get(b.id, []) if a.service}) or sorted({s for x in traces[b.id]["prs"] for s in (x.services or [])}) or ["(unknown)"]
        for s in svcs:
            r = per.setdefault(s, {"service": s, "builds": 0, "succeeded": 0, "with_artifact": 0, "stories": set(), "last": ""})
            r["builds"] += 1
            r["succeeded"] += b.status == "succeeded"
            r["with_artifact"] += bool(arts_of_build.get(b.id))
            r["stories"] |= set(traces[b.id]["stories"])
            r["last"] = max(r["last"], aware(b.started_at).isoformat())
    service_rows = [{**r, "stories": len(r["stories"]), "latest": latest[r["service"]].version if r["service"] in latest else ""}
                    for r in sorted(per.values(), key=lambda r: -r["builds"])]

    options = {"days": [{"value": d, "label": f"Last {d} days"} for d in (7, 14, 30, 90, 180, 365)],
               "repo": [{"value": "", "label": "All repositories"}] + [{"value": x, "label": x} for x in sorted({b.repo for b in all_builds.values() if b.repo} |
                                                                                                                 {a.repo for a in arts if a.repo})][:200],
               "service": [{"value": "", "label": "All services"}] + [{"value": x, "label": x} for x in sorted({a.service for a in arts if a.service})][:200]}
    scope = {"days": p.days, "repo": p.repo or "all", "service": p.service or "all"}
    records = len(builds) + len(win_arts) + len(win_deps)
    if not builds and not arts:
        return Report(summary=f"There are no builds and no artifacts in the last {p.days} days. Builds come from the CI/CD connectors (see CI/CD "
                              "intelligence); images from the connector Container registry (Import → Connectors) or an upload of artifacts as JSON.",
                      scope=scope, options=options, records=0,
                      notes=["Nothing to go on: no builds (di_builds) and no artifacts (di_build_artifacts) in the window."])

    rate = insights.ratio
    tiles = [
        Tile(key="builds", label="Builds", value=len(builds), hint="success rate, durations and DORA: CI/CD intelligence",
             formula=f"builds started in the last {p.days} days", inputs={"days": p.days}),
        Tile(key="with_commit", label="Builds with a commit", value=rate(len(with_commit), len(builds)), format="pct",
             tone="good" if len(no_commit) == 0 else "warn", hint=f"{len(no_commit)} untraceable",
             formula="builds with a commit id ÷ builds", inputs={"with_commit": len(with_commit), "builds": len(builds)}),
        Tile(key="to_story", label="Builds traced to a story", value=rate(len(to_story), len(with_commit)), format="pct",
             formula="builds whose commit (its record, the pull requests of its branch, or merged pull requests naming its stories) names a story "
                     "÷ builds with a commit", inputs={"to_story": len(to_story), "with_commit": len(with_commit)}),
        Tile(key="artifacts", label="Artifacts", value=len(win_arts), formula=f"artifacts built (or recorded) in the last {p.days} days",
             inputs={"days": p.days}),
        Tile(key="artifacts_with_build", label="Artifacts with a known build", value=rate(len(with_build), len(win_arts)), format="pct",
             tone="good" if win_arts and len(with_build) == len(win_arts) else "warn" if win_arts else "",
             formula="artifacts linked to a build (named, or by commit) ÷ artifacts", inputs={"with_build": len(with_build), "artifacts": len(win_arts)}),
        Tile(key="never_deployed", label="Artifacts never deployed", value=len(never), formula="artifacts of the window with no successful deployment matching them",
             inputs={"never": len(never)}),
        Tile(key="unknown_provenance", label="Deployments of unknown provenance", value=len(unknown), tone="bad" if unknown_prod else "warn" if unknown else "good",
             hint=f"{len(unknown_prod)} in production", formula="deployments of the window whose artifact, build reference, version or commit matches no recorded build",
             inputs={"unknown": len(unknown), "production": len(unknown_prod)}),
    ]

    findings: list[Note] = []
    proposals: list[insights.Proposal] = []
    for u in unknown_prod[:5]:
        findings.append(Note(statement=f"A production deployment ({u['environment']}, {u['service'] or 'the application'} {u['artifact']}, "
                                       f"{u['at'][:10]}) has an artifact with no known build: {u['why']}.", severity="problem",
                             ref=f"deployment:{u['id']}", ref_text=u["artifact"]))
    if unknown_prod:
        proposals.append(insights.Proposal(action="advice", title="A production deployment has an artifact with no known build",
                                           summary=f"{len(unknown_prod)} production deployment(s) cannot be traced to a build, so nobody can say which commits "
                                                   "and stories they carry. Deploy only artifacts your CI built, and record the image digest or build with each deployment.",
                                           payload={"deployments": [u["id"] for u in unknown_prod][:20]},
                                           evidence=[insights.Evidence(ref=f"deployment:{u['id']}", text=u["artifact"]) for u in unknown_prod[:5]], risk="medium"))
    if no_label:
        findings.append(Note(statement=f"{len(no_label)} artifact(s) carry no commit and match no build: their contents cannot be traced.", severity="warning",
                             ref=f"build_artifact:{no_label[0].id}", ref_text=_ref(no_label[0])))
        proposals.append(insights.Proposal(action="advice", title="Label images with their commit",
                                           summary=f"{len(no_label)} artifact(s) have no commit. Build images with the label org.opencontainers.image.revision "
                                                   "(docker build --label org.opencontainers.image.revision=$GIT_COMMIT) so each image leads to its build and stories.",
                                           payload={"artifacts": [a.id for a in no_label][:20]},
                                           evidence=[insights.Evidence(ref=f"build_artifact:{a.id}", text=_ref(a)) for a in no_label[:5]], risk="low"))
    if no_commit:
        findings.append(Note(statement=f"{len(no_commit)} of {len(builds)} build(s) have no commit id, so they cannot be traced to code.", severity="warning",
                             ref=f"build:{no_commit[0].id}", ref_text=no_commit[0].url or no_commit[0].pipeline))
        proposals.append(insights.Proposal(action="advice", title="Record the commit of every build",
                                           summary=f"{len(no_commit)} build(s) name no commit. Make the CI system report the commit it built (GitHub Actions and "
                                                   "GitLab do; for Jenkins pass GIT_COMMIT), or include commit_sha when builds are uploaded.",
                                           payload={"builds": len(no_commit)}, risk="low"))
    behind = [r for r in latest_rows if r["behind"]]
    if behind:
        findings.append(Note(statement="Production runs an older artifact than the latest build for: " +
                                       ", ".join(f"{r['service']} ({r['production'] or '?'} → {r['version']})" for r in behind[:6]) + ".", severity="info"))
    if unknown_commit:
        notes_commit = f"{len(unknown_commit)} build(s) name a commit that no code record (Code intelligence) knows; pull the code host to trace them."
    else:
        notes_commit = ""
    notes = [n for n in (notes_commit,) if n]
    if not code:
        notes.append("No pull requests or commits are recorded (connector GitHub code or an upload), so builds cannot be traced to stories.")
    if not deps:
        notes.append("No deployments are recorded, so no artifact can be shown as deployed.")
    notes.append("Success rate, build durations, failing and flaky pipelines and the DORA figures are on CI/CD intelligence; they are not counted twice here.")

    summary = (f"{len(builds)} build(s) in the last {p.days} days: {len(with_commit)} with a commit, {len(to_story)} traced to a story, "
               f"{len(no_commit)} untraceable. {len(win_arts)} artifact(s), {len(with_build)} with a known build, {len(never)} never deployed.")
    if unknown:
        summary += f" {len(unknown)} deployment(s) of unknown provenance" + (f", {len(unknown_prod)} in production." if unknown_prod else ".")

    sections = [
        Section(key="history", title="Build history", description="Each build with what it produced and the pull requests and stories its commit belongs to.",
                ask=r"history|which (commit|stor\w*)|build (to|for) commit|carr(y|ies)|in (the )?(build|image)",
                columns=[Col(key="at", label="Started", format="datetime"), Col(key="pipeline", label="Pipeline"), Col(key="status", label="Status", format="status"),
                         Col(key="minutes", label="Duration", format="minutes"), Col(key="branch", label="Branch"), Col(key="commit", label="Commit"),
                         Col(key="artifacts", label="Artifacts", format="list"), Col(key="prs", label="Pull requests", format="list"),
                         Col(key="stories", label="Stories", format="list"), Col(key="basis", label="Traced by"), Col(key="url", label="Build", format="link")],
                rows=build_rows, empty="No builds in the window."),
        Section(key="untraceable", title="Builds without a commit", description="Builds that name no commit: nothing can say what code they built.",
                ask=r"untrace|without (a )?commit|no commit",
                columns=[Col(key="at", label="Started", format="datetime"), Col(key="pipeline", label="Pipeline"), Col(key="branch", label="Branch"),
                         Col(key="status", label="Status", format="status"), Col(key="url", label="Build", format="link")],
                rows=[{"at": aware(b.started_at).isoformat(), "pipeline": b.pipeline, "branch": b.branch, "status": b.status, "url": b.url} for b in no_commit[:200]],
                empty="Every build names its commit."),
        Section(key="artifacts", title="Artifacts", description="Images, packages and binaries built in the window: their build, commit, stories and where they run now.",
                ask=r"artifact|image|docker|package|digest|provenance|deployed",
                columns=[Col(key="service", label="Service"), Col(key="kind", label="Kind"), Col(key="version", label="Version"), Col(key="digest", label="Digest"),
                         Col(key="built_at", label="Built", format="datetime"), Col(key="build", label="Build"), Col(key="commit", label="Commit"),
                         Col(key="stories", label="Stories", format="list"), Col(key="deployed_now", label="Running now in", format="list"),
                         Col(key="deployments", label="Deployments", format="num"), Col(key="build_url", label="Build", format="link")],
                rows=art_rows, empty="No artifacts in the window. Add the connector Container registry or upload artifacts."),
        Section(key="latest", title="Latest artifact per service", description="The newest artifact of each service, where it runs, and whether production runs an older one.",
                ask=r"latest|newest|per service|each service",
                columns=[Col(key="service", label="Service"), Col(key="version", label="Latest"), Col(key="built_at", label="Built", format="datetime"),
                         Col(key="commit", label="Commit"), Col(key="build", label="Build"), Col(key="deployed_now", label="Running now in", format="list"),
                         Col(key="production", label="In production"), Col(key="behind", label="Production behind", format="status")],
                rows=latest_rows, empty="No artifacts recorded."),
        Section(key="never_deployed", title="Artifacts never deployed", description="Built in the window, with no successful deployment matching them.",
                ask=r"never deployed|not deployed|undeployed|unused",
                columns=[Col(key="service", label="Service"), Col(key="version", label="Version"), Col(key="built_at", label="Built", format="datetime"),
                         Col(key="age_days", label="Age", format="days"), Col(key="build", label="Build"), Col(key="newer", label="A newer one exists", format="status")],
                rows=never_rows, empty="Every artifact of the window was deployed."),
        Section(key="unknown_provenance", title="Deployments of unknown provenance", description="Deployments whose artifact, build reference, version or commit matches no recorded build.",
                ask=r"unknown provenance|no (known )?build|untrusted|where .* come from",
                columns=[Col(key="at", label="Deployed", format="datetime"), Col(key="environment", label="Environment"), Col(key="service", label="Service"),
                         Col(key="artifact", label="Artifact or version"), Col(key="status", label="Status", format="status"), Col(key="why", label="Why")],
                rows=unknown, empty="Every deployment of the window leads to a build."),
        Section(key="services", title="Builds by service", description="Builds per service: by their artifacts, else by the services their pull requests touch.",
                ask=r"by service|per service|services",
                columns=[Col(key="service", label="Service"), Col(key="builds", label="Builds", format="num"), Col(key="succeeded", label="Succeeded", format="num"),
                         Col(key="with_artifact", label="With an artifact", format="num"), Col(key="stories", label="Stories", format="num"),
                         Col(key="latest", label="Latest artifact"), Col(key="last", label="Last build", format="datetime")],
                rows=service_rows, empty="No builds in the window."),
    ]
    return Report(summary=summary, scope=scope, tiles=tiles, sections=sections, findings=findings, notes=notes, records=records, options=options,
                  proposals=proposals)


INSIGHT = insights.register(insights.Insight(
    key="build_intelligence", title="Build intelligence", module=MODULE, tab="devops", group="build", order=20, Params=Params, compute=compute,
    description="Build Intelligence: what each build produced and carries: build → commit → pull request → story, artifacts (images, packages) "
                "with their digest and where they are deployed, and deployments no build explains.",
    how=["Reads the builds of the window (CI/CD connectors, builds API or upload), the artifacts (connector Container registry, the CI runs, "
         "the artifacts API or upload), the commits and pull requests of Code intelligence and the deployments.",
         "Maps each build's commit to the commit records (a short id matches the full one), the pull requests of its branch and the merged pull "
         "requests naming the same stories, and so to the stories it carries.",
         "Links each artifact to its build (named, or the build of its commit) and each deployment to an artifact (by artifact name and tag or "
         "digest, build reference, service and version, or commit).",
         "Lists the latest artifact per service and where it runs, artifacts never deployed and deployments that lead to no build.",
         "Proposes advice: label images with their commit; record the commit of every build; deploy only artifacts with a known build."],
    runs=["By hand on DevOps and release → Build intelligence", "From the assistant (“which stories are in build …?”, “build artifacts?”)",
          "After each pull of the connector Container registry, in workflows or on a schedule", "Through MCP as delivery_build_intelligence"],
    proposes="Advice (into Decisions, with propose=true): label images with their commit; record the commit of every build; a production deployment "
             "has an artifact with no known build.",
    phrases=(r"\bbuild artifacts?\b", r"\b(docker|container) images?\b", r"\bimages? (tags?|digests?|registry)\b", r"\bcontainer registry\b",
             r"\bwhich (commits?|stor(y|ies)|prs?|pull requests?) (is|are|went|go) in(to)? (the |this |that )?(build|image|artifact)\b",
             r"\bbuild (to|for|of) (a |the )?commits?\b", r"\b(build|artifact|image) provenance\b", r"\bprovenance\b",
             r"\bartifacts? (of|for|from)\b", r"\b(latest|newest) (image|artifact)s?\b", r"\bartifacts? never deployed\b",
             r"\bwhat (did|does) (the |this |each )?build (produce|carry|contain)\b", r"\b(untraceable|traceable) builds?\b",
             r"\bbuilds? without (a )?commits?\b"),
    examples=("Which stories are in the latest build?", "Show the build artifacts.", "Which docker images were built this week?",
              "Build provenance of the production deployments.", "Which artifacts were never deployed?", "Show builds without a commit."),
    suggestions=("Show the build artifacts.", "Which stories are in the latest build?"), weight=1.35))


# ------------------------------------------------------------------ demonstration data

def demo(db: Session, tenant_id: str, project_id: str, actor: str = "demo") -> dict:
    """Artifacts for the demonstration builds: the images of the registry demonstration (app/tools/devops_registry.py), whose revisions are
    commits of the code demonstration (a build of each commit is added when none exists, on the branch of an open pull request naming
    its story, else main), and an image for each of the three latest successful builds of build-and-test on main (pipeline.demo).
    Does nothing when the project has demonstration artifacts already."""
    from app.tools import devops_registry as reg
    if db.scalar(select(DiBuildArtifact.id).where(DiBuildArtifact.project_id == project_id, DiBuildArtifact.source == "demo").limit(1)):
        return {"artifacts": 0, "builds": 0, "note": "The project has demonstration artifacts already."}
    out = {"artifacts": 0, "builds": 0}
    prs = cc.changes(db, project_id, kinds=("pull_request",))
    commits = {x.ref.lower(): x for x in cc.changes(db, project_id, kinds=("commit",))}
    for repository in reg.IMAGES:
        data = reg._tags({"repository": repository})
        for t in data["tags"]:
            created = parse_time(t["created"])
            build = None
            if t["revision"]:
                build = find_build(db, project_id, commit=t["revision"])
                if build is None:
                    rec = commits.get(t["revision"][:7])
                    keys = set(rec.item_keys or []) if rec else set()
                    pr = next((x for x in prs if x.status in ("open", "draft") and keys & set(x.item_keys or [])), None)
                    build = DiBuild(tenant_id=tenant_id, project_id=project_id, pipeline=f"image-{repository.rsplit('/', 1)[-1]}", repo="example/learning-portal",
                                    branch=pr.branch if pr else "main", commit_sha=t["revision"], status="succeeded", trigger="push",
                                    started_at=created - timedelta(minutes=11), finished_at=created, duration_s=660,
                                    url=f"https://ci.example.invalid/image-{repository.rsplit('/', 1)[-1]}/{t['tag']}", source="demo",
                                    source_id=f"demo-image-{repository}-{t['tag']}")
                    db.add(build)
                    db.flush()
                    out["builds"] += 1
            body = ArtifactIn(kind="image", name=f"{data['registry']}/{repository}", version=t["tag"], digest=t["digest"], size_bytes=t["size_bytes"],
                              service=repository.rsplit("/", 1)[-1], repo=git_repo(t["source"]), commit_sha=t["revision"], built_at=created,
                              build=build.id if build else "", source="demo")
            _, state, _ = upsert(db, tenant_id, project_id, body)
            out["artifacts"] += state == "new"
    main = list(db.scalars(select(DiBuild).where(DiBuild.project_id == project_id, DiBuild.pipeline == "build-and-test", DiBuild.branch == "main",
                                                 DiBuild.status == "succeeded").order_by(DiBuild.started_at.desc()).limit(3)))
    for n, b in enumerate(reversed(main)):
        body = ArtifactIn(kind="image", name="registry.example.invalid/learning/portal", version=f"2.4.{8 + n}",
                          digest=reg.demo_digest("learning/portal", f"2.4.{8 + n}"), size_bytes=142_000_000 + n * 250_000, service="portal",
                          repo=b.repo, commit_sha=b.commit_sha, built_at=aware(b.finished_at or b.started_at), build=b.id, source="demo")
        _, state, _ = upsert(db, tenant_id, project_id, body)
        out["artifacts"] += state == "new"
    audit(db, "di.build_artifact.demo", tenant_id=tenant_id, workspace_id=project_id, actor=actor, **out)
    db.flush()
    return out
