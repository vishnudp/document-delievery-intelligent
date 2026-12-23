"""Step 14 checks, also run on a reviewer's edit at Gate D. Each issue: {severity, check, message}."""
from __future__ import annotations

import re

from app.domain.code import normalize_path

REQ_ID = re.compile(r"\b[A-Z][A-Z0-9]+(?:-[A-Z0-9]+)*-(?:BR|FR|NFR|CON)-\d{3}\b")
API_REF = re.compile(r"\b(GET|POST|PUT|PATCH|DELETE)\b\s*\|?\s*`?(/[\w/{}:.-]+)`?")
NOT_IN_CODE = ("Postman only:", "Swagger only:")


UNSTATED = "_Not stated in the approved sources._"
_SOURCE = re.compile(r"^\[\^(\d+)\]:")


def used_sources(md: str) -> set[str]:
    return set(re.findall(r"\[\^(\d+)\](?!:)", md))


def drop_unused_sources(md: str, before: str) -> str:
    """Text that an edit took out leaves its sources behind at the end of the document. Those that were used `before` go as well."""
    gone = used_sources(before) - used_sources(md)
    lines = [ln for ln in md.split("\n") if not ((m := _SOURCE.match(ln)) and m[1] in gone)]
    out = "\n".join(lines)
    if gone and not any(_SOURCE.match(ln) for ln in lines):
        out = re.sub(r"\n+---\s*\Z", "\n", out)      # the line above a list that is empty now
    return out


def markdown_issues(md: str, known_reqs: set[str], rejected: set[str], endpoints: set[tuple[str, str]],
                    has_code: bool) -> list[dict]:
    out = []
    body = "\n".join(ln for ln in md.splitlines() if not re.match(r"^\[\^\d+\]:", ln))
    refs = set(re.findall(r"\[\^(\d+)\](?!:)", md))
    defs = set(re.findall(r"^\[\^(\d+)\]:", md, re.M))
    for n in sorted(refs - defs, key=int):
        out.append({"severity": "error", "check": "citations", "message": f"Citation [^{n}] has no source listed."})
    for n in sorted(defs - refs, key=int):
        out.append({"severity": "warning", "check": "citations", "message": f"Source [^{n}] is listed but not used."})
    # a rejected ID may appear only on a line that says it was rejected (the SRS decision log does this)
    unflagged = "\n".join(ln for ln in body.splitlines() if "rejected" not in ln.lower())
    for rid in sorted(set(REQ_ID.findall(body))):
        if rid in rejected and rid not in unflagged:
            continue
        if rid in rejected:
            out.append({"severity": "error", "check": "requirements", "message": f"{rid} was rejected at Gate B but is mentioned."})
        elif rid not in known_reqs:
            out.append({"severity": "error", "check": "requirements", "message": f"{rid} is not in the approved requirement baseline."})
    if has_code:
        checked = "\n".join(ln for ln in body.splitlines() if not any(t in ln for t in NOT_IN_CODE))
        for m, p in sorted(set(API_REF.findall(checked))):
            if (m, normalize_path(p)) not in endpoints:
                out.append({"severity": "error", "check": "api", "message": f"{m} {p} is mentioned but was not found in the analysed code."})
    if "```mermaid" in md:
        out.append({"severity": "warning", "check": "diagrams", "message": "A diagram is still Mermaid code (not rendered)."})
    n_unknown = md.count(UNSTATED)
    if n_unknown:
        out.append({"severity": "warning", "check": "coverage",
                    "message": f"{n_unknown} part(s) are 'Not stated in the approved sources'."})
    return out
