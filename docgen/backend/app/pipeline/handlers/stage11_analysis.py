"""Step 11: Code and API analysis, from the approved source baseline only.

Per feature, per pinned repository: read the file list at the pinned commit, pick likely files, read them,
and extract endpoints, data models and API calls deterministically (process pool). Readable code becomes
citable sections (K1#2 ...), so documents can point to the exact lines. Then:
* OpenAPI from implemented endpoints plus what Swagger and Postman say, validated;
* Swagger and Postman compared with the code;
* component and sequence diagrams drawn only from observed calls;
* for platform topics, the whole of each repository instead of one feature, and a system diagram across all of them
  (app/domain/system.py), with the connections described in the user's notes;
* for Update features, a change-impact report: commits since the existing docs changed, API added/removed.
"""
from __future__ import annotations

import asyncio
import re

from sqlalchemy import delete, select

from app.domain.issues import jira_keys
from app.domain import catalog, diagrams, master, openapi, system
from app.domain import code as cd
from app.domain.baselines import approved
from app.domain.swagger import about as about_feature
from app.domain.swagger import is_spec, operations_of
from app.models import Analysis, Feature, PostmanCollection, SourceDocument
from app.pipeline.context import StageContext, StageFailed, StageOutcome, about
from app.pipeline.handlers.stage04_actions import docs_repo
from app.pipeline.turns import Turns, turns_for
from app.pipeline.handlers.stage09_requirements import chunk_snippets
from app.prompts.runner import GuardFailure, RoutingError



async def read_repo(ctx: StageContext, repo: dict, terms: list[str], label: str, whole: bool = False,
                    feature: tuple[str, str] | None = None) -> dict:
    t = ctx.container.tools
    name, sha = repo["repo"], repo["sha"]
    tree = await t.call("git.get_tree", {"repo": name, "ref": sha})
    if not tree.ok:
        return {"repo": name, "kind": repo["kind"], "sha": sha, "error":
                f"Commit {sha[:10]} could not be read ({tree.error}). It may have been removed by a force push."}
    s = ctx.container.settings
    picked = system.select_files(tree.data["files"], terms, s.system_max_files) if whole else \
        cd.select_files(tree.data["files"], terms, s.analysis_max_files)
    ctx.item(f"{label}:{name}", f"{label} / {name.split('/')[-1]}", "working", f"reading {len(picked)} of "
             f"{len(tree.data['files'])} files at {sha[:10]}", feature=feature)
    sem = asyncio.Semaphore(8)

    async def get(f):
        async with sem:
            r = await t.call("git.get_file", {"repo": name, "path": f["path"], "ref": sha})
            return {"path": f["path"], "text": r.data["text"], "why": f["why"]} if r.ok else None

    texts = [x for x in await asyncio.gather(*(get(f) for f in picked)) if x]
    res = await ctx.container.workers.run_cpu(cd.analyze_repo_files, name, repo["kind"], texts, terms, whole)
    res.update(repo=name, sha=sha, files_scanned=len(texts), files_in_tree=len(tree.data["files"]),
               truncated=tree.data.get("truncated", False))
    return res


async def change_impact(ctx: StageContext, f: Feature, endpoints: list[dict], used_files: list[dict],
                        repos: list[dict]) -> dict:
    existing = (f.existing_docs or {}).get("documents", {})
    dates = [d.get("last_updated") for d in existing.values() if d.get("last_updated")]
    if f.action != "update" or not dates:
        return {}
    since = min(dates)[:10]
    t = ctx.container.tools
    by_file = []
    for uf in used_files[:12]:
        sha = next((r["sha"] for r in repos if r["repo"] == uf["repo"]), None)
        r = await t.call("git.list_commits", {"repo": uf["repo"], "sha": sha, "since": since, "path": uf["path"]})
        n = len((r.data or {}).get("commits", [])) if r.ok else 0
        if n:
            by_file.append({"repo": uf["repo"], "path": uf["path"], "commits": n})
    api_added, api_removed = [], []
    api_doc = existing.get("D")
    repo = docs_repo(ctx.container.settings)
    if api_doc and repo:
        r = await t.call("git.get_file", {"repo": repo, "path": api_doc["path"]})
        if r.ok:
            documented = {(m.group(1), cd.normalize_path(m.group(2))) for m in
                          re.finditer(r"\b(GET|POST|PUT|PATCH|DELETE)\b[^\n/]*?(/[\w/{}:.-]+)", r.data["text"])}
            code = {(e["method"], cd.normalize_path(e["path"])): e for e in endpoints}
            api_added = [f"{e['method']} {e['path']}" for k, e in code.items() if k not in documented]
            api_removed = [f"{m} {p}" for m, p in documented if (m, p) not in code]
    rec = []
    if api_added or api_removed:
        for c in "DGH":
            rec.append({"code": c, "reason": f"API changed since the docs: {len(api_added)} added, {len(api_removed)} "
                                              "no longer in the code."})
    if by_file:
        for c in "FGH":
            if not any(x["code"] == c for x in rec):
                rec.append({"code": c, "reason": f"{sum(x['commits'] for x in by_file)} commit(s) since {since} touch "
                                                  "the analysed code."})
    return {"since": since, "commits_by_file": by_file, "api_added": api_added, "api_removed": api_removed,
            "recommended": rec}


