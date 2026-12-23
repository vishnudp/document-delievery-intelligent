"""C. Development assistance: a brief for one assigned story, and drafts by a local model on request.

The brief (insight story_brief) is rule-based and reads records only, without a model:
* the story: its acceptance criteria (custom["acceptance_criteria"], else the lines under "Acceptance criteria", Given … When … Then
  sentences or checklist lines of the description) and what blocks it;
* the documents: sections of the approved documents of the Documentation Pipeline (SRS, API documentation, context diagrams, HLD, LLD,
  SDD) of the features the story belongs to. A feature belongs to the story as on the developer workbench (code_workbench._match): the
  same Jira key (of the story or its parent), its module, or two title words. A section is relevant when it cites the story's Jira
  source, an endpoint or data model the story names (API:GET /path, MODEL:Name), a requirement cited together with them, or mentions
  two words of the story;
* the existing code: files, endpoints, data models and calls between services from the pipeline's code analysis (step 11) of those
  features, and the files earlier pull requests changed for the same story or the same module (di_code_changes.paths);
* an implementation approach: a checklist derived from that evidence, labelled as a suggestion; and the risks;
* unit tests to write: one per acceptance criterion (Given/When/Then → test name and assertion outline), plus negative and edge cases;
* the open pull requests that name the story, with their merge readiness (code_common.readiness).

It advises the developer only: it proposes nothing to the Decision register and changes nothing.

Two routes add to it:
* GET …/assist/{item}/context.md: the brief as a context file for coding assistants (GitHub Copilot, Cursor, Claude Code), with
  anything that looks like a token, a password or credentials in a URL removed;
* POST …/assist/{item}/draft: a draft by a LOCAL model only (an approach, code, tests or an explanation of a file), with the brief as
  context. The answer is marked as written by a model and is never stored, committed, pushed, put in a pull request, in Jira or in a
  document: only an audit entry records who asked, for which story and task, which model answered and how long the draft was.
  The developer owns the implementation and the merge; the platform never commits, pushes, opens pull requests or merges.
"""
from __future__ import annotations

import re
import time
from collections import defaultdict
from datetime import date
from typing import Literal

from fastapi import Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_actor, get_container, get_db
from app.container import Container
from app.delivery import config, insights
from app.delivery.api import project
from app.delivery.api_more import _gate, _see
from app.delivery.insights import Col, Ctx, Note, Report, Section, Tile
from app.delivery.intel import code_common as cc
from app.delivery.intel import code_workbench as wb
from app.delivery.intel.planning_ready import AC
from app.delivery.models import DiCodeChange, DiDependency, DiWorkItem
from app.pipeline.engine import audit

DOC_CODES = {"C": "SRS", "D": "API documentation", "E": "Context diagrams", "F": "HLD", "G": "LLD", "H": "SDD"}
ENDPOINT = re.compile(r"\b(GET|POST|PUT|PATCH|DELETE)\s+(/[\w/{}:.\-]*)", re.I)
FLAG = re.compile(r"\b(feature[ -]?flags?|toggles?|configuration|config|settings?|environment variables?)\b[^.\n]{0,80}", re.I)
ENV_NAME = re.compile(r"\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\b")
SETTING_NAME = re.compile(r"`?\b([a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*){1,4})\b`?")
GWT = re.compile(r"\bgiven\b(?P<given>.*?)\bwhen\b(?P<when>.*?)\bthen\b(?P<then>.*)", re.I | re.S)
HOT_SCORE = 5.0         # a module whose technical-debt hot spot score is at least this is a risk to change carefully
MAX_ROWS = 40


class Params(BaseModel):
    item_key: str = Field(default="", max_length=60)      # key or id of the story; default: the person's first open story of the running sprint
    person: str = Field(default="", max_length=120)       # default: the signed-in user (with the names of the team list)


# ------------------------------------------------------------------ reading the story

def criteria(i: DiWorkItem) -> list[str]:
    """The acceptance criteria of an item, one per entry: custom["acceptance_criteria"] (a list or lines), else from the description
    the lines under a heading "Acceptance criteria", checklist lines ([ ] …) and Given … When … Then sentences."""
    ac = (i.custom or {}).get("acceptance_criteria")
    if isinstance(ac, list):
        out = [str(x).strip() for x in ac if str(x).strip()]
    elif isinstance(ac, str) and ac.strip():
        out = [x for x in (_bullet(line) for line in ac.splitlines()) if x]
    else:
        out = []
    if out:
        return out[:30]
    desc = i.description or ""
    lines = desc.splitlines()
    under = False
    for line in lines:
        if re.search(r"acceptance criteria", line, re.I):
            under = True
            rest = re.split(r"acceptance criteria\s*:?", line, flags=re.I)[-1].strip()
            if rest:
                out.append(_bullet(rest))
            continue
        if under:
            if not line.strip():
                if out:
                    under = False
                continue
            if re.match(r"^\s*#+\s", line):
                under = False
                continue
            out.append(_bullet(line))
    for line in lines:
        if re.match(r"^\s*(?:[-*]\s*)?\[[ xX]\]", line):
            out.append(_bullet(line))
    for m in re.finditer(r"\bgiven\b.{0,400}?\bwhen\b.{0,400}?\bthen\b[^.\n]*", desc, re.I | re.S):
        out.append(re.sub(r"\s+", " ", m.group(0)).strip())
    seen: list[str] = []
    for x in out:
        if x and not any(x in s or s in x for s in seen):
            seen.append(x)
    return seen[:30]


def _bullet(line: str) -> str:
    return re.sub(r"^\s*(?:[-*•]|\d+[.)])?\s*(?:\[[ xX]\])?\s*", "", line).strip()


def find_item(db: Session, project_id: str, ref: str) -> DiWorkItem:
    ref = (ref or "").strip()
    x = db.scalar(select(DiWorkItem).where(DiWorkItem.project_id == project_id, DiWorkItem.key == ref.upper()))
    if x is None:
        x = db.get(DiWorkItem, ref)
        x = x if x is not None and x.project_id == project_id else None
    if x is None:
        raise HTTPException(404, f"There is no work item {ref} in this project.")
    return x


