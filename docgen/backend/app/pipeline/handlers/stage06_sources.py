"""Step 6: Source discovery.

For each feature to document, finds and classifies:
* Jira: the feature issue, child stories, linked issues and attachments (verified: linked in Jira);
* Documents linked anywhere in those issues (and in the parent Epic of a story): dedicated fields such as
  "Business Requirements Document", descriptions, other long text fields and comments;
* Confluence: pages linked from the Jira issue (verified) and pages whose title matches the feature name
  (suggested: plausible but not linked), plus their attachments;
* Repositories: each workspace repository's latest relevant branch and the commit SHA to pin;
* Swagger and Postman: the Swagger links of the project settings are read again, files and links that people add are kept
  (and links found in Jira are offered as suggestions).

A feature that uses uploaded files only is not looked up in Jira and Confluence (app/domain/files_only.py).
Discovery is repeatable: re-running keeps manual sources, include/exclude choices and manual branch choices.
"""
from __future__ import annotations

import asyncio
import hashlib
import re

from sqlalchemy import select

from app.domain import swagger
from app.domain.branches import MAX_DATED, branch_dates, choose, feature_terms, list_branches, rank
from app.domain.expectations import REQ_DOC_TYPES
from app.domain.features import in_scope, label
from app.domain.issues import jira_keys
from app.domain.links import host_of, is_document_host, is_share_link, page_id_from
from app.models import ConfluencePage, FeatureRepo, PipelineRun, PostmanCollection, Repository, Source, Workspace
from app.pipeline.context import StageContext, StageFailed, StageOutcome

DOC_WORDS = [("prd", "prd"), ("product requirement", "prd"), ("brd", "brd"), ("business requirement", "brd"),
             ("frs", "frs"), ("functional requirement", "frs"), ("srs", "srs"), ("software requirement", "srs"),
             ("hld", "hld"),
             ("high level design", "hld"), ("lld", "lld"), ("low level design", "lld"), ("sdd", "sdd"),
             ("swagger", "api_spec"), ("openapi", "api_spec"), ("api", "api_spec"), ("test", "test"),
             ("qa", "test"), ("architecture", "design"), ("design", "design"), ("diagram", "design"),
             ("acceptance", "frs"), ("requirement", "prd")]


DOC_FILE = re.compile(r"\.(pdf|docx|txt|md|html?)$", re.I)   # document files this app can read


def doc_type_of(title: str) -> str:
    t = title.lower().replace("_", " ")   # "SRS_Marketplace"
    for word, typ in DOC_WORDS:
        if re.search(rf"\b{re.escape(word)}s?\b", t):
            return typ
    return "other"


async def confluence_page_id(tools, url: str, site: str | None) -> str | None:
    """Page id of a link to this Confluence site, opening a share link when needed. Other sites give None."""
    if site and host_of(url) != host_of(site):
        return None
    if is_share_link(url):
        r = await tools.call("confluence.resolve_link", {"path": re.search(r"/l/cp/[A-Za-z0-9_-]+", url).group(0)})
        url = (r.data or {}).get("url", "") if r.ok else ""
    return page_id_from(url)


class RepoCache:
    """Branch data per repository, fetched once per discovery run and shared by all features."""

    def __init__(self, tools, wanted: dict[str, set[str]] | None = None, terms: list[str] | None = None):
        self.tools = tools
        self.wanted = wanted or {}   # branches people chose: always read, however many branches there are
        self.terms = terms or []
        self._data: dict[str, asyncio.Task] = {}

    def get(self, full_name: str):
        if full_name not in self._data:
            self._data[full_name] = asyncio.ensure_future(self._load(full_name))
        return self._data[full_name]

    async def _load(self, full_name: str) -> dict:
        info = await self.tools.call("git.get_repo", {"repo": full_name})
        if not info.ok:
            status = "access_denied" if any(c in (info.error or "") for c in ("401", "403")) else "not_found"
            return {"status": status, "detail": info.error, "branches": [], "mock": info.mock}
        rows, _, _ = await branch_dates(self.tools, full_name)
        if rows is not None:
            return {"status": "ok", "detail": f"{len(rows)} branches read", "default_branch": info.data["default_branch"], "branches": rows, "mock": info.mock}
        branches, _, _ = await list_branches(self.tools, full_name)
        heads = {b["name"]: b["commit"]["sha"] for b in branches}
        wanted = sorted(self.wanted.get(full_name, ()))
        names = list(dict.fromkeys([*wanted, *({info.data.get("default_branch")} & heads.keys()),
                                    *rank(list(heads), self.terms)[:MAX_DATED]]))

        async def dated(name):
            cm = await self.tools.call("git.get_commit", {"repo": full_name, "ref": name})
            return {"name": name, "sha": (cm.data or {}).get("sha") or heads.get(name),
                    "date": (cm.data or {}).get("date") if cm.ok else None}

        rows = [b for b in await asyncio.gather(*(dated(n) for n in names)) if b["sha"]]
        return {"status": "ok", "detail": f"{len(branches)} branches read", "default_branch": info.data["default_branch"],
                "branches": rows, "mock": info.mock}


