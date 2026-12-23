"""GAP analysis: is each approved requirement in the code? An optional check of one feature at a time, at the end.

It is not a step: nothing waits for it. The code comes from the repositories and branches chosen for it, or from step 11.
Its results become the "Implementation" column of the feature's SDD, as a new draft (pipeline/gap_sdd.py). It works in two parts.

1. Words (no model, immediate): the words of a requirement are looked up in the feature's code. A requirement with no
   matching code is reported as such, marked as a comparison of words: the code may use other names.
2. The model, when a person asks for it: the best code parts of each requirement, the most important
   requirements first, as many as the person chose. "Implemented" and "partly implemented" count only when the quoted code
   exists; otherwise the result is lowered to "cannot verify".

Each model result keeps a fingerprint of the requirement and of the code it was compared with, so a later check asks
again only for what changed.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from collections import defaultdict
from dataclasses import dataclass, field
from typing import NamedTuple

from app.domain import docbuild
from app.domain.evidence import Evidence, Item
from app.prompts.guard import literals

PROMPT = "gap.classify"
CODE_POOLS = ("CODE", "API", "MODEL")
PARTS = 5               # code parts for one requirement
LINES, STEP = 10, 5     # a part is ten lines; the next one starts five lines further
PART_CHARS = 900        # of very long lines
BATCH = 4               # requirements in one request
BATCH_CHARS = 6000      # code in one request
CHECKED = ("implemented", "partial", "not_found", "cannot_verify")
_TYPE_ORDER = {"functional": 0, "business": 1, "constraint": 2, "non_functional": 3}

_STOP = frozenset("""
the and for with from that this these those than then when where which while who whom whose will would shall should must can could may might not
are was were been being has have had its their they them there here our your you all any each every other into onto upon also only such more most
able allow allowed allows provide provided provides within without per via using used use uses based case required requirement requirements system
const let var function return import export class public private protected static final void null true false async await new else string number
boolean undefined default extends implements throws throw try catch require module
""".split())


# ------------------------------------------------------------------ words

_SHORT = {"administrator": "admin", "administration": "admin", "authentication": "auth", "authenticate": "auth", "authorization": "auth", "authorize": "auth",
          "configuration": "config", "configure": "config", "identifier": "id", "parameter": "param", "message": "msg", "organisation": "org", "organization": "org"}


def stem(w: str) -> str:
    w = _SHORT.get(w, _SHORT.get(w.rstrip("s"), w))      # the short form is what code uses
    for end, repl in (("ications", "y"), ("ication", "y"), ("ies", "y"), ("ied", "y")):
        if w.endswith(end) and len(w) - len(end) >= 3:
            return (w[:-len(end)] + repl)[:6]
    if w.endswith("s") and not w.endswith("ss") and len(w) > 3:
        w = w[:-1]
    for end in ("ing", "ed", "er"):
        if w.endswith(end) and len(w) - len(end) >= 4:
            w = w[:-len(end)]
            break
    return (w[:-1] if w.endswith("e") and len(w) > 4 else w)[:6]


def stems(text: str) -> set[str]:
    """Words and numbers of a text or of code; camelCase and snake_case names are split."""
    return set(re.findall(r"(?<![\w.])\d{2,}(?![\w.]\d)", text)) | {stem(w) for m in re.findall(r"[A-Z]+(?![a-z])|[A-Za-z][a-z]+", text) if len(w := m.lower()) > 2 and w not in _STOP}


class Part(NamedTuple):
    """Some lines of a code section. What is compared is also what the model is shown."""
    id: str             # the section, as it is cited
    start: int
    end: int


@dataclass
class Match:
    parts: list[Part] = field(default_factory=list)      # best code parts; empty: no code uses these words
    score: float = 0.0
    basis: str = ""                                      # what a model result for it was based on

    @property
    def ids(self) -> list[str]:
        return list(dict.fromkeys(p.id for p in self.parts))


class Code:
    """The feature's code, with an index of its words."""

    def __init__(self, ev: Evidence):
        self.items: dict[str, Item] = {i.id: i for i in ev.pool(*CODE_POOLS)}
        self.common = stems(" ".join(str(ev.feature.get(k) or "") for k in ("name", "label")))   # in every part, so it says nothing
        self.lines = {i.id: i.text.splitlines() or [""] for i in self.items.values()}
        self.index: dict[str, set[Part]] = defaultdict(set)
        self.parts: list[Part] = []
        for i in self.items.values():
            lines, title = self.lines[i.id], stems(i.title)
            words = [stems(ln) for ln in lines]
            for start in range(0, max(1, len(lines) - STEP), STEP):
                p = Part(i.id, start, min(len(lines), start + LINES))
                self.parts.append(p)
                for w in title.union(*words[p.start:p.end]):
                    self.index[w].add(p)

    def text(self, p: Part) -> str:
        return "\n".join(self.lines[p.id][p.start:p.end])[:PART_CHARS]

    def match(self, req: dict) -> Match:
        words = stems(_req_text(req)) - self.common
        n, score, seen = len(self.parts), defaultdict(float), defaultdict(set)
        for w in words:
            found = self.index.get(w, ())
            if n >= 10 and len(found) > 0.5 * n:
                continue
            for p in found:
                score[p] += math.log(1 + n / len(found))
                if not w.isdigit():         # a number helps to find the place, but says nothing about the subject
                    seen[p.id].add(w)
        need = 2 if sum(not w.isdigit() for w in words) > 2 else 1       # in one section of the code, not necessarily on neighbouring lines
        best: list[Part] = []
        for p in sorted((p for p in score if len(seen[p.id]) >= need), key=lambda p: (-score[p], p)):
            if not any(p.id == b.id and p.start < b.end and b.start < p.end for b in best):
                best.append(p)
                if len(best) == PARTS:
                    break
        return Match(best, score[best[0]] if best else 0.0, self.basis(req, best))

    def basis(self, req: dict, parts: list[Part]) -> str:
        return hashlib.sha256(json.dumps([_req_text(req), [(p.id, self.text(p)) for p in parts]]).encode()).hexdigest()[:20]

    def parts_for(self, m: Match) -> list[Part]:
        """What the model is shown when a person asks for a requirement without matching code: what there is to see."""
        if m.parts:
            return m.parts
        short = [p for p in self.parts if self.items[p.id].pool != "CODE"][:12]
        return short or self.parts[:PARTS]