def _default_item(ctx: Ctx, person: str) -> tuple[DiWorkItem | None, list[DiWorkItem]]:
    """The person's open stories of the running sprint (in progress first, then by due date, priority and key) and the first of them."""
    from app.delivery.test_progress import active_sprint
    me = cc.aliases(ctx.db, ctx.project_id, person) if person else set()
    per = active_sprint(ctx.db, ctx.project_id, ctx.today)
    q = select(DiWorkItem).where(DiWorkItem.project_id == ctx.project_id, DiWorkItem.archived.is_(False), DiWorkItem.status.in_(cc.OPEN_ITEM),
                                 DiWorkItem.kind.notin_(("epic", "bug")))
    if per is not None:
        q = q.where(DiWorkItem.period_id == per.id)
    rows = [i for i in ctx.db.scalars(q) if (i.assignee or "").strip().lower() in me]
    rows.sort(key=lambda i: (i.status != "in_progress", i.due_on or date.max, wb._prio(i.priority), i.key))
    return (rows[0] if rows else None), rows


# ------------------------------------------------------------------ the documents and the code

def _wanted(i: DiWorkItem, parent: DiWorkItem | None, acs: list[str]) -> set[str]:
    return wb._words(i.title, i.module, parent.title if parent else "", " ".join(acs))


def _named(text: str) -> dict[str, list[str]]:
    """Endpoints, setting or environment names and configuration words the story text names."""
    eps = list(dict.fromkeys(f"{m.group(1).upper()} {m.group(2).rstrip('.')}" for m in ENDPOINT.finditer(text)))
    flags = list(dict.fromkeys(re.sub(r"\s+", " ", m.group(0)).strip() for m in FLAG.finditer(text)))
    names = list(dict.fromkeys(ENV_NAME.findall(text) + [s for s in SETTING_NAME.findall(text) if "." in s and not re.match(r"^(e\.g|i\.e)\b", s)
                                                          and not s.endswith((".md", ".py", ".ts", ".tsx", ".js", ".json", ".com", ".org"))]))
    return {"endpoints": eps, "flags": flags[:6], "names": names[:10]}


def _doc_title(v) -> str:
    kind = DOC_CODES[v.code]
    return v.title if (v.title or "").lower().startswith(kind.lower()) else f"{kind}: {v.title}"


def _section_text(sec: dict) -> str:
    out = [sec.get("title") or ""]
    for b in sec.get("blocks", []):
        out.append(str(b.get("text") or ""))
        for row in b.get("rows") or []:
            out.append(" ".join(str(x) for x in row) if isinstance(row, list) else str(row))
    return " ".join(out)


