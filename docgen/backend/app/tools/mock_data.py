"""Deterministic sample data for mock adapters.

Everything here is invented for trying the app without credentials. Keys use the MOCK project, page ids start
with 9, repositories live under 'mock-org', and every result carries mock=True, so none of it can pass as
evidence about the real iGOT platform.
"""
from __future__ import annotations

import base64
import hashlib

from app.tools import mock_code as mc
import io
import re

FEATURES = {
    "MOCK-101": ("Event Hub", ["Q7"]),
    "MOCK-102": ("AI Assessment Tools", ["Q9"]),
    "MOCK-103": ("AI Tutor", ["Q10"]),
    "MOCK-104": ("Access Control", ["Q3"]),
    "MOCK-105": ("Samuhik Charcha", ["Q12"]),
    "MOCK-106": ("Competency Passbook", ["Q5"]),
    "MOCK-107": ("Event Hub Analytics", ["Q11"]),
    "MOCK-108": ("Discussion Forum", ["Q4"]),
    "MOCK-109": ("Discussion Forum", ["Q8"]),
}
NOW = "2026-11-28T10:00:00.000+0000"


def _sha(*parts: str) -> str:
    return hashlib.sha1("|".join(parts).encode()).hexdigest()


def _num(key: str) -> int:
    return int(key.split("-")[1])


def name_of(key: str) -> str:
    return FEATURES.get(key, (f"Sample issue {key}", []))[0]


def _adf(paragraphs: list[str]) -> dict:
    return {"type": "doc", "version": 1, "content": [
        {"type": "paragraph", "content": [{"type": "text", "text": p}]} for p in paragraphs]}


def _requirement_lines(name: str) -> list[str]:
    return [
        f"{name} lets learners and administrators work with {name.lower()} items in one place.",
        f"Learners must be able to see a list of {name} items filtered by their department.",
        f"Administrators shall be able to create, edit and publish {name} items.",
        f"A published {name} item must notify subscribed learners within 5 minutes.",
        "Acceptance criteria: the list loads in under 2 seconds for 500 items.",
    ]


# tickets of the made-up Jira: some that exist, and those created while the app runs
TICKETS: dict[str, dict] = {
    "MOCK-901": {"summary": "Notify learners when an event is published", "type": "Story", "status": ("To Do", "new"),
                 "text": "Subscribed learners must get a notification within 5 minutes after an item is published."},
    "MOCK-902": {"summary": "Filter the list of items by department", "type": "Task", "status": ("Done", "done"), "text": "Learners see the items of their department only."},
    "MOCK-903": {"summary": "Administrators edit and publish items", "type": "Story", "status": ("In Progress", "indeterminate"), "text": "Create, edit and publish items in the admin portal."},
}
SENT: list[dict] = []       # what a test or a trial created


def _ticket(key: str) -> dict:
    t = TICKETS[key]
    return {"key": key, "mock": True, "fields": {"summary": t["summary"], "status": {"name": t["status"][0], "statusCategory": {"key": t["status"][1]}}, "issuetype": {"name": t["type"]},
                                                 "updated": NOW, "parent": t.get("parent"), "description": t["text"] if isinstance(t["text"], dict) else _adf([t["text"]])}}


def ticket_types(project: str) -> dict | None:
    names = {"MOCK": "Made-up project", "LOCKED": "Project without rights"}
    return {"key": project, "name": names[project], "may_create": project != "LOCKED", "types": [{"id": "10001", "name": "Story"}, {"id": "10004", "name": "Bug"}, {"id": "10009", "name": "Change"}]} \
        if project in names else None


def ticket_fields(type_id: str) -> dict:
    f = lambda i, name, schema, need=True, **k: {"fieldId": i, "name": name, "required": need, "hasDefaultValue": False, "schema": schema, **k}  # noqa: E731
    own = {"10004": [f("customfield_1", "Severity", {"type": "option"}, allowedValues=[{"id": "1", "value": "High"}, {"id": "2", "value": "Low"}])],
           "10009": [f("customfield_2", "Approver", {"type": "user"})]}
    return {"fields": [f("summary", "Summary", {"type": "string"}), f("priority", "Priority", {"type": "priority"}, False), *own.get(type_id, [])]}


