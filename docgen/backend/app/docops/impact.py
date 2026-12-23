"""Code change impact analysis: which requirements, APIs, data models, diagrams, tests and documents a change touches.

Input: a repository and the files a pull request (or a comparison of two commits) changed. The changed files are matched with
the files step 11 analysed for each feature; the code at the new commit is read again so that endpoints, outgoing calls and data
models that were added, removed or changed are found. Documents are affected when they cite evidence from a changed file (the same
rule as step 19), or when the kind of change concerns them: API changes the API documentation and the LLD, calls between services
the context diagrams and the HLD, data models the LLD and the SDD. Rule-based throughout: no model is asked.
"""
from __future__ import annotations

import re

from sqlalchemy import select

from app.docops.core import Facts, FeatureFacts, file_kind, sections_citing
from app.domain.code import client_calls_in, endpoints_in, models_in, mounts

# Which documents a kind of change concerns, besides the ones that cite the changed evidence.
CONCERNS = {"api": ("D", "G"), "calls": ("E", "F"), "models": ("G", "H"), "tests": (), "dependency": ("F", "H")}
WHY = {"D": "the API documentation describes the endpoints", "G": "the LLD describes endpoints and data models",
       "E": "the context diagrams show the calls between components", "F": "the HLD describes the components and how they connect",
       "H": "the SDD describes the design and the data"}


def _key(e: dict) -> str:
    return f"{e['method'].upper()} {e['path']}"


async def read_head(tools, repo: str, refs: list[str | None], paths: list[str]) -> dict[str, str | None]:
    """The text of these files at the new commit (the first of `refs` that can be read, e.g. the merge commit, then the target
    branch); None when a file cannot be read there."""
    out: dict[str, str | None] = {}
    for p in paths:
        out[p] = None
        for ref in refs or [None]:
            r = await tools.call("git.get_file", {"repo": repo, "path": p, **({"ref": ref} if ref else {})})
            if r.ok and (r.data or {}).get("text") is not None:
                out[p] = r.data["text"]
                break
    return out


def code_at_head(texts: dict[str, str | None], removed: set[str] = frozenset()) -> dict[str, dict]:
    """Per file: endpoints, outgoing calls and data models found in its new text. A removed file has none; a file that could not
    be read is left out (unknown, not removed)."""
    mount: dict[str, str] = {}
    for p, t in texts.items():
        if t:
            mount.update(mounts(p, t))
    out = {p: {"gone": True, "endpoints": [], "calls": [], "models": []} for p in removed}
    for p, t in texts.items():
        if t is None or p in removed:
            continue
        stem = re.sub(r"\.(js|ts|mjs)$", "", p)
        out[p] = {"gone": False, "endpoints": endpoints_in(p, t, mount.get(stem, "")), "calls": client_calls_in(p, t),
                  "models": models_in(p, t)}
    return out


def _diff(old: list[dict], new: list[dict], key) -> tuple[list[str], list[str]]:
    a, b = {key(x) for x in old}, {key(x) for x in new}
    return sorted(b - a), sorted(a - b)