def evidence(ctx: Ctx, item: DiWorkItem, parent: DiWorkItem | None, acs: list[str]) -> dict:
    """What the Documentation Pipeline and the recorded pull requests know about the story. Read-only, rule-based."""
    from app.docops import core
    db = ctx.db
    keys = {item.key.upper()} | ({parent.key.upper()} if parent else set())
    text = "\n".join([item.title or "", item.description or "", *acs])
    named = _named(text)
    wanted = _wanted(item, parent, acs)
    low = text.lower()
    out: dict = {"docs": [], "code": [], "endpoints": [], "models": [], "calls": [], "features": [], "notes": [], "run": None,
                 "documented_apis": set(), "doc_apis": [], "doc_models": [], "files": {}, "named": named}
    run = core.base_run(db, ctx.project_id)
    facts = core.load(db, run) if run else None
    if facts is not None:
        out["run"] = run.id
        feats = {f.id: f for f in facts.features}
        fdocs = [{"fid": f.id, "jira": ({(f.jira_key or "").upper()} | {str(s.get("key") or "").upper() for s in f.stories}) - {""},
                  "feature": f.name or f.label, "words": wb._words(f.name or f.label)} for f in facts.features]
        matched = [(feats[d["fid"]], why) for d, why in wb._match(item, parent, fdocs)]
        out["features"] = [(f.label, why) for f, why in matched]
        story_codes = {code for code, s in facts.source_codes.items() if (s.get("key") or "").upper() in keys
                       or ("jira" in str(s.get("kind") or "") and set(insights.item_keys(s.get("title") or "")) & keys)}
        named_apis = {f"API:{e}" for e in named["endpoints"]}
        for f, fwhy in matched:
            a = f.analysis
            model_names = {m.get("name", "") for m in (a.data_models if a else [])}
            named_models = {f"MODEL:{n}" for n in model_names if n and re.search(rf"\b{re.escape(n.lower())}\b", low)}
            req_ids = {f"REQ:{r['req_id']}" for r in f.requirements
                       if any(c.split("#")[0] in story_codes for c in r.get("citations", [])) or len(wb._words(r.get("statement", "")) & wanted) >= 3}
            for v in f.documents:
                if v.code not in DOC_CODES:
                    continue
                rows = []
                for sec in (v.content or {}).get("sections", []):
                    cited = {c for b in sec.get("blocks", []) for c in b.get("citations", [])}
                    out["documented_apis"] |= {c for c in cited if c.startswith("API:")}
                    why = []
                    if story_codes and any(c.split("#")[0] in story_codes for c in cited):
                        why.append("cites the Jira story")
                    hit = sorted((cited & (named_apis | named_models)))
                    if hit:
                        why.append("cites " + ", ".join(h.split(":", 1)[1] for h in hit[:3]) + " named in the story")
                    if cited & req_ids:
                        why.append("cites requirement " + ", ".join(sorted(c[4:] for c in cited & req_ids)[:3]))
                    common = wb._words(_section_text(sec)) & wanted
                    if len(common) >= 2:
                        why.append("mentions " + ", ".join(sorted(common)[:4]))
                    if why:
                        rows.append({"document": _doc_title(v), "kind": DOC_CODES[v.code], "section": sec.get("title") or sec.get("key"),
                                     "status": v.status, "why": "; ".join(why), "link": f"#ws-{ctx.project_id}/docs/{v.master_id or v.feature_id}/{v.doc_key or v.code}",
                                     "feature": f.label})
                        out["doc_apis"] += [c[4:] for c in cited if c.startswith("API:")]
                        out["doc_models"] += [c[6:] for c in cited if c.startswith("MODEL:")]
                if not rows and v.code in ("D", "F", "G") and fwhy == "same Jira key":
                    rows.append({"document": _doc_title(v), "kind": DOC_CODES[v.code], "section": "(whole document)", "status": v.status,
                                 "why": f"feature {f.label}: {fwhy}", "link": f"#ws-{ctx.project_id}/docs/{v.master_id or v.feature_id}/{v.doc_key or v.code}",
                                 "feature": f.label})
                out["docs"] += rows[:6]
            if a is None:
                continue
            ep_named = {e.split(" ", 1)[1] for e in named["endpoints"]}
            for fl in a.files or []:
                out["files"][fl["path"]] = {"repo": fl.get("repo", ""), "code": fl.get("code"), "run": run.id}
            for e in a.endpoints or []:
                api = f"{str(e.get('method', '')).upper()} {e.get('path', '')}"
                why = "named in the story" if e.get("path") in ep_named or api in named["endpoints"] else \
                      "cited by a matched document section" if api in out["doc_apis"] else \
                      ("path mentions " + ", ".join(sorted(wb._words(e.get("path", "").replace("/", " ")) & wanted)[:3])) if wb._words(e.get("path", "").replace("/", " ")) & wanted else ""
                out["endpoints"].append({"api": api, "file": e.get("file", ""), "repo": e.get("repo", ""), "handler": e.get("handler", ""), "why": why, "feature": f.label})
            for m in a.data_models or []:
                n = m.get("name", "")
                why = "named in the story" if f"MODEL:{n}" in named_models else "cited by a matched document section" if n in out["doc_models"] else \
                      "name mentions " + ", ".join(sorted(wb._words(re.sub(r"(?<!^)(?=[A-Z])", " ", n)) & wanted)[:3]) if wb._words(re.sub(r"(?<!^)(?=[A-Z])", " ", n)) & wanted else ""
                out["models"].append({"name": n, "file": m.get("file", ""), "repo": m.get("repo", ""), "why": why, "feature": f.label})
            for c in a.client_calls or []:
                out["calls"].append({"call": f"{str(c.get('method', '')).upper()} {c.get('path', '')}".strip(), "file": c.get("file", ""), "repo": c.get("repo", ""),
                                     "feature": f.label})
            for fl in a.files or []:
                path = fl.get("path", "")
                eps = [e for e in out["endpoints"] if e["file"] == path and e["why"] and e["feature"] == f.label]
                mods = [m for m in out["models"] if m["file"] == path and m["why"] and m["feature"] == f.label]
                pw = wb._words(re.sub(r"[/_.\-]", " ", path)) & wanted
                why = ("has " + ", ".join(e["api"] for e in eps[:2]) + f" ({eps[0]['why']})") if eps else \
                      ("defines " + ", ".join(m["name"] for m in mods[:2]) + f" ({mods[0]['why']})") if mods else \
                      ("path mentions " + ", ".join(sorted(pw)[:3])) if pw else f"read by the pipeline for {f.label}: {fl.get('why') or 'related to the feature'}"
                out["code"].append({"kind": "file", "what": path, "where": fl.get("repo", ""), "source": "pipeline analysis", "why": why,
                                    "rank": 0 if eps or mods else 1 if pw else 2})
    elif not run:
        out["notes"].append("The Documentation Pipeline has no run with approved documents or a code analysis for this project, so documents and code "
                            "come only from recorded pull requests.")
    if not out["docs"]:      # documents of other runs, matched as on the developer workbench (no section detail)
        for d, why in wb._match(item, parent, wb.documents(ctx))[:6]:
            out["docs"].append({"document": d["title"], "kind": "", "section": "(whole document)", "status": d["status"], "why": why,
                                "link": f"#ws-{ctx.project_id}/docs/{d['fid']}/{d['key']}", "feature": d["feature"]})
    for u in list(dict.fromkeys(wb.URL.findall(item.description or "")))[:5]:
        out["docs"].append({"document": u, "kind": "link", "section": "", "status": "", "why": "linked in the description", "link": u, "feature": ""})

    # files changed by earlier pull requests and commits of the same story or module
    module = (item.module or "").strip().lower()
    same_module = {k.upper() for k in db.scalars(select(DiWorkItem.key).where(DiWorkItem.project_id == ctx.project_id,
                                                                              DiWorkItem.module == item.module))} if module else set()
    per_path: dict[str, dict] = {}
    for x in db.scalars(select(DiCodeChange).where(DiCodeChange.project_id == ctx.project_id, DiCodeChange.kind.in_(("pull_request", "commit")))
                        .order_by(DiCodeChange.opened_at.desc()).limit(2000)):
        ks = {k.upper() for k in x.item_keys or []}
        mine = bool(ks & keys)
        mod = bool(module and (ks & same_module or module in {s.strip().lower() for s in x.services or []}))
        if not (mine or mod) or not x.paths:
            continue
        label = ("pull request " if x.kind == "pull_request" else "commit ") + (x.ref if x.kind == "pull_request" else x.ref[:8])
        for p in x.paths[:300]:
            r = per_path.setdefault(p, {"mine": [], "module": [], "repo": x.repo})
            (r["mine"] if mine else r["module"]).append(label + ("" if mine else f" ({', '.join(sorted(ks & same_module)[:2]) or item.module})"))
    listed = {r["what"]: r for r in out["code"] if r["kind"] == "file"}
    for p, r in sorted(per_path.items(), key=lambda kv: (not kv[1]["mine"], -len(kv[1]["mine"]) - len(kv[1]["module"]), kv[0])):
        why = ("changed for this story by " + ", ".join(r["mine"][:3])) if r["mine"] else ("changed for the same module by " + ", ".join(r["module"][:2]))
        if p in listed:            # known from the analysis too: one row with both reasons
            x = listed[p]
            x["why"] += "; " + why
            x["source"] = "pipeline analysis and earlier pull request"
            x["rank"] = min(x["rank"], 0 if r["mine"] else 1)
            continue
        out["code"].append({"kind": "file", "what": p, "where": r["repo"], "source": "earlier pull request", "why": why, "rank": 0 if r["mine"] else 1})
        out["files"].setdefault(p, {"repo": r["repo"], "code": None, "run": None})
    for e in out["endpoints"]:
        if e["why"]:
            out["code"].append({"kind": "endpoint", "what": e["api"], "where": e["file"], "source": "pipeline analysis", "why": e["why"], "rank": 0})
    for m in out["models"]:
        if m["why"]:
            out["code"].append({"kind": "data model", "what": m["name"], "where": m["file"], "source": "pipeline analysis", "why": m["why"], "rank": 0})
    touched = {e["api"].split(" ", 1)[1] for e in out["endpoints"] if e["why"]} | {e.split(" ", 1)[1] for e in named["endpoints"]}
    for c in out["calls"]:
        path = c["call"].split(" ", 1)[-1]
        if any(path and (path == t or _same_route(path, t)) for t in touched):
            c["why"] = "calls an endpoint of this story"
            out["code"].append({"kind": "call", "what": c["call"], "where": f"{c['repo']} {c['file']}".strip(), "source": "pipeline analysis",
                                "why": c["why"], "rank": 1})
    out["code"].sort(key=lambda r: (r["rank"], r["kind"] != "file", r["what"]))
    return out