def create_issue(fields: dict) -> dict:
    key = f"MOCK-{950 + len(SENT)}"
    SENT.append({"key": key, "fields": fields, "files": []})
    TICKETS[key] = {"summary": fields["summary"], "type": "Story", "status": ("To Do", "new"), "text": fields.get("description") or {}, "parent": fields.get("parent")}
    return {"key": key}


def attach_to_issue(key: str, name: str) -> dict:
    next(s for s in SENT if s["key"] == key)["files"].append(name)
    return {"name": name}


def create_ticket(title: str, description: str) -> dict:
    SENT.append({"key": f"INC{1000 + len(SENT)}", "title": title, "description": description})
    return {"key": SENT[-1]["key"], "url": None}


def _find_tickets(jql: str) -> list[dict]:
    keys = re.search(r"key in \(([^)]*)\)", jql)
    if keys:
        return [_ticket(k.strip()) for k in keys.group(1).split(",") if k.strip() in TICKETS]
    words = [w.lower() for w in re.findall(r'summary ~ "([^"]+)"', jql)]
    return [_ticket(k) for k, t in TICKETS.items() if any(w in t["summary"].lower() for w in words) and not ("statusCategory != Done" in jql and t["status"][1] == "done")]


def issue(key: str) -> dict:
    if key in TICKETS:
        return _ticket(key)
    if key == "MOCK-404":
        raise ValueError("404 Not Found (mock)")
    name, versions = FEATURES.get(key, (f"Sample issue {key}", ["Q2"]))
    known = key in FEATURES
    n = _num(key)
    fields = {
        "summary": name, "status": {"name": "Done" if n % 2 else "In Progress"},
        "issuetype": {"name": "Epic" if known else "Story"},
        "fixVersions": [{"name": v} for v in versions],
        "updated": "2026-12-04T09:00:00.000+0000" if key == "MOCK-103" and mc.STATE["tick"] >= 1 else NOW,
        "labels": ["mock"],
        "description": _adf(_requirement_lines(name) if known else [f"Mock description for {key}."]),
        "issuelinks": ([{"type": {"outward": "relates to"}, "outwardIssue": {
            "key": "MOCK-107", "fields": {"summary": "Event Hub Analytics"}}}] if key == "MOCK-101" else []),
        "attachment": ([{"id": f"{n}01", "filename": f"{name} requirements.pdf", "mimeType": "application/pdf",
                         "size": 1200, "created": NOW}] if known else []),
        "parent": None,
    }
    return {"key": key, "fields": fields, "mock": True}


def children(parent: str) -> list[dict]:
    name = name_of(parent)
    n = _num(parent)
    stories = [
        (f"MOCK-{n}1", f"As a learner, I can browse {name} items"),
        (f"MOCK-{n}2", f"As an administrator, I can publish a {name} item"),
    ]
    return [{"key": k, "fields": {"summary": s, "status": {"name": "Done"}, "issuetype": {"name": "Story"},
                                  "fixVersions": [], "updated": NOW,
                                  "description": _adf([s + ".", "Acceptance criteria: a confirmation message is shown."]),
                                  "attachment": [], "issuelinks": []}} for k, s in stories]


def search(jql: str, max_results: int = 50) -> dict:
    if re.match(r"key in \(|(project in \([A-Z, ]+\) AND )?\(summary ~ \"|parent in \([^)]*\)( AND statusCategory != Done)? ORDER BY updated", jql):     # the GAP analysis asks like this
        return {"issues": _find_tickets(jql) if "parent in" not in jql else [], "mock": True}
    parent = re.search(r'(?:parent|"Epic Link")\s*=\s*"?([A-Z][A-Z0-9]+-\d+)', jql)
    if parent:
        return {"issues": children(parent.group(1)) if parent.group(1) in FEATURES else [], "mock": True}
    parents = re.search(r'parent\s+in\s*\(([^)]*)\)', jql)
    if parents:
        keys = [k for k in re.findall(r"[A-Z][A-Z0-9]+-\d+", parents.group(1)) if k in FEATURES]
        return {"issues": [{**i, "fields": {**i["fields"], "parent": {"key": k}}} for k in keys for i in children(k)],
                "mock": True}
    # the quarter filter is configurable: fixVersion = "Q7" or summary ~ "Q7"
    release = re.search(r'(?:fixVersion\s*=|summary\s*~)\s*"(Q\d+)"', jql)
    text = re.search(r'summary\s*~\s*"((?!Q\d+")[^"]*)"', jql)
    rows = []
    for key, (summary, versions) in FEATURES.items():
        if text and text.group(1).lower().strip(" *") not in summary.lower():
            continue
        if release and release.group(1) not in versions:
            continue
        rows.append(issue(key))
    return {"issues": rows[:max_results], "mock": True}