async def described_connections(ctx: StageContext, fid: str, name: str, label: str, turns: Turns) -> tuple[list[dict], str | None]:
    """Connections stated in the topic's notes and documents: (connections, problem)."""
    with ctx.container.session_factory() as db:
        snippets = [{"id": s["id"], "title": d.title + (f", {s['heading']}" if s["heading"] not in ("", None, d.title) else ""), "text": s["text"]}
                    for d in db.scalars(select(SourceDocument).where(
                        SourceDocument.run_id == ctx.run_id, SourceDocument.feature_id == fid, SourceDocument.kind != "code",
                        SourceDocument.status.in_(("extracted", "needs_review"))).order_by(SourceDocument.code))
                    for s in d.sections]
    if not snippets:
        return [], None
    titles, texts = {s["id"]: s["title"] for s in snippets}, {s["id"]: s["text"] for s in snippets}
    out, problem = [], None
    chunks = chunk_snippets(snippets, ctx.container.settings.requirement_chunk_chars)
    for i, ch in enumerate(chunks, 1):
        ctx.item(fid, label, "working", f"reading connections in your notes and documents, {i} of {len(chunks)}")
        try:
            async with turns.take(fid):     # several topics at once would time out waiting for one local model
                with about(fid, section="Reading the connections"):
                    res = await ctx.container.runner.run("diagram.connections", {"topic": name}, ch, ctx.policy,
                                                         model_override=ctx.model_override, on_call=ctx.log_call,
                                                         on_tokens=ctx.token_meter(f"{label}, connections"))
            out += system.grounded(res.data["connections"], texts)
        except (GuardFailure, RoutingError) as e:
            problem = ("Some connections described in your notes or documents could not be read, so they are missing from the "
                       f"diagram ({e.report.errors[0] if isinstance(e, GuardFailure) and e.report.errors else e}).")
    return [{**d, "source": titles[d["citations"][0]], "quote": d["evidence_quote"]} for d in out], problem


def operations(db, fs: dict, terms: list[str], topic: bool) -> list[dict]:
    """The operations of a feature's Swagger and Postman files."""
    out = []
    for p in fs["postman"]:
        pc = db.get(PostmanCollection, p["id"])
        if pc:
            ops = operations_of(pc.content)
            if is_spec(pc.content) and not pc.feature_id and not topic:     # the whole platform's: list what is about this feature
                mine = {id(o) for o in about_feature(ops, terms)}
                ops = [{**o, "listed": id(o) in mine} for o in ops]
            out += ops
    return out


