"""Technical debt documentation: deprecated APIs, outdated libraries and architectural weaknesses of the approved code.

Everything is read at the pinned commits the documents were written from: the approved OpenAPI (and any uploaded Swagger file)
for operations marked deprecated, the analysed files for deprecation notes next to routes, oversized files and TODO markers, the
dependency manifests for packages known to be deprecated or unmaintained and for versions that are not pinned, and open
dependency findings of Delivery Intelligence. The step 11 analysis shows calls nothing implements, endpoints nothing cites and
data shared by several services. Each finding proposes the known limitations / technical debt section of the HLD and the SDD.
Rule-based: no model is asked.
"""
from __future__ import annotations

import re

from sqlalchemy import select

from app.docops import contract
from app.docops.core import Facts
from app.docops.drift import owners, pinned_repos
from app.docops.impact import read_head
from app.docops.rules import (api_key, counted, documents_for, finding, is_manifest, manifest_deps, report, result, status_of,
                              table)

KIND = "debt"
TITLE = "Technical debt"
TRIGGER = "tech_debt"
CODES = ("F", "H")
REASON = "known limitations / technical debt section"
WORDS = ("limitation", "debt", "risk", "constraint")
GROUPS = {"deprecated_api": "Deprecated APIs", "library": "Libraries", "architecture": "Architectural weaknesses"}
LARGE_FILE = 800
MANY_MARKERS = 5
MAX_FILES = 60
_DEPRECATED = re.compile(r"@deprecated|\bdeprecated\b", re.I)
_MARKER = re.compile(r"\b(TODO|FIXME|HACK|XXX)\b")

# Packages known to be deprecated or unmaintained: name -> (severity, why, suggested action)
KNOWN = {
    "request": ("medium", "deprecated since 2020", "Replace with axios, got or the built-in fetch."),
    "request-promise": ("medium", "deprecated with request", "Replace with axios, got or the built-in fetch."),
    "moment": ("low", "in maintenance mode, no new features", "Move to date-fns, Luxon or Day.js."),
    "node-sass": ("medium", "deprecated; LibSass is no longer developed", "Move to the sass (Dart Sass) package."),
    "tslint": ("medium", "deprecated since 2019", "Move to ESLint with typescript-eslint."),
    "left-pad": ("low", "unmaintained; String.prototype.padStart does the same", "Use String.prototype.padStart."),
    "bower": ("medium", "deprecated", "Install front-end packages with npm or yarn."),
    "gulp-util": ("low", "deprecated", "Use the separate modules gulp-util was split into."),
    "babel-eslint": ("low", "deprecated, renamed @babel/eslint-parser", "Use @babel/eslint-parser."),
    "core-js@2": ("low", "no longer maintained", "Upgrade to core-js 3."),
    "nose": ("medium", "unmaintained since 2015", "Move the tests to pytest."),
    "pycrypto": ("high", "unmaintained and has known vulnerabilities", "Replace with pycryptodome or cryptography."),
    "distribute": ("low", "merged back into setuptools", "Use setuptools."),
    "mock": ("low", "part of the standard library since Python 3.3", "Use unittest.mock."),
    "log4j:log4j": ("high", "Log4j 1 reached end of life in 2015", "Move to Log4j 2 or Logback."),
    "commons-httpclient:commons-httpclient": ("medium", "end of life", "Move to Apache HttpClient 4 or 5."),
}
WILDCARDS = ("*", "latest", "x", "", "any")


# ------------------------------------------------------------------ deprecated APIs (pure)

def deprecated_api_findings(facts: Facts, ops: dict[str, dict], texts: dict[str, dict[str, str | None]]) -> list[dict]:
    """Operations the approved specification marks deprecated, and routes with a deprecation note next to them in the code.
    texts: {repo: {path: text at the pinned commit}}."""
    found: dict[str, dict] = {}
    for k, op in ops.items():
        if op.get("deprecated"):
            shown = f"{op['method'].upper()} {op['path']}"
            found[k] = {"api": shown, "where": ["marked deprecated in the approved specification"],
                        "features": contract.features_of(facts, k, op.get("features", []))}
    for ff in facts.features:
        for e in (ff.analysis.endpoints if ff.analysis else []):
            text = (texts.get(e["repo"]) or {}).get(e["file"])
            line = note_near(text, e["line"]) if text else None
            if line is None:
                continue
            k = api_key(e["method"], e["path"])
            cur = found.setdefault(k, {"api": f"{e['method'].upper()} {e['path']}", "where": [], "features": []})
            cur["where"].append(f"{e['repo']} {e['file']}:{line}")
            if ff not in cur["features"]:
                cur["features"].append(ff)
    out = []
    for k, x in sorted(found.items()):
        ids = {f"API:{x['api']}"}
        out.append(finding(
            f"debt:deprecated-api:{x['api']}", "deprecated_api", "medium", f"Deprecated API {x['api']} still in use",
            f"{x['api']} is deprecated ({'; '.join(x['where'])}) but the approved documents still describe it.", x["features"],
            {"group": "deprecated_api", "api": x["api"], "where": "; ".join(x["where"]),
             "action": "Document the replacement and a removal date, then remove the operation and update its callers."},
            documents_for(x["features"], CODES, REASON, ids, WORDS)))
    return out


