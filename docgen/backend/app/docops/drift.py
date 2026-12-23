"""Architecture drift: the code at the head of each approved repository's branch compared with the approved architecture.

The approved architecture is what Gate C approved (the step 11 analysis of each feature: endpoints, calls between components,
data models) plus the APIs the approved documents cite. When a branch has moved past the pinned commit, the files that changed
and the files step 11 analysed are read again at the head, and every difference that makes a document out of date is a finding:
new or removed endpoints (API documentation, LLD, HLD), new calls between components or to other systems (context diagrams,
HLD), new or removed data models and stores (LLD, SDD) and new dependencies (HLD, SDD). Rule-based: no model is asked.
"""
from __future__ import annotations

import re

from sqlalchemy import select

from app.docops.core import Facts, FeatureFacts, file_kind
from app.docops.impact import code_at_head, read_head
from app.docops.rules import (api_key, counted, documents_for, finding, findings_table, is_manifest, manifest_deps, report,
                              result, status_of)
from app.domain.baselines import approved

KIND = "drift"
TITLE = "Architecture drift"
TRIGGER = "architecture_drift"
MAX_FILES = 60
_HOST = re.compile(r"['\"`]https?://([A-Za-z0-9.-]+)(?::\d+)?[^'\"`\s]*['\"`]")
IGNORED_HOSTS = ("localhost", "127.0.0.1", "0.0.0.0", "example.com", "example.org", "www.w3.org", "w3.org", "json-schema.org",
                 "schemas.xmlsoap.org", "github.com", "www.npmjs.com", "reactjs.org")


# ------------------------------------------------------------------ the approved architecture (pure)

def approved_model(facts: Facts, snapshot: dict | None = None) -> dict:
    """Endpoints, calls, data models and connections of the approved architecture, by repository."""
    m = {"endpoints": {}, "calls": {}, "models": {}, "documented": set(), "edges": set(), "repos": {}, "sections": {}}
    snap = {f["feature_id"]: f for f in (snapshot or {}).get("features", [])}
    for ff in facts.features:
        a = ff.analysis
        m["repos"][ff.id] = {r["repo"] for r in ff.repositories} | {r["repo"] for r in (a.repos if a else [])}
        m["documented"] |= {_norm_key(k) for k in snap.get(ff.id, {}).get("endpoints", [])}
        m["documented"] |= {_norm_key(c[4:]) for v in ff.documents for c in (v.citations or []) if c.startswith("API:")}
        if not a:
            continue
        for e in a.endpoints:
            m["endpoints"].setdefault(e["repo"], {}).setdefault(api_key(e["method"], e["path"]), e)
        for c in a.client_calls:
            m["calls"].setdefault(c["repo"], {}).setdefault(api_key(c["method"], c["path"]), c)
        for d in a.data_models:
            m["models"].setdefault(d["repo"], {}).setdefault(d["name"], d)
        for f in a.files:
            m["sections"].setdefault((f["repo"], f["path"]), set()).update(s["id"] for s in f.get("sections", []))
    for repo, calls in m["calls"].items():
        for k in calls:
            impl = implementer(m, {}, k, repo)
            if impl:
                m["edges"].add((repo, impl[0]))
    return m


def _norm_key(k: str) -> str:
    method, _, path = k.strip().partition(" ")
    return api_key(method, path) if path else k


def implementer(model: dict, heads: dict[str, dict], key: str, caller: str) -> tuple[str, dict] | None:
    """The repository (and endpoint) that implements an operation, approved or at the head; never the caller itself."""
    for repo, eps in model["endpoints"].items():
        if repo != caller and key in eps:
            return repo, eps[key]
    for repo, files in heads.items():
        for path, code in files.items():
            for e in code.get("endpoints", []):
                if repo != caller and api_key(e["method"], e["path"]) == key:
                    return repo, {**e, "repo": repo, "file": path}
    return None


