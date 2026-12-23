"""Search in a project's knowledge: documents of its docs site, decisions and meeting notes.

Only the projects the person may open are searched, and they are chosen before anything is read (tenant and project filter
first). Text found here is data written by people or tools: it is quoted, marked as untrusted, and never followed as an
instruction (red-team 14).
"""
from __future__ import annotations

import re

from sqlalchemy import select

from app.api import site
from app.assistant.capabilities import Ask, Capability, Result, register
from app.assistant.help_kb import tokens
from app.delivery.models import DiDecision, DiMeeting
from app.models import Workspace

_FENCE = re.compile(r"```.*?```", re.S)


def _sections(md: str) -> list[tuple[str, str]]:
    return [(h or "", t) for h, t in site.sections_of(_FENCE.sub("", md or ""))]


def of_project(db, ws: Workspace, approved: bool) -> list[dict]:
    """The passages of one project: document sections (approved versions, or what the team sees), decisions, meeting notes."""
    pid, out = ws.id, []
    for p in site._pages(db, pid, approved, site.D.markdown):
        for heading, text in _sections(p.markdown):
            out.append({"project": ws.name, "kind": "document", "title": f"{p.title}: {heading}" if heading else p.title, "text": text,
                        "link": f"#ws-{pid}/docs/{p.master_id or p.feature_id}/{p.doc_key or p.code}"})
    for d in db.scalars(select(DiDecision).where(DiDecision.project_id == pid)):
        out.append({"project": ws.name, "kind": "decision", "title": f"Decision #{d.number}: {d.title}", "text": f"{d.summary} {d.reason or ''}",
                    "link": f"#ws-{pid}/delivery/decisions"})
    for m in db.scalars(select(DiMeeting).where(DiMeeting.project_id == pid)):
        out.append({"project": ws.name, "kind": "meeting", "title": f"Meeting: {m.title}", "text": m.notes or "", "link": f"#ws-{pid}/delivery/meetings"})
    return out


def passages(a: Ask, projects: list[str], limit: int = 800) -> list[dict]:
    """Every passage the person may read in these projects: document sections, decisions, meeting notes (tenant and project first)."""
    out = []
    for pid in projects:
        ws = a.db.get(Workspace, pid)
        if ws is None or ws.tenant_id != a.tenant_id:      # never another organisation, whatever was asked
            continue
        out += of_project(a.db, ws, "see" not in a.may if pid == a.project_id else True)
        if len(out) >= limit:
            break
    return out[:limit]


async def warm(c, project_id: str) -> int:
    """Embed the passages of a project now, after its documents were published, so the first question does not wait for them.
    The vectors go to the disk store of app/assistant/embed.py. Returns how many passages were embedded (0: off or no model)."""
    from app.assistant import embed, policy
    with c.session_factory() as db:
        ws = db.get(Workspace, project_id)
        if ws is None or not policy.value(db, ws.tenant_id, None, "assistant.embeddings"):
            return 0
        every = {(p["title"], p["text"]): p for approved in (True, False) for p in of_project(db, ws, approved) if p["text"].strip() or p["title"].strip()}
    ps = list(every.values())
    if not ps:
        return 0
    try:
        vecs = await embed_passages(embed.embedder(c.settings), ps)
    except Exception:      # noqa: BLE001  never let a warm-up fail the publishing it follows
        return 0
    return len(ps) if vecs else 0


def _want(q: str) -> set[str]:
    return set(tokens(q)) - {"document", "doc", "search", "find", "say", "says", "about", "knowledge", "mention", "written"}


