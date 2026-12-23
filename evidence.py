"""Evidence pool for generating one feature's documents: every item has an id the model can cite and a label
the rendered document can show. Built only from approved baselines and the step 11 analysis."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from sqlalchemy import select

from app.models import Analysis, DocumentVersion, SourceDocument


@dataclass
class Item:
    id: str
    pool: str          # REQ | SNIP | CODE | API | MODEL | REPO | DOC
    title: str
    text: str
    label: str         # shown in footnotes
    url: str | None = None
    meta: dict = field(default_factory=dict)


@dataclass
class Evidence:
    feature: dict
    items: dict[str, Item]
    requirements: list[dict]
    analysis: Analysis | None

    def pool(self, *names: str) -> list[Item]:
        return [i for i in self.items.values() if i.pool in names]


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 3}


def build(db, run_id: str, feature: dict, req_snapshot: dict, source_snapshot: dict) -> Evidence:
    items: dict[str, Item] = {}
    fid = feature["feature_id"]
    rf = next((f for f in req_snapshot["features"] if f["feature_id"] == fid), {"requirements": []})
    for r in rf["requirements"]:
        ac = "; ".join(a["statement"] for a in r.get("acceptance_criteria", []))
        rid = f"REQ:{r['req_id']}"
        items[rid] = Item(rid, "REQ", r["req_id"], r["statement"] + (f" Acceptance criteria: {ac}" if ac else ""),
                          f"Requirement {r['req_id']}: {r['statement']}", meta={"type": r["type"], "req": r})
    for d in db.scalars(select(SourceDocument).where(SourceDocument.run_id == run_id, SourceDocument.feature_id == fid,
                                                     SourceDocument.status.in_(("extracted", "needs_review")))
                        .order_by(SourceDocument.code)):
        pool = "CODE" if d.kind == "code" else "SNIP"
        for s in d.sections:
            where = f", {s['heading']}" if s["heading"] not in ("", None, d.title) else ""
            items[s["id"]] = Item(s["id"], pool, f"{d.title}{where}", s["text"], f"{s['id']}: {d.title}{where}",
                                  meta={"doc": d.title, "kind": d.kind})
    a = db.scalar(select(Analysis).where(Analysis.run_id == run_id, Analysis.feature_id == fid))
    if a:
        for e in a.endpoints:
            eid = f"API:{e['method']} {e['path']}"
            items.setdefault(eid, Item(eid, "API", f"{e['method']} {e['path']}",
                                       f"{e['method']} {e['path']} is implemented in {e['repo']} {e['file']} line {e['line']} "
                                       f"({e['framework']}). Responses seen: {', '.join(e.get('statuses', []))}. "
                                       f"Handler: {e['handler']}",
                                       f"{e['method']} {e['path']}, {e['repo'].split('/')[-1]} {e['file']}:{e['line']}",
                                       meta=e))
        for m in a.data_models:
            mid = f"MODEL:{m['name']}"
            items.setdefault(mid, Item(mid, "MODEL", m["name"],
                                       f"Data model {m['name']} ({m['framework']}, {m.get('store') or 'no store'}) in "
                                       f"{m['repo']} {m['file']} line {m['line']}. Fields: {', '.join(m['fields']) or 'not listed'}.",
                                       f"Model {m['name']}, {m['repo'].split('/')[-1]} {m['file']}:{m['line']}", meta=m))
        for r in a.repos:
            rid = f"REPO:{r['repo'].split('/')[-1]}"
            items[rid] = Item(rid, "REPO", r["repo"], f"Repository {r['repo']} ({r['kind']}) analysed at commit {r['sha']}. "
                              + (f"Branch {r['branch']}. " if r.get("branch") else "")
                              + (f"{r.get('files_used', 0)} relevant files, {r.get('endpoints', 0)} endpoints."
                                 + (f" Its build and configuration files declare {', '.join(t['name'] for t in r['tech'])}." if r.get("tech") else "")
                                 if not r.get("error") else f"Not readable: {r['error']}"),
                              f"{r['repo']} @ {r['sha'][:10]}", meta=r)
    return Evidence(feature=feature, items=items, requirements=rf["requirements"], analysis=a)


def add_doc_sections(ev: Evidence, code: str, version: DocumentVersion) -> None:
    for s in version.content.get("sections", []):
        text = " ".join(b.get("text", "") for b in s.get("blocks", []) if b.get("type") in ("para", "bullet", "step")
                        and b.get("text") != "UNKNOWN")
        if s.get("llm"):
            text = " ".join([text, *("; ".join(f"{h}: {c}" for h, c in zip(b["headers"], r) if c != "Not documented") + "." for b in s.get("blocks", []) if b.get("type") == "table" for r in b["rows"])]).strip()
        if text:
            iid = f"DOC:{code}/{s['key']}"
            ev.items[iid] = Item(iid, "DOC", f"{version.title}, {s['title']}", text[:3000],
                                 f"{version.title}, section '{s['title']}'")


def pick(ev: Evidence, pools: list[str], focus: str, budget: int, must: list[str] | None = None) -> list[dict]:
    """Pick evidence: pools in priority order, most relevant to `focus` first, within budget.

    The result is returned in evidence order, not in order of relevance, so calls that use the same evidence start
    with the same text. A local model then reads that text once and reuses it for every section."""
    fw = _words(focus)
    chosen, used = [], 0
    for iid in must or []:
        if iid in ev.items:
            chosen.append(ev.items[iid])
            used += len(ev.items[iid].text)
    ranked = {p: sorted((i for i in ev.pool(p) if i not in chosen), key=lambda i: -len(fw & _words(i.title + " " + i.text))) for p in pools}
    share = (budget - used) // max(1, sum(1 for c in ranked.values() if c))
    taken = {i.id for i in chosen}
    for limit in (share, None):      # first a fair share for every kind, then what is left, in order of priority
        for p in pools:
            mine = 0
            for i in ranked[p]:
                n = len(i.text) + len(i.title) + 30
                if i.id in taken or used + n > budget or (limit is not None and mine + n > limit):
                    continue
                chosen.append(i)
                taken.add(i.id)
                used += n
                mine += n
    ids = {i.id for i in chosen}
    return [{"id": i.id, "title": i.title, "text": i.text} for i in ev.items.values() if i.id in ids]
