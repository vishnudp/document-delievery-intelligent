"""Step 16: Publication preview. Builds the exact files that would change in the docs repository, with diffs for
files that already exist, a link check, a navigation snippet and a downloadable bundle. Without a docs repository the same
files are prepared for download, and step 17 is passed over."""
from __future__ import annotations

from sqlalchemy import select

from app.domain.publication import assemble, branch_name
from app.models import Publication
from app.pipeline.context import StageContext, StageFailed, StageOutcome
from app.pipeline.handlers.stage04_actions import docs_repo


async def run(ctx: StageContext) -> StageOutcome:
    c = ctx.container
    repo = docs_repo(c.settings)
    if repo:
        info = await c.tools.call("git.get_repo", {"repo": repo})
        if not info.ok:
            raise StageFailed(f"The docs repository {repo} could not be read: {info.error}. Correct it in the project settings, or finish without publishing.")
        base_branch = c.settings.docs_base_branch or info.data["default_branch"]
        ctx.progress(f"Assembling the site change against {repo} ({base_branch})", pct=5)
    else:
        base_branch = ""
        ctx.progress("No docs repository is set, so the files are prepared for download", pct=5)
    try:
        plan = await assemble(ctx, repo, base_branch)
    except RuntimeError as e:
        raise StageFailed(str(e)) from e
    ctx.progress("Checking links", pct=75)
    broken = plan["link_report"]["broken"]
    with c.session_factory() as db:
        for old in db.scalars(select(Publication).where(Publication.run_id == ctx.run_id,
                                                        Publication.status == "planned")):
            old.status = "superseded"
        p = Publication(run_id=ctx.run_id, status="planned", repo=repo or "", base_branch=base_branch,
                        base_sha=plan["base_sha"], branch=branch_name(ctx.run_id), files=plan["files"],
                        bundle_path=plan["bundle_path"], link_report={**plan["link_report"], "nav": plan["nav"],
                                                                      "base_tree": plan["base_tree"]},
                        mock=plan["mock"])
        db.add(p)
        db.commit()
        pid = p.id
    counts = {a: sum(1 for f in plan["files"] if f["action"] == a) for a in ("add", "update", "unchanged")}
    out = {"publication_id": pid, "repo": repo, "base_branch": base_branch, "files": len(plan["files"]),
           **counts, "broken_links": len(broken), "external_links": len(plan["link_report"]["external"]),
           **({} if repo else {"local_only": True})}
    if broken:
        raise StageFailed(f"{len(broken)} broken link(s), for example {broken[0]['link']} in {broken[0]['file']}.", out)
    warnings = ["The docs repository is a mock: nothing real will be published."] if plan["mock"] else []
    return StageOutcome(output=out, warnings=warnings)