def lexical(want: set[str], p: dict) -> int:
    bag = tokens(f"{p['title']} {p['title']} {p['text']}")
    score = sum(min(bag.count(w), 5) for w in want)
    return score if score and len(want & set(bag)) >= max(1, len(want) // 2) else 0


def search(a: Ask, q: str, projects: list[str], n: int = 6) -> list[dict]:
    """By words (always)."""
    want = _want(q)
    if not want:
        return []
    hits = [{"score": s, **p, "text": p["text"][:400]} for p in passages(a, projects) if (s := lexical(want, p))]
    hits.sort(key=lambda h: -h["score"])
    return hits[:n]


async def search_meaning(a: Ask, q: str, projects: list[str], n: int = 6) -> tuple[list[dict], str]:
    """By words and by meaning (local embeddings), merged; by words alone when the embedding model is off or does not answer."""
    from app.assistant import embed, policy
    if not policy.value(a.db, a.tenant_id, None, "assistant.embeddings"):
        return search(a, q, projects, n), "words"
    every = [p for p in passages(a, projects) if p["text"].strip() or p["title"].strip()]
    if not every:
        return [], "words"
    e = embed.embedder(a.settings)
    vecs = await embed_passages(e, every)
    qv = await e.vectors([q], prefix="search_query: ") if vecs is not None else None
    if not vecs or not qv:
        return search(a, q, projects, n), "words"
    want = _want(q)
    lex = [lexical(want, p) if want else 0 for p in every]
    top_lex = max(lex) or 1
    hits = []
    for p, v, s in zip(every, vecs, lex):
        m = max(0.0, min(1.0, (embed.cosine(qv[0], v) - 0.45) / 0.3))     # passages: the related ones sit above 0.45
        score = 0.55 * m + 0.45 * (s / top_lex)
        if s or m >= 0.35:
            hits.append({"score": round(score, 3), "meaning": round(m, 2), **p, "text": p["text"][:400]})
    hits.sort(key=lambda h: -h["score"])
    return hits[:n], "words and meaning"


async def embed_passages(e, ps: list[dict]):
    return await e.vectors([f"{p['title']}\n{p['text'][:1500]}" for p in ps], prefix="search_document: ")


async def _knowledge(a: Ask) -> Result:
    projects = [a.project_id] if a.project_id else sorted(a.visible)
    q = re.sub(r"^(search|find|look up|what do|what does|where do|where does)\b", "", a.text, flags=re.I)
    hits, how = await search_meaning(a, q, projects)
    if not hits:
        return Result("I found nothing about that in the documents, decisions and meeting notes you can open.", outcome="answered")
    return Result(f"I found {len(hits)} passage(s). They are quoted from documents and notes, as written there:",
                  rows=[{"project": h["project"], "where": h["title"], "passage": h["text"]} for h in hits], columns=["project", "where", "passage"],
                  sources=[{"title": h["title"], "link": h["link"], "kind": h["kind"]} for h in hits], untrusted=True,
                  definition=f"Search by {how} in the docs site (approved versions for readers), decisions and meeting notes of the projects you may open."
                             + (" Meaning comes from a local embedding model." if how != "words" else ""),
                  limitations=["Passages are shown as written; they are not checked by the assistant."])


register(Capability("knowledge.search", "Search documents, decisions and meeting notes", "knowledge", None, None, "internal", "read",
                    (r"\b(search|find|look up)\b(?!.*\b(guide|manual|hld|lld|srs)\b)", r"\b(similar|lessons?|occurred previously|previously|before)\b", r"\bwhy (was|were|did)\b", r"\bregarding\b", r"\bwhat (do|does) (the|our) (docs?|documents?|hld|lld|srs|notes?|decisions?)\b",
                     r"\b(mentioned|written|documented|decided) (about|in)\b", r"\bwhere (is|are) .* (documented|described)\b"),
                    _knowledge, needs_project=False, weight=1.1, suggestions=("Search the documents for \"payment\"",),
                    description="Search in documents, decisions and meeting notes: why something happened, what was decided, lessons learned",
                    examples=("Why was this feature delayed?", "Have we implemented similar functionality?", "Which integration issues occurred previously?",
                              "What were the lessons learned from the previous release?", "What decisions were made regarding this integration?",
                              "Have we implemented something similar before?", "Search the meeting notes for payment")))