def owners(facts: Facts, repo: str, path: str | None = None, key: str | None = None) -> list[FeatureFacts]:
    """The features a change belongs to: those that analysed the file, else those whose APIs share the path prefix, else
    (for repository-wide changes such as manifests) those that use the repository."""
    if path:
        hit = [ff for ff in facts.features if ff.analysis and any(f["repo"] == repo and f["path"] == path for f in ff.analysis.files)]
        if hit:
            return hit
    if key:
        pre = _prefix(key)
        hit = [ff for ff in facts.features if ff.analysis and pre in
               {_prefix(api_key(x["method"], x["path"])) for x in [*ff.analysis.endpoints, *ff.analysis.client_calls]}]
        if hit:
            return hit
        return []
    return [ff for ff in facts.features if repo in {r["repo"] for r in ff.repositories}
            or repo in {r["repo"] for r in (ff.analysis.repos if ff.analysis else [])}]


def _prefix(key: str) -> str:
    return "/".join(key.split(" ", 1)[-1].split("/")[:3])


# ------------------------------------------------------------------ comparison (pure)

def drift_findings(facts: Facts, model: dict, repo: str, state: dict, heads: dict[str, dict], known_repos: list[str]) -> list[dict]:
    """Findings for one repository. state: {pinned, head, branch, changed: [{path, status}] | None, head_texts, pin_texts}."""
    head = heads.get(repo, {})
    changed = state.get("changed")
    paths = set(head) if changed is None else {f["path"] for f in changed}
    out = []
    out += endpoint_findings(facts, model, repo, state, head, paths)
    out += call_findings(facts, model, repo, state, heads, paths)
    out += model_findings(facts, model, repo, state, head, paths)
    out += host_findings(facts, model, repo, state, known_repos)
    out += dependency_findings(facts, repo, state)
    return out


def endpoint_findings(facts: Facts, model: dict, repo: str, state: dict, head: dict, paths: set[str]) -> list[dict]:
    out = []
    approved_eps = model["endpoints"].get(repo, {})
    known = set(approved_eps) | model["documented"]
    for path in sorted(paths & set(head)):
        for e in head[path]["endpoints"]:
            k = api_key(e["method"], e["path"])
            if k in known:
                continue
            shown = f"{e['method'].upper()} {e['path']}"
            feats = owners(facts, repo, path, k)
            ids = {f"API:{shown}"} | model["sections"].get((repo, path), set())
            out.append(finding(
                f"drift:new-endpoint:{shown}", "new_endpoint", "high", f"New endpoint {shown}",
                f"{repo} {path}:{e['line']} `{e.get('handler', '')}` implements {shown} at {_at(state)}; the approved architecture "
                "and the LLD do not have it.", feats,
                {"repo": repo, "file": path, "line": e["line"], "api": shown, "head": state.get("head")},
                documents_for(feats, ("D", "G"), f"{shown} is new in the code and not documented", ids)))
            known.add(k)
    for k, e in sorted(approved_eps.items()):
        now = head.get(e["file"])
        if e["file"] not in paths or now is None:
            continue
        if any(api_key(x["method"], x["path"]) == k for x in now["endpoints"]):
            continue
        shown = f"{e['method'].upper()} {e['path']}"
        feats = owners(facts, repo, e["file"], k)
        ids = {f"API:{shown}"} | model["sections"].get((repo, e["file"]), set())
        where = "the file was removed" if now.get("gone") else f"{e['file']} no longer implements it"
        out.append(finding(
            f"drift:removed-endpoint:{shown}", "removed_endpoint", "high", f"Approved endpoint {shown} removed",
            f"{shown} was implemented at {repo} {e['file']}:{e['line']} in the approved commit {_short(state.get('pinned'))}; "
            f"at {_at(state)} {where}.", feats,
            {"repo": repo, "file": e["file"], "line": e["line"], "api": shown, "head": state.get("head")},
            documents_for(feats, ("D", "G", "F"), f"{shown} is documented but no longer in the code", ids)))
    return out


