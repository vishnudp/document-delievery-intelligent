"""What the assistant may use of Requirement Intelligence: the summary of app/requirements/backlog.py, read only."""
from __future__ import annotations

import re

from app.assistant.capabilities import Ask, Capability, Result, register
from app.requirements import backlog

DOCS = {"brd": "BR", "prd": "PR", "frs": "FR"}


def _answer(a: Ask) -> Result:
    s = backlog.summary(a.db, a.project_id)
    link = f"#ws-{a.project_id}/requirements"
    src = [{"title": "Requirement Intelligence", "link": link, "kind": "page"}]
    if not s["runs"]:
        return Result("This project has no requirements run yet. Start one in Requirement Intelligence: it builds the requirement inventory "
                      "and the BRD, PRD and FRS from Jira, Confluence, files and meetings.", sources=src, outcome="unavailable")
    cov = s["coverage"]
    asked = next((DOCS[w] for w in DOCS if re.search(rf"\b{w}\b", a.words)), None)
    if asked:
        rows = [{"run": r["name"], "document": d["title"], "status": d["status"], "approved": "yes" if d["approved"] else "no"}
                for r in s["runs"] for d in r["documents"] if d["code"] == asked]
        if not rows:
            name = {v: k.upper() for k, v in DOCS.items()}[asked]
            return Result(f"No {name} has been written in a requirements run of this project yet.", sources=src, outcome="unavailable")
        ok = sum(1 for r in rows if r["approved"] == "yes")
        return Result(f"{ok} of {len(rows)} {rows[0]['document']} version(s) in the requirements runs are approved.", rows=rows,
                      columns=["run", "document", "status", "approved"], sources=src,
                      definition="Latest version of the document per feature and run; approved at Gate D (or published).")
    if re.search(r"\b(stor(y|ies)|work items?|items)\b.*\b(not (traced|linked)|without|with no|no)\b.*\brequirements?\b", a.words):
        rows = cov["stories_without_requirement"]
        return Result(f"{len(rows)} open stor{'ies' if len(rows) != 1 else 'y'} in Delivery {'are' if len(rows) != 1 else 'is'} traced to no requirement"
                      + (" (at most 50 listed)." if len(rows) >= 50 else "."), rows=[{k: r[k] for k in ("key", "title", "status")} for r in rows],
                      columns=["key", "title", "status"], sources=src,
                      definition="Open stories (not done or cancelled) without custom req_id and without a source link of the requirements.")
    if cov["run_id"] is None:
        return Result("No requirements run of this project is approved at Gate B yet, so there are no accepted requirements to trace.",
                      sources=src, outcome="unavailable")
    rows = cov["without_story"]
    return Result(f"{cov['with_story']} of {cov['requirements']} accepted requirements have a story in Delivery; {len(rows)} have none.",
                  rows=rows, columns=["req_id", "statement", "type", "feature"], sources=src, definition=cov["formula"],
                  limitations=["Propose the missing stories from Requirement Intelligence (Backlog from requirements); a person approves them."])


register(Capability(
    "requirements.traceability", "Requirement traceability", "pipeline", None, "see", "internal", "read",
    (r"\brequirements?\b.{0,40}\b(no|without|have no|has no|missing|lack\w*)\b.{0,20}\b(stor(y|ies)|work items?|backlog items?|tickets?)\b",
     r"\b(stor(y|ies)|work items?)\b.{0,40}\bnot (traced|linked|mapped)\b.{0,20}\b(to )?(a |any )?requirements?\b",
     r"\b(stor(y|ies)|work items?)\b.{0,30}\b(without|with no|have no|has no) (a |any )?requirements?\b",
     r"\b(is|are|has|have) (the |our )?(prd|brd|frs)s?\b.{0,30}\b(approved|signed off|ready|done|finished)\b",
     r"\b(prd|brd|frs)\b.{0,20}\b(approved|approval|status)\b",
     r"\brequirements? (coverage|traceability)\b", r"\brequirement intelligence\b", r"\btraced to (a )?requirements?\b"),
    _answer, weight=1.7, suggestions=("Which requirements have no story?",), pages=("requirements",),
    description="Accepted requirements against the Delivery backlog, stories traced to no requirement, and the status of the BRD, PRD and FRS",
    examples=("Which requirements have no story?", "Which stories are not traced to a requirement?", "Is the PRD approved?",
              "Show the requirement coverage")))
