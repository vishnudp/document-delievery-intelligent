"""Evidence pool for generating one feature's documents: every item has an id the model can cite and a label
the rendered document can show. Built only from approved baselines and the step 11 analysis."""
from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field

from sqlalchemy import select

from app.domain import openapi
from app.models import Analysis, DocumentVersion, Requirement, SourceDocument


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


# Words of the guidance that say how to write, not what about. They are rare in the sources, so they would count most.
HOW_TO_WRITE = frozenset("""about after also answer appear apart apply area areas before began begin beginning behind beyond bullet called cell change
changed changes connected could counts current describe described describes different does each earlier evidence example explain explained feature
find first five following found four from give gives goes have here how however into item items keep kind know larger latest least list main makes
matter matters means more most much name named names need needed needs next oldest once only other outside over paragraph paragraphs part parts
possible project reason said says section sentence sentences several shows show shown similar single some source sources stand stands start starts
step steps story stories than that their them then there these they things this those three through today together topic under understand understands
used uses using very want wants ways well were what when where whether which while whom whose will with without word words work works would
write years""".split())


def _terms(text: str) -> list[str]:
    """The words of a text, with the endings off, so that "filters" finds "filter" and "publishing" finds "published"."""
    return [re.sub(r"(ings?|ed|es|s)$", "", w) if len(w) > 4 else w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 2]


TEST_FILE = re.compile(r"\.(spec|test)\.|(^|/)(tests?|__tests__)/|(^|/)test_", re.I)


def _elsewhere(ev: Evidence) -> Callable[[Item], bool]:
    """Is an item from a document that never names the feature? Such a document of another feature is often collected with it.
    Its texts stay usable, but come after fitting ones from documents that do. A requirement counts like the documents it cites."""
    def plain(text: str) -> str:
        return re.sub(r"[^a-z0-9]", "", text.lower())

    name = plain(ev.feature.get("name") or "")
    naming: set[str] = set()
    if len(name) >= 4:
        naming = {i.id.split("#")[0] for i in ev.items.values() if i.pool in ("SNIP", "CODE") and name in plain(f"{i.title} {i.text}")}

    def elsewhere(i: Item) -> bool:
        if not naming or i.pool not in ("SNIP", "CODE", "REQ"):
            return False
        cites = (i.meta.get("req") or {}).get("citations") or [] if i.pool == "REQ" else [i.id]
        return bool(cites) and name not in plain(i.text) and not any(str(c).split("#")[0] in naming for c in cites)
    return elsewhere


def _relevance(items: list[Item], focus: str) -> Callable[[Item], float]:
    """How well an item fits `focus` (BM25): a rare word counts more than one that is everywhere, and a long text does not win
    because it is long."""
    want = {t for w in re.findall(r"[a-z0-9]+", focus.lower()) if len(w) > 2 and w not in HOW_TO_WRITE for t in _terms(w)}
    words = {i.id: Counter(_terms(f"{i.title} {i.title} {i.text}")) for i in items}
    n = len(items) or 1
    have = Counter(t for c in words.values() for t in want & c.keys())
    rare = {t: math.log(1 + (n - k + 0.5) / (k + 0.5)) for t, k in have.items()}
    size = {iid: sum(c.values()) for iid, c in words.items()}
    usual = sum(size.values()) / n or 1

    def score(i: Item) -> float:
        c, long = words[i.id], 0.4 + 0.8 * size[i.id] / usual
        return sum(rare[t] * c[t] * 2.2 / (c[t] + long) for t in rare.keys() & c.keys())
    return score


def add_analysis(items: dict[str, Item], a: Analysis) -> None:
    """What step 11 found: endpoints, data models and repositories."""
    for e in a.endpoints:
        eid = f"API:{e['method']} {e['path']}"
        items.setdefault(eid, Item(eid, "API", f"{e['method']} {e['path']}",
                                   f"{e['method']} {e['path']} is implemented in {e['repo']} {e['file']} line {e['line']} "
                                   f"({e['framework']}). Responses seen: {', '.join(e.get('statuses', []))}. "
                                   f"Handler: {e['handler']}",
                                   f"{e['method']} {e['path']}, {e['repo'].split('/')[-1]} {e['file']}:{e['line']}",
                                   meta=e))
    for x in openapi.described(a):
        eid = f"API:{x['method']} {x['path']}"
        items.setdefault(eid, Item(eid, "API", f"{x['method']} {x['path']}",
                                   f"{x['method']} {x['path']} ({x['postman']}) is described in the Swagger file. It was not checked against code. "
                                   f"Responses described: {', '.join(x['responses']) or 'none'}.",
                                   f"{x['method']} {x['path']}, Swagger file", meta=x))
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
            if s.get("ocr"):
                where += " (read from a scan)"
            items[s["id"]] = Item(s["id"], pool, f"{d.title}{where}", s["text"], f"{s['id']}: {d.title}{where}",
                                  meta={"doc": d.title, "kind": d.kind})
    add_decisions(db, items, fid, rf)
    a = db.scalar(select(Analysis).where(Analysis.run_id == run_id, Analysis.feature_id == fid))
    if a:
        add_analysis(items, a)
    return Evidence(feature=feature, items=items, requirements=rf["requirements"], analysis=a)