def _same_route(a: str, b: str) -> bool:
    pa, pb = a.strip("/").split("/"), b.strip("/").split("/")
    return len(pa) == len(pb) and all(x == y or x.startswith(("{", ":")) or y.startswith(("{", ":")) or x.startswith("$") or y.startswith("$")
                                      for x, y in zip(pa, pb))


# ------------------------------------------------------------------ approach and tests

def _slug(text: str, n: int = 60) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    return s[:n].rstrip("_") or "behaviour"


def tests_for(acs: list[str], endpoints: list[str], models: list[str]) -> list[dict]:
    """One test per acceptance criterion (Given/When/Then → name and assertion outline), then negative and edge cases."""
    rows = []
    for n, a in enumerate(acs, start=1):
        m = GWT.search(a)
        if m:
            given, when, then = (re.sub(r"\s+", " ", m.group(k)).strip(" ,.;") for k in ("given", "when", "then"))
            rows.append({"test": f"test_{_slug(then)}", "kind": "criterion", "given": given, "when": when, "then": f"assert {then}",
                         "from": f"criterion {n}"})
        else:
            rows.append({"test": f"test_{_slug(a)}", "kind": "criterion", "given": "the state the criterion assumes", "when": "the action it describes",
                         "then": f"assert {a.rstrip('.')}", "from": f"criterion {n}"})
    for e in endpoints[:6]:
        method, path = e.split(" ", 1)
        base = f"test_{method.lower()}_{_slug(path, 40)}"
        if method in ("POST", "PUT", "PATCH"):
            rows.append({"test": f"{base}_rejects_invalid_body", "kind": "negative", "given": "a body with a missing or wrong field", "when": f"{e} is called",
                         "then": "assert the answer is 422 and nothing is stored", "from": e})
        rows.append({"test": f"{base}_needs_permission", "kind": "negative", "given": "a user without the permission", "when": f"{e} is called",
                     "then": "assert the answer is 401 or 403", "from": e})
        if re.search(r"\{[^}]+\}|/:\w+", path):
            rows.append({"test": f"{base}_unknown_id_returns_404", "kind": "negative", "given": "an id that does not exist", "when": f"{e} is called",
                         "then": "assert the answer is 404", "from": e})
    for m in models[:4]:
        rows.append({"test": f"test_{_slug(m, 40)}_required_fields", "kind": "edge", "given": f"a {m} without its required fields",
                     "when": "it is validated or saved", "then": "assert it is refused with a clear message", "from": f"model {m}"})
    if acs:
        rows.append({"test": "test_empty_or_missing_input", "kind": "edge", "given": "empty or missing input", "when": "the behaviour of the story runs",
                     "then": "assert a clear error and no partial change", "from": "edge case"})
    nums = sorted({x for a in acs for x in re.findall(r"\b\d+\b", a)}, key=int)[:2]
    for x in nums:
        rows.append({"test": f"test_boundary_around_{x}", "kind": "edge", "given": f"values {int(x) - 1}, {x} and {int(x) + 1}", "when": "the criterion is checked",
                     "then": "assert the limit is applied exactly at the boundary", "from": f"the number {x} in the criteria"})
    return rows


# ------------------------------------------------------------------ the brief