def page_id(key: str, kind: int) -> str:
    return f"9{_num(key)}{kind}"


def remote_links(key: str) -> dict:
    if key not in FEATURES:
        return {"links": []}
    name = name_of(key)
    links = [(page_id(key, 1), f"{name} PRD")]
    if key == "MOCK-101":
        links.append((page_id(key, 2), f"{name} BRD"))
    return {"links": [{"object": {"title": t, "url": f"https://mock.atlassian.net/wiki/spaces/MOCK/pages/{pid}"},
                       "application": {"type": "com.atlassian.confluence"}} for pid, t in links]}


def _pages() -> dict[str, tuple[str, str]]:
    out = {}
    for key, (name, _) in FEATURES.items():
        out[page_id(key, 1)] = (f"{name} PRD", key)
        out[page_id(key, 2)] = (f"{name} BRD", key)
        out[page_id(key, 3)] = (f"{name} FRS", key)
    return out


PAGES = _pages()


def page(pid: str) -> dict | None:
    if pid in WRITTEN:
        return _written(pid)
    if pid not in PAGES:
        return None
    title, key = PAGES[pid]
    name = name_of(key)
    lines = _requirement_lines(name)
    body = (f"<h1>{title}</h1><p>This is a mock page for trying the pipeline.</p>"
            f"<h2>Goals</h2><p>{lines[0]}</p>"
            f"<h2>Functional requirements</h2><ul><li>{lines[1]}</li><li>{lines[2]}</li></ul>"
            f"<h2>Notifications</h2><p>{lines[3]}</p>")
    changed = pid == "91011" and mc.STATE["tick"] >= 1
    if changed:
        body = body.replace("within 5 minutes", "within 10 minutes")
    if title.endswith("BRD"):
        body += "<h2>Business rules</h2><p>Only administrators of the owning department may publish items.</p>"
        body += f"<h2>Notifications</h2><p>A published {name} item must notify subscribed learners within 15 minutes.</p>"
    number = 4 if changed else (3 if title.endswith("PRD") else 1)
    return {"id": pid, "title": title, "version": {"number": number, "createdAt": NOW},
            "body": {"storage": {"value": body}}, "_links": {"webui": f"/spaces/MOCK/pages/{pid}"}}


def confluence_search(cql: str, limit: int = 25) -> dict:
    text = re.search(r'title\s*~\s*"([^"]*)"', cql) or re.search(r'text\s*~\s*"([^"]*)"', cql)
    q = (text.group(1) if text else "").lower().strip(" *")
    hits = [{"content": {"id": pid, "type": "page", "title": t, "_links": {"webui": f"/spaces/MOCK/pages/{pid}"},
                         "version": {"number": 3 if t.endswith("PRD") else 1}}, "lastModified": NOW}
            for pid, (t, _) in PAGES.items() if q and t.lower().startswith(q + " ")]
    return {"results": hits[:limit]}


def attachments(pid: str) -> dict:
    if pid not in PAGES or not pid.endswith("1"):
        return {"results": []}
    title = PAGES[pid][0].replace(" PRD", "")
    return {"results": [
        {"id": f"att{pid}1", "title": f"{title} acceptance criteria.docx", "fileSize": 9000,
         "mediaType": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
         "downloadLink": f"/download/attachments/{pid}/criteria.docx", "version": {"number": 1}},
        {"id": f"att{pid}2", "title": f"{title} context diagram.png", "fileSize": 4000, "mediaType": "image/png",
         "downloadLink": f"/download/attachments/{pid}/diagram.png", "version": {"number": 2}},
    ]}


# ------------------------------------------------------------------ binary fixtures (built on demand)

