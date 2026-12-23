"""The knowledge graph of a run: requirements, stories, APIs, repositories, services, data, tests, documents, pull requests and
proposals, and the traceability matrix built from it.

Every edge comes from stored evidence (approved baselines, the step 11 analysis, document citations, Delivery Intelligence
rows, proposals); nothing is guessed and nothing calls a model. Node ids are typed and stable, e.g. "req:MOCK-101-FR-001",
"api:GET /api/events", "repo:mock-org/event-service", "doc:<feature_id>:<code>", so a view can link to one.
"""
from __future__ import annotations

import re
from collections import Counter, deque

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.docops.core import Facts, file_kind
from app.docops.impact import delivery_tests
from app.docops.models import DocProposal

TYPES = ("feature", "requirement", "story", "api", "repository", "service", "datastore", "data_model", "test", "document",
         "pull_request", "proposal")
REPO_TYPES = ("repository", "service")


def _short(repo: str) -> str:
    return repo.split("/")[-1]


def _segments(path: str) -> list[str]:
    path = path.split("?", 1)[0].split("#", 1)[0]
    if "://" in path:
        path = "/" + path.split("://", 1)[1].split("/", 1)[-1]
    return [s for s in path.strip("/").split("/") if s]


def _variable(seg: str) -> bool:
    return seg.startswith((":", "{", "<")) or "${" in seg or seg in {"*", "_"}


def path_matches(call: str, endpoint: str) -> bool:
    """Whether a client call path reaches an endpoint path; path parameters ({id}, :id, ${id}) match any segment."""
    a, b = _segments(call), _segments(endpoint)
    if len(a) != len(b):
        return False
    return all(x == y or _variable(x) or _variable(y) for x, y in zip(a, b))


class _G:
    """Collects nodes and edges without duplicates."""

    def __init__(self):
        self.nodes: dict[str, dict] = {}
        self.edges: dict[tuple[str, str, str], dict] = {}

    def node(self, nid: str, type_: str, label: str, ref: str | None = None, **meta) -> str:
        if nid not in self.nodes:
            n = {"id": nid, "type": type_, "label": label}
            if ref:
                n["ref"] = ref
            n["meta"] = {k: v for k, v in meta.items() if v is not None}
            self.nodes[nid] = n
        else:
            self.nodes[nid]["meta"].update({k: v for k, v in meta.items() if v is not None})
        return nid

    def edge(self, a: str, b: str, kind: str, **extra) -> None:
        if a not in self.nodes or b not in self.nodes or a == b:
            return
        e = self.edges.setdefault((a, b, kind), {"from": a, "to": b, "kind": kind})
        e.update({k: v for k, v in extra.items() if v is not None})

    def out(self, run_id: str | None) -> dict:
        nodes = list(self.nodes.values())
        return {"nodes": nodes, "edges": list(self.edges.values()), "counts": dict(Counter(n["type"] for n in nodes)),
                "run_id": run_id}


def _delivery_code_changes(db: Session, workspace_id: str) -> list:
    try:
        from app.delivery.models import DiCodeChange
        return list(db.scalars(select(DiCodeChange).where(DiCodeChange.project_id == workspace_id,
                                                          DiCodeChange.kind == "pull_request")))
    except Exception:   # Delivery not installed or its tables missing: no pull requests
        return []


def _tests(db: Session, workspace_id: str) -> list[dict]:
    try:
        return delivery_tests(db, workspace_id)
    except Exception:
        return []