def note_near(text: str, line: int, before: int = 4) -> int | None:
    """The line of a deprecation note on a route's line or in the few lines above it."""
    lines = text.splitlines()
    for n in range(line, max(line - before, 1) - 1, -1):
        if 0 < n <= len(lines) and _DEPRECATED.search(lines[n - 1]):
            return n
    return None


# ------------------------------------------------------------------ libraries (pure)

def library_findings(facts: Facts, manifests: dict[str, dict[str, dict]], security: list[dict] = ()) -> list[dict]:
    """manifests: {repo: {path: manifest_deps()}}; security: open dependency findings of Delivery Intelligence."""
    out = []
    for repo, files in sorted(manifests.items()):
        feats = owners(facts, repo)
        for path, deps in sorted(files.items()):
            for name, d in sorted(deps.items()):
                where = f"{repo} {path}:{d['line']}"
                known = KNOWN.get(name) or KNOWN.get(f"{name}@{d['version'].lstrip('^~=<> ').split('.')[0]}")
                if known:
                    sev, why, action = known
                    out.append(finding(
                        f"debt:library:{repo}:{name}", "deprecated_library", sev, f"{name} is {why.split(',')[0].split(';')[0]}",
                        f"{where} depends on {name} {d['version']}".rstrip() + f", which is {why}.", feats,
                        {"group": "library", "repo": repo, "file": path, "line": d["line"], "package": name,
                         "version": d["version"], "where": where, "action": action},
                        documents_for(feats, CODES, REASON, words=WORDS)))
                elif d["version"].strip().lower() in WILDCARDS and path.rsplit("/", 1)[-1] in ("package.json", "composer.json"):
                    out.append(finding(
                        f"debt:unpinned:{repo}:{name}", "unpinned_version", "low", f"{name} has no fixed version",
                        f"{where} asks for {name} at version '{d['version'] or 'any'}', so every install may bring a different one.",
                        feats, {"group": "library", "repo": repo, "file": path, "line": d["line"], "package": name,
                                "version": d["version"], "where": where,
                                "action": "Pin a version range and keep a lock file in the repository."},
                        documents_for(feats, CODES, REASON, words=WORDS)))
    repos = list(manifests) or list(facts.repos)
    for s in security:
        repo = next((r for r in repos if r.rsplit("/", 1)[-1].lower() in (s.get("component") or "").lower()
                     or r.lower() == (s.get("component") or "").lower()), None)
        feats = owners(facts, repo) if repo else []
        sev = {"critical": "high", "high": "high", "medium": "medium"}.get((s.get("severity") or "").lower(), "low")
        label = s.get("identifier") or s.get("title") or "finding"
        where = f"{s.get('component') or 'the project'}, {s.get('package')} {s.get('version') or ''}".strip()
        out.append(finding(
            f"debt:vulnerable:{s.get('package')}:{label}", "vulnerable_dependency", sev,
            f"{s.get('package')} has an open {s.get('severity')} finding {label}",
            f"{where}: {s.get('title') or label} (reported by {s.get('tool') or 'a scanner'})"
            + (f"; fixed in {s['fixed_in']}." if s.get("fixed_in") else "."), feats,
            {"group": "library", "repo": repo, "package": s.get("package"), "version": s.get("version"), "identifier": label,
             "where": where, "action": f"Upgrade {s.get('package')}" + (f" to {s['fixed_in']}" if s.get("fixed_in") else "")
             + " and record the decision if it cannot be upgraded yet."},
            documents_for(feats, CODES, REASON, words=WORDS)))
    return out


# ------------------------------------------------------------------ architectural weaknesses (pure)

def architecture_findings(facts: Facts, texts: dict[str, dict[str, str | None]]) -> list[dict]:
    return [*unimplemented_calls(facts), *uncited_endpoints(facts), *shared_stores(facts), *file_findings(facts, texts)]