async def match_repositories(c, f: dict, repos: list[dict], cache: RepoCache) -> list[dict]:
    """The branch of each repository that fits this feature."""
    terms, rows = feature_terms(f["name"], *jira_keys(f)), []
    for repo in repos:
        data = await cache.get(repo["full_name"])
        sel = choose(data["branches"], data.get("default_branch"), terms, c.settings.analysis_branch_policy,
                     repo.get("branch")) \
            if data["status"] == "ok" else {"candidates": [], "selected": None, "needs_choice": True,
                                            "rationale": f"Repository not readable: {data['detail']}", "ignored": []}
        mentions = [b["name"] for b in sel["candidates"] if b.get("category") == "feature"]
        rows.append({"repo": repo, "data": data, "selection": sel,
                     "reason": (f"Branch {mentions[0]} mentions this feature." if mentions else
                                "Repository of this project. Confirm it holds this feature's code.")})
    return rows


def save_repositories(db, fid: str, rows: list[dict]) -> None:
    for rr in rows:
        repo, data, sel = rr["repo"], rr["data"], rr["selection"]
        r = db.get(Repository, repo["id"])
        r.status, r.detail, r.mock = data["status"], data.get("detail") or "", bool(data.get("mock"))
        r.default_branch = data.get("default_branch")
        fr = db.scalar(select(FeatureRepo).where(FeatureRepo.feature_id == fid, FeatureRepo.repo_id == repo["id"]))
        if fr is None:
            fr = FeatureRepo(feature_id=fid, repo_id=repo["id"], included=True, mapping="suggested",
                             mapping_reason=rr["reason"])
            db.add(fr)
        fr.candidates = sel["candidates"]
        names = {b["name"]: b for b in data["branches"]}
        manual_ok = fr.selection_method == "manual" and fr.selected_branch in names
        if manual_ok:
            b = names[fr.selected_branch]
            if b["sha"] != fr.selected_sha:
                fr.rationale = (f"You chose '{b['name']}'. It has a new commit since then; the pinned commit "
                                f"moved to {b['sha'][:10]}.")
            fr.selected_sha, fr.commit_date = b["sha"], b.get("date")
        else:
            pick = sel["selected"]
            fr.selected_branch = pick["name"] if pick else None
            fr.selected_sha = pick["sha"] if pick else None
            fr.commit_date = pick.get("date") if pick else None
            fr.selection_method = ("repository" if repo.get("branch") else "automatic") if pick else None
            fr.needs_choice = sel["needs_choice"]
            fr.rationale = sel["rationale"] + (
                f" Ignored experimental branches: {', '.join(sel['ignored'])}." if sel["ignored"] else "")


async def link_repositories(c, run_id: str, ids: list[str] | None = None) -> int:
    """Link repositories of the project to every feature of the run that does not have them yet. A repository added after
    discovery would otherwise stay in the project's list without any feature using it. `c`: the run's own settings."""
    with c.session_factory() as db:
        fs = [{"id": f.id, "jira_key": f.jira_key, "jira_issues": f.jira_issues, "name": f.name} for f in in_scope(db, run_id)]
        ws_id = db.get(PipelineRun, run_id).workspace_id
        repos = [{"id": r.id, "full_name": r.full_name, "branch": r.branch} for r in
                 db.scalars(select(Repository).where(Repository.workspace_id == ws_id)) if ids is None or r.id in ids]
        have = {(x.feature_id, x.repo_id) for x in db.scalars(select(FeatureRepo).where(FeatureRepo.feature_id.in_([f["id"] for f in fs])))}
    todo = [(f, new) for f in fs if (new := [r for r in repos if (f["id"], r["id"]) not in have])]
    if not todo:
        return 0
    cache = RepoCache(c.tools, {r["full_name"]: {r["branch"]} - {None} for r in repos}, [t for f in fs for t in feature_terms(f["name"], *jira_keys(f))])
    for f, new in todo:
        rows = await match_repositories(c, f, new, cache)
        with c.session_factory() as db:
            save_repositories(db, f["id"], rows)
            db.commit()
    return len(todo)


