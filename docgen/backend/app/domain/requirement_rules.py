"""Step 9, quick mode: lists requirements by rules, without a language model.

A local model on a CPU needs minutes for a few pages, so a feature with hundreds of sources takes hours. The rules read
the same sources in seconds. They pick sentences that state a requirement ("must", "should", "as a user I want …",
acceptance criteria) and never rewrite them, so every requirement is an exact quote of its source.

What the rules cannot do: understand a requirement that is only implied, or see that two differently worded sentences
mean the same. The thorough mode, which uses the model, is for that.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict

from app.imports.parser import canon_name

FORMAL = {"brd", "frs", "srs", "prd", "epic"}
_NOT_REQUIREMENTS = re.compile(r"telemetry|sign[ -]?off|deployment|release notes|\bminutes\b|meeting|retrospective|test (case|report|plan)", re.I)
_CODE_FILE = re.compile(r"\.(py|js|ts|java|sql|sh|json|ya?ml|xml|log|csv|html?)$", re.I)
_DEFECT = re.compile(r"steps? to (re-?)?(produce|create)|actual (result|behaviou?r)|\bobserved\b.{0,40}\bissue|expected (result|behaviou?r)|\bexpected\s*:"
                     r"|\b(not|isn't|is|are) (working|getting|coming|reflecting|syncing)\b|\bstill (showing|displaying)|\bissues? (with|in|on|when)\b|\bmismatch"
                     r"|\bthrowing\b|\btaking (more )?time\b|\bwrong(ly)?\b", re.I)
_AS_BUILT = re.compile(r"as[- ]built", re.I)
_TODAY = re.compile(r"^(in the (current|existing)|currently|at present|as of now|today)\b", re.I)
_MARKUP = re.compile(r"[|`]|\*\*|^#|[{}<>]|=>|^verify\b|\bis (defined as|the (capability|ease|ability) )", re.I)
_OWN_ID = re.compile(r"^[A-Z]{1,6}[-_ ]?[\w-]*\d+\s*[:.)-]?\s+")     # "FR-18: …", "EVE_KT_BR1_FR1 …"

_STRONG = re.compile(r"\b(must|shall|should|needs? to|ha(?:s|ve) to|(?:is|are|be) required to|mandatory|not allowed|only\b.{0,40}\bcan)\b", re.I)
_WEAK = re.compile(r"\b(will|can|cannot|can't|able to|allows?|enables?|ability (?:to|for)|supports?)\b", re.I)
_STORY = re.compile(r"\bas an? .{2,80}?\b(i|we) (want|need|should|would|can|must|shall|will)\b|\bas an? .{2,80}?\bable to\b", re.I | re.S)
_CRITERIA = re.compile(r"acceptance criteria", re.I)
_RULE_HEADING = re.compile(r"requirement|business rule|validation|performance|security|usability|scalab|maintainab|accessib", re.I)
_SKIP_HEADING = re.compile(r"purpose of the document|acronym|abbreviation|revision history|traceab|references|version control|confidential|table of contents|out of scope", re.I)
_NFR = re.compile(r"\b(performance|response time|latency|concurrent|availability|uptime|scalab\w*|secur\w+|encrypt\w*|accessib\w*|usab\w+|maintainab\w*|throughput|wcag|load time|backup)\b", re.I)
_CONSTRAINT = re.compile(r"\b(must not|shall not|should not|shouldn't|cannot|can't|not allowed|only|at least|at most|maximum|minimum|(?:is|are|be) mandatory|limit(?:ed)?|up to|no more than|not exceed)\b", re.I)
_BUSINESS = re.compile(r"\b(objective|goal|business (?:need|value|driver)|stakeholders?|adoption|improve|increase|reduce)\b", re.I)

_BULLET = re.compile(r"^\s*(?:[-*•▪◦●]|\d{1,2}[.)]|[a-z][.)])\s*", re.I)
_SENTENCE = re.compile(r"(?<=[.;!?])\s+(?=[A-Z“\"'(-])|\s+-\s*$")
_WORD = re.compile(r"[a-z0-9]+")
_STOP = set("a an the to of in on for and or is are be will should shall must can able user users as with by that this it its from at when if then which who i want so they their has have system".split())
_VALUE = re.compile(r"\b(\d+(?:\.\d+)?)\s*(%|percent|seconds?|secs?|minutes?|mins?|hours?|hrs?|days?|weeks?|months?|years?|mb|gb|kb|characters?|chars?|words?|users?|times?)(?!\w)", re.I)
_NEGATION = re.compile(r"\b(not|cannot|never|no)\b|n't\b", re.I)


def from_meeting(doc: dict) -> list[dict]:
    """Requirement lines of meeting notes (app/requirements/meeting_rules.py): one section per line, so each requirement cites its line. The
    rules only take lines that say they are a requirement, so they are as strong as a formal document. Its open questions are kept apart:
    meeting_questions."""
    from app.requirements import meeting_rules
    secs = doc["sections"]
    found = meeting_rules.extract("\n".join(" ".join((s["text"] or "").split()) or "-" for s in secs))
    out = []
    for r in found["requirements"]:
        sid = secs[r["line"] - 1]["id"]
        item = _item(r["statement"], sid, "", "high", 0)
        item["type"] = r["type"]
        item["meeting"] = {"line": secs[r["line"] - 1].get("line"), "speaker": r["speaker"], "priority": r["priority"], "kind": r["kind"]}
        item["acceptance_criteria"] = [{"statement": a["text"], "citations": [secs[a["line"] - 1]["id"]], "confidence": "high"}
                                       for a in r["acceptance_criteria"]]
        out.append(item)
    return out


def meeting_questions(doc: dict) -> list[str]:
    from app.requirements import meeting_rules
    secs = doc["sections"]
    found = meeting_rules.extract("\n".join(" ".join((s["text"] or "").split()) or "-" for s in secs))
    def where(line: int) -> str:     # a heading may repeat the meeting's name ("Meeting X 2026-11-14, line 5"): say it once
        h = secs[line - 1]["heading"]
        return h[len(doc["title"]):].lstrip(" ,") if h.startswith(doc["title"]) else h
    return [f"{q['text']} (asked in {doc['title']}, {where(q['line'])})" for q in found["questions"]]


def why_not_read(doc: dict) -> str | None:
    """Sources that describe something else than requirements. Shown to the user, not left out silently."""
    if doc["kind"] == "code" or _CODE_FILE.search(doc["title"]) or doc["doc_type"] in ("test", "api_spec"):
        return "code, test or API file"
    if _NOT_REQUIREMENTS.search(doc["title"]):
        return "telemetry, sign-off or deployment page"
    if doc["kind"] == "jira_issue" and doc["doc_type"] != "epic" and _DEFECT.search(" ".join(s["text"] for s in doc["sections"])):
        return "defect report"
    return None


def units(text: str) -> list[tuple[str, bool]]:
    """Sentences and list items, each an exact piece of the text apart from white space, and whether it is a list item."""
    out, marker = [], False
    for line in text.splitlines():
        body = _BULLET.sub("", line).strip()
        item = marker or body != line.strip()
        marker = bool(re.search(r"(^|\s)-\s*$", line))     # the bullet can end the line before its text
        for part in _SENTENCE.split(body):
            part = " ".join(_BULLET.sub("", (part or "").strip()).split())
            part = re.sub(r"(?<=[.])\s\d{1,3}$", "", part)      # the number of the next table row
            if part:
                out.append((part, item))
    return out


def usable(s: str) -> bool:
    n = len(s.split())
    return 5 <= n <= 70 and not s.endswith("?") and "http" not in s and not _MARKUP.search(s) and not _TODAY.search(s) and sum(ch.isalpha() for ch in s) > len(s) * 0.6


def type_of(s: str, heading: str) -> str:
    if _NFR.search(s) or _NFR.search(heading):
        return "non_functional"
    if _CONSTRAINT.search(s):
        return "constraint"
    if _BUSINESS.search(s) and not _STRONG.search(s):
        return "business"
    return "functional"


def _item(s: str, sid: str, heading: str, confidence: str, rank: int) -> dict:
    return {"statement": s, "type": type_of(s, heading), "citations": [sid], "confidence": confidence, "rank": rank,
            "evidence": [{"snippet": sid, "quote": s}], "acceptance_criteria": []}


def _from_ticket(doc: dict) -> list[dict]:
    """One requirement per story, with its acceptance criteria. The wording is the story's own."""
    main, criteria, title = None, [], None
    for sec in doc["sections"]:
        head, parts = sec["heading"] or "", units(sec["text"])
        if head.startswith("Summary"):
            title = (sec["id"], " ".join(sec["text"].split()))
        in_criteria = bool(_CRITERIA.search(head))
        whole = " ".join(sec["text"].split())
        if main is None and not in_criteria and (m := _STORY.search(whole)):
            s = re.split(r"(?<=[.;])\s|acceptance criteria", whole[m.start():], maxsplit=1, flags=re.I)[0].strip()
            if usable(s):
                main = (sec["id"], s)
        listing = False     # "… the following details:" and then short items
        for p, listed in parts:
            listing = p.endswith(":") or (listing and listed)
            if _CRITERIA.search(p) and len(p.split()) < 6:
                in_criteria = True
            elif listing and listed and main and not _MARKUP.search(p) and not p.endswith(":"):
                criteria.append((sec["id"], p))
            elif usable(p) and (in_criteria or _STRONG.search(p)) and not (main and (p in main[1] or main[1] in p)):
                criteria.append((sec["id"], p))
    if main is None and criteria:
        main = criteria.pop(0)
    if main is None:
        if not title or not usable(title[1]):
            return []
        main = title
    item = _item(main[1], main[0], "", "medium" if main == title else "high", 1)
    seen = {canon_name(main[1])}
    for sid, c in criteria:
        if (k := canon_name(c)) not in seen:
            seen.add(k)
            item["acceptance_criteria"].append({"statement": c, "citations": [sid], "confidence": "high"})
    return [item]