def minimal_pdf(lines: list[str]) -> bytes:
    """A valid one-page PDF with plain text, built without any PDF library."""
    text = "BT /F1 11 Tf 50 780 Td 14 TL " + " ".join(
        "(" + ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") + ") '" for ln in lines) + " ET"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
            "/Resources << /Font << /F1 5 0 R >> >> >>",
            f"<< /Length {len(text)} >>\nstream\n{text}\nendstream",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = io.BytesIO(), []
    out.write(b"%PDF-1.4\n")
    for i, o in enumerate(objs, 1):
        offsets.append(out.tell())
        out.write(f"{i} 0 obj\n{o}\nendobj\n".encode("latin-1"))
    xref = out.tell()
    out.write(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode())
    for off in offsets:
        out.write(f"{off:010d} 00000 n \n".encode())
    out.write(f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode())
    return out.getvalue()


def _docx(lines: list[str]) -> bytes:
    import docx  # python-docx
    d = docx.Document()
    d.add_heading("Acceptance criteria", level=1)
    for ln in lines:
        d.add_paragraph(ln, style="List Bullet")
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def _png(lines: list[str]) -> bytes | None:
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return None
    img = Image.new("RGB", (900, 60 + 40 * len(lines)), "white")
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.load_default(size=26)
    except TypeError:
        font = ImageFont.load_default()
    for i, ln in enumerate(lines):
        draw.text((30, 30 + 40 * i), ln, fill="black", font=font)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def download(kind: str, ident: str) -> dict | None:
    if kind == "jira":
        key = f"MOCK-{ident[:-2]}"
        name = name_of(key)
        content, mime = minimal_pdf([f"{name} requirements (mock)", *_requirement_lines(name)[1:4]]), "application/pdf"
    else:
        m = re.match(r"/download/attachments/(\d+)/(criteria\.docx|diagram\.png)$", ident)
        if not m or m.group(1) not in PAGES:
            return None
        name = name_of(PAGES[m.group(1)][1])
        if m.group(2).endswith("docx"):
            content = _docx([f"Learners see a confirmation after subscribing to a {name} item.",
                             "Administrators cannot publish an item without a title."])
            mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        else:
            png = _png(["Learner -> Web portal -> API gateway", f"API gateway -> {name} service -> Database"])
            if png is None:
                return None
            content, mime = png, "image/png"
    return {"mime": mime, "size": len(content), "base64": base64.b64encode(content).decode()}


# ------------------------------------------------------------------ git and docs site

def repo(full_name: str) -> dict:
    return {"full_name": full_name, "default_branch": "main", "private": True, "pushed_at": NOW,
            "description": "Mock repository"}


BRANCHES = ["main", "develop", "release/q12", "feature/MOCK-101-event-hub-filters", "experiment/spike-cache"]


def _head(full_name: str, b: str, tick: int | None = None) -> tuple[str, str, int]:
    """(sha, date, tick) of a branch head. develop moves forward when a change is simulated."""
    t = mc.STATE["tick"] if tick is None else tick
    if b == "develop" and t >= 1 and mc.changed_at_tick1(full_name):
        return _sha(full_name, b, "t1"), "2026-12-04T10:00:00Z", 1
    return _sha(full_name, b), _DATES[b], 0


def branches(full_name: str) -> list[dict]:
    return [{"name": b, "commit": {"sha": _head(full_name, b)[0]}} for b in BRANCHES]


def branch_heads(full_name: str) -> list[dict]:
    return [{"name": b, "sha": h[0], "date": h[1]} for b in BRANCHES for h in [_head(full_name, b)]]


def resolve_sha(full_name: str, ref: str) -> tuple[str, str, int, str] | None:
    """Any known branch head, past or present. Returns (sha, date, tick, branch)."""
    for b in BRANCHES:
        for t in (0, 1):
            s, d, tt = _head(full_name, b, t)
            if s == ref or (b == ref and t == mc.STATE["tick"]) or (b == ref and t == 0 and tt == 0 and mc.STATE["tick"] == 0):
                return s, d, tt, b
    return None


_DATES = {"main": "2026-11-02T09:00:00Z", "develop": "2026-11-27T16:30:00Z", "release/q12": "2026-11-20T12:00:00Z",
          "feature/MOCK-101-event-hub-filters": "2026-11-25T11:15:00Z", "experiment/spike-cache": "2026-11-28T08:00:00Z"}