async def discover_feature(ctx: StageContext, f: dict, repos: list[dict], cache: RepoCache) -> dict:
    c = ctx.container
    tools = c.tools
    on = set(ctx.workspace["enabled_integrations"]) - ({"jira", "confluence"} if f.get("files_only") else set())
    found: dict[tuple, dict] = {}
    notes: list[str] = []
    fid, keys, name = f["id"], jira_keys(f), f["name"]
    urls = {i["key"]: i.get("url") for i in f.get("jira_issues") or []}
    site = None if c.settings.use_mock_integrations else c.settings.confluence_base_url

    with c.session_factory() as db:
        ours = set(db.scalars(select(ConfluencePage.page_id)))

    def put(**s):
        if s["category"] == "confluence_page" and s["external_id"] in ours:
            return      # written by this app: a document is no source for the next one
        first = found.setdefault((s["category"], s["external_id"]), s)
        typ = (s.get("meta") or {}).get("field_type", "other")
        if typ != "other" and (first.get("meta") or {}).get("field_type", "other") == "other":
            # also linked in a dedicated field, which says what the document is
            first["meta"], first["relation"] = {**(first.get("meta") or {}), "field_type": typ}, s["relation"]

    linked: list[tuple[str, dict]] = []   # (issue key, document link)

    def child_files(issue: dict):
        """Documents attached to a story or parent Epic. Screenshots and data files there are not sources."""
        for a in issue.get("fields", {}).get("attachment") or []:
            if DOC_FILE.search(a.get("filename", "")):
                put(category="attachment", doc_type=doc_type_of(a["filename"]), title=a["filename"],
                    ref=f"jira-attachment:{a['id']}", external_id=f"jira:{a['id']}", version=a.get("created"),
                    mime=a.get("mimeType"), size=a.get("size"), verification="verified",
                    relation=f"Attached to {issue['key']}", meta={"jira_attachment_id": a["id"]})

    ctx.item(fid, f["label"], "working", "uses uploaded files" if f.get("files_only") else "reading Jira")
    for key in keys if "jira" in on else []:
        if len(keys) > 1:
            ctx.item(fid, f["label"], "working", f"reading Jira, {keys.index(key) + 1} of {len(keys)} issues: {key}")
        r = await tools.call("jira.get_issue", {"key": key})
        if r.ok:
            fl = r.data.get("fields", {})
            # of several issues, a story or task stays one; a feature's only issue describes the feature
            epic = len(keys) == 1 or (fl.get("issuetype") or {}).get("name") == "Epic"
            found.pop(("jira_issue", key), None)   # an issue read before may have linked to it
            put(category="jira_issue", doc_type="epic" if epic else "story", title=f"{key} {fl.get('summary', '')}",
                ref=urls.get(key) or f.get("url") or key,
                external_id=key, version=fl.get("updated"), verification="verified",
                relation="The feature's Jira issue" if len(keys) == 1 else "Chosen for this feature", mock=r.mock)
            linked += [(key, d) for d in r.data.get("document_links") or []]
            up = fl.get("parent") or {}
            if (((up.get("fields") or {}).get("issuetype") or {}).get("name")) == "Epic":
                # a story or task documented on its own: its documents are usually linked on the Epic
                pr = await tools.call("jira.get_issue", {"key": up["key"]})
                if pr.ok:
                    linked += [(up["key"], d) for d in pr.data.get("document_links") or []]
                    child_files(pr.data)
            for a in fl.get("attachment") or []:
                put(category="attachment", doc_type=doc_type_of(a.get("filename", "")), title=a.get("filename", ""),
                    ref=f"jira-attachment:{a['id']}", external_id=f"jira:{a['id']}", version=a.get("created"),
                    mime=a.get("mimeType"), size=a.get("size"), verification="verified",
                    relation=f"Attached to {key}", mock=r.mock, meta={"jira_attachment_id": a["id"]})
            for link in fl.get("issuelinks") or []:
                other = link.get("outwardIssue") or link.get("inwardIssue")
                if other:
                    rel = (link.get("type") or {}).get("outward" if "outwardIssue" in link else "inward", "linked to")
                    put(category="jira_issue", doc_type="linked",
                        title=f"{other['key']} {(other.get('fields') or {}).get('summary', '')}", ref=other["key"],
                        external_id=other["key"], version=None, verification="verified",
                        relation=f"{key} {rel} {other['key']}", mock=r.mock)
        else:
            notes.append(f"Jira issue {key} could not be read: {r.error}")
        # stories and tasks first: an Epic can have hundreds of defects, which would otherwise crowd them out
        for jql in (f"parent = {key} AND ({c.settings.jira_child_jql}) ORDER BY created ASC",
                    f"parent = {key} ORDER BY created ASC"):
            kids = await tools.call("jira.search", {"jql": jql, "max_results": 100, "documents": True})
            for i in (kids.data or {}).get("issues", []) if kids.ok else []:
                fl = i.get("fields", {})
                put(category="jira_issue", doc_type="story", title=f"{i['key']} {fl.get('summary', '')}", ref=i["key"],
                    external_id=i["key"], version=fl.get("updated"), verification="verified",
                    relation=f"Child of {key}", mock=kids.mock)
                linked += [(i["key"], d) for d in i.get("document_links") or []]
                child_files(i)
        rl = await tools.call("jira.get_remote_links", {"key": key})
        for link in (rl.data or {}).get("links", []) if rl.ok else []:
            o = link.get("object") or {}
            url = o.get("url", "")
            pid = await confluence_page_id(tools, url, site)
            if pid:
                put(category="confluence_page", doc_type=doc_type_of(o.get("title", "")), title=o.get("title", url),
                    ref=url, external_id=pid, version=None, verification="verified",
                    relation=f"Linked from {key}", mock=rl.mock)
            elif "postman" in url:
                notes.append(f"{key} links to a Postman resource: {url}. Add it as a collection if it is relevant.")
            elif re.search(r"swagger|openapi|api-docs", url, re.I):
                notes.append(f"{key} links to a Swagger page: {url}. Add it under Swagger and Postman if it is relevant.")

    for owner, d in linked:
        url, where = d["url"], f"Linked in {d['where']} of {owner}"
        typ = doc_type_of(d["field"]) if d["field"] else "other"
        pid = await confluence_page_id(tools, url, site)
        if pid and "confluence" in on:
            put(category="confluence_page", doc_type=typ if typ != "other" else doc_type_of(d["text"]),
                title=d["text"] or d["field"] or url, ref=url, external_id=pid, version=None, verification="verified",
                relation=where, meta={"field_type": typ})
        elif is_document_host(url) or (d["field"] and typ in REQ_DOC_TYPES):
            put(category="link", doc_type=typ if typ != "other" else doc_type_of(d["text"]),
                title=(d["text"] or d["field"] or url)[:500], ref=url[:1000],
                external_id=hashlib.sha256(url.encode()).hexdigest()[:40], version=None, verification="verified",
                relation=where, status="not_readable")

    if "confluence" in on and name:
        ctx.item(fid, f["label"], "working", "searching Confluence")
        safe = name.replace('"', " ")[:100]
        sr = await tools.call("confluence.search", {"cql": f'type = page AND title ~ "{safe}"', "limit": 25})
        for h in (sr.data or {}).get("results", []) if sr.ok else []:
            ct = h.get("content") or {}
            if not ct.get("id"):
                continue
            put(category="confluence_page", doc_type=doc_type_of(ct.get("title", "")), title=ct.get("title", ""),
                ref=ct.get("_links", {}).get("webui", ""), external_id=ct["id"], version=None,
                verification="suggested", relation="Title matches the feature name; not linked from Jira",
                mock=sr.mock)

        pages = [s for s in found.values() if s["category"] == "confluence_page"]

        async def check_page(s):
            pg = await tools.call("confluence.get_page", {"page_id": s["external_id"]})
            if not pg.ok:
                s["status"] = "access_denied" if any(x in (pg.error or "") for x in ("401", "403")) else "not_found"
                return
            s["version"] = str((pg.data.get("version") or {}).get("number"))
            s["title"] = pg.data.get("title") or s["title"]
            # a title that names the document ("FRS ...") decides; otherwise the Jira field it was linked in does
            by_title, by_field = doc_type_of(s["title"]), (s.get("meta") or {}).get("field_type", "other")
            s["doc_type"] = by_title if by_field == "other" or re.search(
                r"\b(prd|brd|frs|srs)\b", s["title"].lower().replace("_", " ")) else by_field
            at = await tools.call("confluence.list_attachments", {"page_id": s["external_id"]})
            for a in (at.data or {}).get("results", []) if at.ok else []:
                put(category="attachment", doc_type=doc_type_of(a.get("title", "")), title=a.get("title", ""),
                    ref=a.get("downloadLink", ""), external_id=f"conf:{a['id']}",
                    version=str((a.get("version") or {}).get("number")), mime=a.get("mediaType"),
                    size=a.get("fileSize"), verification=s["verification"],
                    relation=f"Attached to the page '{s['title']}'", mock=at.mock,
                    meta={"download_path": a.get("downloadLink")})

        await asyncio.gather(*(check_page(s) for s in pages))

    repo_rows = []
    if "github" in on and repos:
        ctx.item(fid, f["label"], "working", f"choosing branches in {len(repos)} repositories")
        repo_rows = await match_repositories(c, f, repos, cache)
    return {"sources": list(found.values()), "notes": notes, "repos": repo_rows}