def unimplemented_calls(facts: Facts) -> list[dict]:
    """Client calls that no endpoint of any analysed repository implements."""
    implemented = {api_key(e["method"], e["path"]) for ff in facts.features for e in (ff.analysis.endpoints if ff.analysis else [])}
    out, seen = [], set()
    for ff in facts.features:
        for c in (ff.analysis.client_calls if ff.analysis else []):
            k = api_key(c["method"], c["path"])
            if k in implemented or k in seen:
                continue
            seen.add(k)
            shown = f"{c['method'].upper()} {c['path']}"
            where = f"{c['repo']} {c['file']}:{c['line']}"
            out.append(finding(
                f"debt:unimplemented-call:{shown}", "unimplemented_call", "medium", f"Call {shown} has no known implementation",
                f"{where} calls {shown}, but no analysed repository implements it: the service behind it is missing from the "
                "approved repositories or the call is dead code.", [ff],
                {"group": "architecture", "call": shown, "repo": c["repo"], "file": c["file"], "line": c["line"], "where": where,
                 "action": "Add the repository that implements it to the feature, or remove the call."},
                documents_for([ff], CODES, REASON, {f"API:{shown}"}, WORDS)))
    return out


def uncited_endpoints(facts: Facts) -> list[dict]:
    """Endpoints that no requirement and no approved document cites."""
    cited = set()
    for ff in facts.features:
        refs = [c for r in ff.requirements for c in r.get("citations", [])] + [c for v in ff.documents for c in (v.citations or [])]
        for c in refs:
            if c.startswith("API:"):
                m, _, p = c[4:].partition(" ")
                cited.add(api_key(m, p))
    out = []
    for ff in facts.features:
        for e in (ff.analysis.endpoints if ff.analysis else []):
            k = api_key(e["method"], e["path"])
            if k in cited:
                continue
            cited.add(k)
            shown = f"{e['method'].upper()} {e['path']}"
            where = f"{e['repo']} {e['file']}:{e['line']}"
            out.append(finding(
                f"debt:uncited-endpoint:{shown}", "uncited_endpoint", "low", f"Endpoint {shown} is not traced to a requirement",
                f"{where} implements {shown}; no requirement and no approved document cites it.", [ff],
                {"group": "architecture", "api": shown, "repo": e["repo"], "file": e["file"], "line": e["line"], "where": where,
                 "action": "Trace it to a requirement and document it, or remove it if nothing uses it."},
                documents_for([ff], CODES, REASON, words=WORDS)))
    return out


def shared_stores(facts: Facts) -> list[dict]:
    """The same data model of the same store defined in several repositories: several services write one store."""
    by: dict[tuple, dict] = {}
    for ff in facts.features:
        for m in (ff.analysis.data_models if ff.analysis else []):
            if not m.get("store"):
                continue
            cur = by.setdefault((m["store"], m["name"]), {"repos": {}, "features": []})
            cur["repos"].setdefault(m["repo"], f"{m['repo']} {m['file']}:{m['line']}")
            if ff not in cur["features"]:
                cur["features"].append(ff)
    out = []
    for (store, name), x in sorted(by.items()):
        if len(x["repos"]) < 2:
            continue
        out.append(finding(
            f"debt:shared-store:{store}:{name}", "shared_data_store", "medium", f"{name} in {store} is written by "
            f"{len(x['repos'])} repositories", f"{name} is defined in {'; '.join(x['repos'].values())}: several services write "
            "the same data, so a change in one can break the others.", x["features"],
            {"group": "architecture", "store": store, "model": name, "repos": sorted(x["repos"]), "where": "; ".join(x["repos"].values()),
             "action": "Give the data one owning service and let the others use its API."},
            documents_for(x["features"], CODES, REASON, {f"MODEL:{name}"}, WORDS)))
    return out


def file_findings(facts: Facts, texts: dict[str, dict[str, str | None]]) -> list[dict]:
    """Analysed files over LARGE_FILE lines, or with MANY_MARKERS or more TODO / FIXME / HACK notes."""
    out = []
    for repo, files in sorted(texts.items()):
        for path, text in sorted(files.items()):
            if not text or is_manifest(path):
                continue
            feats = owners(facts, repo, path)
            lines = text.splitlines()
            if len(lines) > LARGE_FILE:
                where = f"{repo} {path}:1-{len(lines)}"
                out.append(finding(
                    f"debt:large-file:{repo}:{path}", "large_file", "low", f"{path} has {len(lines)} lines",
                    f"{where} is over {LARGE_FILE} lines, which makes it hard to change safely.", feats,
                    {"group": "architecture", "repo": repo, "file": path, "lines": len(lines), "where": where,
                     "action": "Split it by responsibility."},
                    documents_for(feats, CODES, REASON, words=WORDS)))
            marks = [n for n, ln in enumerate(lines, 1) if _MARKER.search(ln)]
            if len(marks) >= MANY_MARKERS:
                where = f"{repo} {path}:" + ",".join(str(n) for n in marks[:8]) + ("…" if len(marks) > 8 else "")
                out.append(finding(
                    f"debt:markers:{repo}:{path}", "todo_markers", "low", f"{path} has {len(marks)} TODO, FIXME or HACK notes",
                    f"{where} marks unfinished or provisional work.", feats,
                    {"group": "architecture", "repo": repo, "file": path, "markers": len(marks), "where": where,
                     "action": "Turn the notes into backlog items and resolve them."},
                    documents_for(feats, CODES, REASON, words=WORDS)))
    return out


