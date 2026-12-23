"""What the shared assistant can answer about continuous documentation. Every answer comes from stored proposals and checks or from
the knowledge graph, so the figures are the same as on the Continuous documentation page. The assistant never approves a proposal:
it points to the page where a person decides."""
from __future__ import annotations

import re

from sqlalchemy import select

from app.assistant.capabilities import Ask, Capability, Result, register
from app.docops import core
from app.docops.models import DocCheck, DocProposal
from app.docops.proposals import TRIGGERS, progress

C = "pipeline"
KIND_TITLE = {"drift": "Architecture drift", "contract": "API contract", "debt": "Technical debt", "impact": "Change impact"}


def _page(a: Ask) -> list[dict]:
    return [{"title": "Continuous documentation", "link": f"#ws-{a.project_id}/pipeline", "kind": "page"}]


def _proposals(a: Ask) -> Result:
    rows = list(a.db.scalars(select(DocProposal).where(DocProposal.workspace_id == a.project_id)
                             .order_by(DocProposal.created_at.desc()).limit(30)))
    open_ = [p for p in rows if p.status == "proposed"]
    out = []
    for p in rows[:15]:
        u = progress(a.db, p)
        out.append({"proposal": p.title, "trigger": TRIGGERS.get(p.trigger, p.trigger), "status": p.status if not u else f"{p.status}, {u['label']}",
                    "documents": ", ".join(sorted({f"{d['feature']}: {d['code']}" for d in p.documents}))[:200], "severity": p.severity})
    if not rows:
        text = "No documentation update proposal yet. They are made when a merged pull request or a check affects approved documents."
    else:
        text = (f"{len(open_)} documentation update proposal(s) wait for a decision" if open_ else "No proposal waits for a decision") + \
               f"; {len(rows) - len(open_)} decided. Approving one starts an update run of only the affected documents."
    return Result(text, rows=out, columns=["proposal", "trigger", "status", "documents", "severity"], sources=_page(a),
                  definition="Documentation update proposals of the project, newest first.",
                  limitations=["Only a person with the right to handle source changes approves or rejects a proposal, on the Continuous documentation page."])


def _check_kind(words: str) -> str | None:
    if re.search(r"\bdrift|architecture\b", words):
        return "drift"
    if re.search(r"\bcontract|swagger|openapi|deployed api\b", words):
        return "contract"
    if re.search(r"\b(technical|tech) debt|deprecated\b", words):
        return "debt"
    return None


def _checks(a: Ask) -> Result:
    kind = _check_kind(a.words)
    q = select(DocCheck).where(DocCheck.workspace_id == a.project_id, DocCheck.kind != "impact")
    if kind:
        q = q.where(DocCheck.kind == kind)
    chk = a.db.scalar(q.order_by(DocCheck.created_at.desc()).limit(1))
    if chk is None:
        what = KIND_TITLE.get(kind or "", "No drift, contract or debt")
        return Result(f"{what} check has not been run for this project yet. Run it on the Continuous documentation page.",
                      sources=_page(a), outcome="answered")
    f = (chk.result or {}).get("findings", [])
    rows = [{"severity": x.get("severity"), "finding": x.get("title"), "feature": x.get("feature") or "",
             "documents": ", ".join(d["code"] for d in x.get("documents", []))} for x in f[:20]]
    return Result(f"{KIND_TITLE[chk.kind]} check of {chk.created_at:%d %b %Y %H:%M}: {chk.summary}", rows=rows,
                  columns=["severity", "finding", "feature", "documents"], sources=_page(a), as_of=chk.created_at.isoformat(),
                  definition="The latest check of this kind; rule-based, no model.")


def _impact(a: Ask) -> Result:
    m = re.search(r"(?:pr|pull request|#)\s*#?(\d+)", a.words)
    q = select(DocCheck).where(DocCheck.workspace_id == a.project_id, DocCheck.kind == "impact")
    rows = list(a.db.scalars(q.order_by(DocCheck.created_at.desc()).limit(50)))
    if m:
        rows = [c for c in rows if c.target.endswith(f"#{m.group(1)}")]
    if not rows:
        return Result(("Pull request #" + m.group(1) + " has not been analysed yet. " if m else "No change has been analysed yet. ")
                      + "Analyse it under Change impact on the Continuous documentation page; merged pull requests are analysed automatically "
                        "when the GitHub webhook or Delivery Intelligence's GitHub connector is set up.", sources=_page(a))
    c = rows[0]
    r = c.result or {}
    out = [{"affects": "document", "what": f"{d['feature']}: {d['title']}", "why": d["reason"]} for d in r.get("documents", [])]
    out += [{"affects": "API", "what": x["api"], "why": x["change"]} for x in r.get("apis", [])]
    out += [{"affects": "requirement", "what": x["req_id"], "why": x.get("why", "")} for x in r.get("requirements", [])]
    out += [{"affects": "test", "what": x["key"], "why": x["why"]} for x in r.get("tests", [])]
    return Result(f"{c.target}: {c.summary}", rows=out[:40], columns=["affects", "what", "why"], sources=_page(a),
                  as_of=c.created_at.isoformat(), definition="Rule-based impact of the changed files on the approved documents.")