def analyse(facts: Facts, repo: str, files: list[dict], head: dict[str, dict] | None = None, tests: list[dict] | None = None,
            item_keys: list[str] | None = None) -> dict:
    """files: [{path, status}] changed in `repo`; head: code_at_head() of those files (and of the analysed files of the repo).
    tests: test cases from Delivery Intelligence [{key, title, item_key, automation_ref}]. Returns the impact."""
    head = head or {}
    changed = {f["path"]: f for f in files}
    out = {"repo": repo, "files": [], "features": [], "components": [], "apis": [], "data_models": [], "calls": [],
           "requirements": [], "untraced": [], "diagrams": [], "tests": [], "documents": [], "untouched": []}
    used_any: set[str] = set()
    for ff in facts.features:
        a = ff.analysis
        analysed = {x["path"]: x for x in (a.files if a else []) if x["repo"] == repo}
        uses_repo = repo in {r["repo"] for r in ff.repositories} or repo in {r["repo"] for r in (a.repos if a else [])}
        hit = [p for p in changed if p in analysed]
        kinds: set[str] = set()
        ids: set[str] = {sec["id"] for p in hit for sec in analysed[p].get("sections", [])}
        apis, models, calls = [], [], []
        old_eps = [e for e in (a.endpoints if a else []) if e["repo"] == repo]
        old_models = [m for m in (a.data_models if a else []) if m["repo"] == repo]
        old_calls = [c for c in (a.client_calls if a else []) if c["repo"] == repo]
        for p in changed:
            now = head.get(p)
            before_eps = [e for e in old_eps if e["file"] == p]
            # a file that was not analysed counts only when the new code in it concerns what the feature already has
            if p not in analysed and not (now and _relevant_new(now, ff, old_eps, old_calls)):
                continue
            if p not in hit:
                hit.append(p)
            if now is None:
                apis += [{"api": _key(e), "change": "changed", "file": p} for e in before_eps]
                continue
            added, removed = _diff(before_eps, now["endpoints"], _key)
            if now.get("gone"):
                removed = sorted({_key(e) for e in before_eps})
            apis += [{"api": k, "change": "added", "file": p} for k in added]
            apis += [{"api": k, "change": "removed", "file": p} for k in removed]
            if not (added or removed):
                apis += [{"api": _key(e), "change": "changed", "file": p} for e in before_eps]
            m_add, m_rem = _diff([m for m in old_models if m["file"] == p], now["models"], lambda m: m["name"])
            models += [{"name": n, "change": "added", "file": p} for n in m_add] + [{"name": n, "change": "removed", "file": p} for n in m_rem]
            if not (m_add or m_rem):
                models += [{"name": m["name"], "change": "changed", "file": p} for m in old_models if m["file"] == p]
            c_add, c_rem = _diff([c for c in old_calls if c["file"] == p], now["calls"], _key)
            calls += [{"call": k, "change": "added", "file": p} for k in c_add] + [{"call": k, "change": "removed", "file": p} for k in c_rem]
        if not hit:
            continue
        used_any |= set(hit)
        ids |= {f"API:{x['api']}" for x in apis} | {f"MODEL:{m['name']}" for m in models}
        if apis:
            kinds.add("api")
        if [c for c in calls] or any(x["change"] != "changed" for x in apis):
            kinds.add("calls")
        if models:
            kinds.add("models")
        if any(file_kind(p) == "dependency" for p in hit):
            kinds.add("dependency")
        reqs = [r for r in ff.requirements if set(r.get("citations", [])) & ids]
        req_ids = {f"REQ:{r['req_id']}" for r in reqs}
        # requirements realised by the changed code: a section of a document cites both
        for v in ff.documents:
            for sec in (v.content or {}).get("sections", []):
                cited = {c for b in sec.get("blocks", []) for c in b.get("citations", [])}
                if cited & ids:
                    req_ids |= {c for c in cited if c.startswith("REQ:")}
        reqs = [{**r, "why": "cited with the changed code"} for r in ff.requirements if f"REQ:{r['req_id']}" in req_ids]
        untraced = []
        for x in apis:
            if x["change"] == "changed":
                continue
            term = _term(x["api"], old_eps)
            hits = [r for r in ff.requirements if term and re.search(rf"\b{re.escape(term)}", r.get("statement", "").lower())]
            for r in hits:
                if all(r["req_id"] != q["req_id"] for q in reqs):
                    reqs.append({**r, "why": f"mentions {term}"})
            if not hits and x["change"] == "added":
                untraced.append(x["api"])
        if untraced:
            kinds.add("untraced")
        docs = []
        for v in ff.documents:
            secs = sections_citing(v, ids | req_ids)
            direct = set(v.citations or []) & ids
            concern = [k for k in kinds if v.code in CONCERNS.get(k, ())]
            if v.code == "C" and untraced:
                concern.append("untraced")
            if not (direct or concern):
                continue
            why = []
            if direct:
                why.append(f"cites {', '.join(sorted(direct)[:4])}{'…' if len(direct) > 4 else ''}")
            if concern:
                why.append(f"no requirement covers {', '.join(untraced)}" if concern == ["untraced"] else WHY.get(v.code, f"concerns {', '.join(concern)}"))
            docs.append({"feature_id": ff.id, "feature": ff.label, "code": v.code, "title": v.title, "version_id": v.id,
                         "status": v.status, "reason": "; ".join(why), "sections": secs[:8]})
        diagrams = []
        for d in (a.diagrams if a else []):
            basis = " ".join(d.get("basis", []))
            if any(p in basis for p in hit) or (d["key"] == "components" and ("calls" in kinds or "models" in kinds)):
                diagrams.append({"feature": ff.label, "key": d["key"], "title": d["title"],
                                 "why": "drawn from a changed file" if any(p in basis for p in hit) else "the components or their calls changed"})
        for v in ff.documents:
            if v.code == "E" and "calls" in kinds:
                diagrams.append({"feature": ff.label, "key": f"doc-{v.code}", "title": v.title, "why": "context diagrams of the feature"})
        story_keys = {s["key"] for s in ff.stories} | ({ff.jira_key} if ff.jira_key else set()) | set(item_keys or [])
        tcs = []
        for t in tests or []:
            ref = (t.get("automation_ref") or "").split(">")[0].strip()
            if t.get("item_key") in story_keys:
                tcs.append({**t, "why": f"tests {t['item_key']}"})
            elif ref and any(ref in p or p in ref for p in changed):
                tcs.append({**t, "why": f"its automation {ref} changed"})
        for p in changed:
            if file_kind(p) == "test" and uses_repo:
                tcs.append({"key": p, "title": p.rsplit("/", 1)[-1], "why": "a test file in the change", "source": "repository"})
        out["features"].append({"feature_id": ff.id, "label": ff.label, "jira_key": ff.jira_key, "files": hit,
                                "kinds": sorted(kinds)})
        out["apis"] += [{**x, "feature": ff.label} for x in apis]
        out["data_models"] += [{**x, "feature": ff.label} for x in models]
        out["calls"] += [{**x, "feature": ff.label} for x in calls]
        out["requirements"] += [{"req_id": r["req_id"], "statement": r.get("statement", ""), "feature": ff.label, "why": r["why"]} for r in reqs]
        out["untraced"] += [{"api": a, "feature": ff.label} for a in untraced]
        out["diagrams"] += diagrams
        out["tests"] += [{**t, "feature": ff.label} for t in tcs]
        out["documents"] += docs
    for p, f in changed.items():
        out["files"].append({"path": p, "status": f.get("status") or "modified", "kind": file_kind(p), "used": p in used_any,
                             "features": [x["label"] for x in out["features"] if p in x["files"]]})
    out["untouched"] = [p for p in changed if p not in used_any]
    out["components"] = _components(facts, repo, out)
    out["severity"] = severity(out)
    out["summary"] = summary(out)
    return out