def build(db: Session, facts: Facts) -> dict:
    """The whole graph of the run."""
    g = _G()
    run = facts.run
    ws = run.workspace_id
    story_keys: set[str] = set()
    repo_kind: dict[str, str] = {}

    # ---- features, stories, requirements
    for ff in facts.features:
        fid = g.node(f"feature:{ff.id}", "feature", ff.label, ref=ff.id, jira_key=ff.jira_key, name=ff.name)
        stories = list(ff.stories)
        if ff.jira_key and ff.jira_key not in {s["key"] for s in stories}:
            stories.insert(0, {"key": ff.jira_key, "title": ff.name})
        for s in stories:
            title = s.get("title") or s["key"]
            sid = g.node(f"story:{s['key']}", "story", title if title.startswith(s["key"]) else f"{s['key']} {title}",
                         ref=s["key"], key=s["key"], feature_issue=True if s["key"] == ff.jira_key else None)
            story_keys.add(s["key"])
            g.edge(sid, fid, "part_of")
        for r in ff.requirements:
            rid = g.node(f"req:{r['req_id']}", "requirement", r["req_id"], ref=r["req_id"], statement=r.get("statement", ""),
                         req_type=r.get("type"), feature_id=ff.id, citations=list(r.get("citations", [])))
            g.edge(rid, fid, "specifies")
            for c in r.get("citations", []):
                src = facts.source_codes.get(c.split("#", 1)[0])
                if src and src.get("key") and f"story:{src['key']}" in g.nodes:
                    g.edge(rid, f"story:{src['key']}", "from", section=c)

    # ---- repositories, services, data stores, APIs, data models, calls, test files
    for ff in facts.features:
        a = ff.analysis
        for r in [*ff.repositories, *(a.repos if a else [])]:
            kind = r.get("kind") or repo_kind.get(r["repo"]) or "other"
            repo_kind.setdefault(r["repo"], kind)
    for repo, kind in repo_kind.items():
        g.node(f"repo:{repo}", "service" if kind == "backend" else "repository", _short(repo), ref=repo, kind=kind, repo=repo)

    endpoints: list[tuple[str, dict]] = []     # (api id, endpoint)
    for ff in facts.features:
        a = ff.analysis
        if a is None:
            continue
        fid = f"feature:{ff.id}"
        for e in a.endpoints or []:
            key = f"{e['method']} {e['path']}"
            aid = g.node(f"api:{key}", "api", key, ref=key, method=e["method"], path=e["path"], feature_id=ff.id,
                         handler=e.get("handler"), file=e.get("file"))
            endpoints.append((aid, e))
            if e.get("repo"):
                g.node(f"repo:{e['repo']}", "service", _short(e["repo"]), ref=e["repo"], kind=repo_kind.get(e["repo"], "backend"),
                       repo=e["repo"])
                g.edge(aid, f"repo:{e['repo']}", "implemented_in", file=e.get("file"), line=e.get("line"))
        for m in a.data_models or []:
            mid = g.node(f"model:{m.get('repo', '')}:{m['name']}", "data_model", m["name"], ref=m["name"], store=m.get("store"),
                         repo=m.get("repo"), file=m.get("file"), fields=[f.get("name", f) if isinstance(f, dict) else f
                                                                         for f in (m.get("fields") or [])][:20])
            if m.get("repo"):
                g.edge(mid, f"repo:{m['repo']}", "in")
                if m.get("store"):
                    sid = g.node(f"datastore:{m['store']}", "datastore", m["store"], ref=m["store"])
                    g.edge(f"repo:{m['repo']}", sid, "stores", models=None)
        for x in a.files or []:
            if file_kind(x.get("path", "")) == "test":
                tid = g.node(f"test:file:{x['repo']}/{x['path']}", "test", x["path"].rsplit("/", 1)[-1], ref=f"{x['repo']}/{x['path']}",
                             source="code", repo=x["repo"], path=x["path"])
                g.edge(tid, fid, "verifies")
    calls: Counter = Counter()
    for ff in facts.features:
        for c in (ff.analysis.client_calls if ff.analysis else []) or []:
            for aid, e in endpoints:
                if e.get("repo") and e["repo"] != c.get("repo") and e["method"].upper() == str(c.get("method", "")).upper() \
                        and path_matches(c.get("path", ""), e["path"]):
                    calls[(c["repo"], e["repo"])] += 1
                    break
    for (src, dst), n in calls.items():
        g.edge(f"repo:{src}", f"repo:{dst}", "calls", label=f"{n} call{'s' if n != 1 else ''}", count=n)

    # ---- documents and what they cite
    for ff in facts.features:
        fid = f"feature:{ff.id}"
        model_ids = {n["label"]: n["id"] for n in g.nodes.values() if n["type"] == "data_model"}
        for v in ff.documents:
            title = v.title if v.title.lower().startswith(ff.name.lower()) else f"{ff.name}: {v.title}"
            did = g.node(f"doc:{ff.id}:{v.code}", "document", title, ref=v.id, code=v.code, status=v.status,
                         stale=bool(v.stale), version=v.version, feature_id=ff.id)
            g.edge(did, fid, "documents")
            for c in v.citations or []:
                target = _cited(c, model_ids)
                if target:
                    g.edge(did, target, "cites")
            _realised_by(g, v)

    # ---- tests from Delivery Intelligence
    for t in _tests(db, ws):
        k = t.get("item_key")
        if not k or f"story:{k}" not in g.nodes:
            continue
        tid = g.node(f"test:{t['key']}", "test", f"{t['key']} {t['title']}", ref=t["key"], source="delivery", kind=t.get("kind"),
                     automation_ref=t.get("automation_ref") or None, item_key=k)
        g.edge(tid, f"story:{k}", "verifies")

    # ---- pull requests from Delivery Intelligence
    for pr in _delivery_code_changes(db, ws):
        named = [k for k in (pr.item_keys or []) if k in story_keys]
        known_repo = pr.repo in repo_kind
        if not (named or known_repo):
            continue
        ref = f"{pr.repo}#{pr.ref}"
        pid = g.node(f"pr:{ref}", "pull_request", f"{_short(pr.repo)}#{pr.ref} {pr.title}".strip(), ref=ref, status=pr.status,
                     repo=pr.repo, author=pr.author or None, url=pr.url or None,
                     merged_at=pr.merged_at.isoformat() if pr.merged_at else None, item_keys=list(pr.item_keys or []))
        if known_repo:
            g.edge(pid, f"repo:{pr.repo}", "changes")
        for k in named:
            g.edge(pid, f"story:{k}", "implements")

    # ---- documentation update proposals of the run
    for p in db.scalars(select(DocProposal).where(DocProposal.workspace_id == ws, DocProposal.run_id == run.id)
                        .order_by(DocProposal.created_at)):
        pid = g.node(f"proposal:{p.id}", "proposal", p.title, ref=p.id, status=p.status, trigger=p.trigger,
                     severity=p.severity, source_ref=p.source_ref or None)
        for d in p.documents or []:
            g.edge(pid, f"doc:{d.get('feature_id')}:{d.get('code')}", "updates")
    return g.out(run.id)