def save(ctx: StageContext, fid: str, result: dict) -> dict:
    with ctx.container.session_factory() as db:
        existing = {(s.category, s.external_id): s for s in
                    db.scalars(select(Source).where(Source.feature_id == fid))}
        seen = set()
        for s in result["sources"]:
            k = (s["category"], s["external_id"])
            seen.add(k)
            row = existing.get(k)
            fields = {kk: s.get(kk) for kk in ("doc_type", "title", "ref", "version", "mime", "size", "verification",
                                               "relation", "mock")}
            fields["mock"] = bool(fields["mock"])
            fields["status"] = s.get("status", "available")
            fields["meta"] = s.get("meta") or {}
            if row is None:
                db.add(Source(run_id=ctx.run_id, feature_id=fid, category=s["category"], external_id=s["external_id"],
                              included=fields["status"] == "available", **fields))
            elif row.origin == "discovered":
                if (row.meta or {}).get("typed_by"):   # a person set the type: keep it
                    fields["doc_type"], fields["meta"] = row.doc_type, {**fields["meta"], "typed_by": row.meta["typed_by"]}
                for kk, v in fields.items():
                    setattr(row, kk, v)
                if row.status != "available":
                    row.included = False
        for k, row in existing.items():
            if k not in seen and row.origin == "discovered":
                db.delete(row)
        save_repositories(db, fid, result["repos"])
        db.commit()
        n = db.scalars(select(Source).where(Source.feature_id == fid)).all()
        return {"sources": len(n), "verified": sum(1 for s in n if s.verification == "verified"),
                "suggested": sum(1 for s in n if s.verification == "suggested")}