def _req_text(r: dict) -> str:
    return " ".join([r["statement"], *(a["statement"] for a in r.get("acceptance_criteria") or [])])


# ------------------------------------------------------------------ requests to the model

@dataclass
class Batch:
    reqs: list[dict]
    parts: list[Part]


def _shown(parts: list[Part], code: Code) -> dict[str, str]:
    """The text of each section, with its parts in order and the lines between them marked as left out."""
    lines: dict[str, set[int]] = defaultdict(set)
    for p in parts:
        lines[p.id].update(range(p.start, p.end))
    out = {}
    for cid, keep in lines.items():
        rows, last = [], -1
        for k in sorted(keep):
            rows += ["…"] if k != last + 1 else []
            rows.append(code.lines[cid][k][:PART_CHARS])
            last = k
        out[cid] = "\n".join(rows)
    return out


def batches(reqs: list[dict], code: Code, matches: dict[str, Match]) -> list[Batch]:
    """Requirements about the same code share a request, so that code is read once."""
    out: list[Batch] = []
    for r in reqs:
        parts = code.parts_for(matches[r["req_id"]])
        fits = [(sum(map(len, _shown(b.parts, code).values())), b) for b in out[-12:] if len(b.reqs) < BATCH]
        grown = [(sum(map(len, _shown([*b.parts, *parts], code).values())), n, b) for n, b in fits]
        best = min(((size - n, i) for i, (size, n, _) in enumerate(grown) if size <= BATCH_CHARS), default=None)     # least new code to read
        if best is None:
            out.append(Batch([r], list(parts)))
        else:
            b = grown[best[1]][2]
            b.reqs.append(r)
            b.parts += [p for p in parts if p not in b.parts]
    return out


def sources(b: Batch, code: Code) -> list[dict]:
    return [{"id": cid, "title": code.items[cid].title, "text": text} for cid, text in _shown(b.parts, code).items()] + \
           [{"id": f"REQ:{r['req_id']}", "title": r["req_id"], "text": _req_text(r)[:900]} for r in b.reqs]


def _norm(t: str) -> str:
    t = re.sub(r"\\[nrt]", " ", t).replace('\\"', '"')       # models often write a line break or quotation mark inside a quote as \\n or \\"
    return re.sub(r"\s+", " ", t).strip().strip(".,;:\"'`").casefold()


