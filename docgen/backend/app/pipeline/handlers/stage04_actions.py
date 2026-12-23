"""Step 4: Action per feature.

Looks for each feature's existing documentation in the docs site repository, then proposes an action:
Update when documentation was found with a confident match, Create otherwise. The user reviews and can change
any action. Update without verified documents, or Create when documents exist, need explicit acknowledgement:
the system never switches an action silently.
"""
from __future__ import annotations

from app.domain.docsite import find_existing
from app.domain import master
from app.domain.features import features, label, preset_for
from app.pipeline.context import StageContext, StageFailed, StageOutcome


def docs_repo(settings) -> str | None:
    if settings.docs_repo:
        return settings.docs_repo
    return "mock-org/igot-docs" if settings.use_mock_integrations else None


def default_action(existing: dict) -> str:
    return "update" if existing.get("status") == "found" and existing.get("confirmed") else "create"


async def run(ctx: StageContext) -> StageOutcome:
    c = ctx.container
    with c.session_factory() as db:
        master.link_run(db, ctx.run_id)   # decisions made in step 3 may have added or renamed features
        db.commit()
        rows = [(f.id, label(f), f.name, f.jira_key, f.action) for f in features(db, ctx.run_id)
                if f.resolution in ("resolved", "manual")]
    if not rows:
        raise StageFailed("No resolved features. Resolve or keep at least one feature in step 3.")
    repo = docs_repo(c.settings)
    github_on = "github" in ctx.workspace["enabled_integrations"]
    ctx.progress(f"Checking {repo}/{c.settings.docs_features_path} for existing documentation" if repo and github_on
                 else "Existing documentation is not checked (no docs repository or GitHub disabled)", pct=5)
    listing: dict = {}
    total, done = len(rows), 0

    async def check(row):
        nonlocal done
        fid, lbl, name, key, _ = row
        ctx.item(fid, lbl, "working", "looking for existing documents")
        if repo and github_on:
            existing = await find_existing(c.tools, repo, c.settings.docs_features_path, name, key, listing)
        else:
            existing = {"status": "not_checked",
                        "detail": "This project has no documentation repository, or GitHub is switched off."}
        done += 1
        n = len(existing.get("documents", {}))
        state = "done" if existing["status"] in ("found", "not_found") else "warning"
        ctx.item(fid, lbl, state, {"found": f"found {n} existing document file{'s' if n != 1 else ''}",
                                   "not_found": "no existing documentation"}.get(existing["status"], existing["detail"]),
                 pct=5 + 90 * done / total)
        return existing

    results = await c.workers.map_isolated(rows, check)
    from app.models import Feature
    with c.session_factory() as db:
        for r in results:
            fid, *_ , prev_action = r.item
            f = db.get(Feature, fid)
            f.existing_docs = r.value if r.ok else {"status": "error", "detail": r.error}
            if prev_action is None or prev_action not in ("create", "update", "skip"):
                preset = preset_for(db, f)
                f.action = (preset or {}).get("action") or default_action(f.existing_docs)
            f.action_ack = False
        db.commit()
        fs = [f for f in features(db, ctx.run_id) if f.resolution in ("resolved", "manual")]
        counts = {a: sum(1 for f in fs if f.action == a) for a in ("create", "update", "skip")}
        unconfirmed = sum(1 for f in fs if f.existing_docs.get("status") == "found" and not f.existing_docs.get("confirmed"))
        unchecked = sum(1 for f in fs if f.existing_docs.get("status") in ("not_checked", "error"))
    warnings = []
    if unconfirmed:
        warnings.append(f"{unconfirmed} feature(s) matched existing documentation by a similar name only. Confirm "
                        "or correct the match.")
    if unchecked:
        warnings.append(f"Existing documentation could not be checked for {unchecked} feature(s). Choosing Update "
                        "for them needs your confirmation.")
    if any(f.existing_docs.get("mock") for f in fs):
        warnings.append("The docs repository is a mock: matches are sample data.")
    return StageOutcome(output={"counts": counts, "docs_repo": repo, "docs_path": c.settings.docs_features_path},
                        warnings=warnings, awaiting=True)