def _trace(a: Ask) -> Result:
    from app.docops import graph
    run = core.base_run(a.db, a.project_id)
    if run is None:
        return Result("This project has no run with analysed code yet, so there is no traceability to show.", sources=_page(a))
    t = graph.traceability(graph.build(a.db, core.load(a.db, run)))
    rows = t["rows"]
    gaps = [r for r in rows if r.get("flags")]
    out = [{"requirement": r["requirement"], "feature": r.get("feature", ""), "gaps": ", ".join(r["flags"]),
            "tests": len(r.get("tests") or []), "apis": len(r.get("apis") or [])} for r in gaps[:30]]
    return Result(f"{len(rows)} requirement(s) traced; {len(gaps)} have gaps (no story, API, test or document, or an out-of-date document).",
                  rows=out, columns=["requirement", "feature", "gaps", "tests", "apis"], sources=_page(a),
                  definition="From the knowledge graph: requirements linked to stories, APIs, services, tests and documents by the evidence.")


register(Capability("docops.proposals", "Documentation update proposals", C, None, "see", "internal", "read",
                    (r"\b(documentation|docs?) update proposals?\b", r"\bupdate proposals?\b", r"\bproposals?\b.*\b(documentation|docs|documents?)\b",
                     r"\b(documentation|docs|documents?)\b.*\b(need|needs|waiting|wait)\b.*\b(update|approval)\b"), _proposals, weight=1.8,
                    pages=("pipeline",), suggestions=("Which documentation updates wait for approval?",),
                    description="Proposals made from merged pull requests and checks, their decisions and where their update runs are.",
                    examples=("Which documentation updates wait for approval?", "Show the documentation update proposals", "Which documents need an update after the last merges?")))
register(Capability("docops.checks", "Architecture drift, API contract and technical debt", C, None, "see", "internal", "read",
                    (r"\barchitecture drift\b", r"\bdrift\w*\b(?!.*\b(environments?|versions?|deploy\w*)\b)(?<!version drift)", r"\bapi contract\b", r"\bcontract (check|monitor\w*)\b",
                     r"\b(deployed|live) api\b.*\b(swagger|openapi|spec\w*|documented)\b", r"\bdeprecated (apis?|librar\w+)\b",
                     r"\btechnical debt (register|documentation|of the (code|architecture))\b", r"\bdeviat\w+ from (the )?(hld|lld|design|architecture)\b"),
                    _checks, weight=1.9, pages=("pipeline",), suggestions=("Has the architecture drifted from the HLD?",),
                    description="The latest architecture drift, API contract or technical debt check and its findings.",
                    examples=("Has the architecture drifted from the approved HLD?", "Does the deployed API match the Swagger?",
                              "Which deprecated APIs and libraries do we have?", "Where does the code deviate from the LLD?")))
register(Capability("docops.impact", "Code change impact on documentation", C, None, "see", "internal", "read",
                    (r"\b(impact|affect\w*)\b.*\b(pr|pull request|merge|change|commit)\b", r"\b(pr|pull request)\b.*\b(impact|affect\w*|documents?|docs)\b",
                     r"\bwhich (documents|docs|apis|requirements|tests|diagrams)\b.*\b(change|pr|pull request)\b"), _impact, weight=1.6,
                    pages=("pipeline",), suggestions=("What does the last merged pull request affect?",),
                    description="Which documents, APIs, requirements, diagrams and tests a pull request affects.",
                    examples=("What does pull request 41 affect in the documentation?", "Which documents does the last merge affect?",
                              "Impact of the latest change on APIs and requirements")))
register(Capability("docops.traceability", "Traceability and knowledge graph", C, None, "see", "internal", "read",
                    (r"\btraceability\b", r"\bknowledge graph\b", r"\brequirements?\b.*\b(without|no|missing)\b.*\b(tests?|apis?|stor(y|ies))\b",
                     r"\b(trace|traced|link\w*)\b.*\brequirements?\b.*\b(tests?|apis?|code)\b"), _trace, weight=1.8,
                    pages=("pipeline",), suggestions=("Which requirements have no test?",),
                    description="Requirements traced to stories, APIs, services, tests and documents, with the gaps.",
                    examples=("Show the traceability matrix", "Which requirements have no test or API?", "Open the knowledge graph of requirements and APIs")))
