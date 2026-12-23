"""What every part of continuous documentation reads: the run whose approved documents are the reference, and its evidence.

The reference is the newest run of the project whose step 18 is completed (its documents are published); without one, the newest
run that has an analysis (step 11). Everything here only reads approved baselines and stored results, so nothing is invented and
nothing calls a model.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.baselines import approved
from app.models import Analysis, DocumentVersion, Feature, PipelineRun, SourceDocument, StageRun

TEST_HINTS = ("test", "spec", "__tests__", "e2e", "cypress", "playwright")
DEPENDENCY_FILES = ("package.json", "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "requirements.txt", "pyproject.toml",
                    "poetry.lock", "pom.xml", "build.gradle", "build.gradle.kts", "go.mod", "go.sum", "Gemfile", "Gemfile.lock",
                    "composer.json", "Cargo.toml")


def file_kind(path: str) -> str:
    """code | test | dependency | config | docs."""
    low = path.lower()
    name = low.rsplit("/", 1)[-1]
    if name in {d.lower() for d in DEPENDENCY_FILES}:
        return "dependency"
    if any(h in low for h in TEST_HINTS):
        return "test"
    if low.endswith((".md", ".rst", ".txt", ".adoc")):
        return "docs"
    if low.endswith((".yml", ".yaml", ".json", ".toml", ".ini", ".env", ".properties", ".conf", ".xml")) or "dockerfile" in name:
        return "config"
    return "code"


def base_run(db: Session, workspace_id: str, run_id: str | None = None) -> PipelineRun | None:
    """The run whose approved documents are compared with the changes."""
    if run_id:
        run = db.get(PipelineRun, run_id)
        return run if run and run.workspace_id == workspace_id else None
    done = db.scalar(select(PipelineRun).join(StageRun, StageRun.run_id == PipelineRun.id).where(
        PipelineRun.workspace_id == workspace_id, StageRun.stage_no == 18, StageRun.status == "completed")
        .order_by(PipelineRun.created_at.desc()).limit(1))
    if done:
        return done
    return db.scalar(select(PipelineRun).join(Analysis, Analysis.run_id == PipelineRun.id).where(
        PipelineRun.workspace_id == workspace_id).order_by(PipelineRun.created_at.desc()).limit(1))


@dataclass
class FeatureFacts:
    id: str
    label: str
    name: str
    jira_key: str | None
    stories: list[dict] = field(default_factory=list)        # [{key, title, source_code}] Jira issues among its approved sources
    repositories: list[dict] = field(default_factory=list)   # approved repositories, with branch and pinned commit
    analysis: Analysis | None = None
    requirements: list[dict] = field(default_factory=list)   # approved requirements [{req_id, statement, citations, ...}]
    documents: list[DocumentVersion] = field(default_factory=list)   # latest version of each document


@dataclass
class Facts:
    run: PipelineRun
    features: list[FeatureFacts]
    source_codes: dict[str, dict] = field(default_factory=dict)    # citation prefix (D7) -> {kind, key, title}

    def feature(self, fid: str) -> FeatureFacts | None:
        return next((f for f in self.features if f.id == fid), None)

    @property
    def repos(self) -> list[str]:
        out: list[str] = []
        for f in self.features:
            for r in f.repositories:
                if r.get("included", True) and r["repo"] not in out:
                    out.append(r["repo"])
            for r in (f.analysis.repos if f.analysis else []):
                if r["repo"] not in out:
                    out.append(r["repo"])
        return out


def load(db: Session, run: PipelineRun) -> Facts:
    """The approved evidence of a run: features, their stories, repositories, analysis, requirements and documents."""
    src = approved(db, run.id, "source")
    req = approved(db, run.id, "requirement")
    snap = {f["feature_id"]: f for f in (src.snapshot["features"] if src else [])}
    reqs = {f["feature_id"]: f["requirements"] for f in (req.snapshot["features"] if req else [])}
    features = []
    ids = list(snap) or [f.id for f in db.scalars(select(Feature).where(Feature.run_id == run.id))]
    by_id = {f.id: f for f in db.scalars(select(Feature).where(Feature.id.in_(ids)))}
    analyses = {a.feature_id: a for a in db.scalars(select(Analysis).where(Analysis.run_id == run.id))}
    docs: dict[str, list[DocumentVersion]] = {}
    for v in db.scalars(select(DocumentVersion).where(DocumentVersion.run_id == run.id, DocumentVersion.is_latest.is_(True))
                        .order_by(DocumentVersion.code)):
        docs.setdefault(v.feature_id, []).append(v)
    source_codes: dict[str, dict] = {}
    by_source = {s["id"]: s for f in snap.values() for s in f.get("sources", [])}
    for d in db.scalars(select(SourceDocument).where(SourceDocument.run_id == run.id)):
        s = by_source.get(d.source_id or "")
        source_codes[d.code] = {"kind": (s or {}).get("category", d.kind), "key": (s or {}).get("external_id") if s and s.get("category") == "jira_issue" else None,
                                "title": d.title, "feature_id": d.feature_id}
    for fid in ids:
        f = by_id.get(fid)
        if f is None:
            continue
        s = snap.get(fid, {})
        stories = [{"key": x["external_id"], "title": x["title"]} for x in s.get("sources", []) if x.get("category") == "jira_issue"]
        features.append(FeatureFacts(
            id=fid, label=s.get("label") or (f"{f.name} ({f.jira_key})" if f.jira_key else f.name), name=f.name, jira_key=f.jira_key,
            stories=stories, repositories=[r for r in s.get("repositories", []) if r.get("included", True)],
            analysis=analyses.get(fid), requirements=[r for r in reqs.get(fid, []) if r.get("status") != "rejected"],
            documents=docs.get(fid, [])))
    return Facts(run=run, features=features, source_codes=source_codes)


def sections_citing(v: DocumentVersion, ids: set[str]) -> list[str]:
    """Titles of the sections of a document that cite any of these ids."""
    out = []
    for s in (v.content or {}).get("sections", []):
        cited = {c for b in s.get("blocks", []) for c in b.get("citations", [])}
        if cited & ids:
            out.append(s.get("title") or s.get("key"))
    return out


def tenant_of(db: Session, workspace_id: str) -> str | None:
    from app.models import Workspace
    ws = db.get(Workspace, workspace_id)
    return ws.tenant_id if ws else None