def commit(full_name: str, ref: str) -> dict | None:
    if ref in BRANCHES:
        s, d, t = _head(full_name, ref)
        return {"sha": s, "date": d, "message": f"Mock head of {ref}", "tree": _sha("tree", s)}
    hit = resolve_sha(full_name, ref)
    if hit is None:
        return None
    s, d, t, b = hit
    return {"sha": s, "date": d, "message": f"Mock commit on {b}", "tree": _sha("tree", s)}


def tick_of(full_name: str, ref: str | None) -> int | None:
    if ref is None:
        return mc.STATE["tick"]
    if full_name.endswith("/igot-docs"):
        return 0
    hit = resolve_sha(full_name, ref) if ref not in BRANCHES else (None, None, _head(full_name, ref)[2], ref)
    return None if hit is None else hit[2]


def tree(full_name: str, ref: str) -> dict | None:
    t = tick_of(full_name, ref)
    if t is None:
        return None
    files = mc.files_for(full_name, t)
    return {"files": [{"path": p, "size": len(c), "sha": _sha(full_name, p, c)} for p, c in files.items()],
            "truncated": False}


def file(full_name: str, path: str, ref: str | None) -> dict | None:
    t = tick_of(full_name, ref)
    files = mc.files_for(full_name, t or 0) if t is not None else {}
    if path not in files:
        return None
    return {"path": path, "text": files[path], "sha": _sha(full_name, path, files[path]), "size": len(files[path])}


def compare(full_name: str, base: str, head: str) -> dict | None:
    a, b = resolve_sha(full_name, base), commit(full_name, head)
    if a is None or b is None:
        return None
    ta, tb = a[2], tick_of(full_name, b["sha"]) or 0
    changed = mc.changed_at_tick1(full_name) if tb > ta else []
    return {"status": "ahead" if a[0] != b["sha"] else "identical", "ahead_by": 1 if changed else 0, "behind_by": 0,
            "files": [{"path": p, "status": "modified", "additions": 6, "deletions": 0} for p in changed],
            "commits": [{"sha": b["sha"], "date": b["date"], "message": "Mock change"}] if changed else []}


def list_commits(full_name: str, sha: str, since: str | None, path: str | None) -> dict:
    c = commit(full_name, sha)
    if c is None:
        return {"commits": []}
    rows = [{"sha": c["sha"], "date": c["date"], "message": "Mock commit"}]
    if since:
        rows = [r for r in rows if r["date"] >= since[:10]]
    return {"commits": rows}


# ------------------------------------------------------------------ mock writes (publish step)

def create_tree(full_name: str, base_tree: str, files: list[dict]) -> dict:
    s = _sha("newtree", base_tree, *[f["path"] + f["content"] for f in files])
    mc.STATE["commits"][s] = {"files": [f["path"] for f in files]}
    return {"sha": s}


def create_commit(full_name: str, message: str, tree: str, parent: str) -> dict:
    s = _sha("commit", tree, parent, message)
    mc.STATE["commits"][s] = {"tree": tree, "parent": parent, "message": message}
    return {"sha": s}


def create_ref(full_name: str, branch: str, sha: str) -> dict:
    if branch in mc.STATE["refs"]:
        raise ValueError(f"422 Reference already exists: {branch}")
    mc.STATE["refs"][branch] = sha
    return {"branch": branch, "sha": sha}


def create_pull(full_name: str, title: str, head: str, base: str, body: str) -> dict:
    n = 100 + len(mc.STATE["prs"]) + 1
    mc.STATE["prs"][n] = {"state": "open", "title": title, "head": head}
    return {"number": n, "url": f"https://github.com/{full_name}/pull/{n}", "state": "open"}


def get_pull(full_name: str, number: int) -> dict | None:
    pr = mc.STATE["prs"].get(number)
    if pr is None:
        return None
    return {"number": number, "state": pr["state"], "url": f"https://github.com/{full_name}/pull/{number}",
            "merge_sha": _sha("merge", str(number)) if pr["state"] == "merged" else None}


DOCS_TREE = {
    "features": ["event-hub", "ai-tutor", "aicbp.md"],
    "features/event-hub": ["overview.md", "srs.md", "hld.md", "api.md"],
    "features/ai-tutor": ["overview.md", "user-manual.md"],
}