def compute(ctx: Ctx, p: Params) -> Report:
    db = ctx.db
    person = (p.person or ctx.actor or "").strip()
    first, mine = _default_item(ctx, person)
    opts = {"item_key": [{"value": i.key, "label": f"{i.key} {i.title}"[:120]} for i in mine],
            "person": [{"value": x.person, "label": x.display_name or x.person} for x in cc.people(db, ctx.project_id) if x.active]}
    item = find_item(db, ctx.project_id, p.item_key) if p.item_key.strip() else first
    if item is None:
        return Report(summary=f"No open story of the running sprint is assigned to {person or 'you'}. Choose a story.", scope={"person": person},
                      notes=["Give the story's key (item_key) to see its brief."], options=opts, records=0)
    parent = db.get(DiWorkItem, item.parent_id) if item.parent_id else None
    acs = criteria(item)

    # dependencies, both ways
    deps = list(db.scalars(select(DiDependency).where(DiDependency.project_id == ctx.project_id, DiDependency.kind.in_(("blocks", "depends_on")),
                                                      or_(DiDependency.from_item_id == item.id, DiDependency.to_item_id == item.id))))
    other = {i.id: i for i in db.scalars(select(DiWorkItem).where(DiWorkItem.id.in_({d.from_item_id for d in deps} | {d.to_item_id for d in deps})))} if deps else {}
    dep_rows = []
    for d in deps:
        first_id, then_id = (d.from_item_id, d.to_item_id) if d.kind == "blocks" else (d.to_item_id, d.from_item_id)
        o = other.get(then_id if first_id == item.id else first_id)
        if o is None or o.id == item.id:
            continue
        dep_rows.append({"direction": "blocks" if first_id == item.id else "blocked by", "key": o.key, "title": o.title, "status": o.status,
                         "assignee": o.assignee, "open": o.status not in cc.CLOSED_ITEM})
    blockers = [r for r in dep_rows if r["direction"] == "blocked by" and r["open"]]

    ev = evidence(ctx, item, parent, acs)
    named = ev["named"]

    # the approach: a checklist from the evidence
    have = {e["api"]: e for e in ev["endpoints"]}
    wanted_eps = list(dict.fromkeys(named["endpoints"] + [a for a in ev["doc_apis"] if a in have or a in named["endpoints"]] +
                                    [e["api"] for e in ev["endpoints"] if e["why"].startswith(("named", "cited"))]))
    steps = []
    if acs:
        steps.append({"step": "Agree the behaviour", "detail": f"{len(acs)} acceptance criteria; each becomes a test below.", "evidence": "the story"})
    else:
        steps.append({"step": "Agree the behaviour", "detail": "The story has no acceptance criteria: ask the product owner before building.", "evidence": "the story"})
    if blockers:
        steps.append({"step": "Clear the blockers", "detail": ", ".join(f"{b['key']} ({b['status']})" for b in blockers), "evidence": "dependencies"})
    for d in ev["docs"][:3]:
        if d["kind"] in ("HLD", "LLD", "API documentation", "SDD"):
            steps.append({"step": f"Read the {d['kind']}", "detail": f"{d['section']}", "evidence": d["document"]})
    for e in wanted_eps[:8]:
        x = have.get(e) or next((h for k, h in have.items() if k.split(" ")[0] == e.split(" ")[0] and _same_route(k.split(" ", 1)[1], e.split(" ", 1)[1])), None)
        if x:
            steps.append({"step": f"Change endpoint {e}", "detail": f"in {x['file']}" + (f" ({x['handler']})" if x.get("handler") else ""),
                          "evidence": "the code analysis" + ("; named in the story" if e in named["endpoints"] else "; cited by the documents")})
        else:
            steps.append({"step": f"Add endpoint {e}", "detail": "the documents or the story name it; the analysed code does not have it yet",
                          "evidence": "the story" if e in named["endpoints"] else "the documents"})
    model_rows = [m for m in ev["models"] if m["why"]]
    for m in model_rows[:5]:
        steps.append({"step": f"Touch data model {m['name']}", "detail": f"in {m['file']}", "evidence": m["why"]})
    for n in [x for x in ev["doc_models"] if x not in {m["name"] for m in ev["models"]}][:3]:
        steps.append({"step": f"Add data model {n}", "detail": "the documents name it; the analysed code does not have it", "evidence": "the documents"})
    for c in [c for c in ev["calls"] if c.get("why")][:5]:
        steps.append({"step": f"Check the caller {c['call']}", "detail": f"{c['repo']} {c['file']}".strip() + " calls it: keep it compatible", "evidence": "the code analysis"})
    for f in named["flags"][:3]:
        steps.append({"step": "Configuration", "detail": f, "evidence": "the story"})
    for n in named["names"][:4]:
        steps.append({"step": f"Configuration {n}", "detail": "named in the story: add it with a safe default, never a secret in the code", "evidence": "the story"})
    files = [r for r in ev["code"] if r["kind"] == "file"][:3]
    if files:
        steps.append({"step": "Start from these files", "detail": ", ".join(r["what"] for r in files), "evidence": files[0]["why"]})
    test_rows = tests_for(acs, wanted_eps, [m["name"] for m in model_rows])
    steps.append({"step": f"Write {len(test_rows)} test(s)", "detail": "one per acceptance criterion, then negative and edge cases (table below)", "evidence": "the criteria"})
    steps.append({"step": "Open the pull request yourself", "detail": f"name {item.key} in the branch or title so the story is linked; you own the review and the merge",
                  "evidence": "code intelligence"})

    # risks
    risks = []
    if not acs:
        risks.append(("The story has no acceptance criteria.", "warning"))
    if not [d for d in ev["docs"] if d["kind"] != "link"]:
        risks.append(("No approved document covers this story.", "warning"))
    undocumented = [e for e in ev["endpoints"] if e["why"] and e["api"] not in {a[4:] for a in ev["documented_apis"]}]
    if ev["documented_apis"] or ev["docs"]:
        for e in undocumented[:3]:
            risks.append((f"Endpoint {e['api']} ({e['file']}) has code but no document section cites it.", "info"))
    pr_files = [r for r in ev["code"] if r["source"] == "earlier pull request"]
    if pr_files and not [d for d in ev["docs"] if d["kind"] != "link"]:
        risks.append((f"{len(pr_files)} file(s) changed for this story or module are not described by any document.", "warning"))
    for b in blockers:
        risks.append((f"Blocked by {b['key']} ({b['assignee'] or 'unassigned'}, {b['status']}).", "warning"))
    if item.module:
        try:
            from app.delivery.intel import code_debt
            hot = next((s for s in code_debt.compute(ctx, code_debt.Params(module=item.module)).sections if s.key == "hot_spots"), None)
            spot = hot.rows[0] if hot and hot.rows else None
            if spot and spot["score"] >= HOT_SCORE:
                risks.append((f"Module {item.module} is a hot spot (score {spot['score']:g}: {spot['bugs']} bug(s), {spot['incidents']} incident(s), "
                              f"{spot['lines']} lines changed in 90 days): change it carefully and test well.", "warning"))
        except Exception:  # noqa: BLE001  the hot spot is a hint; the brief does not depend on it
            pass
    if not ev["code"]:
        risks.append(("No existing code was found for this story: neither the pipeline's analysis nor earlier pull requests name its files.", "info"))

    # open pull requests naming the story
    required = int(cc.setting(ctx, "code.required_approvals"))
    sla = float(cc.setting(ctx, "code.review_sla_hours"))
    large = int(cc.setting(ctx, "code.large_pr_lines"))
    _, prefixes = cc.project_keys(db, ctx.project_id)
    me = cc.aliases(db, ctx.project_id, person) if person else set()
    now = insights.now()
    pr_rows = []
    for x in cc.changes(db, ctx.project_id, kinds=("pull_request",)):
        if x.status in ("open", "draft") and item.key.upper() in {k.upper() for k in x.item_keys or []}:
            state, why = cc.readiness(x, required, sla, large, prefixes, now)
            pr_rows.append({"ref": x.ref, "title": x.title, "author": x.author, "mine": (x.author or "").lower() in me, "state": state, "why": why,
                            "approvals": x.approvals, "checks": x.checks or "–", "url": x.url})
    pr_rows.sort(key=lambda r: (not r["mine"], r["ref"]))

    findings = [Note(statement=s, severity=sev, ref=f"work_item:{item.id}", ref_text=item.title) for s, sev in risks]
    code_rows = [{k: v for k, v in r.items() if k != "rank"} for r in ev["code"][:MAX_ROWS]]
    doc_rows = ev["docs"][:MAX_ROWS]
    tiles = [
        Tile(key="criteria", label="Acceptance criteria", value=len(acs), tone="good" if acs else "bad",
             formula="custom acceptance_criteria, else the lines under \"Acceptance criteria\", checklists and Given/When/Then in the description"),
        Tile(key="documents", label="Document sections", value=len([d for d in doc_rows if d["kind"] != "link"]), tone="good" if doc_rows else "warn",
             formula="sections of approved SRS, API, context, HLD, LLD and SDD documents of the story's features that cite the story, its endpoints, "
                     "models or requirements, or mention two of its words"),
        Tile(key="code", label="Existing code", value=len(code_rows), formula="files, endpoints, models and callers from the pipeline's analysis and earlier pull requests"),
        Tile(key="tests", label="Tests to write", value=len(test_rows), formula="one per acceptance criterion, plus negative and edge cases"),
        Tile(key="open_prs", label="Open pull requests", value=len(pr_rows), hint=f"{sum(r['state'] == 'ready' for r in pr_rows)} ready to merge",
             formula="open or draft pull requests that name the story"),
    ]
    sections = [
        Section(key="story", title="The story", columns=[Col(key="field", label="Field"), Col(key="value", label="Value")],
                rows=[{"field": "Key", "value": item.key}, {"field": "Title", "value": item.title}, {"field": "Status", "value": item.status},
                      {"field": "Assignee", "value": item.assignee or "unassigned"}, {"field": "Module", "value": item.module or "–"},
                      {"field": "Parent", "value": f"{parent.key} {parent.title}" if parent else "–"}], ask=r"\b(story|status|assignee)\b"),
        Section(key="criteria", title="Acceptance criteria", columns=[Col(key="n", label="#", format="num"), Col(key="criterion", label="Criterion")],
                rows=[{"n": n, "criterion": a} for n, a in enumerate(acs, start=1)], empty="The story has no acceptance criteria.",
                ask=r"\b(acceptance|criteria|criterion)\b"),
        Section(key="dependencies", title="Dependencies",
                columns=[Col(key="direction", label=""), Col(key="key", label="Item"), Col(key="title", label="Title"), Col(key="status", label="Status", format="status"),
                         Col(key="assignee", label="Assignee")],
                rows=[{k: v for k, v in r.items() if k != "open"} for r in dep_rows], empty="Nothing blocks it and nothing waits on it.",
                ask=r"\b(block\w*|dependenc\w*|depends)\b"),
        Section(key="documents", title="Relevant documents", description="Sections of the approved documents of the Documentation Pipeline about this story, and why each matched.",
                columns=[Col(key="document", label="Document"), Col(key="section", label="Section"), Col(key="status", label="Status", format="status"),
                         Col(key="why", label="Why it matched"), Col(key="link", label="Link", format="link")],
                rows=doc_rows, empty="No approved document matches this story.", ask=r"\b(hld|lld|design|docs?|documents?|documentation|spec\w*|srs|api doc\w*)\b"),
        Section(key="code", title="Existing code", description="From the Documentation Pipeline's code analysis and the files earlier pull requests changed.",
                columns=[Col(key="kind", label="Kind"), Col(key="what", label="What"), Col(key="where", label="Where"), Col(key="source", label="Source"),
                         Col(key="why", label="Why it is relevant")],
                rows=code_rows, empty="No existing code is known for this story.", ask=r"\b(code|files?|explain|existing|endpoints?|models?)\b"),
        Section(key="approach", title="Implementation approach (suggestion)",
                description="A suggestion derived by rules from the evidence above, not a decision: the developer chooses the implementation.",
                columns=[Col(key="step", label="Step"), Col(key="detail", label="Detail"), Col(key="evidence", label="From")],
                rows=steps, ask=r"\b(implement\w*|approach|build|start|how)\b"),
        Section(key="tests", title="Unit tests to write",
                columns=[Col(key="test", label="Test"), Col(key="kind", label="Kind"), Col(key="given", label="Given"), Col(key="when", label="When"),
                         Col(key="then", label="Then (assertion)"), Col(key="from", label="From")],
                rows=test_rows, empty="No test can be derived: the story has no acceptance criteria.", ask=r"\b(unit )?tests?\b"),
        Section(key="prs", title="Open pull requests for this story",
                columns=[Col(key="ref", label="PR"), Col(key="title", label="Title"), Col(key="author", label="Author"), Col(key="approvals", label="Approvals", format="num"),
                         Col(key="checks", label="Checks", format="status"), Col(key="state", label="Readiness", format="status"), Col(key="why", label="Why"),
                         Col(key="url", label="Link", format="link")],
                rows=[{k: v for k, v in r.items() if k != "mine"} for r in pr_rows], empty="No open pull request names this story.",
                ask=r"\b(prs?|pull requests?|merge\w*)\b"),
    ]
    notes = list(ev["notes"])
    if ev["features"]:
        notes.append("Features of the Documentation Pipeline matched: " + "; ".join(f"{label} ({why})" for label, why in ev["features"][:5]) + ".")
    notes.append("The approach and the tests are suggestions made by rules, not by a model. Drafts by a local model are asked for separately and are "
                 "never committed, pushed or merged: the developer owns the implementation and the merge.")
    summary = (f"{item.key} {item.title} ({item.status}): {len(acs)} acceptance criteria, {len(blockers)} open blocker(s), "
               f"{int(tiles[1].value or 0)} document section(s), {len(code_rows)} piece(s) of existing code, {len(test_rows)} test(s) to write, "
               f"{len(pr_rows)} open pull request(s).")
    return Report(summary=summary, scope={"item": item.key, "person": person}, tiles=tiles, sections=sections, findings=findings, notes=notes,
                  records=1 + len(doc_rows) + len(code_rows) + len(pr_rows), options=opts)