async def analyse_feature(ctx: StageContext, fs: dict, baseline_id: str, code_counter: list[int], turns: Turns) -> dict:
    c = ctx.container
    label = fs["label"]
    repos = [r for r in fs["repositories"] if r["included"] and r.get("sha")]
    with c.session_factory() as db:
        f = db.get(Feature, fs["feature_id"])
        terms = cd.terms_for(f.name, *jira_keys(f))
        topic = master.is_topic(db, f)   # the whole system, not the files that mention one feature
        needs_code = catalog.for_run(db, ctx.run_id).needs_code(fs["documents"])
        pm_reqs = operations(db, fs, terms, topic)
    if not needs_code:
        ctx.item(fs["feature_id"], label, "done", "no selected document needs code; skipped")
        return {"status": "done", "warnings": []}
    group = (fs["feature_id"], label)
    ctx.item(fs["feature_id"], label, "working", f"reading {len(repos)} repositor{'ies' if len(repos) != 1 else 'y'}" if repos else "no repository is linked")
    for r in repos:
        ctx.item(f"{label}:{r['repo']}", f"{label} / {r['repo'].split('/')[-1]}", "queued", "", feature=group)
    results = await asyncio.gather(*(read_repo(ctx, r, terms, label, topic, group) for r in repos), return_exceptions=True)
    endpoints, models, calls, files, warnings, repo_rows = [], [], [], [], [], []
    with c.session_factory() as db:
        for r, res in zip(repos, results):
            item = f"{label}:{r['repo']}"
            if isinstance(res, BaseException) or res.get("error"):
                msg = str(res) if isinstance(res, BaseException) else res["error"]
                warnings.append(f"{r['repo']}: {msg}")
                ctx.item(item, f"{label} / {r['repo'].split('/')[-1]}", "failed", msg, feature=group)
                repo_rows.append({"repo": r["repo"], "kind": r["kind"], "sha": r["sha"], "branch": r.get("branch"),
                                  "mock": r.get("mock", False), "error": msg})
                continue
            for kf in res["files"]:
                code_counter[0] += 1
                code = f"K{code_counter[0]}"
                secs = [{"id": f"{code}#{i}", **s} for i, s in enumerate(kf["sections"], 1)]
                db.add(SourceDocument(run_id=ctx.run_id, baseline_id=baseline_id, feature_id=fs["feature_id"],
                                      code=code, title=f"{r['repo']} {kf['path']} @ {r['sha'][:10]}", kind="code",
                                      doc_type="code", status="extracted", extractor="code-reader", sections=secs,
                                      text_chars=kf["text_chars"], warnings=[], mock=r.get("mock", False)))
                files.append({"code": code, "repo": r["repo"], "path": kf["path"], "sha": r["sha"], "why": kf["why"],
                              "sections": [{"id": s["id"], "from": s["line_start"], "to": s["line_end"]} for s in secs]})

            def section_of(path, line):
                fl = next((x for x in files if x["repo"] == r["repo"] and x["path"] == path), None)
                if not fl:
                    return None
                return next((s["id"] for s in fl["sections"] if s["from"] <= line <= s["to"]), None)

            for e in res["endpoints"]:
                endpoints.append({**e, "code_section": section_of(e["file"], e["line"])})
            for m in res["models"]:
                models.append({**m, "code_section": section_of(m["file"], m["line"])})
            for cl in res["calls"]:
                calls.append({**cl, "code_section": section_of(cl["file"], cl["line"])})
            n_ep = sum(1 for e in res["endpoints"])
            repo_rows.append({"repo": r["repo"], "kind": r["kind"], "sha": r["sha"], "files_scanned": res["files_scanned"],
                              "files_in_tree": res["files_in_tree"], "files_used": len(res["files"]), "endpoints": n_ep,
                              "truncated": res["truncated"], "branch": r.get("branch"), "mock": r.get("mock", False),
                              "tech": res["tech"]})
            ctx.item(item, f"{label} / {r['repo'].split('/')[-1]}", "done" if res["files"] else "warning",
                     f"{len(res['files'])} relevant file(s), {n_ep} endpoint(s), {len(res['models'])} data model(s), "
                     f"{len(res['calls'])} API call(s)", feature=group)
        db.commit()

    ctx.item(fs["feature_id"], label, "working", "building OpenAPI and diagrams")
    spec, rec = openapi.build(fs["name"] or label, endpoints, pm_reqs,
                              version="code at " + ", ".join(f"{r['repo'].split('/')[-1]}@{r['sha'][:7]}" for r in repos))
    errors = await c.workers.run_cpu(openapi.validate, spec) if spec["paths"] else []
    # no related code means no evidence for a component picture; drawing the repos anyway would imply calls nobody found
    diags = [diagrams.component_diagram([{"repo": r["repo"], "kind": r["kind"]} for r in repos], endpoints, calls, models),
             *diagrams.sequence_diagrams(endpoints, calls, models)] if files else []
    described = []
    if topic:
        described, problem = await described_connections(ctx, fs["feature_id"], fs["name"] or label, label, turns)
        warnings += [problem] if problem else []
        if repos and not described and all(r.get("error") for r in repo_rows):
            raise StageFailed(f"None of the repositories could be read. {repo_rows[0]['repo']}: {repo_rows[0]['error']}")
        diags = [system.diagram(repo_rows, endpoints, calls, models, described), *diags[1:]] if files or described or any(
            r.get("tech") for r in repo_rows) else []
    with c.session_factory() as db:
        f = db.get(Feature, fs["feature_id"])
        impact = await change_impact(ctx, f, endpoints, files, repos)
    if not files and repos and not topic:
        warnings.append("No code related to this feature was found in " + ", ".join(f"{r['repo']} ({r.get('branch') or r['sha'][:7]})" for r in repos)
                        + f". The app looked for {' or '.join(terms)}. Choose another branch or add the right repository in step 6.")
    if not repos:
        warnings.append("No repository is linked to this feature, so no code was read. Open step 6, choose its repository and branch, "
                        "and run the steps after it again.")
    elif files and not endpoints and not topic and all(r["kind"] in ("frontend", "mobile") for r in repos):
        warnings.append("No endpoint was found, because only frontend or mobile repositories are linked. Endpoints and the OpenAPI file "
                        "come from backend repositories. Add them in step 6.")
    if not files and repos and topic:
        warnings.append("No code was found in the chosen repositories and branches.")
    if topic and not calls and not described and len(repos) > 1:
        warnings.append("No API call between the repositories was recognised in the files that were read. To show how they connect, "
                        "describe it in the notes.")
    if rec["only_in_postman"]:
        warnings.append(f"{len(rec['only_in_postman'])} operation(s) in {rec['against']} have no matching code at the pinned commits.")
    if errors:
        warnings.append(f"The generated OpenAPI has {len(errors)} validation error(s).")
    status = "done" if files or described or not repos else "partial"
    with c.session_factory() as db:
        db.execute(delete(Analysis).where(Analysis.run_id == ctx.run_id, Analysis.feature_id == fs["feature_id"]))
        db.add(Analysis(run_id=ctx.run_id, feature_id=fs["feature_id"], baseline_id=baseline_id, status=status,
                        repos=repo_rows, files=files, endpoints=endpoints, data_models=models, client_calls=calls,
                        openapi=spec, openapi_valid=not errors and bool(spec["paths"]), openapi_errors=errors,
                        reconciliation=rec, diagrams=diags, change_impact=impact, warnings=warnings,
                        stats={"files": len(files), "endpoints": len(endpoints), "models": len(models),
                               "calls": len(calls), "postman_requests": len(pm_reqs), "described": len(described)}))
        db.commit()
    detail = (f"{len(files)} files, {len(endpoints)} endpoints, OpenAPI "
              f"{'valid' if not errors and spec['paths'] else ('not generated' if not spec['paths'] else 'has errors')}; {rec['summary']}")
    ctx.item(fs["feature_id"], label, "done" if not warnings else "warning", detail)
    return {"status": status, "warnings": [f"{label}: {w}" for w in warnings]}


