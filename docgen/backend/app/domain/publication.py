"""Steps 16-17: assemble the site change, compare with the docs repository, check links, open the pull request."""
from __future__ import annotations

import asyncio
import difflib
import hashlib
import posixpath
import re
import shutil
import zipfile
from datetime import datetime, timezone

from sqlalchemy import select

from app.domain import catalog, menu
from app.domain.features import label
from app.domain.storage import run_dir
from app.models import DocumentVersion, Feature, MasterFeature
from app.tools.base import ToolResult

LINK = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)\)")


def nav_snippet(features: list[dict]) -> str:
    """`level`: how deep a feature stands in the menu. One without documents is only the heading of those under it."""
    lines = ["# Add to mkdocs.yml nav (not changed automatically):", "- Features:"]
    for f in features:
        pad = "    " * (f.get("level", 0) + 1)
        lines.append(f"{pad}- {f['name']}:")
        for d in f["docs"]:
            lines.append(f"{pad}    - {d['title']}: {d['path'].split('/', 1)[-1] if d['path'].startswith('docs/') else d['path']}")
    return "\n".join(lines) + "\n"


async def assemble(ctx, repo: str | None, base_branch: str) -> dict:
    """Bundle files, diff them against the base branch, check links. Returns the plan. Without `repo` every file is new."""
    c = ctx.container
    t = c.tools
    files: dict[str, dict] = {}
    nav = []
    with c.session_factory() as db:
        versions = db.scalars(select(DocumentVersion).where(DocumentVersion.run_id == ctx.run_id,
                                                            DocumentVersion.is_latest.is_(True))).all()
        feats = {}
        cat = catalog.for_run(db, ctx.run_id)
        for v in versions:
            f = feats.setdefault(v.feature_id, db.get(Feature, v.feature_id))
            path = v.content.get("path")
            files[path] = {"path": path, "kind": "document", "text": v.markdown, "doc_version_id": v.id,
                           "title": v.title, "feature": f.name or f.jira_key, "group": (f.id, label(f))}
            for d in v.diagrams:
                if d.get("svg"):
                    p = posixpath.join(posixpath.dirname(path), "diagrams", d["svg"])
                    src = run_dir(ctx.run_id, "diagrams") / d["svg"]
                    if src.exists():
                        files[p] = {"path": p, "kind": "diagram", "text": src.read_text(encoding="utf-8"),
                                    "doc_version_id": v.id, "title": d["title"], "feature": f.name}
        docs = {fid: sorted([{"title": cat.title(v.code), "path": v.content.get("path")} for v in versions if v.feature_id == fid],
                            key=lambda d: d["path"]) for fid in feats}
        mine = {f.master_id: fid for fid, f in feats.items() if f.master_id}
        masters = list(db.scalars(select(MasterFeature).where(MasterFeature.workspace_id == ctx.workspace["id"])))
        for level, m in menu.tree(masters, lambda m: m.id in mine):
            nav.append({"name": m.name, "level": level, "docs": docs.get(mine.get(m.id), [])})
        known = {m.id for m in masters}
        nav += [{"name": f.name or f.jira_key, "docs": docs[fid]} for fid, f in feats.items() if f.master_id not in known]
    if repo:
        base = await t.call("git.get_commit", {"repo": repo, "ref": base_branch})
        if not base.ok:
            raise RuntimeError(f"Could not read branch {base_branch} of {repo}: {base.error}")
        tree = await t.call("git.get_tree", {"repo": repo, "ref": base.data["sha"]})
    else:
        base = ToolResult(ok=True, data={"sha": None})
        tree = ToolResult(ok=True, data={"files": []})
    if not tree.ok:
        raise RuntimeError(f"Could not list the files of {repo}: {tree.error}")
    existing_paths = {f["path"] for f in tree.data["files"]}
    whole = not tree.data.get("truncated")      # GitHub lists only a part of a very large repository
    total = len(files)
    for path, f in sorted(files.items()):
        if f["kind"] == "document":
            ctx.item(path, path, "queued", feature=f["group"])
    sem = asyncio.Semaphore(8)

    async def current(path: str) -> str | None:
        """The file as it is in the docs repository; None when it is not there."""
        if whole and path not in existing_paths:
            return None
        async with sem:
            r = await t.call("git.get_file", {"repo": repo, "path": path, "ref": base.data["sha"]})
        if r.ok:
            return r.data["text"]
        if path not in existing_paths and "404" in (r.error or ""):
            return None
        if "is larger than" in (r.error or ""):
            return ""       # too large to compare: shown as a change of the whole file
        # not "a new file": publishing would then replace one that nobody has compared
        raise RuntimeError(f"{path} is in {repo}, but could not be read to compare it: {r.error}")

    before = dict(zip(files, await asyncio.gather(*map(current, files))))
    for i, (path, f) in enumerate(sorted(files.items()), 1):
        f["sha256"] = hashlib.sha256(f["text"].encode()).hexdigest()
        f["bytes"] = len(f["text"].encode())
        old = before[path]
        if old is None:
            f["action"], f["diff"] = "add", ""
        elif old == f["text"]:
            f["action"], f["diff"] = "unchanged", ""
        else:
            f["action"] = "update"
            f["diff"] = "".join(difflib.unified_diff(old.splitlines(True), f["text"].splitlines(True),
                                                     f"a/{path}", f"b/{path}", n=2))[:20000]
        if f["kind"] == "document":
            ctx.item(path, path, "done", {"add": "new file", "update": "changes an existing file",
                                          "unchanged": "same as the site"}[f["action"]], pct=10 + 60 * i / total, feature=f["group"])
    # link check
    broken, external = [], set()
    all_paths = existing_paths | set(files)
    for path, f in files.items():
        if f["kind"] != "document":
            continue
        for target in LINK.findall(f["text"]):
            if re.match(r"^[a-z]+:", target) or target.startswith("#"):
                if target.startswith("http"):
                    external.add(target)
                continue
            resolved = posixpath.normpath(posixpath.join(posixpath.dirname(path), target.split("#")[0]))
            if resolved not in all_paths:
                broken.append({"file": path, "link": target, "resolves_to": resolved})
    # bundle on disk + zip
    bdir = run_dir(ctx.run_id, "bundle")
    shutil.rmtree(bdir)
    bdir.mkdir(parents=True)
    for path, f in files.items():
        p = bdir / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f["text"], encoding="utf-8")
    (bdir / "NAV_SNIPPET.yml").write_text(nav_snippet(nav), encoding="utf-8")
    zpath = run_dir(ctx.run_id) / "preview.zip"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(bdir.rglob("*")):
            if p.is_file():
                z.write(p, p.relative_to(bdir).as_posix())
    return {"files": [{k: v for k, v in f.items() if k not in ("text", "group")} for f in sorted(files.values(), key=lambda x: x["path"])],
            "base_sha": base.data["sha"], "base_tree": base.data.get("tree"), "mock": base.mock,
            "link_report": {"broken": broken, "external": sorted(external), "checked_files": sum(
                1 for f in files.values() if f["kind"] == "document")},
            "nav": nav_snippet(nav), "bundle_path": str(bdir)}