def list_dir(path: str) -> dict | None:
    path = path.strip("/")
    if path not in DOCS_TREE:
        return None
    return {"entries": [{"name": n, "path": f"{path}/{n}", "type": "file" if "." in n else "dir",
                         "html_url": f"https://github.com/mock-org/igot-docs/blob/main/{path}/{n}"}
                        for n in DOCS_TREE[path]]}


def last_commit(path: str) -> dict:
    return {"sha": _sha("docs", path), "date": "2026-06-15T10:00:00Z" if "srs" in path else "2026-10-01T10:00:00Z"}


# ------------------------------------------------------------------ postman

def collection(uid: str) -> dict:
    return {"collection": {
        "info": {"name": f"Mock collection {uid}", "schema": "https://schema.getpostman.com/json/collection/v2.1.0/"},
        "auth": {"type": "bearer", "bearer": [{"key": "token", "value": "mock-secret-token-1234567890"}]},
        "item": [{"name": "Events", "item": [
            {"name": "List events", "request": {"method": "GET", "url": {"raw": "{{baseUrl}}/api/events?dept=:dept"},
                                                "header": [{"key": "Authorization", "value": "Bearer abc.def.ghi"}]}},
            {"name": "Publish event", "request": {"method": "POST", "url": {"raw": "{{baseUrl}}/api/events/publish"},
                                                  "body": {"mode": "raw", "raw": "{\"title\": \"Demo\"}"}}},
        ]}],
        "variable": [{"key": "baseUrl", "value": "https://mock.example.invalid"}],
    }}


# ---------------------------------------------------------------- Confluence, written pages

WRITTEN: dict[str, dict] = {}


def spaces(key: str | None = None) -> dict:
    every = [{"id": "7001", "key": "MOCK", "name": "Mock space"}, {"id": "7002", "key": "DOCS", "name": "Product documents"}]
    return {"results": [s for s in every if not key or s["key"] == key]}


def _written(pid: str) -> dict:
    p = WRITTEN[pid]
    return {"id": pid, "status": "current", "title": p["title"], "spaceId": p["space_id"], "parentId": p["parent_id"], "version": {"number": p["version"]},
            "body": {"storage": {"value": p["body"]}}, "_links": {"webui": f"/spaces/MOCK/pages/{pid}"}}


def find_page(space_id: str, title: str) -> dict:
    return {"results": [_written(i) for i, p in WRITTEN.items() if (p["space_id"], p["title"]) == (space_id, title)]}


def create_page(space_id: str, title: str, body: str, parent_id: str | None) -> dict:
    pid = str(880000 + len(WRITTEN) + 1)
    WRITTEN[pid] = {"space_id": space_id, "title": title, "body": body, "parent_id": parent_id, "version": 1, "files": []}
    return _written(pid)


def update_page(pid: str, title: str, body: str, version: int) -> dict | None:
    if pid not in WRITTEN:
        return None
    WRITTEN[pid].update(title=title, body=body, version=version)
    return _written(pid)


def attach_file(pid: str, name: str) -> dict:
    WRITTEN[pid]["files"].append(name)
    return {"name": name}


# Merged pull requests the mock repositories know of: #41 adds the archive endpoint of the event service (the change that
# "Simulate a source change" makes on develop), #42 only edits the README of the portal.
MOCK_PULLS = {
    ("event-service", 41): {"title": "MOCK-101 Archive events", "author": "dev.one", "files": lambda: list(mc.EVENT_SERVICE_TICK1)},
    ("igot-portal", 42): {"title": "Fix a typo in the README", "author": "dev.two", "files": lambda: list(mc.PORTAL_TICK1)},
}


def pull_files(full_name: str, number: int) -> dict | None:
    pr = MOCK_PULLS.get((full_name.split("/")[-1], number))
    if pr is None:
        return None
    return {"number": number, "title": pr["title"], "author": pr["author"], "state": "merged",
            "url": f"https://github.com/{full_name}/pull/{number}", "merged_at": "2026-12-04T10:00:00Z",
            "merge_sha": _sha("merge", full_name, str(number)), "base": "develop", "head": f"pr-{number}", "body": "",
            "files": [{"path": p, "status": "modified", "additions": 6, "deletions": 0} for p in pr["files"]()]}