def add_decisions(db, items: dict[str, Item], fid: str, rf: dict) -> None:
    """Conflicts decided at Gate B by preferring one requirement: the writer must follow the decision, not the sources.

    The sources still say both values, and the general rule is to report both sides of a conflict. So the kept
    requirement says it was decided, and every source passage that backs only the rejected version says that it was
    overruled, with the wording that is right."""
    decided = [c for c in rf.get("conflicts", []) if c.get("resolution") == "prefer" and c.get("prefer")]
    if not decided:
        return
    ids = {r for c in decided for r in c.get("requirements", [])}
    rows = {r.req_id: r for r in db.scalars(select(Requirement).where(Requirement.feature_id == fid, Requirement.req_id.in_(ids)))}
    for c in decided:
        keep = rows.get(c["prefer"])
        lost = [rows[r] for r in c.get("requirements", []) if r != c["prefer"] and r in rows]
        if keep is None or not lost:
            continue
        if (k := items.get(f"REQ:{keep.req_id}")) is not None:
            k.text += (" Decided at Gate B: this is correct, and " + "; ".join(f"{r.req_id} (\u201c{r.statement}\u201d)" for r in lost)
                       + " was rejected. Do not state the rejected version.")
        kept = set(keep.citations or [])
        for r in lost:
            for cid in set(r.citations or []) - kept:
                if (i := items.get(cid)) is not None and i.pool in ("SNIP", "CODE"):
                    i.text += (f" [Overruled at Gate B: \u201c{r.statement}\u201d was rejected. "
                               f"The decided requirement is {keep.req_id}: \u201c{keep.statement}\u201d.]")


def add_doc_sections(ev: Evidence, code: str, version: DocumentVersion) -> None:
    for s in version.content.get("sections", []):
        text = " ".join(b.get("text", "") for b in s.get("blocks", []) if b.get("type") in ("para", "bullet", "step")
                        and b.get("text") != "UNKNOWN")
        if s.get("llm"):
            text = " ".join([text, *("; ".join(f"{h}: {c}" for h, c in zip(b["headers"], r) if c != "Not documented") + "." for b in s.get("blocks", []) if b.get("type") == "table" for r in b["rows"])]).strip()
        if text:
            iid = f"DOC:{code}/{s['key']}"
            ev.items[iid] = Item(iid, "DOC", f"{version.title}, {s['title']}", text[:3000],
                                 f"{version.title}, section '{s['title']}'",
                                 meta={"document": code, "llm": bool(s.get("llm")), "repos": (version.content.get("inputs") or {}).get("repos")})


def pick(ev: Evidence, pools: list[str], focus: str, budget: int, must: list[str] | None = None) -> list[dict]:
    """Pick evidence: pools in priority order, most relevant to `focus` first, within budget.

    The result is returned in evidence order, not in order of relevance, so calls that use the same evidence start
    with the same text. A local model then reads that text once and reuses it for every section."""
    chosen, used = [], 0
    for iid in must or []:
        if iid in ev.items:
            chosen.append(ev.items[iid])
            used += len(ev.items[iid].text)
    score, elsewhere = _relevance(ev.pool(*pools), focus), _elsewhere(ev)

    def order(i: Item) -> tuple[int, float]:        # fits and is about the feature, fits, does not fit
        fit = score(i) * (0.5 if i.pool == "CODE" and TEST_FILE.search(i.title) else 1)
        return (2 + elsewhere(i) if fit <= 0 else int(elsewhere(i))), -fit

    rank = {i.id: order(i) for i in ev.pool(*pools) if i not in chosen and len(i.text.strip()) > 12}
    ranked = {p: sorted((i for i in ev.pool(p) if i.id in rank), key=lambda i: rank[i.id]) for p in pools}
    share = (budget - used) // max(1, sum(1 for c in ranked.values() if c))
    taken = {i.id for i in chosen}
    texts = {" ".join(i.text.split()).lower() for i in chosen}      # the same text in two documents is sent once
    mine: Counter[str] = Counter()
    # First a fair share for every kind, then what is left, in order of priority. Other features' texts only fill what is free then.
    for limit, groups in ((share, (0,)), (share, (0, 2)), (None, (0,)), (None, (0, 1, 2, 3))):
        for p in pools:
            for i in ranked[p]:
                n = len(i.text) + len(i.title) + 30
                if rank[i.id][0] not in groups or i.id in taken or used + n > budget or (limit is not None and mine[p] + n > limit):
                    continue
                if (text := " ".join(i.text.split()).lower()) in texts:
                    continue
                texts.add(text)
                chosen.append(i)
                taken.add(i.id)
                used += n
                mine[p] += n
    ids = {i.id for i in chosen}
    return [{"id": i.id, "title": i.title, "text": i.text} for i in ev.items.values() if i.id in ids]