def call_findings(facts: Facts, model: dict, repo: str, state: dict, heads: dict[str, dict], paths: set[str]) -> list[dict]:
    out = []
    head = heads.get(repo, {})
    approved_calls = model["calls"].get(repo, {})
    seen = set()
    for path in sorted(paths & set(head)):
        for c in head[path]["calls"]:
            k = api_key(c["method"], c["path"])
            if k in approved_calls or k in seen:
                continue
            seen.add(k)
            shown = f"{c['method'].upper()} {c['path']}"
            feats = owners(facts, repo, path, k)
            ids = {f"API:{shown}"} | model["sections"].get((repo, path), set())
            where = f"{repo} {path}:{c['line']} `{c.get('code', '')}`"
            impl = implementer(model, heads, k, repo)
            ev = {"repo": repo, "file": path, "line": c["line"], "call": shown, "head": state.get("head")}
            if impl is None:
                out.append(finding(
                    f"drift:new-call:{repo}:{shown}", "new_call", "medium", f"New call {shown} from {_name(repo)}",
                    f"{where} calls {shown}, which no repository of the approved architecture implements.", feats, ev,
                    documents_for(feats, ("E", "F"), "a call between components that the component diagram does not show", ids)))
                continue
            target, ep = impl
            ev |= {"implemented_in": target, "implemented_at": f"{ep['file']}:{ep['line']}"}
            arch = set().union(*(model["repos"].get(ff.id, set()) for ff in feats)) if feats else set(facts.repos)
            if target not in arch:
                out.append(finding(
                    f"drift:new-repository:{target}", "new_repository", "high", f"Calls {_name(target)}, outside the architecture",
                    f"{where} calls {shown}, implemented in {target} {ep['file']}:{ep['line']}; {target} is not part of the "
                    "approved architecture.", feats, ev,
                    documents_for(feats, ("E", "F"), f"the code now depends on {target}", ids)))
            elif (repo, target) not in model["edges"]:
                out.append(finding(
                    f"drift:new-call:{repo}:{shown}", "new_call", "medium", f"New connection {_name(repo)} to {_name(target)}",
                    f"{where} calls {shown} in {target} {ep['file']}:{ep['line']}; the approved component diagram has no "
                    f"connection from {_name(repo)} to {_name(target)}.", feats, ev,
                    documents_for(feats, ("E", "F"), "a call between components that the component diagram does not show", ids)))
            else:
                out.append(finding(
                    f"drift:new-call:{repo}:{shown}", "new_call", "low", f"New call {shown} from {_name(repo)}",
                    f"{where} calls {shown} in {target} {ep['file']}:{ep['line']}, over a connection the architecture already has.",
                    feats, ev, documents_for(feats, ("E",), "the sequence diagrams do not show this call", ids)))
    return out