def accept(raw: dict | None, rid: str, srcs: list[dict]) -> dict:
    """One answer of the model, checked against what it was shown. A bad answer costs its own result, not the request."""
    if raw is None:
        return {"classification": "cannot_verify", "statement": "The model gave no usable answer for this requirement.",
                "citations": [rid], "evidence_quote": "", "confidence": "low", "verified": True}
    texts = {s["id"]: _norm(s["text"]) for s in srcs}
    code = [c for c in dict.fromkeys(raw["code"]) if c in texts and not c.startswith("REQ:")]
    result, why, verified = raw["result"], raw["why"].strip(), True
    unsure = not why
    why = why or "The model gave no reason. Look at the code before you rely on this result."
    said = raw["quote"].strip()
    if len(said) > 1 and said[0] == said[-1] and said[0] in "\"'`":      # the model put the line itself in quotation marks
        said = said[1:-1].strip()
    quote = _norm(said)
    if not any(said in s["text"] for s in srcs):
        said = said.replace("\\n", "\n").replace('\\"', '"')
    if result in ("implemented", "partial"):
        # the right code under another id is still the right code
        holds = [c for c in code if quote in texts[c]] or [c for c, t in texts.items() if not c.startswith("REQ:") and quote in t]
        if len(quote) < 8 or not holds:
            result, verified = "cannot_verify", False
        else:
            code = [holds[0], *(c for c in code if c != holds[0])]
    seen = " ".join(texts[c] for c in (rid, *code)) + " " + " ".join(s["title"].casefold() for s in srcs if s["id"] in code)
    if any(_norm(x) not in seen for x in literals(why)):
        why = "See the quoted code. The model's explanation named a value that is not in it, so it is left out." if verified and code \
            else "The model's explanation named a value that is not in the code, so it is left out."
    return {"classification": result, "statement": why, "citations": [rid, *code], "evidence_quote": said if verified and code else "",
            "confidence": "medium" if verified and not unsure else "low", "verified": verified}


# ------------------------------------------------------------------ state of a feature

def merged(reqs: list[dict], code: Code, matches: dict[str, Match], stored: dict) -> list[dict]:
    """Every requirement with its current result: the model's when it is still valid, else what the words say."""
    out = []
    for r in reqs:
        rid, m, s = f"REQ:{r['req_id']}", matches[r["req_id"]], stored.get(r["req_id"]) or {}
        res, changed = s.get("result"), False
        if res and s.get("basis") != m.basis:
            res, changed = None, True
        if res:
            item = {**res, "method": "model", "model": s.get("model")}
        elif m.parts:
            item = {"classification": "unchecked", "method": None, "model": None, "citations": [rid, *m.ids], "evidence_quote": "", "confidence": "low",
                    "verified": True, "statement": "The requirement or its code changed since the last check." if changed
                    else "Code with the same words exists. The model has not compared them yet."}
        else:
            item = {"classification": "not_found", "method": "words", "model": None, "citations": [rid], "evidence_quote": "", "confidence": "low",
                    "verified": True, "statement": "No analysed code uses the words of this requirement. This is a comparison of words only; the code may use other names."}
        ov = s.get("override")
        out.append({"requirement": rid, "text": r["statement"], "type": r["type"], "changed": changed,
                    "override": ov if ov and ov.get("text") == r["statement"] else None, "score": m.score, **item})
    return out


def waiting(items: list[dict]) -> list[str]:
    """Requirements the model has still to look at, the most important first."""
    todo = [i for i in items if i["classification"] == "unchecked" and not i["override"] and not i.get("dismissed")]
    todo.sort(key=lambda i: (_TYPE_ORDER.get(i["type"], 9), -i["score"], i["requirement"]))
    return [i["requirement"].removeprefix("REQ:") for i in todo]


def counts(items: list[dict]) -> dict[str, int]:
    out = {k: 0 for k in (*CHECKED, "unchecked")}
    items = [i for i in items if not i.get("dismissed")]      # a dismissed result is counted on its own (tickets.actions)
    for i in items:
        out[docbuild.effective_class(i)] += 1
    out["by_words"] = sum(1 for i in items if i["method"] == "words" and not i["override"])
    return out


def report(title: str, items: list[dict], ev: Evidence, req_version: int, code_from: str, ui: dict | None = None) -> str:
    """`ui`: what the analysis saw on the running portal (GapCheck.ui)."""
    from app.domain import ui_check
    n = counts(items)
    sec = docbuild.j_sections(items, [])
    notes = [docbuild.para(f"The model compares a requirement with the {PARTS} parts of the code, ten lines each, that share the most words with it, not with all the code. "
                           "A quoted line exists, but it can be misread. Use the results as a list to check, not as proof.")]
    notes += [docbuild.para(f"{n['by_words']} of the results 'not found' come from a comparison of words, without the model. The code may use other names.")] \
        if n["by_words"] else []
    notes.append(docbuild.para(ui_check.gap_note(ui)))
    screens = ui_check.gap_table(items, ui) if ui and ui.get("used") else []
    content = {"sections": [{"key": "summary", "title": "Summary", "blocks": sec["summary"] + notes},
                            {"key": "table", "title": "Requirement by requirement", "blocks": sec["table"]},
                            *([{"key": "screens", "title": "What the running portal shows", "blocks": screens}] if screens else [])],
               "provenance": f"Compared with version {req_version} of the approved requirements and the code of {code_from}."}
    content["citation_labels"] = {c: ev.items[c].label if c in ev.items else c for c in docbuild.citations_of(content)}
    return docbuild.render(title, content)