STORY_BRIEF = insights.register(insights.Insight(
    key="story_brief", title="Development assistance", module="dev_assist", tab="engineering", order=12, group="assist",
    description="Development Assistance: a brief for one assigned story with its acceptance criteria, the HLD/LLD/API sections and existing code it "
                "touches, a suggested implementation approach and the unit tests to write. Local model drafts only on request; nothing is committed or merged.",
    Params=Params, compute=compute,
    how=["Takes the story asked for, or the person's first open story of the running sprint (in progress first).",
         "Reads its acceptance criteria and what blocks it.",
         "Finds the features of the Documentation Pipeline it belongs to (Jira key, module, title words, as on the developer workbench) and the sections "
         "of their approved SRS, API, HLD, LLD and SDD that cite the story, its endpoints, data models or requirements, or mention its words.",
         "Lists the existing code: files, endpoints, data models and callers from the pipeline's code analysis, and the files earlier pull requests "
         "changed for the same story or module.",
         "Derives a suggested approach (endpoints to add or change, models, callers, configuration, tests), the risks, one unit test per criterion "
         "plus negative and edge cases, and the open pull requests of the story with their merge readiness.",
         "Gives the brief as a context file for GitHub Copilot, Cursor or Claude Code; a local model can write a draft on request, which is never stored "
         "or committed."],
    runs=["By hand on Engineering → Development assistance.", "From the assistant: \"implementation approach for DDMD-12\".",
          "As an agent in workflows and through MCP (delivery_story_brief)."],
    proposes="Nothing: it advises the developer, who owns the implementation and the merge.",
    phrases=(r"\bhow (do|should|can) i (implement|build|start|code)\b", r"\bimplementation (approach|plan) (for|of)\b", r"\bimplementation approach\b",
             r"\b(brief|briefing) (for|on|of) (the |this |my )?(story|[a-z][a-z0-9]{1,14}-\d+)\b", r"\bcontext (file )?for (the |this |my )?(story|[a-z][a-z0-9]{1,14}-\d+)\b",
             r"\b((show|give|find|list) (me )?)?(the )?(relevant|related) (hld|lld|design|docs?|documents?|code) (sections? )?(for|of|to) (the |this |my )?(story|[a-z][a-z0-9]{1,14}-\d+)\b", r"\bexplain (the )?(existing )?code (for|of)\b",
             r"\bunit tests? (for|of) (the |this |my )?(story|[a-z][a-z0-9]{1,14}-\d+)\b", r"\bwhich unit tests (should|do) i write\b",
             r"\bdevelopment assistance\b", r"\bstory brief\b"),
    examples=("What is the implementation approach for DDMD-12?", "Give me a brief for story DDMD-12.", "Which unit tests should I write for DDMD-12?",
              "Show the relevant HLD for DDMD-12.", "Explain the existing code for DDMD-12."),
    suggestions=("Give me a brief for my story.", "Which unit tests should I write for my story?"), weight=1.5))