def _cited(c: str, model_ids: dict[str, str]) -> str | None:
    if c.startswith("REQ:"):
        return f"req:{c[4:]}"
    if c.startswith("API:"):
        return f"api:{c[4:]}"
    if c.startswith("MODEL:"):
        return model_ids.get(c[6:])
    return None


def _realised_by(g: _G, v) -> None:
    """requirement -realised_by-> api when one block (or one table row) cites both. In the API documentation (code D), the
    requirements it says the API is for are realised by the endpoints it lists, so the same document counts as evidence there."""
    req_in_doc: set[str] = set()
    api_in_doc: set[str] = set()
    for s in (v.content or {}).get("sections", []):
        for b in s.get("blocks", []):
            groups = [b.get("citations") or []] + [rc or [] for rc in (b.get("row_citations") or [])]
            for cited in groups:
                reqs = [c[4:] for c in cited if c.startswith("REQ:")]
                apis = [c[4:] for c in cited if c.startswith("API:")]
                req_in_doc |= set(reqs)
                api_in_doc |= set(apis)
                for r in reqs:
                    for a in apis:
                        g.edge(f"req:{r}", f"api:{a}", "realised_by", basis=f"{v.code}: {s.get('title') or s.get('key')}")
    if v.code == "D":
        for r in req_in_doc:
            for a in api_in_doc:
                if (f"req:{r}", f"api:{a}", "realised_by") not in g.edges:
                    g.edge(f"req:{r}", f"api:{a}", "realised_by", basis="D: API documentation")


def neighbourhood(graph: dict, focus: str, depth: int = 2, types: list[str] | set[str] | None = None) -> dict:
    """The part of the graph within `depth` steps of `focus`, following edges both ways. `types` keeps only nodes of
    those types (the focus is always kept); the walk still passes through the others."""
    ids = {n["id"] for n in graph["nodes"]}
    if focus not in ids:
        return {"nodes": [], "edges": [], "counts": {}, "run_id": graph.get("run_id"), "focus": focus}
    adj: dict[str, set[str]] = {}
    for e in graph["edges"]:
        adj.setdefault(e["from"], set()).add(e["to"])
        adj.setdefault(e["to"], set()).add(e["from"])
    seen = {focus: 0}
    q = deque([focus])
    while q:
        n = q.popleft()
        if seen[n] >= depth:
            continue
        for m in adj.get(n, ()):
            if m not in seen:
                seen[m] = seen[n] + 1
                q.append(m)
    keep = {n for n in seen if not types or n == focus or _type(graph, n) in set(types)}
    nodes = [dict(n, meta={**n.get("meta", {}), "distance": seen[n["id"]]}) for n in graph["nodes"] if n["id"] in keep]
    edges = [e for e in graph["edges"] if e["from"] in keep and e["to"] in keep]
    return {"nodes": nodes, "edges": edges, "counts": dict(Counter(n["type"] for n in nodes)), "run_id": graph.get("run_id"),
            "focus": focus}