# ------------------------------------------------------------------ reading

async def read_pinned(tools, facts: Facts) -> tuple[dict, dict, list[str]]:
    """Analysed files and dependency manifests of every repository at its pinned commit: (texts, manifests, notes)."""
    texts: dict[str, dict] = {}
    manifests: dict[str, dict] = {}
    notes: list[str] = []
    for r in pinned_repos(facts):
        repo, sha = r["repo"], r["sha"]
        analysed = sorted({f["path"] for ff in facts.features for f in (ff.analysis.files if ff.analysis else []) if f["repo"] == repo})
        texts[repo] = await read_head(tools, repo, [sha], analysed[:MAX_FILES]) if analysed else {}
        tree = await tools.call("git.get_tree", {"repo": repo, "ref": sha})
        if not tree.ok:
            notes.append(f"{repo}: the file list could not be read ({tree.error})")
            continue
        paths = [f["path"] for f in (tree.data or {}).get("files", []) if is_manifest(f["path"])][:20]
        found = await read_head(tools, repo, [sha], paths)
        manifests[repo] = {p: manifest_deps(p, t) for p, t in found.items() if t}
    return texts, manifests, notes


def security_rows(db, workspace_id: str) -> list[dict]:
    """Open dependency findings of Delivery Intelligence; empty when it is not used."""
    try:
        from app.delivery.models import DiSecurityFinding
    except ImportError:   # pragma: no cover
        return []
    rows = db.scalars(select(DiSecurityFinding).where(DiSecurityFinding.project_id == workspace_id,
                                                      DiSecurityFinding.category == "dependency",
                                                      DiSecurityFinding.status == "open"))
    return [{k: getattr(s, k) for k in ("tool", "severity", "identifier", "title", "package", "version", "fixed_in", "component")}
            for s in rows]


async def check(container, db, facts: Facts, **params) -> dict:
    """The technical debt register of the approved code."""
    target = ", ".join(f"{r['repo']}@{r['sha'][:7]}" for r in pinned_repos(facts)) or "the approved specification"
    texts, manifests, notes = await read_pinned(container.tools, facts)
    ops, _ = contract.approved_spec(db, facts)
    security = security_rows(db, facts.run.workspace_id)
    findings = [*deprecated_api_findings(facts, ops, texts), *library_findings(facts, manifests, security),
                *architecture_findings(facts, texts)]
    findings = list({f["id"]: f for f in findings}.values())
    groups = {g: sum(1 for f in findings if f["evidence"].get("group") == g) for g in GROUPS}
    if findings:
        summary = (f"{counted(findings)}: {groups['deprecated_api']} deprecated API(s), {groups['library']} library issue(s) and "
                   f"{groups['architecture']} architectural weakness(es) in the approved code.")
    else:
        summary = "No technical debt was found in the approved code, its libraries or its architecture."
    if notes:
        summary += " Not read: " + "; ".join(notes) + "."
    return result(status_of(findings), target, summary, findings, repositories=len(texts), files_read=sum(len(v) for v in texts.values()),
                  manifests=sum(len(v) for v in manifests.values()), security_findings=len(security),
                  deprecated_apis=groups["deprecated_api"], libraries=groups["library"], architecture=groups["architecture"])


def markdown(res: dict) -> str:
    body: list[str] = []
    for g, title in GROUPS.items():
        rows = [f for f in res.get("findings", []) if f["evidence"].get("group") == g]
        body += [f"## {title}", ""]
        if not rows:
            body += ["Nothing found.", ""]
            continue
        body += table(["Severity", "Item", "Feature", "Evidence", "Suggested action"],
                      [[f["severity"], f["title"], f.get("feature") or "-", f["evidence"].get("where") or f["detail"],
                        f["evidence"].get("action") or "-"] for f in rows])
        body.append("")
    return report("Technical debt register", res, body)