def _from_document(doc: dict) -> list[dict]:
    formal = doc["doc_type"] in FORMAL and not _AS_BUILT.search(doc["title"])
    out = []
    for sec in doc["sections"]:
        head = sec["heading"] or ""
        if _SKIP_HEADING.search(head):
            continue
        owner = None       # "… must show:" followed by a list
        for p, listed in units(sec["text"]):
            if owner and listed and len(p.split()) <= 15 and not (_STRONG.search(p) or _WEAK.search(p)):
                owner["acceptance_criteria"].append({"statement": p, "citations": [sec["id"]], "confidence": "high"})
                continue
            owner = None
            if not usable(p):
                continue
            strong = _STRONG.search(p) or _STORY.search(p)
            if strong or (formal and (_WEAK.search(p) or _RULE_HEADING.search(head) and len(p.split()) > 7)):
                out.append(_item(p, sec["id"], head, "high" if formal and strong else "medium" if formal else "low",
                                 0 if formal and strong else 2 if formal else 3))
                owner = out[-1] if p.endswith(":") else None
    # "The following points are to be considered:" says nothing when no list follows
    return [i for i in out if i["rank"] < 2 or i["acceptance_criteria"] or not i["statement"].endswith(":")]


def _words(s: str) -> frozenset[str]:
    s = _OWN_ID.sub("", s)
    return frozenset(w[:-1] if len(w) > 3 and w.endswith("s") else w for w in _WORD.findall(s.lower()) if w not in _STOP)


