"""Deterministic document sections and the markdown renderer.

Content is stored as structured blocks so it can be re-rendered when diagrams are drawn (step 14), or when a citation needs checking (step 14).
Block types: para | bullet | step (text, citations), table (headers, rows, row_citations),
diagram (key, title, mermaid), picture (key, title, svg: a file that exists), code (lang, text), note (text).
"""
from __future__ import annotations

import json
import re

from app.domain import openapi
from app.domain.catalog import BUILTIN, Catalog
from app.domain.diagrams import source_map
from app.domain.docsite import slug

GAP_TEXT = {"implemented": "Implemented", "partial": "Partly implemented", "not_found": "Not found in code",
            "cannot_verify": "Cannot verify from code", "unchecked": "Not checked"}
IMPLEMENTATION = "Implementation"      # the column of the SDD that the GAP analysis fills
UNKNOWN_TEXT = "_Not stated in the approved sources._"


def feature_dir(feature: dict, docs_path: str) -> str:
    match = ((feature.get("existing_docs") or {}).get("match") or {})
    if match.get("type") == "dir":
        return match["path"]
    return f"{docs_path.strip('/')}/{slug(feature.get('name') or feature.get('jira_key') or 'feature')}"


def site_path(feature: dict, code: str, docs_path: str, cat: Catalog = BUILTIN) -> str:
    existing = ((feature.get("existing_docs") or {}).get("documents") or {}).get(code)
    if feature.get("action") == "update" and existing:
        return existing["path"]
    return f"{feature_dir(feature, docs_path)}/{cat.file_names[code]}"


def esc(text: str) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


# ------------------------------------------------------------------ renderer

