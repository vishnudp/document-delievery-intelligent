"""Requirements and open questions in meeting notes, by fixed rules (no model).

A line is a requirement when it starts with "Requirement:", "Req:" or "Need:", with a MoSCoW word "Must:", "Should:", "Could:",
"Won't:" (the priority), when it says "The system shall / must / should / will …", or when it is a user story "As a …, I want …
(so that …)". "Acceptance:", "AC:" or "Acceptance criteria:" adds an acceptance criterion to the requirement before it. "Open question:",
"Question:" or "Q:" is an open question. A speaker in front ("Ravi: Must: …", as a Teams transcript gives it) is kept as the speaker.

Each found line keeps its line number, so a citation points at "meeting <title> <date>, line N". The type is guessed from words:
performance, security, availability and the like make it non-functional; budget, deadline, regulation make it a constraint; goals,
revenue, KPIs make it business; else functional.
"""
from __future__ import annotations

import re

_LEAD = r"^\s*(?:[-*•]\s*)?"
SPEAKER = re.compile(r"^\s*([A-Z][\w .'-]{0,38}?):\s+(?=\S)")
REQ = re.compile(_LEAD + r"(?:requirement|req|need)\s*[:\-]\s*(.+)$", re.I)
MOSCOW = re.compile(_LEAD + r"(must(?: have)?|should(?: have)?|could(?: have)?|won'?t(?: have)?)\s*[:\-]\s*(.+)$", re.I)
SYSTEM = re.compile(_LEAD + r"((?:the )?(?:system|application|app|platform|portal|service)\s+(shall|must|should|will|needs? to)\s+.+)$", re.I)
STORY = re.compile(_LEAD + r"(as an?\s+(.{2,80}?),?\s+i\s+(?:want|need|would like)\s+(?:to\s+)?(.+?)(?:,?\s+so\s+that\s+(.+))?)\s*$", re.I)
ACCEPT = re.compile(_LEAD + r"(?:acceptance(?: criteria| criterion)?|ac)\s*[:\-]\s*(.+)$", re.I)
QUESTION = re.compile(_LEAD + r"(?:open question|question|q)\s*[:\-]\s*(.+)$", re.I)

NFR = re.compile(r"\b(performance|fast|response time|latency|seconds?|ms\b|concurrent|load|throughput|availab\w*|uptime|reliab\w*|secur\w*|encrypt\w*|"
                 r"privacy|gdpr|pii|password|authenticat\w*|accessib\w*|wcag|usab\w*|scal\w*|backup|recover\w*|audit (log|trail)|languages?|"
                 r"locali[sz]\w*|browsers?|offline)\b", re.I)
CONSTRAINT = re.compile(r"\b(budget|deadline|regulat\w*|complian\w*|legal|law|licen[cs]e|contract\w*|must use|only (use|on)|limited to|"
                        r"no more than|not exceed|by (q[1-4]|\d{4}-\d{2}-\d{2}|end of))\b", re.I)
BUSINESS = re.compile(r"\b(business|revenue|cost|roi|kpi|goal|objective|stakeholders?|market|adoption|customers?|sales|growth|"
                      r"reduce|increase|improve)\b", re.I)
PRIORITY = {"must": "must", "should": "should", "could": "could", "won't": "wont", "wont": "wont", "shall": "must", "needs": "must",
            "need": "must", "will": "should"}


def type_of(text: str) -> str:
    if NFR.search(text):
        return "non_functional"
    if CONSTRAINT.search(text):
        return "constraint"
    if BUSINESS.search(text) and not re.search(r"\b(shall|must|should)\b", text, re.I):
        return "business"
    return "functional"


def _split_speaker(line: str) -> tuple[str, str]:
    """("Ravi", "Must: …") for "Ravi: Must: …"; ("", line) when the line has no speaker or the prefix is itself a keyword."""
    m = SPEAKER.match(line)
    if not m:
        return "", line
    who, rest = m.group(1).strip(), line[m.end():]
    if re.fullmatch(r"(requirement|req|need|must(?: have)?|should(?: have)?|could(?: have)?|won'?t(?: have)?|acceptance(?: criteria)?|ac|"
                    r"open question|question|q|action(?: item)?s?|ai|todo|decision|agreed|risk|issue|blocker|concern|note)", who, re.I):
        return "", line
    return who, rest


def extract(notes: str) -> dict:
    """{"requirements": [{line, text, statement, speaker, priority, type, kind, acceptance_criteria: [{line, text}]}],
    "questions": [{line, text, speaker}]}"""
    reqs: list[dict] = []
    questions: list[dict] = []
    for n, raw in enumerate((notes or "").splitlines(), start=1):
        if not raw.strip():
            continue
        speaker, line = _split_speaker(raw)
        found = None
        if m := ACCEPT.match(line):
            if reqs:
                reqs[-1]["acceptance_criteria"].append({"line": n, "text": m.group(1).strip()[:1000]})
            continue
        if m := QUESTION.match(line):
            questions.append({"line": n, "text": m.group(1).strip()[:1000], "speaker": speaker})
            continue
        if m := MOSCOW.match(line):
            word = m.group(1).lower().split()[0].replace("’", "'")
            found = {"statement": m.group(2).strip(), "priority": PRIORITY.get(word, ""), "kind": "moscow"}
        elif m := REQ.match(line):
            found = {"statement": m.group(1).strip(), "priority": "", "kind": "requirement"}
        elif m := STORY.match(line):
            found = {"statement": m.group(1).strip(), "priority": "", "kind": "user_story", "role": m.group(2).strip(), "want": m.group(3).strip(),
                     "so_that": (m.group(4) or "").strip()}
        elif m := SYSTEM.match(line):
            found = {"statement": m.group(1).strip(), "priority": PRIORITY.get(m.group(2).lower().split()[0], ""), "kind": "system"}
        if found is None or len(found["statement"].split()) < 2:
            continue
        found["statement"] = found["statement"].rstrip()[:1000]
        reqs.append({"line": n, "text": raw.strip()[:1000], "speaker": speaker, "type": "functional" if found["kind"] == "user_story" else type_of(found["statement"]),
                     "acceptance_criteria": [], **found})
    return {"requirements": reqs, "questions": questions}