# ------------------------------------------------------------------ the context file

SECRET_PATTERNS = [
    (re.compile(r"(https?://)[^/\s:@]+:[^/\s@]+@"), r"\1"),                                              # credentials in a URL
    (re.compile(r"\b(gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|glpat-[A-Za-z0-9_\-]{16,}|xox[abposr]-[A-Za-z0-9-]{10,}|"
                r"AKIA[0-9A-Z]{16}|sk-[A-Za-z0-9_\-]{16,}|eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{5,})"), "[removed]"),
    (re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=\-]{12,}"), r"\1 [removed]"),
    (re.compile(r"(?i)\b(password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key|client[_-]?secret|private[_-]?key)(\"?\s*[:=]\s*)(\"[^\"]*\"|'[^']*'|[^\s,;|]+)"),
     r"\1\2[removed]"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S), "[removed]"),
]


def scrub(text: str) -> str:
    """Removes what looks like a secret: tokens of GitHub, GitLab, Slack, AWS and model providers, bearer tokens, JWTs, password=…,
    private keys, and the user:password part of URLs."""
    for rx, rep in SECRET_PATTERNS:
        text = rx.sub(rep, text)
    return text


def context_file(r: Report) -> str:
    key = r.scope.get("item") or "story"
    today = (r.as_of or "")[:10]
    head = [
        "---",
        f"description: Context for {key}, from Delivery Intelligence (rule-based brief, {today})",
        "alwaysApply: false",
        "---",
        "",
        f"<!-- Context file for coding assistants: {key}. Generated on {today} from the project's records and approved documents, by rules; "
        "no model wrote it. It holds no secrets: anything that looked like a token, a password or credentials in a URL was removed. -->",
        "",
        "## Where to save this file",
        "",
        "- **GitHub Copilot**: `.github/copilot-instructions.md` (for the whole repository), or a prompt file "
        f"`.github/prompts/{key.lower()}.prompt.md` to use for this story only.",
        f"- **Cursor**: `.cursor/rules/{key.lower()}.mdc` (the front matter above is for Cursor; set `alwaysApply` as you need).",
        f"- **Claude Code**: `CLAUDE.md`, or `docs/context/{key.lower()}.md` referenced from `CLAUDE.md` with a line `@docs/context/{key.lower()}.md`.",
        "",
        "## Rules for the assistant",
        "",
        "- The developer owns the implementation, the commits and the merge. Propose code; do not commit, push or merge on your own.",
        "- The approach and the tests below are suggestions derived from records, not decisions. Check them against the code.",
        "- Follow the acceptance criteria and the approved documents; where the code and the documents differ, say so.",
        "",
    ]
    body = insights.markdown(r).split("\n")
    story = next((s for s in r.sections if s.key == "story"), None)
    title = next((row["value"] for row in (story.rows if story else []) if row["field"] == "Title"), "")
    if body and body[0].startswith("# "):
        body[0] = f"# {key}: {title}" if title else f"# {key}"
    return scrub("\n".join(head + body)) + "\n"


def _brief(db: Session, c: Container, ws, actor: str, item: str) -> Report:
    x = find_item(db, ws.id, item)
    return insights.run(STORY_BRIEF, Ctx(db, c.settings, ws.tenant_id, ws.id, actor), {"item_key": x.key})


