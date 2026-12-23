"""A deterministic stand-in model for tests and the sandbox demo server.

It reads SOURCES from the prompt and answers like a careful model would: requirement sentences are copied
from the snippets they cite, and values that differ between snippets are reported as conflicts.
"""
from __future__ import annotations

import json
import re

GOOD_PROBE = json.dumps({"answers": [
    {"question_id": "q_answerable", "statement": "Event Hub was first released in Q7.", "citations": ["S1"], "confidence": "high"},
    {"question_id": "q_unanswerable", "statement": "UNKNOWN", "citations": [], "confidence": "none"},
], "open_questions": ["Which database does Event Hub use?"]})

REQ_WORDS = re.compile(r"\b(must|shall|should|will|cannot|can't|only)\b", re.I)


def sources_of(user: str) -> list[dict]:
    m = re.search(r"SOURCES[^\n]*:\n(.*?)\n\n(?:OUTPUT_SCHEMA|TOOLS|INPUTS):", user, re.S)
    return json.loads(m.group(1)) if m else []


def _sentences(text: str) -> list[str]:
    out = []
    for line in text.splitlines():
        line = re.sub(r"^\s*[-*]\s*", "", line).strip()
        out.extend(s.strip() for s in re.split(r"(?<=[.!?])\s+", line) if s.strip())
    return out


def extract(user: str) -> str:
    reqs = []
    for s in sources_of(user):
        for sent in _sentences(s["text"]):
            if REQ_WORDS.search(sent) and len(sent.split()) >= 4:
                typ = "non_functional" if re.search(r"\b(seconds?|minutes?|ms|load)\b", sent) else "functional"
                if sent.lower().startswith("only"):
                    typ = "constraint"
                reqs.append({"statement": sent.rstrip("."), "type": typ, "citations": [s["id"]],
                             "evidence_quote": sent.rstrip("."), "acceptance_criteria": [], "confidence": "high"})
    return json.dumps({"requirements": reqs, "open_questions": []})


def _shape(text: str) -> str:
    return re.sub(r"\d+", "#", text.split(" [from")[0].lower())


def consolidate(user: str) -> str:
    cands = sources_of(user)
    by_shape: dict[str, list[dict]] = {}
    for c in cands:
        by_shape.setdefault(_shape(c["text"]), []).append(c)
    groups, conflicts = [], []
    for members in by_shape.values():
        texts = {m["text"].split(" [from")[0].lower() for m in members}
        if len(texts) == 1:
            groups.append({"representative": members[0]["id"], "members": [m["id"] for m in members]})
        else:
            distinct: dict[str, list[str]] = {}
            for m in members:
                distinct.setdefault(m["text"].split(" [from")[0].lower(), []).append(m["id"])
            for ids in distinct.values():
                groups.append({"representative": ids[0], "members": ids})
            conflicts.append({"statement": "These candidates give different values for the same requirement.",
                              "citations": [ids[0] for ids in distinct.values()], "confidence": "high"})
    q = ["Which of the conflicting values is correct?"] if conflicts else []
    return json.dumps({"groups": groups, "conflicts": conflicts, "open_questions": q})


def inputs_of(user: str) -> dict:
    m = re.search(r"INPUTS:\n(.*?)(?:\n\n(?:SOURCES|TOOLS)|\Z)", user, re.S)
    return json.loads(m.group(1)) if m else {}


ORDER = {"REQ": 0, "D": 1, "DOC": 2, "API": 3, "MODEL": 4, "REPO": 5, "K": 6}


def _prefix(sid: str) -> str:
    return sid.split(":")[0] if ":" in sid else re.match(r"[A-Z]+", sid).group(0)


def section(user: str) -> str:
    srcs = sorted(sources_of(user), key=lambda s: ORDER.get(_prefix(s["id"]), 9))
    sec = inputs_of(user).get("section", {})
    kind = "step" if sec.get("key") == "tasks" else ("bullet" if sec.get("key") in ("users", "capabilities", "modules") else "paragraph")
    paras = []
    for src in srcs[:3]:
        first = next((x for x in _sentences(src["text"]) if len(x.split()) >= 4), None)
        if first:
            paras.append({"kind": kind, "statement": first[:300].rstrip(".") + ".", "citations": [src["id"]],
                          "confidence": "high"})
    if not paras:
        paras = [{"kind": "paragraph", "statement": "UNKNOWN", "citations": [], "confidence": "none"}]
    return json.dumps({"paragraphs": paras, **(graph(srcs) if "diagram" in inputs_of(user) else {}), **(rows(srcs, inputs_of(user)["table"]["columns"]) if "table" in inputs_of(user) else {}), "open_questions": []})