VERBS = {"GET": "see", "POST": "creat", "PUT": "edit", "PATCH": "edit", "DELETE": "delet"}


def _term(api: str, endpoints: list[dict]) -> str | None:
    """The word a requirement would use for what an endpoint does: its last path segment (publish, archive), or for a bare
    resource the verb of its method (see, create, edit, delete)."""
    method, path = api.split(" ", 1)
    segs = [x for x in path.strip("/").split("/") if x and not x.startswith(("{", ":")) and x.lower() not in ("api", "v1", "v2", "v3")]
    if not segs:
        return None
    last = segs[-1].lower()
    common = {(e["path"].strip("/").split("/") + [""])[1].lower() for e in endpoints}
    return VERBS.get(method.upper()) if last in common or len(segs) == 1 else last.rstrip("s") if len(last) > 4 else last


def _relevant_new(now: dict, ff: FeatureFacts, old_eps: list[dict], old_calls: list[dict]) -> bool:
    """A new or unanalysed file matters for a feature when its endpoints share a path prefix with the feature's endpoints or are
    called by it."""
    prefixes = {"/".join(e["path"].split("/")[:3]) for e in old_eps} | {"/".join(c["path"].split("/")[:3]) for c in old_calls}
    prefixes.discard("")
    return any("/".join(e["path"].split("/")[:3]) in prefixes for e in now.get("endpoints", []))