def render(title: str, content: dict, diagram_files: dict[str, str] | None = None) -> str:
    labels = content.get("citation_labels", {})
    notes: dict[str, int] = {}

    def refs(cites: list[str]) -> str:
        out = ""
        for c in cites or []:
            if c not in notes:
                notes[c] = len(notes) + 1
            out += f"[^{notes[c]}]"
        return out

    lines = [f"# {title}", ""]
    if content.get("provenance"):
        lines += [f"_{content['provenance']}_", ""]
    # The document's own open questions go into its "Open questions" section when it has one, not under a second heading.
    asked = list(content.get("open_questions") or [])
    home = next((s for s in content.get("sections", []) if s.get("key") == "questions" or s.get("title", "").strip().lower() == "open questions"), None)
    if home is not None:
        said = {" ".join(str(b.get("text", "")).split()).lower() for b in home.get("blocks", [])}
        extra = [q for q in asked if " ".join(q.split()).lower() not in said]
        blocks = [b for b in home.get("blocks", []) if not (extra and b.get("type") == "para" and b.get("text") == "None.")]
        home = {**home, "blocks": blocks + [{"type": "bullet", "text": q, "citations": []} for q in extra]}
        asked = []
    for s in content.get("sections", []):
        if home is not None and s.get("key") == home.get("key") and s.get("title") == home.get("title"):
            s = home
        lines += [f"## {s['title']}", ""]
        step = 0
        for b in s.get("blocks", []):
            t = b.get("type")
            text = UNKNOWN_TEXT if b.get("text") == "UNKNOWN" else b.get("text", "")
            if t == "para":
                lines += [f"{text}{refs(b.get('citations'))}", ""]
            elif t == "bullet":
                lines.append(f"- {text}{refs(b.get('citations'))}")
            elif t == "step":
                step += 1
                lines.append(f"{step}. {text}{refs(b.get('citations'))}")
            elif t == "note":
                lines += [f"> {text}", ""]
            elif t == "code":
                lines += [f"```{b.get('lang', '')}", b["text"], "```", ""]
            elif t == "table":
                rc = b.get("row_citations")
                headers = b["headers"] + (["Sources"] if rc else [])
                lines += ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
                for i, row in enumerate(b["rows"]):
                    cells = [esc(c) for c in row] + ([refs(rc[i]) or "–"] if rc else [])
                    lines.append("| " + " | ".join(cells) + " |")
                lines.append("")
            elif t == "picture":
                lines += ["", f"![{b['title']}](diagrams/{b['svg']})", ""]
            elif t == "diagram":
                f = (diagram_files or {}).get(b["key"])
                if f:
                    lines += [f"![{b['title']}]({f})", ""]
                else:
                    lines += ["```mermaid", b["mermaid"], "```", ""]
                if b.get("citations"):
                    lines += [f"_What this diagram is drawn from:_{refs(b['citations'][:8])}", ""]
            if t in ("bullet", "step"):
                nxt = s["blocks"][s["blocks"].index(b) + 1] if s["blocks"].index(b) + 1 < len(s["blocks"]) else None
                if not nxt or nxt.get("type") != t:
                    lines.append("")
    if asked:
        lines += ["## Open questions", ""] + [f"- {q}" for q in asked] + [""]
    if notes:
        lines += ["---", ""]
        for c, n in notes.items():
            lines.append(f"[^{n}]: {esc(labels.get(c, c))}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def citations_of(content: dict) -> list[str]:
    out = []
    for s in content.get("sections", []):
        for b in s.get("blocks", []):
            out += b.get("citations") or []
            for rc in b.get("row_citations") or []:
                out += rc
    return list(dict.fromkeys(out))


def unknown_count(content: dict) -> int:
    return sum(1 for s in content.get("sections", []) for b in s.get("blocks", []) if b.get("text") == "UNKNOWN")


# ------------------------------------------------------------------ deterministic sections

def para(text, cites=None):
    return {"type": "para", "text": text, "citations": cites or []}


def bullet(text, cites=None):
    return {"type": "bullet", "text": text, "citations": cites or []}


def issue_link(i: dict) -> str:
    return f"[{i['key']}]({i['url']})" if i.get("url") else i["key"]


def a_facts(f: dict) -> list[dict]:
    if many := f.get("jira_issues"):
        rows = [[issue_link(i), i.get("summary") or "", i.get("type") or "", i.get("status") or "Unknown"] for i in many]
        return [{"type": "table", "headers": ["Jira issue", "Title", "Type", "Status"], "rows": rows}]
    rows = [["Jira issue", f"[{f['jira_key']}]({f['url']})" if f.get("url") else (f.get("jira_key") or "None (kept by name)")],
            ["Jira status", f.get("jira_status") or "Unknown"],
            ["Releases", ", ".join(f.get("fix_versions") or []) or "Not set in Jira"]]
    return [{"type": "table", "headers": ["", ""], "rows": rows}]


_KEY = re.compile(r"^([A-Z][A-Z0-9_]+-\d+)\b[\s:|-]*")


def _jira_row(s: dict) -> tuple[str, str]:
    """Key and title of a Jira source, whose title begins with the key."""
    m = _KEY.match(s["title"])
    return (m.group(1), s["title"][m.end():]) if m else (s.get("external_id") or "", s["title"])


def a_inventory(f: dict, src: dict) -> list[dict]:
    """Every Jira issue and document that the approved source baseline holds."""
    known = {i["key"]: i for i in f.get("jira_issues") or []}
    rows, seen = [], set()
    for i in known.values():
        rows.append([issue_link(i), i.get("summary") or "", i.get("type") or "", i.get("status") or "Not documented", "Issue of the feature"])
        seen.add(i["key"])
    papers = []
    for s in src.get("sources", []):
        if s["category"] == "jira_issue":
            key, title = _jira_row(s)
            if key not in seen:
                seen.add(key)
                link = f"[{key}]({s['ref']})" if str(s["ref"]).startswith("http") else key
                own = key == f.get("jira_key")
                rows.append([link, title, s["doc_type"].replace("_", " ").capitalize(), own and f.get("jira_status") or "Not documented", "Issue of the feature" if own else "Child or linked issue"])
        else:
            papers.append([f"[{s['title']}]({s['ref']})" if str(s["ref"]).startswith("http") else s["title"],
                           {"confluence_page": "Confluence page", "attachment": "Attachment"}.get(s["category"], s["category"].replace("_", " ")), s["doc_type"].upper()])
    if not rows and f.get("jira_key"):
        rows.append([f"[{f['jira_key']}]({f['url']})" if f.get("url") else f["jira_key"], f.get("name") or "", "", f.get("jira_status") or "Not documented", "Issue of the feature"])
    out = [{"type": "table", "headers": ["Jira issue", "Title", "Type", "Status in Jira", "Relation"], "rows": rows}] if rows else [para("No Jira issue belongs to this feature.")]
    return out + ([{"type": "note", "text": "**Documents**"}, {"type": "table", "headers": ["Document", "Where", "Kind"], "rows": papers}] if papers else [])


def a_trace(ev, src: dict, gap_items: list[dict]) -> list[dict]:
    """Each approved requirement with the issue and the page it comes from, and the code that shows it."""
    if not ev.requirements:
        return [para("No approved requirements.")]
    links = {s["title"]: s for s in src.get("sources", [])}
    gaps = {g["requirement"]: g for g in gap_items}
    rows, rc = [], []
    for r in ev.requirements:
        jira, pages = {}, {}
        for c in r.get("citations", []):
            it = ev.items.get(c)
            title = it.meta.get("doc") if it else None
            if not title:
                continue
            s = links.get(title, {})
            http = str(s.get("ref", "")).startswith("http")
            if m := _KEY.match(title):
                jira[m.group(1)] = f"[{m.group(1)}]({s['ref']})" if http else m.group(1)
            else:
                pages[title] = f"[{title}]({s['ref']})" if http else title
        g = gaps.get(f"REQ:{r['req_id']}")
        rows.append([r["req_id"], r["statement"], ", ".join(jira.values()) or "Not documented", ", ".join(pages.values()) or "–", gap_text(g) if g else "Not checked"])
        rc.append([f"REQ:{r['req_id']}", *r.get("citations", [])[:3]])
    return [{"type": "table", "headers": ["Requirement", "Statement", "Jira issue", "Document", "Check against the code"], "rows": rows, "row_citations": rc}]


def a_documents(f: dict, docs_path: str, cat: Catalog = BUILTIN) -> list[dict]:
    here = feature_dir(f, docs_path)
    out = []
    for c in sorted(f["documents"]):
        rel = site_path(f, c, docs_path, cat)
        rel = rel[len(here) + 1:] if rel.startswith(here + "/") else "../" * here.count("/") + rel
        out.append(bullet(f"[{cat.title(c)}]({rel})"))
    return out


def b_links(f: dict, src: dict, ev, docs_path: str) -> list[dict]:
    rows, cites = [], []
    listed = {s.get("external_id") for s in src.get("sources", [])}
    for i in f.get("jira_issues") or []:
        if i["key"] not in listed:   # the others follow with the sources
            rows.append(["Jira", f"{issue_link(i)} {i.get('summary') or ''}", "Feature issue"])
            cites.append([])
    if f.get("jira_key"):
        rows.append(["Jira", f"[{f['jira_key']} {f.get('name') or ''}]({f['url']})" if f.get("url") else f["jira_key"],
                     "Feature issue"])
        cites.append([])
    for s in src.get("sources", []):
        link = f"[{s['title']}]({s['ref']})" if str(s["ref"]).startswith("http") else s["title"]
        rows.append([{"jira_issue": "Jira", "confluence_page": "Confluence", "attachment": "Attachment"}.get(s["category"], s["category"]),
                     link, f"{s['doc_type'].upper()}{', version ' + str(s['version']) if s.get('version') else ''}"])
        cites.append([])
    for r in src.get("repositories", []):
        if r["included"]:
            rows.append(["Code", f"{r['repo']} @ `{(r.get('sha') or '')[:10]}`", f"{r['kind']}, branch {r.get('branch')}"])
            cites.append([f"REPO:{r['repo'].split('/')[-1]}"] if f"REPO:{r['repo'].split('/')[-1]}" in ev.items else [])
    for p in src.get("postman", []):
        rows.append(["Swagger", p["name"], f"{p['requests']} operations"] if p.get("format") == "swagger" else ["Postman", p["name"], f"{p['requests']} requests"])
        cites.append([])
    existing = (f.get("existing_docs") or {}).get("match")
    if existing and existing.get("html_url"):
        rows.append(["Previous documentation", f"[{existing['path']}]({existing['html_url']})", "Before this update"])
        cites.append([])
    return [{"type": "table", "headers": ["Kind", "Link", "Notes"], "rows": rows}]


def c_requirements(ev, types: tuple[str, ...] | None = None) -> list[dict]:
    """The approved requirements by type, each row citing its requirement ID. `types`: only these (the BRD lists business requirements and
    constraints, the PRD business and functional ones)."""
    out = []
    by_type: dict[str, list] = {}
    for r in ev.requirements:
        if types and r["type"] not in types:
            continue
        by_type.setdefault(r["type"], []).append(r)
    names = {"business": "Business requirements", "functional": "Functional requirements",
             "non_functional": "Non-functional requirements", "constraint": "Constraints"}
    for typ in ("business", "functional", "non_functional", "constraint"):
        rs = by_type.get(typ, [])
        if not rs:
            continue
        out.append({"type": "note", "text": f"**{names[typ]}** ({len(rs)})"})
        rows = [[r["req_id"], r["statement"] + (" (wording edited by the reviewer)" if r.get("origin") == "human" else ""),
                 "; ".join(a["statement"] for a in r.get("acceptance_criteria", [])) or "–"] for r in rs]
        out.append({"type": "table", "headers": ["ID", "Requirement", "Acceptance criteria"], "rows": rows,
                    "row_citations": [[f"REQ:{r['req_id']}", *r.get("citations", [])[:3]] for r in rs]})
    if not out:
        out.append(para("UNKNOWN"))
    return out


def c_decisions(rf: dict) -> list[dict]:
    out = []
    for c in rf.get("conflicts", []):
        res = {"prefer": f"{c.get('prefer')} was kept; the other version was rejected",
               "keep_all": "all versions were kept", "open_question": "it was left as an open question"}.get(c.get("resolution"), "undecided")
        out.append(bullet(f"{c['statement']} ({', '.join(c.get('requirements', []))}): {res}"
                          + (f". Reviewer note: {c['note']}" if c.get("note") else "") + ".", []))
    if rf.get("rejected"):
        out.append(bullet(f"Rejected by the reviewer and not part of this specification: {', '.join(rf['rejected'])}."))
    return out or [para("No conflicts needed a decision.")]


def c_questions(rf: dict) -> list[dict]:
    out = [bullet(q) for q in rf.get("open_questions", [])] or [para("None.")]
    if rf.get("clarifications"):     # Clarify open questions: what was asked, the answer and who gave it, when and how
        out.append({"type": "note", "text": "**Answered before the requirements were approved**"})
        rejected = set(rf.get("rejected", []))
        for c in rf["clarifications"]:
            if c["outcome"] == "not_needed":
                out.append(bullet(f"{c['question']} Not needed: {c['answer']}"))
                continue
            added = "" if not c.get("req_id") else (f" The requirement it proposed, {c['req_id']}, was rejected by the reviewer."
                                                    if c["req_id"] in rejected else f" This adds requirement {c['req_id']}.")
            out.append(bullet(f"{c['question']} Answer ({c['source']}): {c['answer']}{added}"))
    return out


def d_sections(a) -> dict[str, list[dict]]:
    if told := openapi.described(a):
        return {"overview": [para(f"No endpoint was found in code for this feature. The {len(told)} operation(s) below are taken from the Swagger file and "
                                  "were not checked against code.")],
                "endpoints": [{"type": "table", "headers": ["Method", "Path", "Summary", "Responses", "Described in"],
                               "rows": [[x["method"], f"`{x['path']}`", esc(x["postman"]), ", ".join(x["responses"]), "Swagger"] for x in told],
                               "row_citations": [[f"API:{x['method']} {x['path']}"] for x in told]}],
                "reconciliation": [para("There was no code to compare the Swagger file with.")],
                "spec": [{"type": "code", "lang": "json", "text": json.dumps(a.openapi, indent=2)}]}
    if a is None or not a.endpoints:
        msg = para("No endpoints were found in the analysed code for this feature.")
        return {"overview": [msg], "endpoints": [], "reconciliation": [], "spec": []}
    names = {"Postman": "the Postman collection", "Swagger": "the Swagger file"}.get(against := a.reconciliation.get("against", "Postman"), "the Swagger file or the Postman collection")
    ov = [para(f"{len(a.endpoints)} endpoint(s) were found in the code at the pinned commits. The OpenAPI specification "
               f"below is generated from that code, with names, descriptions and examples from {names} "
               f"where one matched. It is {'valid' if a.openapi_valid else 'not valid: ' + '; '.join(a.openapi_errors[:3])}.",
               [f"REPO:{r['repo'].split('/')[-1]}" for r in a.repos if not r.get("error")])]
    rows, rc = [], []
    for e in a.endpoints:
        op = a.openapi.get("paths", {}).get(e["path"], {}).get(e["method"].lower(), {})
        rows.append([e["method"], f"`{e['path']}`", op.get("summary", ""), ", ".join(e.get("statuses", [])),
                     f"{e['repo'].split('/')[-1]} {e['file']}:{e['line']}"])
        rc.append([f"API:{e['method']} {e['path']}"] + ([e["code_section"]] if e.get("code_section") else []))
    rec = a.reconciliation
    recon = [para(rec.get("summary", ""))]
    for label, key in ((f"In code but not in {against}", "only_in_code"), (f"In {against} but not in the pinned code", "only_in_postman")):
        items = rec.get(key, [])
        if items:
            recon.append({"type": "note", "text": f"**{label}**"})
            for x in items:
                tag = f"{x.get('source') or 'Postman'} only: " if key == "only_in_postman" else ""
                recon.append(bullet(f"{tag}{x['method']} `{x['path']}`" + (f" ({x['postman']})" if x.get("postman") else ""),
                                    [x["code_section"]] if x.get("code_section") else []))
    return {"overview": ov,
            "endpoints": [{"type": "table", "headers": ["Method", "Path", "Summary", "Responses", "Implemented in"],
                           "rows": rows, "row_citations": rc}],
            "reconciliation": recon,
            "spec": [{"type": "code", "lang": "json", "text": json.dumps(a.openapi, indent=2)}]}


KIND_TEXT = {"frontend": "Frontend", "backend": "Backend", "mobile": "Mobile app", "data": "Data", "gateway": "API gateway",
             "shared": "Shared library", "infra": "Infrastructure", "other": "Other"}


def repo_table(a) -> list[dict]:
    """The repositories a topic is based on, with the branch and commit of each."""
    if a is None or not a.repos:
        return [para("No repository was chosen. This is based on the notes and documents only.")]
    rows = [[r["repo"], KIND_TEXT.get(r["kind"], r["kind"]), r.get("branch") or "–", f"`{r['sha'][:10]}`",
             f"Not readable: {r['error']}" if r.get("error") else
             f"{r['files_scanned']} of {r['files_in_tree']} files read, {r['endpoints']} endpoint(s)"] for r in a.repos]
    return [{"type": "table", "headers": ["Repository", "Part", "Branch", "Commit", "What was read"], "rows": rows}]


def parts_sections(a) -> list[dict]:
    out = repo_table(a)
    tech: dict[str, list[str]] = {}
    for r in a.repos if a else []:
        for t in r.get("tech") or []:
            tech.setdefault(t["name"], []).append(f"{r['repo'].split('/')[-1]} {t['file']}:{t['line']}")
    if tech:
        out += [para("Databases, queues and other technologies named in build and configuration files. This shows what each "
                     "repository is set up to use, not that every part of it does."),
                {"type": "table", "headers": ["Technology", "Declared in"], "rows": [[k, ", ".join(v)] for k, v in sorted(tech.items())]}]
    return out


def e_sections(a, ev=None) -> dict[str, list[dict]]:
    if a is None or not a.diagrams:
        none = para("No related code was analysed for this feature, so components and calls cannot be drawn.")
        d = source_map(ev) if ev else None
        if d is None:
            return {"context": [none], "sequences": [], "basis": []}
        return {"context": [none, para("This diagram shows the approved requirements and the sources they come from."),
                            {"type": "diagram", "key": d["key"], "title": d["title"], "mermaid": d["mermaid"]}],
                "sequences": [], "basis": [bullet(x) for x in d["basis"]]}
    comp = a.diagrams[0]
    seqs = a.diagrams[1:]
    context = [{"type": "diagram", "key": comp["key"], "title": comp["title"], "mermaid": comp["mermaid"]}]
    if comp.get("dotted"):
        context.append({"type": "note", "text": "Solid lines were found in the code and its configuration. Dotted lines are described "
                        "in the notes and documents, or lead to APIs outside the chosen repositories."})
    return {"context": context,
            "sequences": [b for d in seqs for b in ({"type": "note", "text": f"**{d['title']}**"},
                                                     {"type": "diagram", "key": d["key"], "title": d["title"],
                                                      "mermaid": d["mermaid"]})] or [para("No front-end call matched a back-end endpoint.")],
            "basis": [bullet(x) for d in a.diagrams for x in d.get("basis", [])]}


def g_endpoints(a) -> list[dict]:
    if a is None or not a.endpoints:
        return [para("No endpoints were found in the analysed code.")]
    return [{"type": "table", "headers": ["Endpoint", "Handler", "File"],
             "rows": [[f"{e['method']} `{e['path']}`", f"`{esc(e['handler'])[:90]}`", f"{e['file']}:{e['line']}"] for e in a.endpoints],
             "row_citations": [[e["code_section"]] if e.get("code_section") else [] for e in a.endpoints]}]


def g_models(a) -> list[dict]:
    if a is None or not a.data_models:
        return [para("No data models were found in the analysed code.")]
    return [{"type": "table", "headers": ["Model", "Store", "Fields", "File"],
             "rows": [[m["name"], m.get("store") or "–", ", ".join(m["fields"]) or "–", f"{m['file']}:{m['line']}"]
                      for m in a.data_models],
             "row_citations": [[f"MODEL:{m['name']}"] for m in a.data_models]}]


def gap_text(g: dict | None) -> str:
    if g is None:
        return "Not checked"
    text = "No matching code (words compared)" if g.get("method") == "words" and not g.get("override") else GAP_TEXT[effective_class(g)]
    return f"{text}. {dismissed_text(g)}" if g.get("dismissed") else text


def dismissed_text(g: dict) -> str:
    """Why a person does not count this result as a gap."""
    d = g["dismissed"]
    return f"Dismissed as {'a false positive' if d['why'] == 'false_positive' else 'not needed'}: {d['reason'].rstrip('.')}."


def code_place(title: str) -> str | None:
    """'event.ts lines 1-60' of 'org/repo src/event.ts lines 1-60'."""
    m = re.search(r"(\S+) (lines \d+-\d+)$", title)
    return f"{m.group(1).split('/')[-1]} {m.group(2)}" if m else None


def h_traceability(ev, gap_items: list[dict], note: str = "") -> list[dict]:
    if not ev.requirements:
        return [para("No approved requirements.")]
    if not gap_items:
        return [{"type": "table", "headers": ["Requirement", "Statement"], "rows": [[r["req_id"], r["statement"]] for r in ev.requirements],
                 "row_citations": [[f"REQ:{r['req_id']}"] for r in ev.requirements]}]
    by_req, known = {g["requirement"]: g for g in gap_items}, getattr(ev, "items", {})
    rows, rc = [], []
    for r in ev.requirements:
        g = by_req.get(f"REQ:{r['req_id']}")
        # code that only shares words with the requirement is no evidence
        code = [c for c in (g or {}).get("citations", []) if not c.startswith("REQ:")] if g and g["classification"] != "unchecked" else []
        rows.append([r["req_id"], r["statement"], gap_text(g),
                     ", ".join((code_place(known[c].title) if c in known else None) or c for c in code) or "–"])
        rc.append([f"REQ:{r['req_id']}", *code])
    return [*([para(note)] if note else []),
            {"type": "table", "headers": ["Requirement", "Statement", IMPLEMENTATION, "Code evidence"], "rows": rows, "row_citations": rc}]


def has_implementation(content: dict) -> bool:
    return any(IMPLEMENTATION in (b.get("headers") or []) for s in content.get("sections", []) for b in s.get("blocks", []))


def effective_class(g: dict) -> str:
    return (g.get("override") or {}).get("classification") or g["classification"]


def j_sections(items: list[dict], questions: list[str]) -> dict[str, list[dict]]:
    counts = {k: 0 for k in GAP_TEXT}
    for g in items:
        counts[effective_class(g)] += 1
    summary = [para(f"{len(items)} approved requirement(s) were compared with the code at the pinned commits: "
                    + ", ".join(f"{n} {GAP_TEXT[k].lower()}" for k, n in counts.items() if n) + ".")]
    if any(g.get("override") for g in items):
        summary.append(para(f"{sum(1 for g in items if g.get('override'))} result(s) were changed by a reviewer; "
                            "the model's original result is kept in the history."))
    if n := sum(1 for g in items if g.get("dismissed")):
        summary.append(para(f"{n} result(s) were dismissed by a reviewer. They are still listed, with the reason."))
    if n := sum(1 for g in items if g.get("tickets")):
        summary.append(para(f"{n} requirement(s) have a ticket."))
    rows, rc = [], []
    for g in items:
        ov = g.get("override")
        note = g["statement"]
        if not g.get("verified", True):
            note += " (The model's code evidence could not be verified, so the result was lowered to 'cannot verify'.)"
        if ov:
            note += f" Reviewer: changed from '{GAP_TEXT[g['classification']]}' by {ov['by']}: {ov['note']}"
        if d := g.get("dismissed"):
            note += f" {dismissed_text(g)[:-1]} ({d['by']}, {d['at'][:10]})."
        for t in g.get("tickets") or []:
            note += f" Ticket {t['key']}" + (f" ({t['status']})." if t["status"] else ".")
        rows.append([g["requirement"].removeprefix("REQ:"), GAP_TEXT[effective_class(g)], note])
        rc.append(g.get("citations", []))
    return {"summary": summary,
            "table": [{"type": "table", "headers": ["Requirement", "Result", "Explanation"], "rows": rows, "row_citations": rc}],
            "questions": [bullet(q) for q in questions] or [para("None.")]}


def provenance(feature: dict, src_fp: str, req_version: int, analysis, quick: dict | None = None) -> str:
    code = ", ".join(f"{r['repo'].split('/')[-1]}@{r['sha'][:7]}" for r in (analysis.repos if analysis else [])
                     if r.get("sha"))
    example = " The code is made-up example data, because GitHub is not connected." if any(
        r.get("mock") for r in (analysis.repos if analysis else [])) else ""
    if quick:
        return (f"Created without Jira by {quick.get('started_by', 'a user')}, from the repositories, branches and notes they chose"
                + (f" (code at {code})" if code else "") + ". The sources were not reviewed by anyone else first." + example)
    return (f"Generated from approved source baseline {src_fp[:10]} and requirement baseline v{req_version}"
            + (f", code at {code}" if code else "") + ". Every statement links to its evidence below." + example)


def strip_md(text: str) -> str:
    return re.sub(r"\[\^\d+\]", "", text)