def graph(srcs: list[dict]) -> dict:
    """A chain through the first sources."""
    use = srcs[:3]
    kinds = ["person", "screen", "service", "data"]
    nodes = [{"id": f"x{i}", "label": " ".join(re.findall(r"[A-Za-z]+", (use[i - 1] if i else use[0])["title"])[:4]) or f"Part {'ABCD'[i]}", "type": kinds[i]}
             for i in range(len(use) + 1)] if use else []
    edges = [{"from": f"x{i}", "to": f"x{i + 1}", "statement": "passes the request on", "citations": [s["id"]]} for i, s in enumerate(use)]
    return {"nodes": nodes, "edges": edges}


def rows(srcs: list[dict], columns: list[str]) -> dict:
    return {"rows": [{"cells": [s["title"][:60], *["Not documented"] * (len(columns) - 1)], "citations": [s["id"]]} for s in srcs[:2]]}


def whole(user: str) -> str:
    srcs = sorted(sources_of(user), key=lambda s: ORDER.get(_prefix(s["id"]), 9))
    out = []
    for sec in inputs_of(user)["sections"]:
        src = srcs[len(out) % len(srcs)]
        first = next((x for x in _sentences(src["text"]) if len(x.split()) >= 3), src["text"][:200])
        out.append({"key": sec["key"], "paragraphs": [{"kind": "paragraph", "statement": first[:300].rstrip(".") + ".", "citations": [src["id"]], "confidence": "high"}],
                    **(graph(srcs) if sec.get("diagram") else {}), **(rows(srcs, sec["table"]["columns"]) if sec.get("table") else {})})
    return json.dumps({"sections": out, "open_questions": []})


def _w(t: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]+", t.lower()) if len(w) > 4}


def gap(user: str) -> str:
    srcs = sources_of(user)
    code = [s for s in srcs if s["id"][0] in "KG"]
    texts = {s["id"]: s["text"] for s in srcs}
    items = []
    for rid in inputs_of(user).get("requirements", []):
        r = {"id": rid, "statement": texts[rid]}
        rw = _w(r["statement"])
        best = max(code, key=lambda s: len(rw & _w(s["text"])), default=None)
        if best and len(rw & _w(best["text"])) >= 2:
            line = max((ln.strip() for ln in best["text"].splitlines() if len(ln.split()) >= 3),
                       key=lambda ln: len(rw & _w(ln)), default="")
            nums_req = set(re.findall(r"\d+", r["statement"]))
            partial = bool(nums_req) and not nums_req <= set(re.findall(r"\d+", best["text"]))
            items.append({"id": r["id"], "result": "partial" if partial else "implemented",
                          "why": ("The code handles this, but not with the required value." if partial else
                                        "The code handles this."),
                          "code": [best["id"]], "quote": line})
        else:
            items.append({"id": r["id"], "result": "not_found", "why": "No analysed code relates to this requirement.", "code": [], "quote": ""})
    return json.dumps({"items": items})


KIND_WORDS = {"portal": "frontend", "gateway": "gateway", "service": "backend", "cassandra": "data", "learners": "user"}


def connections(user: str) -> str:
    """'X calls Y.' and 'X stores ... in Y.'"""
    kind = lambda n: next((k for w, k in KIND_WORDS.items() if w in n.lower()), "other")  # noqa: E731
    out = []
    for s in sources_of(user):
        for sent in _sentences(s["text"]):
            m = re.match(r"(?:The )?(.+?) (calls|use|stores \w+ in) (?:the )?(.+?)\.?$", sent)
            if m:
                a, verb, b = m.groups()
                out.append({"from": a, "from_kind": kind(a), "to": b, "to_kind": kind(b), "label": verb, "statement": sent,
                            "citations": [s["id"]], "evidence_quote": sent})
    return json.dumps({"connections": out})


def respond(system: str, user: str) -> str:
    if system.startswith("You rephrase facts"):          # the assistant's phrasing: the same facts, marked, so a test can see it was used
        facts = json.loads(user.split("Facts (JSON):\n", 1)[1])
        return json.dumps({"text": f"Phrased: {facts['answer']}"})
    if "TASK: List every connection" in system:
        return connections(user)
    if "TASK: Write the document" in system:
        return whole(user)
    if "TASK: Write the section" in system:
        return section(user)
    if "TASK: For each requirement id in INPUTS.requirements" in system:
        return gap(user)
    if "TASK: From SOURCES, list every requirement" in system:
        return extract(user)
    if "TASK: Group candidate requirements" in system:
        return consolidate(user)
    return GOOD_PROBE