def _facts(s: str) -> tuple:
    """Values and negation."""
    s = _OWN_ID.sub("", s)
    return tuple(sorted((v, u.lower().rstrip("s")) for v, u in _VALUE.findall(s))), bool(_NEGATION.search(s))


_TELLING = re.compile(r"\b(all|any|every|only|each|before|after|until|past|upcoming|future|live|draft|completed|previous|next|first|last|mandatory|optional"
                      r"|web|mobile|start|end|create|edit|update|delete|archive|publish|reject|cancel)\w{0,3}\b", re.I)


def _must_match(s: str) -> tuple:
    """What two sentences must share to be one requirement: values, negation, numbers, roles in capitals, telling words."""
    body = _OWN_ID.sub("", s)
    return (*_facts(s), tuple(sorted(re.findall(r"\d+", body))), frozenset(re.findall(r"\b[A-Z]{2,}\b", body)),
            frozenset(w.lower() for w in _TELLING.findall(body)))


def merge(cands: list[dict], threshold: float = 0.8) -> list[list[dict]]:
    """Groups nearly identical sentences. The first of a group (the most reliable source) gives the wording."""
    groups: list[list[dict]] = []
    keys: list[tuple[frozenset, tuple]] = []
    index: dict[str, list[int]] = defaultdict(list)
    exact: dict[str, int] = {}
    for c in cands:
        name = canon_name(c["statement"])
        if name in exact:
            groups[exact[name]].append(c)
            continue
        ws, must = _words(c["statement"]), _must_match(c["statement"])
        shared = Counter(g for w in ws for g in index[w])
        best = max(((n / len(ws | keys[g][0]), -g) for g, n in shared.items() if keys[g][1] == must), default=(0, 0))
        if best[0] >= threshold:
            exact[name] = -best[1]
            groups[-best[1]].append(c)
            continue
        for w in ws:
            index[w].append(len(groups))
        exact[name] = len(groups)
        groups.append([c])
        keys.append((ws, must))
    return groups