async def read_swagger(ctx: StageContext) -> list[str]:
    """Reads the Swagger links of the project settings for this run. What cannot be read keeps its earlier copy. Returns the problems."""
    c, run_id = ctx.container, ctx.run_id
    with c.session_factory() as db:
        urls = (db.get(Workspace, ctx.workspace["id"]).settings or {}).get("swagger_urls") or []
        for p in db.scalars(select(PostmanCollection).where(PostmanCollection.run_id == run_id, PostmanCollection.origin == "project")):
            if p.source_url not in urls:
                db.delete(p)
        db.commit()
    problems = []
    for url in urls:
        item = f"swagger:{url}"
        ctx.item(item, "Swagger", "working", f"reading {host_of(url)}")
        try:
            spec, n = swagger.redact(await swagger.read(url, c.settings.swagger_private_hosts))
            meta = swagger.summarize(spec)
        except ValueError as e:
            problems.append(f"Swagger link {url}: {e}")
            ctx.item(item, "Swagger", "failed", str(e))
            continue
        with c.session_factory() as db:
            p = db.scalar(select(PostmanCollection).where(PostmanCollection.run_id == run_id, PostmanCollection.origin == "project",
                                                          PostmanCollection.source_url == url))
            if p is None:
                p = PostmanCollection(run_id=run_id, feature_id=None, origin="project", source_url=url, included=True)
                db.add(p)
            p.name, p.content, p.sha256, p.redactions, p.mock = meta["name"], spec, meta["sha256"], n, False
            p.request_count, p.folders = meta["request_count"], meta["folders"]
            db.commit()
        ctx.item(item, meta["name"], "done", f"{meta['request_count']} operations")
    return problems


