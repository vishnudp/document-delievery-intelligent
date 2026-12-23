"""What people do about a result of the GAP analysis: create a ticket, link one that exists, or dismiss the result with a reason.

Nothing here happens by itself. The app prepares a ticket; a person reads it, changes it and sends it (app/api/gap_actions.py). What was done is
kept with the feature and the wording of the requirement (GapAction), so the next analysis and the next run show it again. When the wording
changed, it is only shown as a hint: whether it still holds is for a person to decide.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from urllib.parse import quote

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain import docbuild, gap
from app.domain.extract import adf_text
from app.domain.jira_lists import safe_words
from app.models import GapAction
from app.security import redact_text

JIRA, OTHER = "jira", "other"
WHY = {"false_positive": "false positive", "not_needed": "not needed"}
ALIKE = 0.6             # share of common words from which another wording counts as the same subject
TITLE = 200
KEY = re.compile(r"\b[A-Z][A-Z0-9]+-\d+\b")


# ------------------------------------------------------------------ what was done before

def text_key(text: str) -> str:
    return hashlib.sha256(re.sub(r"\s+", " ", text).strip(" .").casefold().encode()).hexdigest()


def feature_key(f) -> str:
    return f.master_id or f.id


def ticket_out(a: GapAction) -> dict:
    return {"id": a.id, "key": a.key, "title": a.title, "url": a.url, "status": a.status, "closed": a.closed, "tool": a.tool, "origin": a.origin, "mock": a.mock,
            "by": a.by, "at": a.at.isoformat(), "found": a.found}


def dismissed_out(a: GapAction, run_id: str) -> dict:
    return {"id": a.id, "why": a.why, "reason": a.reason, "by": a.by, "at": a.at.isoformat(), "found": a.found, "earlier_run": a.run_of != run_id}


def attach(db: Session, ws_id: str, fkey: str, run_id: str, items: list[dict]) -> None:
    """Adds `tickets`, `dismissed` and `earlier` (done for a similar requirement that is no longer there) to every result."""
    by_text: dict[str, list[GapAction]] = {}
    for a in db.scalars(select(GapAction).where(GapAction.workspace_id == ws_id, GapAction.feature_key == fkey).order_by(GapAction.at)):
        if a.kind == "dismissed" or a.key:
            by_text.setdefault(a.text_key, []).append(a)
    keys = {id(i): text_key(i["text"]) for i in items}
    old = [(gap.stems(rows[0].text), a) for k, rows in by_text.items() if k not in keys.values() for a in rows]
    for i in items:
        mine = by_text.get(keys[id(i)], [])
        i["tickets"] = [ticket_out(a) for a in mine if a.kind == "ticket"]
        i["dismissed"] = next((dismissed_out(a, run_id) for a in mine if a.kind == "dismissed"), None)
        i["earlier"] = []
        if old and not mine:
            words = gap.stems(i["text"])
            close = [(len(words & w) / (len(words | w) or 1), a) for w, a in old]
            i["earlier"] = [{"text": a.text, "kind": a.kind, **(ticket_out(a) if a.kind == "ticket" else dismissed_out(a, run_id))}
                            for s, a in sorted(close, key=lambda x: -x[0]) if s >= ALIKE][:3]


def is_gap(i: dict) -> bool:
    """Something to act on: not implemented, or not known."""
    return docbuild.effective_class(i) in ("partial", "not_found", "cannot_verify")


def actions(items: list[dict]) -> dict[str, int]:
    left = [i for i in items if is_gap(i) and not i.get("dismissed")]
    return {"gaps": len(left), "with_ticket": sum(1 for i in left if i.get("tickets")), "dismissed": sum(1 for i in items if i.get("dismissed"))}


# ------------------------------------------------------------------ preparing a ticket

def _cut(text: str, n: int) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= n else text[:n - 1].rsplit(" ", 1)[0] + "…"


_PLACE = re.compile(r"^(\S+/\S+) (.+) lines (\d+)-(\d+)$")


def _link(repo: dict | None, path: str, a: int, b: int) -> str:
    return "" if repo is None or repo.get("mock") else f"https://github.com/{repo['repo']}/blob/{repo['sha']}/{quote(path)}#L{a}-L{b}"


def _code_lines(st, g: dict) -> list[str]:
    """The code a result is about: file, lines, address, and the quoted line."""
    repos = {r["repo"]: r for r in st.code_from}
    close = {p.id: p for p in reversed(st.matches[g["requirement"].removeprefix("REQ:")].parts)}      # the best part of each section
    out, quoted = [], g["evidence_quote"].strip()
    for cid in g["citations"]:
        item = st.code.items.get(cid)
        if item is None:
            continue
        m = _PLACE.match(item.title)
        if m is None:
            out.append(f"- {item.label}")
            continue
        repo, path, first, a, b = m[1], m[2], int(m[3]), int(m[3]), int(m[4])
        if quoted and (at := item.text.find(quoted)) >= 0:
            a = first + item.text[:at].count("\n")
            b = a + quoted.count("\n")
        elif cid in close:
            a, b = first + close[cid].start, first + close[cid].end - 1
        link = _link(repos.get(repo), path, a, b)
        sha = f", commit {repos[repo]['sha'][:10]}" if repo in repos else ""
        out.append(f"- {path}, {f'line {a}' if a == b else f'lines {a} to {b}'} ({repo}{sha})" + (f" {link}" if link else ""))
    if quoted:
        out += ["```", redact_text(quoted), "```"]
    return out


def evidence(st, g: dict, screen: dict | None, ui: dict) -> str:
    lines = _code_lines(st, g)
    cls = docbuild.effective_class(g)
    said = {"implemented": "Code:", "partial": "Code that does a part of it:"}.get(cls if g["method"] == "model" else "", "Code with similar words. It may or may not be about this:")
    if lines:
        out = [said, *lines]
    else:
        out = [f"No code with the words of this requirement was found in {st.code_from_text()}. The code may use other names."]
    if screen and screen["seen"]:
        out += ["", f"Screen: “{screen['screen']}”, {screen['path']}, seen as {screen['role']} in {screen['portal']}. Words of the requirement are on it; this does not prove that it works."]
    elif screen:
        out += ["", f"Screens: not found on the {ui.get('screens', 0)} screens that were opened on {(ui.get('at') or '')[:10]}."]
    return "\n".join(out)


def draft(st, g: dict, screen: dict | None) -> dict:
    """A ticket to start from. Everything in it comes from the requirement and the result; nothing is made up."""
    rid, name = g["requirement"].removeprefix("REQ:"), st.feature["name"] or st.feature["label"]
    own = [_cut(a["statement"], 1000) for a in st.reqs[rid].get("acceptance_criteria") or [] if a.get("statement")]
    ov, found = g["override"], docbuild.GAP_TEXT[docbuild.effective_class(g)]
    text = [f"Requirement {rid} of {name}: {g['text']}", "",
            f"Result of the GAP analysis: {found}. {ov['note'] if ov else g['statement']}", "", f"Compared with {st.code_from_text()}."]
    return {"title": _cut(f"{name}: {g['text']}", TITLE), "description": "\n".join(text), "criteria": own or [_cut(g["text"], 1000)], "own_criteria": bool(own),
            "evidence": evidence(st, g, screen, (st.row.ui if st.row else None) or {}), "picture": (screen or {}).get("svg") if (screen or {}).get("seen") else None}


def compose(description: str, criteria: list[str], evidence_: str, actor: str) -> str:
    """The text of the ticket: what a person confirmed, under the usual headings."""
    out = [description.strip()]
    if rows := [re.sub(r"\s+", " ", c).strip() for c in criteria if c.strip()]:
        out += ["## Acceptance criteria", "\n".join(f"- {c}" for c in rows)]
    if evidence_.strip():
        out += ["## Evidence", evidence_.strip()]
    return "\n\n".join([*filter(None, out), f"Checked and sent by {actor} from the GAP analysis of the documentation app."])


_WEB = re.compile(r"https?://[^\s<>]+[^\s<>.,;:)]")


def _inline(text: str) -> list[dict]:
    out, last = [], 0
    for m in _WEB.finditer(text):
        out += [{"type": "text", "text": text[last:m.start()]}] if m.start() > last else []
        out.append({"type": "text", "text": m[0], "marks": [{"type": "link", "attrs": {"href": m[0]}}]})
        last = m.end()
    return out + ([{"type": "text", "text": text[last:]}] if last < len(text) else [])


def to_adf(text: str) -> dict:
    """Headings (##), bullets (-), code between ``` and paragraphs as Jira stores them (Atlassian Document Format)."""
    blocks: list[dict] = []
    para: list[str] = []

    def flush() -> None:
        if para:
            rows: list[dict] = []
            for n, line in enumerate(para):
                rows += ([{"type": "hardBreak"}] if n else []) + _inline(line)
            blocks.append({"type": "paragraph", "content": rows})
            para.clear()

    lines, i = text.replace("\r\n", "\n").split("\n"), 0
    while i < len(lines):
        line = lines[i].rstrip()
        if line.startswith("```"):
            flush()
            end = next((k for k in range(i + 1, len(lines)) if lines[k].startswith("```")), len(lines))
            code = "\n".join(lines[i + 1:end])
            if code.strip():
                blocks.append({"type": "codeBlock", "content": [{"type": "text", "text": code}]})
            i = end
        elif m := re.match(r"(#{1,6}) +(.+)", line):
            flush()
            blocks.append({"type": "heading", "attrs": {"level": len(m[1])}, "content": _inline(m[2])})
        elif m := re.match(r"\s*[-*] +(.+)", line):
            flush()
            if not blocks or blocks[-1]["type"] != "bulletList":
                blocks.append({"type": "bulletList", "content": []})
            blocks[-1]["content"].append({"type": "listItem", "content": [{"type": "paragraph", "content": _inline(m[1])}]})
        elif line.strip():
            para.append(line.strip())
        else:
            flush()
        i += 1
    flush()
    return {"type": "doc", "version": 1, "content": blocks or [{"type": "paragraph", "content": []}]}


# ------------------------------------------------------------------ what Jira wants to know

GIVEN = {"project", "issuetype", "summary", "description", "labels", "parent", "reporter", "attachment"}     # the app sends these, or Jira fills them in


def asked_fields(rows: list[dict]) -> list[dict]:
    """Required fields the app does not fill in itself, and how a person can set them once for the project."""
    out = []
    for f in rows:
        if not f.get("required") or f.get("hasDefaultValue") or f["fieldId"] in GIVEN:
            continue
        schema, allowed = f.get("schema") or {}, f.get("allowedValues")
        long = str(schema.get("custom") or "").endswith(":textarea") or schema.get("system") == "environment"
        kind = ("many" if schema.get("type") == "array" else "one") if allowed and all(isinstance(v, dict) and v.get("id") for v in allowed) else \
            {"string": "long" if long else "text", "number": "number"}.get(schema.get("type"), "unknown")
        out.append({"id": f["fieldId"], "name": f.get("name") or f["fieldId"], "kind": kind,
                    "options": [{"id": str(v["id"]), "name": str(v.get("name") or v.get("value") or v["id"])} for v in allowed][:300] if kind in ("one", "many") else []})
    return out


def field_value(kind: str, value: str):
    if kind == "number":
        return float(value) if "." in value else int(value)
    return {"one": {"id": value}, "many": [{"id": value}], "long": to_adf(value)}.get(kind, value)


def jira_fields(own: dict, title: str, text: str, parent: str | None) -> dict:
    return {"project": {"key": own["project"]["key"]}, "issuetype": {"id": own["type"]["id"]}, "summary": _cut(title, 250), "description": to_adf(text),
            **({"labels": own["labels"]} if own.get("labels") else {}), **({"parent": {"key": parent}} if parent else {}),
            **{k: field_value(f["kind"], f["value"]) for k, f in (own.get("fields") or {}).items()}}


# ------------------------------------------------------------------ tickets that exist

FIELDS = "summary,status,issuetype,parent,updated,description"


@dataclass
class Found:
    rows: list[dict] = field(default_factory=list)
    words: str = ""
    error: str | None = None
    mock: bool = False


def state_of(issue: dict) -> dict:
    f = issue.get("fields") or {}
    s = f.get("status") or {}
    cat = (s.get("statusCategory") or {}).get("key")
    return {"key": issue["key"], "title": (f.get("summary") or "")[:500], "status": s.get("name"), "closed": cat == "done" if cat else s.get("name") in ("Done", "Closed", "Resolved"),
            "type": (f.get("issuetype") or {}).get("name"), "updated": (f.get("updated") or "")[:10] or None}


def search_words(text: str, common: set[str]) -> list[str]:
    """The words of a requirement that say most: not the feature's name, long ones first."""
    words = [w for w in re.findall(r"[^\W\d_]{3,}", text) if (s := gap.stems(w)) and not s & common]
    return sorted(dict.fromkeys(w.lower() for w in words), key=lambda w: -len(w))[:8]


async def similar(c, text: str, common: set[str], projects: list[str], parents: list[str], typed: str = "", closed: bool = False) -> Found:
    """Jira issues about the same thing, open ones unless `closed`. Found by words, so a person decides. `typed`: words or a key of a person."""
    if typed and (m := KEY.fullmatch(typed.strip().upper())):
        r = await c.tools.call("jira.get_issue", {"key": m[0]}, refresh=True)
        return Found([{**state_of(r.data), "shared": None, "of": 0}], m[0], None, r.mock) if r.ok else Found(words=m[0], error=f"{m[0]} was not found in Jira, or this app may not see it.", mock=r.mock)
    words = [w for w in safe_words(typed).split() if len(w) > 2][:8] if typed else search_words(text, common)
    if not words and not parents:
        return Found()
    still = "" if closed else " AND statusCategory != Done"
    scope = f"project in ({', '.join(projects)}) AND " if projects else ""
    asks = [f"{scope}({' OR '.join(f'summary ~ {_q(w)}' for w in words)}){still} ORDER BY updated DESC"] if words else []
    if parents and not typed:
        asks.append(f"parent in ({', '.join(parents)}){still} ORDER BY updated DESC")
    got = await c.workers.gather_io(c.tools.call("jira.search", {"jql": q, "max_results": 100, "fields": FIELDS}, refresh=True) for q in asks)
    ok = [r for r in got if not isinstance(r, BaseException) and r.ok]
    out = Found(words=", ".join(words), mock=any(r.mock for r in ok))
    if not ok:
        bad = got[0]
        out.error = f"Jira could not be searched: {bad if isinstance(bad, BaseException) else bad.error}"
        return out
    want = (gap.stems(" ".join(words)) if typed else gap.stems(text) - common) or gap.stems(text)
    rows = {}
    for i in (i for r in ok for i in r.data.get("issues", [])):
        f = i.get("fields") or {}
        head, body = gap.stems(f.get("summary") or ""), gap.stems(adf_text(f.get("description"))[:4000])
        n, top = len(want & (head | body)), len(want & head)
        if i["key"] not in parents and (typed or (n >= 2 and n >= 0.4 * len(want))):
            rows[i["key"]] = (-(n + top), {**state_of(i), "shared": n, "of": len(want)})
    out.rows = [r for _, r in sorted(rows.values(), key=lambda x: (x[0], x[1]["key"]))][:10]
    return out


def _q(word: str) -> str:
    return '"' + re.sub(r'["\\]', " ", word) + '"'
