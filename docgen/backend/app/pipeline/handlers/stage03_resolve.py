"""Step 3: Parse and resolve.

Each included entry from the step 2 import is looked up in Jira, in parallel:
* a Jira key is fetched directly (found, not found, or no access);
* a name is searched; exactly one issue with the same title resolves it, several make it ambiguous,
  similar titles are offered as candidates, none leaves it unmatched.
Entries that resolve to the same issue are merged (exact identity only). Nothing is guessed: ambiguous and
unmatched features wait for the user, who ticks the issues that belong to it, enters a key, keeps it by name, or
excludes it. Issues ticked for the same name in an earlier run are used again. Features that use uploaded files only are
not looked up (app/domain/files_only.py).
"""
from __future__ import annotations

from sqlalchemy import delete, select, update

from app.domain import files_only, jira_lists, master
from app.domain.features import issue_fields
from app.domain.issues import jira_url, read_issues
from app.imports.parser import canon_name
from app.models import DocumentVersion, Feature, ImportBatch, ImportEntry, MasterFeature, Source
from app.pipeline.context import StageContext, StageFailed, StageOutcome


def candidate(issue: dict) -> dict:
    f = issue.get("fields", {})
    return {"key": issue.get("key"), "summary": f.get("summary"), "type": (f.get("issuetype") or {}).get("name"),
            "status": (f.get("status") or {}).get("name"),
            "fix_versions": [v.get("name") for v in f.get("fixVersions") or []]}


async def lookup_key(c, key: str) -> dict:
    r = await c.tools.call("jira.get_issue", {"key": key}, allowed={"jira.get_issue"})
    if r.ok:
        return {"resolution": "resolved", **issue_fields(r.data), "mock": r.mock,
                "notes": ["Mock data: not a real Jira issue."] if r.mock else []}
    err = r.error or ""
    why = ("Jira refused access to this issue." if any(c in err for c in ("401", "403"))
           else "This issue was not found in Jira." if "404" in err else f"Jira lookup failed: {err}")
    return {"resolution": "unmatched", "notes": [why], "mock": r.mock}


async def lookup_name(c, name: str) -> dict:
    jql = f'({c.settings.jira_feature_jql}) AND summary ~ "{jira_lists.safe_words(name)}" ORDER BY updated DESC'
    r = await jira_lists.read(c, jql, jira_lists.MAX_FOUND)
    if r["error"]:
        return {"resolution": "unmatched", "notes": [f"Jira search failed: {r['error']}"], "mock": r["mock"]}
    issues = r["issues"]
    exact = [i for i in issues if canon_name(i.get("fields", {}).get("summary") or "") == canon_name(name)]
    cands = [candidate(i) for i in issues]
    if len(exact) == 1:
        others = [x["key"] for x in cands if x["key"] != exact[0]["key"]]
        more = f" and {len(others) - 5} more" if len(others) > 5 else ""
        notes = [f"Matched by exact title. Other issues with similar titles: {', '.join(others[:5])}{more}."] if others else \
            ["Matched by exact title."]
        if r["mock"]:
            notes.append("Mock data: not a real Jira issue.")
        return {"resolution": "resolved", "jira_key": exact[0]["key"], **issue_fields(exact[0]), "candidates": cands[:50],
                "notes": notes, "mock": r["mock"]}
    if len(exact) > 1:
        return {"resolution": "ambiguous", "candidates": [candidate(i) for i in exact], "mock": r["mock"],
                "notes": [f"{len(exact)} Jira issues have exactly this title. Tick the ones that belong to this feature."]}
    if cands:
        return {"resolution": "ambiguous", "candidates": cands[:50], "mock": r["mock"],
                "notes": ["No issue has exactly this title; tick every issue that belongs to this feature, enter a key, or keep it by name."]}
    return {"resolution": "unmatched", "candidates": [], "mock": r["mock"],
            "notes": ["No Jira issue matches this name. Enter the Jira key, keep the feature by name only, or exclude it."]}


async def find_in_jira(c, name: str | None, key: str | None, issues: list[str]) -> dict:
    """`issues`: those that were chosen for this feature before."""
    if key:
        res = await lookup_key(c, key)
        res["jira_key"] = key
        if res["resolution"] == "resolved" and name and canon_name(name) != canon_name(res.get("name") or ""):
            res["notes"].append(f"You wrote '{name}'; Jira calls it '{res.get('name')}'. The Jira title is used.")
        return res
    if issues:
        fields, problems = await read_issues(c, issues, name)
        if fields:
            return {"resolution": "resolved", **fields, "notes": [f"Uses the {len(issues)} Jira issues chosen for this feature before.", *problems]}
    return await lookup_name(c, name)


