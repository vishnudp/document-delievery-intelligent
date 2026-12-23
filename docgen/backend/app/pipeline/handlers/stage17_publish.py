"""Step 17: Gate E, publish via pull request.

Preparing: freezes the planned files into a publication baseline and waits for a documentation lead.
Publishing (started by the approval, with inputs.publish): creates ONE commit with every file on a new
docs/... branch from the base branch and opens a pull request. It never writes to an existing branch, so
nothing reaches the site until a maintainer merges. Rollback: close the PR, or revert its one commit.
"""
from __future__ import annotations

from collections import Counter

from sqlalchemy import select

from app.domain.baselines import approved, create_draft
from app.domain.publication import moved_since, pr_body
from app.domain.storage import run_dir
from app.models import Approval, Publication
from app.pipeline.context import StageContext, StageFailed, StageOutcome


def latest_plan(db, run_id: str) -> Publication | None:
    return db.scalar(select(Publication).where(Publication.run_id == run_id,
                                               Publication.status.in_(("planned", "failed", "publishing")))
                     .order_by(Publication.created_at.desc()))


async def prepare(ctx: StageContext) -> StageOutcome:
    with ctx.container.session_factory() as db:
        p = latest_plan(db, ctx.run_id)
        if p is None:
            raise StageFailed("No publication plan. Run step 16 first.")
        per_feature = Counter(f["feature"] for f in p.files if f["kind"] == "document" and f["action"] != "unchanged")
        names = list(dict.fromkeys(f["feature"] for f in p.files if f["kind"] == "document"))
        snap = {"publication_id": p.id, "repo": p.repo, "base_branch": p.base_branch, "base_sha": p.base_sha,
                "branch": p.branch, "files": [{k: f[k] for k in ("path", "action", "sha256")} for f in p.files
                                              if f["action"] != "unchanged"]}
        b = create_draft(db, ctx.run_id, "publication", snap)
        db.commit()
        out = {"baseline_id": b.id, "publication_id": p.id, "repo": p.repo, "branch": p.branch,
               "base_branch": p.base_branch, "files": len(snap["files"])}
    for name in names:
        n = per_feature[name]
        ctx.item(f"feature:{name}", name, "done", f"{n} document(s) will change on the site" if n else "nothing changes on the site")
    warn = ["Nothing changes on the site: every file is identical to the base branch."] if not snap["files"] else []
    return StageOutcome(output=out, warnings=warn, awaiting=True)