def _components(facts: Facts, repo: str, out: dict) -> list[dict]:
    comps = []
    for ff in facts.features:
        a = ff.analysis
        if not a or ff.label not in {x["label"] for x in out["features"]}:
            continue
        for r in a.repos:
            if r["repo"] == repo and not any(c["name"] == repo for c in comps):
                comps.append({"name": repo, "kind": r.get("kind") or "service", "why": "the changed repository"})
        if any(x["change"] != "changed" for x in out["calls"]) or out["apis"]:
            for c in a.client_calls:
                if c["repo"] != repo and any(c["path"] == x["api"].split(" ", 1)[-1] for x in out["apis"]) \
                        and not any(k["name"] == c["repo"] for k in comps):
                    comps.append({"name": c["repo"], "kind": "consumer", "why": f"calls {c['method']} {c['path']}"})
        for m in a.data_models:
            if m["repo"] == repo and any(x["name"] == m["name"] for x in out["data_models"]) and m.get("store") \
                    and not any(k["name"] == m["store"] for k in comps):
                comps.append({"name": m["store"], "kind": "datastore", "why": f"stores {m['name']}"})
    return comps


def severity(out: dict) -> str:
    if any(x["change"] == "removed" for x in out["apis"]) or any(x["change"] == "removed" for x in out["data_models"]):
        return "high"
    if any(x["change"] == "added" for x in out["apis"]) or out["requirements"] or len(out["documents"]) >= 3:
        return "high" if any(x["change"] == "added" for x in out["apis"]) else "medium"
    return "medium" if out["documents"] else "low"


def summary(out: dict) -> str:
    if not out["features"]:
        return (f"{len(out['files'])} file(s) changed in {out['repo']}; none of them is used by an approved document, "
                "so no documentation update is needed.")
    added = [x["api"] for x in out["apis"] if x["change"] == "added"]
    removed = [x["api"] for x in out["apis"] if x["change"] == "removed"]
    parts = [f"{len(out['files'])} file(s) changed in {out['repo']}; {len(out['files']) - len(out['untouched'])} used by "
             f"{', '.join(x['label'] for x in out['features'])}."]
    if added:
        parts.append(f"New endpoint(s): {', '.join(sorted(set(added)))}.")
    if removed:
        parts.append(f"Removed endpoint(s): {', '.join(sorted(set(removed)))}.")
    parts.append(f"{len(out['documents'])} document(s), {len(out['requirements'])} requirement(s), {len(out['diagrams'])} diagram(s) "
                 f"and {len(out['tests'])} test(s) are affected.")
    return " ".join(parts)


def delivery_tests(db, workspace_id: str) -> list[dict]:
    """Test cases of Delivery Intelligence, with the key of the work item each tests. Empty when Delivery is not used."""
    try:
        from app.delivery.models import DiTestCase, DiWorkItem
    except ImportError:   # pragma: no cover
        return []
    rows = db.execute(select(DiTestCase, DiWorkItem.key).outerjoin(DiWorkItem, DiWorkItem.id == DiTestCase.item_id)
                      .where(DiTestCase.project_id == workspace_id, DiTestCase.archived.is_(False))).all()
    return [{"key": t.key, "title": t.title, "item_key": k, "automation_ref": t.automation_ref, "kind": t.kind,
             "source": "delivery"} for t, k in rows]


async def for_change(container, db, facts: Facts, repo: str, files: list[dict], ref: str | None,
                     item_keys: list[str] | None = None, fallback: str | None = None) -> dict:
    """Reads the changed and the analysed files of the repository at `ref` (or `fallback`, or the branch the documents use), then
    analyses the impact."""
    analysed = {x["path"] for ff in facts.features for x in (ff.analysis.files if ff.analysis else []) if x["repo"] == repo}
    removed = {f["path"] for f in files if f.get("status") == "removed"}
    paths = list(dict.fromkeys([f["path"] for f in files if file_kind(f["path"]) in ("code", "test") and f["path"] not in removed]
                               + sorted(analysed - removed)))
    branch = next((r.get("branch") for ff in facts.features for r in ff.repositories if r["repo"] == repo and r.get("branch")), None)
    refs = list(dict.fromkeys(x for x in (ref, fallback, branch) if x)) or [None]
    texts = await read_head(container.tools, repo, refs, paths[:60])
    return analyse(facts, repo, files, code_at_head(texts, removed), delivery_tests(db, facts.run.workspace_id), item_keys)