def model_findings(facts: Facts, model: dict, repo: str, state: dict, head: dict, paths: set[str]) -> list[dict]:
    out = []
    before = model["models"].get(repo, {})
    stores_before = {m.get("store") for m in before.values() if m.get("store")}
    stores_after = set(stores_before)
    for path in sorted(paths & set(head)):
        for m in head[path]["models"]:
            if m["name"] in before:
                continue
            feats = owners(facts, repo, path) or owners(facts, repo)
            ids = {f"MODEL:{m['name']}"} | model["sections"].get((repo, path), set())
            out.append(finding(
                f"drift:new-model:{repo}:{m['name']}", "new_model", "medium", f"New data model {m['name']}",
                f"{repo} {path}:{m['line']} defines {m['name']} ({m.get('framework')}, {m.get('store') or 'no store'}); the approved "
                "design does not have it.", feats, {"repo": repo, "file": path, "line": m["line"], "model": m["name"],
                                                    "store": m.get("store")},
                documents_for(feats, ("G", "H"), f"the data model {m['name']} is new", ids)))
            if m.get("store") and m["store"] not in stores_after:
                stores_after.add(m["store"])
                out.append(finding(
                    f"drift:new-store:{repo}:{m['store']}", "new_store", "medium", f"New data store {m['store']}",
                    f"{repo} {path}:{m['line']} stores {m['name']} in {m['store']}, which {_name(repo)} did not use at the "
                    "approved commit.", feats, {"repo": repo, "file": path, "line": m["line"], "store": m["store"]},
                    documents_for(feats, ("G", "H"), f"{_name(repo)} now uses {m['store']}", ids)))
    for name, m in sorted(before.items()):
        now = head.get(m["file"])
        if m["file"] not in paths or now is None or any(x["name"] == name for x in now["models"]):
            continue
        feats = owners(facts, repo, m["file"]) or owners(facts, repo)
        ids = {f"MODEL:{name}"} | model["sections"].get((repo, m["file"]), set())
        out.append(finding(
            f"drift:removed-model:{repo}:{name}", "removed_model", "medium", f"Data model {name} removed",
            f"{name} was defined at {repo} {m['file']}:{m['line']} in the approved commit; at {_at(state)} it is gone.", feats,
            {"repo": repo, "file": m["file"], "line": m["line"], "model": name},
            documents_for(feats, ("G", "H"), f"the data model {name} is documented but removed", ids)))
    return out


def hosts_in(text: str | None) -> set[str]:
    return {h.lower() for h in _HOST.findall(text or "")} - set(IGNORED_HOSTS)


def host_findings(facts: Facts, model: dict, repo: str, state: dict, known_repos: list[str]) -> list[dict]:
    """Addresses written in the changed code that the approved commit did not call."""
    head_texts, pin_texts = state.get("head_texts") or {}, state.get("pin_texts") or {}
    changed = {f["path"] for f in state.get("changed") or []}
    before = set().union(set(), *(hosts_in(t) for t in pin_texts.values()),
                         *(hosts_in(t) for p, t in head_texts.items() if p not in changed))
    out = []
    for path in sorted(changed & set(head_texts)):
        if file_kind(path) != "code":
            continue
        for host in sorted(hosts_in(head_texts[path]) - before):
            before.add(host)
            line = _line_with(head_texts[path], host)
            feats = owners(facts, repo, path) or owners(facts, repo)
            target = next((r for r in known_repos if r != repo and _name(r).lower() in host), None)
            arch = set().union(*(model["repos"].get(ff.id, set()) for ff in feats)) if feats else set(facts.repos)
            ev = {"repo": repo, "file": path, "line": line, "host": host, "head": state.get("head")}
            ids = model["sections"].get((repo, path), set())
            if target and target not in arch:
                out.append(finding(
                    f"drift:new-repository:{target}", "new_repository", "high", f"Calls {_name(target)}, outside the architecture",
                    f"{repo} {path}:{line} calls {host}, which is {target}; {target} is not part of the approved architecture.",
                    feats, {**ev, "implemented_in": target},
                    documents_for(feats, ("E", "F"), f"the code now depends on {target}", ids)))
            elif target and (repo, target) in model["edges"]:
                continue
            else:
                what = f"{target}, a component without an approved connection from {_name(repo)}" if target else "a system outside the architecture"
                out.append(finding(
                    f"drift:new-call:{repo}:{host}", "new_call", "medium", f"New call from {_name(repo)} to {host}",
                    f"{repo} {path}:{line} calls {host}, {what}.", feats, ev,
                    documents_for(feats, ("E", "F"), "a call to another system that the context diagram does not show", ids)))
    return out