def _type(graph: dict, nid: str) -> str | None:
    return next((n["type"] for n in graph["nodes"] if n["id"] == nid), None)


# ============================================================================ traceability

COLUMNS = [{"key": "requirement", "label": "Requirement"}, {"key": "statement", "label": "Statement"},
           {"key": "feature", "label": "Feature"}, {"key": "stories", "label": "Stories"}, {"key": "apis", "label": "APIs"},
           {"key": "repositories", "label": "Repositories and services"}, {"key": "tests", "label": "Tests"},
           {"key": "documents", "label": "Documents"}, {"key": "flags", "label": "Gaps"}]


def traceability(graph: dict) -> dict:
    """One row per requirement: where it comes from, what realises it, what verifies it, which documents cite it."""
    nodes = {n["id"]: n for n in graph["nodes"]}
    out_e: dict[str, list[dict]] = {}
    in_e: dict[str, list[dict]] = {}
    for e in graph["edges"]:
        out_e.setdefault(e["from"], []).append(e)
        in_e.setdefault(e["to"], []).append(e)

    def outs(nid, kind):
        return [e["to"] for e in out_e.get(nid, []) if e["kind"] == kind]

    def ins(nid, kind):
        return [e["from"] for e in in_e.get(nid, []) if e["kind"] == kind]

    rows = []
    for n in graph["nodes"]:
        if n["type"] != "requirement":
            continue
        rid = n["id"]
        feats = outs(rid, "specifies")
        stories = outs(rid, "from")
        apis = sorted(outs(rid, "realised_by"))
        repos: list[str] = []
        for a in apis:
            for r in outs(a, "implemented_in"):
                if r not in repos:
                    repos.append(r)
        tests: list[str] = []
        for s in stories:
            for t in ins(s, "verifies"):
                if t not in tests:
                    tests.append(t)
        for t in (x for x in nodes.values() if x["type"] == "test"):
            ref = f"{t['label']} {t.get('meta', {}).get('automation_ref') or ''}"
            if n["label"] in ref and t["id"] not in tests:
                tests.append(t["id"])
        docs = [d for d in ins(rid, "cites") if nodes.get(d, {}).get("type") == "document"]
        codes = sorted({nodes[d]["meta"].get("code") for d in docs})
        stale = sorted({nodes[d]["meta"].get("code") for d in docs if nodes[d]["meta"].get("stale")})
        flags = []
        if not stories:
            flags.append("no story")
        if not apis:
            flags.append("no API")
        if not tests:
            flags.append("no test")
        if not docs:
            flags.append("not documented")
        if stale:
            flags.append("document out of date")
        rows.append({
            "id": rid, "requirement": n["label"], "statement": n["meta"].get("statement", ""), "type": n["meta"].get("req_type"),
            "feature": ", ".join(nodes[f]["label"] for f in feats if f in nodes), "feature_id": n["meta"].get("feature_id"),
            "stories": [nodes[s]["meta"].get("key", s) for s in stories],
            "apis": [nodes[a]["label"] for a in apis],
            "repositories": [nodes[r]["label"] for r in repos],
            "tests": [nodes[t]["label"] for t in tests],
            "documents": codes, "stale_documents": stale, "flags": flags})
    rows.sort(key=lambda r: (r["feature"], _natural(r["requirement"])))
    return {"columns": COLUMNS, "rows": rows, "run_id": graph.get("run_id")}


def _natural(s: str) -> list:
    return [int(p) if p.isdigit() else p for p in re.split(r"(\d+)", s)]


def _cell(v) -> str:
    if isinstance(v, list):
        v = ", ".join(str(x) for x in v) or "-"
    return str(v or "-").replace("|", "\\|").replace("\n", " ")


def traceability_markdown(trace: dict, title: str = "Traceability matrix") -> str:
    """The matrix as a Markdown table, with a count of the gaps."""
    rows = trace["rows"]
    md = [f"# {title}", ""]
    if not rows:
        return "\n".join(md + ["No approved requirements recorded for this run.", ""])
    gaps = Counter(f for r in rows for f in r["flags"])
    md.append(f"{len(rows)} requirement(s). " + ("; ".join(f"{n} {k}" for k, n in sorted(gaps.items())) + "." if gaps
                                                    else "Every requirement has a story, an API, a test and a document."))
    md += ["", "| " + " | ".join(c["label"] for c in trace["columns"]) + " |", "|" + "---|" * len(trace["columns"])]
    for r in rows:
        md.append("| " + " | ".join(_cell(r.get(c["key"])) for c in trace["columns"]) + " |")
    md.append("")
    return "\n".join(md)