async def run(ctx: StageContext) -> StageOutcome:
    c = ctx.container
    with c.session_factory() as db:
        fs = [{"id": f.id, "label": label(f), "jira_key": f.jira_key, "jira_issues": f.jira_issues, "name": f.name, "url": f.url, "files_only": f.files_only}
              for f in in_scope(db, ctx.run_id)]
        no_code = (db.get(PipelineRun, ctx.run_id).kind or "documentation") == "requirements"     # Requirement Intelligence: no repository
        repos = [] if no_code else [{"id": r.id, "full_name": r.full_name, "branch": r.branch} for r in
                                    db.scalars(select(Repository).where(Repository.workspace_id == ctx.workspace["id"]))]
        wanted = {r["full_name"]: {r["branch"]} - {None} for r in repos}
        by_id = {r["id"]: r["full_name"] for r in repos}
        for fr in db.scalars(select(FeatureRepo).where(FeatureRepo.feature_id.in_([f["id"] for f in fs]),
                                                       FeatureRepo.selection_method == "manual")):
            if fr.repo_id in by_id and fr.selected_branch:
                wanted[by_id[fr.repo_id]].add(fr.selected_branch)
    if not fs:
        raise StageFailed("No features are set to Create or Update.")
    ctx.progress(f"Discovering sources for {len(fs)} feature(s) across Jira, Confluence and files (a requirements run reads no code)" if no_code else
                 f"Discovering sources for {len(fs)} feature(s) across Jira, Confluence and {len(repos)} "
                 f"repositor{'ies' if len(repos) != 1 else 'y'}", pct=3)
    if not repos and not no_code:
        ctx.progress("No repositories are registered for this project yet. Add them below, then run discovery "
                     "again.", level="warning")
    for f in fs:
        ctx.item(f["id"], f["label"], "queued")
    problems = [] if no_code else await read_swagger(ctx)
    cache = RepoCache(c.tools, wanted, [t for f in fs for t in feature_terms(f["name"], *jira_keys(f))])
    done = 0

    async def one(f):
        nonlocal done
        res = await discover_feature(ctx, f, repos, cache)
        counts = save(ctx, f["id"], res)
        done += 1
        ctx.item(f["id"], f["label"], "done",
                 f"{counts['sources']} sources ({counts['verified']} verified, {counts['suggested']} suggested)"
                 + (f", {len(res['repos'])} repositories" if res["repos"] else ""), pct=5 + 90 * done / len(fs))
        return {**counts, "notes": res["notes"]}

    results = await c.workers.map_isolated(fs, one)
    failed = [r for r in results if not r.ok]
    for r in failed:
        ctx.item(r.item["id"], r.item["label"], "failed", r.error)
    if len(failed) == len(results):
        raise StageFailed(f"Discovery failed for every feature. First error: {failed[0].error}")
    warnings = problems + [n for r in results if r.ok for n in r.value["notes"]]
    if failed:
        warnings.append(f"Discovery failed for {len(failed)} feature(s). Run discovery again to retry them.")
    if not no_code and "github" in ctx.workspace["enabled_integrations"] and await link_repositories(c, ctx.run_id):   # added while this step was running
        repos = repos or [{}]
    if not repos and not no_code:
        warnings.append("No repositories are registered. Documents that need code (API, HLD, LLD, SDD) need "
                        "at least one.")
    return StageOutcome(output={"features": len(fs), "failed": len(failed),
                                "sources": sum(r.value["sources"] for r in results if r.ok)},
                        warnings=warnings, awaiting=True)