async def moved_since(t, repo: str, planned: str, now: str, paths: list[str]) -> tuple[list[str], str | None]:
    """The files of the plan that somebody changed in the docs repository after the preview was made. (files, error)"""
    if planned == now:
        return [], None
    r = await t.call("git.compare", {"repo": repo, "base": planned, "head": now})
    if not r.ok:
        return [], r.error
    if len(r.data["files"]) >= 300:      # GitHub names no more than 300
        return [], "more than 300 files have changed since the preview"
    return sorted({f["path"] for f in r.data["files"]} & set(paths)), None


def branch_name(run_id: str) -> str:
    return f"docs/run-{run_id[:8]}-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M')}"


def pr_body(run_id: str, plan_files: list[dict], baselines: dict, approvals: list[dict], nav: str) -> str:
    adds = [f for f in plan_files if f["action"] == "add"]
    upd = [f for f in plan_files if f["action"] == "update"]
    lines = ["Documentation generated by the iGOT documentation pipeline.", "",
             f"Run `{run_id}`: {len(adds)} new file(s), {len(upd)} changed file(s).", "", "Baselines:"]
    lines += [f"- {k}: `{v[:12]}`" for k, v in baselines.items()]
    lines += ["", "Approvals:"] + [f"- {a['stage']}: {a['actor']} ({a['at']})" for a in approvals]
    lines += ["", "Every statement in these documents links to the approved evidence it comes from.", "",
              "Rollback: close this pull request, or revert its single commit after merging.", "", "```yaml", nav, "```"]
    return "\n".join(lines)