async def publish(ctx: StageContext) -> StageOutcome:
    c = ctx.container
    t = c.tools
    with c.session_factory() as db:
        b = approved(db, ctx.run_id, "publication")
        ok = b and db.scalar(select(Approval).where(Approval.run_id == ctx.run_id, Approval.stage_no == 17,
                                                    Approval.baseline_id == b.id, Approval.decision == "approve"))
        if not ok:
            raise StageFailed("Publishing needs an approved Gate E decision for the current plan.")
        p = db.get(Publication, b.snapshot["publication_id"])
        p.status, p.error = "publishing", None
        db.commit()
        plan = {"repo": p.repo, "base_branch": p.base_branch, "branch": p.branch, "files": list(p.files), "base_sha": p.base_sha,
                "bundle": p.bundle_path, "nav": p.link_report.get("nav", ""), "pid": p.id}
        approvals = [{"stage": f"step {a.stage_no}", "actor": a.actor, "at": a.at.strftime("%Y-%m-%d %H:%M UTC")}
                     for a in db.scalars(select(Approval).where(Approval.run_id == ctx.run_id,
                                                                Approval.decision == "approve").order_by(Approval.at))]
        baselines = {k: approved(db, ctx.run_id, k).fingerprint for k in ("source", "requirement", "architecture",
                                                                          "documents", "publication")
                     if approved(db, ctx.run_id, k)}
    changed = [f for f in plan["files"] if f["action"] != "unchanged"]
    if not changed:
        raise StageFailed("Nothing to publish: every file is identical to the base branch.")
    bundle = run_dir(ctx.run_id, "bundle")

    def fail(msg):
        with c.session_factory() as db:
            pp = db.get(Publication, plan["pid"])
            pp.status, pp.error = "failed", msg
            db.commit()
        return StageFailed(msg)

    # one commit and one pull request hold every feature, so these steps cannot be split by feature
    steps = ["read base branch", "write files", "commit", "create branch", "open pull request"]
    for s in steps:
        ctx.item(s, s.capitalize(), "queued")
    ctx.item(steps[0], "Read base branch", "working", plan["base_branch"])
    base = await t.call("git.get_commit", {"repo": plan["repo"], "ref": plan["base_branch"]})
    if not base.ok:
        raise fail(f"Could not read {plan['base_branch']}: {base.error}")
    # The differences that were approved are against the branch as it was then. A file that changed since would be overwritten.
    moved, why = await moved_since(t, plan["repo"], plan["base_sha"], base.data["sha"], [f["path"] for f in changed])
    if why:
        raise fail(f"{plan['base_branch']} has changed since the preview, and it could not be checked whether that concerns these files: {why}. "
                   "Nothing was published. Run step 16 again.")
    if moved:
        more = f" and {len(moved) - 5} more" if len(moved) > 5 else ""
        raise fail(f"Somebody changed {', '.join(moved[:5])}{more} in {plan['base_branch']} after the preview was made. Nothing was published, so that their change is not "
                   "overwritten. Run step 16 again to see the new differences, then approve them.")
    ctx.item(steps[0], "Read base branch", "done", f"{plan['base_branch']} at {base.data['sha'][:10]}", pct=15)
    ctx.item(steps[1], "Write files", "working", f"{len(changed)} file(s)")
    files = [{"path": f["path"], "content": (bundle / f["path"]).read_text(encoding="utf-8")} for f in changed]
    tree = await t.call("git.create_tree", {"repo": plan["repo"], "base_tree": base.data["tree"], "files": files},
                        allow_write=True)
    if not tree.ok:
        raise fail(f"Could not write the files: {tree.error}")
    ctx.item(steps[1], "Write files", "done", f"{len(files)} file(s) in tree {tree.data['sha'][:10]}", pct=40)
    msg = f"docs: update {len(files)} documentation file(s) from pipeline run {ctx.run_id[:8]}"
    cm = await t.call("git.create_commit", {"repo": plan["repo"], "message": msg, "tree": tree.data["sha"],
                                            "parent": base.data["sha"]}, allow_write=True)
    if not cm.ok:
        raise fail(f"Could not create the commit: {cm.error}")
    ctx.item(steps[2], "Commit", "done", cm.data["sha"][:10], pct=60)
    ref = await t.call("git.create_ref", {"repo": plan["repo"], "branch": plan["branch"], "sha": cm.data["sha"]},
                       allow_write=True)
    if not ref.ok:
        raise fail(f"Could not create branch {plan['branch']}: {ref.error}")
    ctx.item(steps[3], "Create branch", "done", plan["branch"], pct=75)
    pr = await t.call("git.create_pull", {"repo": plan["repo"], "title": f"Documentation update ({len(files)} files)",
                                          "head": plan["branch"], "base": plan["base_branch"],
                                          "body": pr_body(ctx.run_id, plan["files"], baselines, approvals, plan["nav"])},
                      allow_write=True)
    if not pr.ok:
        raise fail(f"The branch {plan['branch']} was pushed, but the pull request could not be opened: {pr.error}. "
                   "Open it by hand from that branch.")
    ctx.item(steps[4], "Open pull request", "done", pr.data["url"], pct=95)
    with c.session_factory() as db:
        p = db.get(Publication, plan["pid"])
        p.status, p.commit_sha, p.pr_number, p.pr_url, p.pr_state = "published", cm.data["sha"], pr.data["number"], \
            pr.data["url"], pr.data["state"]
        p.rollback = {"base_sha": base.data["sha"], "commit_sha": cm.data["sha"], "branch": plan["branch"],
                      "how": "Before merge: close the pull request. After merge: revert the single commit "
                             f"{cm.data['sha'][:10]} (git revert {cm.data['sha']})."}
        db.commit()
    return StageOutcome(output={"pr_url": pr.data["url"], "pr_number": pr.data["number"], "branch": plan["branch"],
                                "commit": cm.data["sha"], "files": len(files), "mock": pr.mock},
                        warnings=["Mock publication: no real repository was changed."] if pr.mock else [])


async def run(ctx: StageContext) -> StageOutcome:
    return await (publish(ctx) if ctx.inputs.get("publish") else prepare(ctx))