async def run(ctx: StageContext) -> StageOutcome:
    c = ctx.container
    with c.session_factory() as db:
        b = approved(db, ctx.run_id, "source")
        if b is None:
            raise StageFailed("There is no approved source baseline.")
        baseline_id, snap = b.id, b.snapshot
        for d in db.scalars(select(SourceDocument).where(SourceDocument.run_id == ctx.run_id, SourceDocument.kind == "code")):
            db.delete(d)
        db.commit()
    feats = snap["features"]
    ctx.progress(f"Analysing pinned code for {len(feats)} feature(s)", pct=3)
    for fs in feats:
        ctx.item(fs["feature_id"], fs["label"], "queued")
    counter = [0]
    with c.session_factory() as db:
        topics = sum(master.is_topic(db, db.get(Feature, fs["feature_id"])) for fs in feats)     # only these ask the model
    turns = await turns_for(ctx, "diagrams", topics)
    done = 0

    async def one(fs):
        nonlocal done
        r = await analyse_feature(ctx, fs, baseline_id, counter, turns)
        done += 1
        ctx.reporter.emit(f"{done} of {len(feats)} features analysed", pct=5 + 92 * done / len(feats), log=False)
        return r

    results = await c.workers.map_isolated(feats, one)
    warnings = [w for r in results if r.ok for w in r.value["warnings"]]
    failed = [r for r in results if not r.ok]
    for r in failed:
        ctx.item(r.item["feature_id"], r.item["label"], "failed", r.error)
        warnings.append(f"{r.item['label']}: analysis failed ({r.error}). Retry this step.")
    if failed and len(failed) == len(results):
        raise StageFailed("Code analysis failed for every feature. See the activity log.")
    with c.session_factory() as db:
        rows = list(db.scalars(select(Analysis).where(Analysis.run_id == ctx.run_id)))
    out = {"features": len(rows), "endpoints": sum(len(a.endpoints) for a in rows),
           "files": sum(len(a.files) for a in rows), "invalid_specs": sum(1 for a in rows if a.openapi_errors),
           "only_in_postman": sum(len(a.reconciliation.get("only_in_postman", [])) for a in rows)}
    return StageOutcome(output=out, warnings=warnings)
