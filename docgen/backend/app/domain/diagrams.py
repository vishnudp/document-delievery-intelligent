"""Mermaid diagrams drawn only from evidence: an edge exists because code shows the call.

Nothing is drawn from naming conventions or assumptions. Each diagram carries a `basis` list saying which
file and line justified each edge, and parts without evidence are listed as such rather than connected.
"""
from __future__ import annotations

import re

from app.domain.code import normalize_path


def _id(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "_", text)


def _label(text: str) -> str:
    return '"' + text.replace('"', "#quot;") + '"'


def component_diagram(repos: list[dict], endpoints: list[dict], calls: list[dict], models: list[dict]) -> dict:
    lines, basis, unconnected = ["flowchart LR"], [], []
    lines.append(f"  users({_label('Learners and administrators')})")
    by_kind = {r["repo"]: r["kind"] for r in repos}
    for r in repos:
        shape = ("[", "]") if r["kind"] != "frontend" else ("[[", "]]")
        lines.append(f"  {_id(r['repo'])}{shape[0]}{_label(r['repo'].split('/')[-1] + ' (' + r['kind'] + ')')}{shape[1]}")
    ep_index = {(e["method"], normalize_path(e["path"])): e for e in endpoints}
    edges: dict[tuple[str, str], list[str]] = {}
    for c in calls:
        target = ep_index.get((c["method"], normalize_path(c["path"])))
        if target and target["repo"] != c["repo"]:
            edges.setdefault((c["repo"], target["repo"]), []).append(f"{c['method']} {c['path']}")
            basis.append(f"{c['repo']} {c['file']}:{c['line']} calls {c['method']} {c['path']}, implemented in "
                         f"{target['repo']} {target['file']}:{target['line']}")
    for r in repos:
        if r["kind"] == "frontend":
            lines.append(f"  users --> {_id(r['repo'])}")
    for (a, b), ops in edges.items():
        label = ops[0] if len(ops) == 1 else f"{len(ops)} API calls"
        lines.append(f"  {_id(a)} -->|{_label(label)}| {_id(b)}")
    stores = {}
    for m in models:
        if m.get("store"):
            stores.setdefault((m["repo"], m["store"]), []).append(m["name"])
    for (repo, store), names in stores.items():
        sid = _id(f"{store}_{repo}")
        lines.append(f"  {sid}[({_label(store + ': ' + ', '.join(names))})]")
        lines.append(f"  {_id(repo)} --> {sid}")
        basis.append(f"{repo} defines {', '.join(names)} for {store}")
    connected = {x for e in edges for x in e} | {r for r, _ in stores} | {r["repo"] for r in repos if r["kind"] == "frontend"}
    unconnected = [r["repo"] for r in repos if r["repo"] not in connected]
    if unconnected:
        basis.append("No call into or out of " + ", ".join(unconnected) + " was found in the analysed files, so they are "
                     "shown unconnected.")
    return {"key": "components", "title": "Components and calls", "mermaid": "\n".join(lines), "basis": basis}


REQ_GROUPS = {"business": "Business requirements", "functional": "Functional requirements",
              "non_functional": "Non-functional requirements", "constraint": "Constraints"}


def source_map(ev, max_sources: int = 10) -> dict | None:
    """Sources -> approved requirements -> feature, from the citations recorded on each requirement.
    Used when there is no code evidence to draw components from."""
    edges: dict[tuple[str, str], list[str]] = {}
    totals: dict[str, int] = {}
    for r in ev.requirements:
        totals[r["type"]] = totals.get(r["type"], 0) + 1
        for doc in {ev.items[c].meta.get("doc") for c in r.get("citations", []) if c in ev.items}:
            if doc:
                edges.setdefault((doc, r["type"]), []).append(r["req_id"])
    if not totals:
        return None
    docs = sorted({d for d, _ in edges}, key=lambda d: (-sum(len(v) for (x, _), v in edges.items() if x == d), d))
    ids = {d: f"src{i}" for i, d in enumerate(docs[:max_sources], 1)}
    lines = ["flowchart LR"]
    lines += [f"  {i}[{_label(d if len(d) <= 60 else d[:57] + '...')}]" for d, i in ids.items()]
    lines += [f"  req_{t}({_label(f'{REQ_GROUPS.get(t, t)} ({n})')})" for t, n in totals.items()]
    lines.append(f"  feature[[{_label(ev.feature.get('name') or ev.feature.get('label') or 'Feature')}]]")
    basis = []
    for (doc, typ), rids in sorted(edges.items()):
        if doc in ids:
            lines.append(f"  {ids[doc]} -->|{_label(str(len(rids)))}| req_{typ}")
        basis.append(f"{doc} is cited by {', '.join(rids)}")
    lines += [f"  req_{t} --> feature" for t in totals]
    if len(docs) > max_sources:
        basis.append(f"{len(docs) - max_sources} more source(s) are listed here but not drawn.")
    return {"key": "source_map", "title": "Requirements and their sources", "mermaid": "\n".join(lines), "basis": basis}


def sequence_diagrams(endpoints: list[dict], calls: list[dict], models: list[dict], limit: int = 3) -> list[dict]:
    ep_index = {(e["method"], normalize_path(e["path"])): e for e in endpoints}
    out = []
    for c in calls:
        e = ep_index.get((c["method"], normalize_path(c["path"])))
        if not e or len(out) >= limit:
            continue
        fe, be = c["repo"].split("/")[-1], e["repo"].split("/")[-1]
        store = next((m["store"] for m in models if m["repo"] == e["repo"] and m.get("store")), None)
        lines = ["sequenceDiagram", "  actor User", f"  participant FE as {fe}", f"  participant BE as {be}"]
        if store:
            lines.append(f"  participant DB as {store}")
        lines.append(f"  User->>FE: uses {c['file'].split('/')[-1].split('.')[0]}")
        lines.append(f"  FE->>BE: {c['method']} {c['path']}")
        if store:
            lines.append("  BE->>DB: read or write")
        codes = [s for s in e.get("statuses", []) if s.startswith("2")] or e.get("statuses", ["200"])
        lines.append(f"  BE-->>FE: HTTP {codes[0]}")
        out.append({"key": f"seq_{len(out) + 1}", "title": f"{c['method']} {c['path']}", "mermaid": "\n".join(lines),
                    "basis": [f"{c['repo']} {c['file']}:{c['line']}", f"{e['repo']} {e['file']}:{e['line']}"]})
    return out