def dependency_findings(facts: Facts, repo: str, state: dict) -> list[dict]:
    """Dependencies a changed manifest declares at the head that it did not declare at the pinned commit."""
    out = []
    head_texts, pin_texts = state.get("head_texts") or {}, state.get("pin_texts") or {}
    for path in sorted(p for p in head_texts if is_manifest(p) and head_texts[p] is not None):
        new = manifest_deps(path, head_texts[path])
        old = manifest_deps(path, pin_texts.get(path) or "")
        feats = owners(facts, repo)
        for name in sorted(set(new) - set(old)):
            d = new[name]
            out.append(finding(
                f"drift:new-dependency:{repo}:{name}", "new_dependency", "low", f"New dependency {name} in {_name(repo)}",
                f"{repo} {path}:{d['line']} adds {name} {d['version']}".rstrip() + f", not declared at the approved commit "
                f"{_short(state.get('pinned'))}.", feats,
                {"repo": repo, "file": path, "line": d["line"], "package": name, "version": d["version"]},
                documents_for(feats, ("F", "H"), "the technology stack and dependencies changed", words=("technolog", "depend"))))
    return out


def _line_with(text: str, needle: str) -> int:
    pos = text.find(needle)
    return text.count("\n", 0, pos) + 1 if pos >= 0 else 1


def _name(repo: str) -> str:
    return repo.rsplit("/", 1)[-1]


def _short(sha: str | None) -> str:
    return (sha or "")[:7] or "unknown"


def _at(state: dict) -> str:
    return f"{state.get('branch') or 'the branch'} head {_short(state.get('head'))}"


# ------------------------------------------------------------------ reading the code

def pinned_repos(facts: Facts) -> list[dict]:
    """Each approved repository once: [{repo, branch, sha}]."""
    out: dict[str, dict] = {}
    for ff in facts.features:
        for r in ff.repositories:
            if r.get("sha") and r["repo"] not in out:
                out[r["repo"]] = {"repo": r["repo"], "branch": r.get("branch"), "sha": r["sha"]}
        for r in (ff.analysis.repos if ff.analysis else []):
            cur = out.setdefault(r["repo"], {"repo": r["repo"], "branch": r.get("branch"), "sha": r.get("sha")})
            cur["branch"] = cur["branch"] or r.get("branch")
    return [r for r in out.values() if r["sha"]]


async def read_repo(tools, facts: Facts, r: dict) -> dict:
    """Head commit, changed files and the texts needed to compare one repository. {"error": ...} when it cannot be read."""
    state = {"repo": r["repo"], "branch": r["branch"], "pinned": r["sha"], "head": None, "changed": [], "head_texts": {},
             "pin_texts": {}}
    if not r["branch"]:
        return {**state, "error": "no branch was chosen for it"}
    c = await tools.call("git.get_commit", {"repo": r["repo"], "ref": r["branch"]})
    if not c.ok or not (c.data or {}).get("sha"):
        return {**state, "error": c.error or f"branch {r['branch']} was not found"}
    state["head"] = c.data["sha"]
    if state["head"] == r["sha"]:
        return state
    cmp = await tools.call("git.compare", {"repo": r["repo"], "base": r["sha"], "head": state["head"]})
    state["changed"] = [{"path": f["path"], "status": f.get("status") or "modified"} for f in (cmp.data or {}).get("files", [])] \
        if cmp.ok else None
    analysed = sorted({f["path"] for ff in facts.features for f in (ff.analysis.files if ff.analysis else []) if f["repo"] == r["repo"]})
    if state["changed"] is None:
        wanted, before = analysed, []
    else:
        relevant = [f for f in state["changed"] if file_kind(f["path"]) == "code" or is_manifest(f["path"]) or f["path"] in analysed]
        if not relevant:
            return state
        wanted = [f["path"] for f in relevant if f["status"] != "removed"] + analysed
        before = [f["path"] for f in relevant if f["status"] != "added" and (file_kind(f["path"]) == "code" or is_manifest(f["path"]))]
    wanted = list(dict.fromkeys(wanted))[:MAX_FILES]
    state["head_texts"] = await read_head(tools, r["repo"], [state["head"]], wanted)
    state["pin_texts"] = await read_head(tools, r["repo"], [r["sha"]], before[:MAX_FILES])
    for f in state["changed"] or []:
        if f["status"] == "removed":
            state["head_texts"][f["path"]] = None
    return state