@project.get("/assist/{item}/context.md")
def assist_context(ws_id: str, item: str, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """The brief of one story (key or id) as a Markdown context file for coding assistants: GitHub Copilot, Cursor and Claude Code, with a
    header saying where to save it. Anything that looks like a token, a password or credentials in a URL is removed. Rule-based: no model."""
    ws = _see(db, c, ws_id, "delivery")
    _see(db, c, ws_id, "dev_assist")
    r = _brief(db, c, ws, actor, item)
    key = r.scope.get("item") or item
    return Response(context_file(r), media_type="text/markdown; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{re.sub(r"[^A-Za-z0-9_.-]", "_", key.lower())}-context.md"'})


# ------------------------------------------------------------------ drafts by a local model

TASKS = {
    "approach": "Write an implementation approach for the story as short numbered steps: what to change where, in which order, and what to watch out for.",
    "code": "Write a code suggestion for the story, as a unified diff or code blocks, for the file given (or the files of the brief). Keep it small and "
            "say which parts are guesses.",
    "tests": "Write unit tests for the story: one per acceptance criterion and the negative and edge cases listed, in the language and test framework "
             "the files of the brief suggest.",
    "explain": "Explain the given file (or the existing code of the brief) in plain words for a developer who has to change it for this story: what it "
               "does, its main functions, and where the story's change would go.",
}


class DraftIn(BaseModel):
    task: Literal["approach", "code", "tests", "explain"]
    path: str = Field(default="", max_length=500)      # a file listed in the brief's existing code
    note: str = Field(default="", max_length=2000)     # what the developer wants to add


_recent: dict[tuple[str, str], list[float]] = defaultdict(list)
RATE = (6, 60.0)           # at most 6 drafts a minute per person and project


def _rate(ws_id: str, actor: str) -> None:
    now = time.monotonic()
    times = [t for t in _recent[(ws_id, actor)] if now - t < RATE[1]]
    if len(times) >= RATE[0]:
        raise HTTPException(429, f"At most {RATE[0]} drafts a minute. Wait a moment and ask again.")
    times.append(now)
    _recent[(ws_id, actor)] = times


def file_text(db: Session, ev_files: dict, path: str, limit: int = 12_000) -> tuple[str | None, str]:
    """The text of a file as the pipeline's analysis read it (read-only, from its stored sources). (text, note)."""
    from app.models import SourceDocument
    f = ev_files.get(path)
    if not f:
        return None, f"{path} is not among the files of the brief."
    if not f.get("code") or not f.get("run"):
        return None, (f"The text of {path} is not available: only the files read by the Documentation Pipeline's code analysis can be read; "
                      "this one is known from a pull request.")
    d = db.scalar(select(SourceDocument).where(SourceDocument.run_id == f["run"], SourceDocument.code == f["code"]))
    if d is None:
        return None, f"The text of {path} is no longer stored."
    text = "\n".join(str(s.get("text") or "") for s in d.sections or [])
    note = "" if len(text) <= limit else f"Only the first {limit} characters of {path} were given to the model."
    return scrub(text[:limit]), note


@project.post("/assist/{item}/draft")
async def assist_draft(ws_id: str, item: str, body: DraftIn, db: Session = Depends(get_db), c: Container = Depends(get_container),
                       actor: str = Depends(get_actor)):
    """A draft by a LOCAL model for one story: task approach, code, tests or explain (optional path: a file of the brief; note: up to 2000
    characters). The brief is the context. Only a local model is asked (never an online one, even when the installation allows it).
    The draft is returned once, marked as written by a model, and never stored, committed, pushed, put in a pull request, Jira or a document:
    the developer owns the implementation and the merge. Only an audit entry is kept (who, story, task, model, size).
    Returns {draft, model, local: true, written_by_model: true, label, warnings}. 409 when the local model is switched off (ai.enabled) or
    none answered."""
    from app.delivery import ai
    ws = _gate(db, c, ws_id, actor, "delivery_work", "draft with the local model", "dev_assist")
    if not config.value(db, ws.tenant_id, ws.id, "ai.enabled"):
        raise HTTPException(409, "The local model is switched off for this project (setting ai.enabled). The brief and the context file work without it.")
    x = find_item(db, ws.id, item)
    ctx = Ctx(db, c.settings, ws.tenant_id, ws.id, actor)
    r = insights.run(STORY_BRIEF, ctx, {"item_key": x.key})
    warnings: list[str] = []
    files = {row["what"] for s in r.sections if s.key == "code" for row in s.rows if row["kind"] == "file"}
    code_text = ""
    if body.path:
        if body.path not in files:
            raise HTTPException(422, "Choose a file listed in the brief's existing code.")
        ev = evidence(ctx, x, db.get(DiWorkItem, x.parent_id) if x.parent_id else None, criteria(x))
        text, note = file_text(db, ev["files"], body.path)
        if note:
            warnings.append(note)
        if text:
            code_text = f"\n\nFile {body.path}:\n```\n{text}\n```"
    elif body.task in ("explain", "code"):
        warnings.append("No file was chosen, so the model saw only the brief, not the code itself.")
    _rate(ws.id, actor)
    brief = scrub(insights.markdown(r))[:14_000]
    system = ("You assist a software developer with one story. " + TASKS[body.task] + " Use only the brief and the file given; do not invent file "
              "names, endpoints or fields that are not in them, and say when something is a guess. Your answer is a draft the developer will check; "
              "the developer commits and merges, never you. Answer in JSON with the key draft (Markdown text).")
    user = f"Brief:\n{brief}{code_text}" + (f"\n\nThe developer adds:\n{scrub(body.note)}" if body.note.strip() else "")
    try:
        data, alias = await ai.ask_json(db, c, ws.tenant_id, ws.id, system, user,
                                        {"type": "object", "properties": {"draft": {"type": "string"}}, "required": ["draft"]},
                                        timeout=180, max_tokens=2000, purpose="delivery.dev_assist")
    except ai.NoModel as e:
        raise HTTPException(409, f"{e} Nothing was drafted; the brief and the context file work without a model.") from None
    draft = scrub(str(data.get("draft") or "")).strip()
    if len(draft) < 10:
        raise HTTPException(422, "The local model gave no usable draft. Ask again or change the note.")
    audit(db, "di.assist.drafted", tenant_id=ws.tenant_id, workspace_id=ws.id, actor=actor, item=x.key, task=body.task, model=alias,
          size=len(draft), path=body.path or None)
    db.commit()
    return {"draft": draft, "model": alias, "local": True, "written_by_model": True, "task": body.task, "item": x.key,
            "label": f"Written by the local model {alias}: a draft for you to check. Nothing is committed, pushed or merged.", "warnings": warnings}