async def run(ctx: StageContext) -> StageOutcome:
    c = ctx.container
    with c.session_factory() as db:
        from app.pipeline.engine import get_stage
        batch_id = (get_stage(db, ctx.run_id, 2).output or {}).get("batch_id")
        batch = db.get(ImportBatch, batch_id) if batch_id else None
        if batch is None or batch.status != "saved":
            raise StageFailed("No saved import was found. Complete step 2 first.")
        entries = [dict(id=e.id, name=e.name, key=e.jira_key, url=e.url, notes=list(e.notes), status=e.status,
                        aliases=list(e.aliases), files_only=e.files_only)
                   for e in db.scalars(select(ImportEntry).where(ImportEntry.batch_id == batch_id,
                                                                 ImportEntry.included.is_(True))
                                       .order_by(ImportEntry.position))
                   if e.status != "not_a_feature"]
        topics = master.topic_names(db, ctx.workspace["id"])
        before = {m.canon: [i["key"] for i in m.jira_issues] for m in db.scalars(select(MasterFeature).where(
            MasterFeature.workspace_id == ctx.workspace["id"], MasterFeature.jira_key.is_(None))) if m.jira_issues}
    if not entries:
        raise StageFailed("Every feature in the import is excluded. Include at least one in step 2.")

    jira_on = "jira" in ctx.workspace["enabled_integrations"]
    total = len(entries)
    ctx.progress(f"Looking up {total} feature{'s' if total != 1 else ''} in Jira" if jira_on
                 else "Jira is not enabled, so every feature is kept by name", pct=3)
    for e in entries:
        ctx.item(e["id"], e["name"] or e["key"], "queued")
    done = 0

    async def resolve(e: dict) -> dict:
        nonlocal done
        lbl = e["name"] or e["key"]
        ctx.item(e["id"], lbl, "working", "uses uploaded files" if e["files_only"] else "looking up in Jira")
        if e["files_only"]:
            res = {"resolution": "manual", "notes": [files_only.NOTE]}
        elif not jira_on:
            res = {"resolution": "manual", "notes": ["Kept by name: Jira is switched off for this project."]}
        elif not e["key"] and canon_name(e["name"] or "") in topics:
            res = {"resolution": "manual", "notes": ["A platform topic from the feature list; it has no Jira issue."]}
        else:
            res = await find_in_jira(c, e["name"], e["key"], before.get(canon_name(e["name"] or ""), []))
        done += 1
        state = {"resolved": "done", "manual": "done"}.get(res["resolution"], "warning")
        detail = {"resolved": f"found {res.get('jira_key') or str(len(res.get('jira_issues') or [])) + ' issues'}", "manual": "uploaded files" if e["files_only"] else "kept by name",
                  "ambiguous": f"{len(res.get('candidates', []))} possible matches, choose",
                  "unmatched": "not found in Jira"}[res["resolution"]]
        ctx.item(e["id"], lbl, state, detail, pct=5 + 85 * done / total)
        return res

    results = await c.workers.map_isolated(entries, resolve)

    ctx.progress("Merging features that point to the same Jira issue", pct=92)
    rows: list[dict] = []
    by_key: dict[str, dict] = {}
    for r in results:
        e = r.item
        res = r.value if r.ok else {"resolution": "unmatched", "notes": [f"Lookup crashed: {r.error}"]}
        if r.ok and res.get("resolution") == "resolved" and res.get("jira_key") and res["jira_key"] in by_key:
            target = by_key[res["jira_key"]]
            target["entry_ids"].append(e["id"])
            target["notes"].append(f"'{e['name'] or e['key']}' points to the same issue and was merged into it.")
            continue
        row = {"entry_ids": [e["id"]], "input_label": e["name"] or e["key"], "resolution": res["resolution"],
               "jira_key": res.get("jira_key"), "jira_issues": res.get("jira_issues", []), "name": res.get("name") or e["name"] or (e["key"] if e["files_only"] else None), "files_only": e["files_only"],
               "issue_type": res.get("issue_type"), "jira_status": res.get("jira_status"),
               "fix_versions": res.get("fix_versions", []), "parent_key": res.get("parent_key"),
               "jira_updated": res.get("jira_updated"), "candidates": res.get("candidates", []),
               "notes": [n for n in e["notes"] if "Looks similar" in n] + res.get("notes", []),
               "mock": bool(res.get("mock"))}
        row["url"] = None if e["files_only"] else e["url"] or (jira_url(c.settings, row["jira_key"]) if row["jira_key"] and not row["mock"] else None)
        if row["resolution"] == "resolved" and row["jira_key"]:
            by_key[row["jira_key"]] = row
        rows.append(row)

    with c.session_factory() as db:
        # earlier documents of this run stay as versions of their feature, but are no longer this run's documents
        db.execute(update(DocumentVersion).where(DocumentVersion.run_id == ctx.run_id).values(is_latest=False))
        old = {f.id: f for f in db.scalars(select(Feature).where(Feature.run_id == ctx.run_id))}
        new = [Feature(run_id=ctx.run_id, position=i, **row) for i, row in enumerate(rows, 1)]
        db.add_all(new)
        db.flush()
        for s in db.scalars(select(Source).where(Source.feature_id.in_(list(old)), Source.origin == "manual")).all():
            if files_only.is_upload(s) and (f := next((n for n in new if set(n.entry_ids) & set(old[s.feature_id].entry_ids)
                                                       or canon_name(n.name or n.input_label) == canon_name(old[s.feature_id].name or old[s.feature_id].input_label)), None)):
                s.feature_id = f.id      # uploaded files stay with their feature
        db.flush()
        db.execute(delete(Feature).where(Feature.id.in_(list(old))))
        db.expire_all()
        master.link_run(db, ctx.run_id)
        for f in new:
            files_only.bring_uploads(db, f)
        db.commit()

    counts = {k: sum(1 for r in rows if r["resolution"] == k) for k in ("resolved", "manual", "ambiguous", "unmatched")}
    warnings = []
    if counts["ambiguous"] or counts["unmatched"]:
        warnings.append(f"{counts['ambiguous'] + counts['unmatched']} feature(s) need a decision before you can "
                        "confirm: tick the matching issues, enter a Jira key, keep by name, or exclude.")
    if any(r["mock"] for r in rows):
        warnings.append("Jira is a mock adapter: matches are sample data, not real issues.")
    return StageOutcome(output={"features": len(rows), "counts": counts, "merged": total - len(rows)},
                        warnings=warnings, awaiting=True)