def head_code(state: dict) -> dict[str, dict]:
    """code_at_head of the files that were read; a file that could not be read is left out unless it was removed."""
    removed = {f["path"] for f in state.get("changed") or [] if f["status"] == "removed"}
    return code_at_head({p: t for p, t in state["head_texts"].items() if not is_manifest(p)}, removed)


def _known_repos(db, facts: Facts) -> list[str]:
    from app.models import Repository
    names = list(db.scalars(select(Repository.full_name).where(Repository.workspace_id == facts.run.workspace_id)))
    return list(dict.fromkeys([*names, *facts.repos]))


async def check(container, db, facts: Facts, **params) -> dict:
    """Compares the head of every approved repository's branch with the approved architecture."""
    repos = pinned_repos(facts)
    target = ", ".join(f"{r['repo']}@{r['branch'] or '?'}" for r in repos) or "no repositories"
    if not repos:
        return result("ok", target, "The approved run has no repositories with a pinned commit, so there is no code to compare.", [],
                      repositories=0)
    arch = approved(db, facts.run.id, "architecture")
    model = approved_model(facts, arch.snapshot if arch else None)
    states = [await read_repo(container.tools, facts, r) for r in repos]
    failed = [s for s in states if s.get("error")]
    if len(failed) == len(states):
        return result("failed", target, "No repository could be read: " + "; ".join(f"{s['repo']}: {s['error']}" for s in failed) + ".",
                      [], repositories=len(repos))
    heads = {s["repo"]: head_code(s) for s in states if not s.get("error") and s["head_texts"]}
    known = _known_repos(db, facts)
    findings: list[dict] = []
    for s in states:
        if not s.get("error") and s["head"] != s["pinned"]:
            findings += drift_findings(facts, model, s["repo"], s, heads, known)
    findings = list({f["id"]: f for f in findings}.values())
    moved = [s for s in states if not s.get("error") and s["head"] != s["pinned"]]
    return result(status_of(findings), target, _summary(states, moved, failed, findings), findings,
                  repositories=len(repos), moved=len(moved), unreadable=len(failed),
                  files_read=sum(len(s["head_texts"]) for s in states), approved_endpoints=sum(len(v) for v in model["endpoints"].values()))


def _summary(states: list[dict], moved: list[dict], failed: list[dict], findings: list[dict]) -> str:
    unread = "; ".join(f"{s['repo']}: {s['error']}" for s in failed)
    gone = f" {len(failed)} could not be read ({unread})." if failed else ""
    if not moved:
        return (f"The code at the head of {len(states) - len(failed)} repositor{'y' if len(states) - len(failed) == 1 else 'ies'} "
                f"is still the approved commit, so the architecture has not drifted.{gone}")
    names = ", ".join(f"{s['repo']} ({s['branch']} {_short(s['head'])})" for s in moved)
    if not findings:
        return f"{names} moved past the approved commit, but the changes do not alter the approved architecture.{gone}"
    return f"{names} moved past the approved commit: {counted(findings)} against the approved architecture.{gone}"


def markdown(res: dict) -> str:
    groups = [("Endpoints", ("new_endpoint", "removed_endpoint")), ("Calls between components", ("new_call", "new_repository")),
              ("Data models and stores", ("new_model", "removed_model", "new_store")), ("Dependencies", ("new_dependency",))]
    body: list[str] = []
    for title, kinds in groups:
        rows = [f for f in res.get("findings", []) if f["kind"] in kinds]
        if rows:
            body += [f"## {title}", "", *findings_table(rows), ""]
    if not res.get("findings"):
        body = ["No drift was found."]
    return report("Architecture drift report", res, body)