def conflicts(reps: list[dict]) -> list[tuple[dict, dict]]:
    """Same sentence, different value or the opposite. Only near-certain cases: each one needs a decision at Gate B."""
    by: dict[frozenset, list[dict]] = defaultdict(list)
    for r in reps:
        s = r["statement"]
        rest = _words(_NEGATION.sub(" ", _VALUE.sub(lambda m: f" {m.group(2).rstrip('s')} ", s)))
        if len(rest) >= 3:
            by[rest].append(r)
    out = []
    for same in by.values():
        for i, a in enumerate(same):
            for b in same[i + 1:]:
                (va, na), (vb, nb) = _facts(a["statement"]), _facts(b["statement"])
                both_rules = _STRONG.search(a["statement"]) and _STRONG.search(b["statement"])
                if (va and vb and va != vb) or (na != nb and both_rules):
                    out.append((a, b))
    # the same limit worded differently: "within 1 hour after a course is completed" against "within 24 hours after the course".
    # Both give a measure of the same kind (a time, a size, a share), most of their other words are the same, and the measures differ.
    seen = {(id(a), id(b)) for a, b in out}
    measured = [(r, _measures(r["statement"]), _words(_VALUE.sub(lambda m: f" {_unit(m.group(2))[0]} ", r["statement"]))) for r in reps]
    measured = [m for m in measured if m[1]]
    for i, (a, ma, wa) in enumerate(measured):
        for b, mb, wb in measured[i + 1:]:
            if (id(a), id(b)) in seen or a.get("citations", [None])[:1] == b.get("citations", [None])[:1]:
                continue
            shared = wa & wb
            kinds = set(ma) & set(mb)
            if kinds and len(shared) >= 4 and len(shared) / len(wa | wb) >= 0.6 and any(ma[k] != mb[k] for k in kinds):
                out.append((a, b))
    return out


_UNITS = {"second": ("time", 1), "sec": ("time", 1), "minute": ("time", 60), "min": ("time", 60), "hour": ("time", 3600), "hr": ("time", 3600),
          "day": ("time", 86400), "week": ("time", 604800), "month": ("time", 2592000), "year": ("time", 31536000),
          "kb": ("size", 1e3), "mb": ("size", 1e6), "gb": ("size", 1e9), "%": ("share", 1), "percent": ("share", 1)}


def _unit(u: str) -> tuple[str, float]:
    u = u.lower().rstrip("s") if u.lower() not in ("%",) else u
    return _UNITS.get(u, (u, 1))


def _measures(s: str) -> dict[str, frozenset[float]]:
    """The measures of a sentence by kind, in one unit: {"time": {3600.0}}."""
    out: dict[str, set[float]] = defaultdict(set)
    for v, u in _VALUE.findall(_OWN_ID.sub("", s)):
        kind, factor = _unit(u)
        out[kind].add(float(v) * factor)
    return {k: frozenset(v) for k, v in out.items()}


def choose(groups: list[list[dict]], limit: int) -> list[list[dict]]:
    """The strongest `limit` groups, in source order: rules of formal documents and stories first."""
    best = sorted(range(len(groups)), key=lambda i: (groups[i][0]["rank"] > 1, groups[i][0]["rank"], -len(groups[i])))[:limit]
    return [groups[i] for i in sorted(best)]


def extract(docs: list[dict], limit: int = 1000) -> dict:
    """docs: {code, title, kind, doc_type, sections:[{id, heading, text}]} → groups (first = wording), conflicts, stats."""
    skipped: Counter = Counter()
    cands: list[dict] = []
    seen: dict[str, str] = {}
    for d in docs:
        body = "\n".join(s["text"] for s in d["sections"])
        if body in seen:
            skipped["the same text as another source"] += 1
            continue
        seen[body] = d["code"]
        if d["doc_type"] == "meeting":       # chosen in step 6: its requirement lines, by the meeting rules
            cands += from_meeting(d)
            continue
        if why := why_not_read(d):
            skipped[why] += 1
            continue
        ticket = d["kind"] == "jira_issue" and d["doc_type"] != "epic"
        cands += _from_ticket(d) if ticket else _from_document(d)
    cands.sort(key=lambda c: c["rank"])   # stable: the order of the sources stays
    every = merge(cands)
    groups = choose(every, limit)
    return {"groups": groups, "conflicts": conflicts([g[0] for g in groups]), "candidates": len(cands),
            "left_out": len(every) - len(groups),
            "read": len(docs) - sum(skipped.values()), "skipped": dict(skipped)}
