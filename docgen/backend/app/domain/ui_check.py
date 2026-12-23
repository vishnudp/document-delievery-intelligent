"""What the running portal shows about a feature, seen through a browser (Playwright MCP). Optional everywhere: no step waits for it.

Three levels decide what happens: whether a feature uses it at all, what it is used for (screen check, User Manual, GAP analysis),
and which portals and roles are opened. The first two are kept with the feature (MasterFeature.playwright), the portals with the
project (ProjectSettings.portals).

No model is involved. The app opens the start pages, reads what is on them, and follows links about the feature on the same site,
up to a limit. It presses a button or fills in a field only where a person wrote that down as a step.
"""
from __future__ import annotations

import base64
import re
import struct
from urllib.parse import urljoin, urlsplit, urlunsplit

from app.domain import docbuild, gap
from app.domain.portals import Portal, Step

MASK = "•••"
SIGN_IN = re.compile(r"/(log-?in|sign-?in|sso|auth/realms)\b|/openid-connect/", re.I)
PRIVATE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+|(?<![\w/#-])\+?\d(?:[ -]?\d){8,}(?![\w-])")


# ------------------------------------------------------------------ reading a page

def clean(text: str, limit: int = 200) -> str:
    """Text from a page, safe to put into a document: no markup, no mail addresses or long numbers."""
    text = PRIVATE.sub(MASK, re.sub(r"[-\x00-\x1f]", " ", text))
    text = re.sub(r"[<>\[\]`*|\\]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "…"


_NODE = re.compile(r'^\s*- (?:\'|")?(\w+)(?: "((?:[^"\\]|\\.)*)")?((?: \[[^\]]*\])*)(?:\'|")?:?(?: (.*))?$')
_URL = re.compile(r"^\s*- /url: (.*)$")
FIELDS = {"textbox": "text field", "searchbox": "search field", "combobox": "list", "checkbox": "tick box", "radio": "choice", "switch": "switch", "spinbutton": "number field",
          "slider": "slider"}


def read(snapshot: str) -> dict:
    """The accessibility tree of a page as lists: headings, buttons, fields, links and other text. What is in a field is left out."""
    out: dict = {"headings": [], "buttons": [], "fields": [], "links": [], "text": [], "refs": []}
    link: dict | None = None
    for line in snapshot.splitlines():
        if (m := _URL.match(line)) and link is not None:
            link["url"], link = m.group(1).strip().strip('"'), None
            continue
        m = _NODE.match(line)
        if not m:
            continue
        role, name, attrs, rest = m.group(1), clean((m.group(2) or "").replace('\\"', '"')), m.group(3) or "", m.group(4) or ""
        ref = re.search(r"\[ref=(\w+)\]", attrs)
        if role in FIELDS:
            if name:
                out["fields"].append({"name": name, "kind": FIELDS[role]})
        elif role in ("heading", "button", "link", "tab", "menuitem"):
            name = name or clean(rest)
            if role == "heading" and name:
                out["headings"].append(name)
            elif role == "link":
                link = {"name": name, "url": ""}
                out["links"].append(link)
            elif name and "[disabled]" not in attrs:
                out["buttons"].append(name)
        elif text := clean(rest if role != "img" else "", 400).strip("\"'"):
            out["text"].append(text)
        if ref and name:
            out["refs"].append({"role": role, "name": name, "ref": ref.group(1)})
    for k in ("headings", "buttons", "text"):
        out[k] = list(dict.fromkeys(out[k]))
    out["fields"] = list({f["name"]: f for f in out["fields"]}.values())
    return out


def tree_of(answer: str) -> str:
    """The snapshot inside an answer of the server."""
    m = re.search(r"```yaml\n(.*?)\n```", answer, re.S)
    return m.group(1) if m else ""


def meta(answer: str) -> dict:
    url, title = re.search(r"Page URL: (\S+)", answer), re.search(r"Page Title: (.*)", answer)
    return {"url": url.group(1) if url else "", "title": clean(title.group(1)) if title else ""}


def calls_of(answer: str, origin: str) -> list[dict]:
    """The requests of a page to its own site, without what is after the question mark."""
    out = {}
    for method, url, status in re.findall(r"\[([A-Z]+)\] (\S+)(?: => \[(\d{3}|[A-Z_a-z:]+)\])?", answer):
        u = urlsplit(url)
        if f"{u.scheme}://{u.netloc}" == origin and not u.path.endswith("/favicon.ico"):
            out[(method, u.path)] = {"method": method, "path": u.path, "status": int(status) if status.isdigit() else None}
    return list(out.values())


_FILE = re.compile(r"\.(js|mjs|css|png|jpe?g|svg|gif|webp|ico|woff2?|ttf|map|json5?|html?)$", re.I)     # not an API call
_NOT_A_PAGE = re.compile(r"\.(js|mjs|css|png|jpe?g|svg|gif|webp|ico|woff2?|ttf|map|json5?|pdf|zip|docx?|xlsx?|csv)$", re.I)     # a link to a file, not a screen


def api_calls(calls: list[dict]) -> list[dict]:
    return [c for c in calls if c["path"] not in ("", "/") and not _FILE.search(c["path"])]


def console_errors(answer: str) -> int:
    """A missing icon of the site is no error of the page."""
    return sum(1 for ln in answer.splitlines() if re.match(r"\s*(?:- )?\[ERROR\]", ln) and "favicon" not in ln)


# ------------------------------------------------------------------ where to go

def origin(url: str) -> str:
    u = urlsplit(url)
    return f"{u.scheme}://{u.netloc}"


def same_site(a: str, b: str) -> bool:
    """The same address, or one is directly above or below the other: portal.dev.example.org sends visitors to dev.example.org.
    A name with only two parts, such as example.org, is too wide to count."""
    if origin(a) == origin(b):
        return True
    x, y = urlsplit(a), urlsplit(b)
    h, k = (x.hostname or "").lower(), (y.hostname or "").lower()
    return {x.scheme, y.scheme} <= {"http", "https"} and x.port == y.port and min(h.count("."), k.count(".")) >= 2 and (h.endswith("." + k) or k.endswith("." + h))


def address(portal: Portal, path: str) -> str:
    url = urljoin(portal.url, path)
    if not same_site(url, portal.url):
        raise ValueError(f"{path} is not on {portal.name} ({origin(portal.url)}).")
    return url


def same_page(url: str) -> str:
    """Two addresses with the same result are one page. A fragment is part of it only when the app uses it as a path:
    "#/users", "#!/users", and also "#ws-1/pipeline/3" or "#page=2" as some apps route. "#top" or "#section-2" is a place on the page."""
    u = urlsplit(url)
    route = u.fragment.startswith(("/", "!")) or "/" in u.fragment or "=" in u.fragment
    return urlunsplit((u.scheme, u.netloc, u.path.rstrip("/") or "/", u.query, u.fragment if route else ""))


_LEAVE = re.compile(r"log-?out|sign-?out|delete|remove|unsubscribe|download|export", re.I)


def follow(page: dict, at: str, portal: Portal, terms: list[str], below: list[str]) -> list[str]:
    """Links about the feature: its words are in the link, or the link is below a start page. Never a link that may change something."""
    out = []
    for ln in page["links"]:
        if not ln["url"] or ln["url"].startswith(("mailto:", "tel:", "javascript:")):
            continue
        url = urljoin(at, ln["url"])
        u = urlsplit(url)
        if not same_site(url, portal.url) or _NOT_A_PAGE.search(u.path) or _LEAVE.search(f"{ln['name']} {u.path} {u.query}"):
            continue
        where = f"{u.path} {u.fragment}".lower()
        name = ln["name"].lower()
        if any(t in name or t.replace(" ", "-") in where or t.replace(" ", "") in where for t in terms) or any(
                p not in ("/", "") and same_page(url).startswith(p.rstrip("/") + "/") for p in below):
            out.append(same_page(url))
    return list(dict.fromkeys(out))


def sign_in_asked(url: str, portal: Portal, page: dict, has_password: bool) -> bool:
    return not same_site(url, portal.url) or bool(SIGN_IN.search(url)) or has_password


def find(page: dict, step: Step) -> dict | None:
    """The thing on the page a step names: the exact name first, then a name that contains it."""
    roles = {"click": None, "type": ("textbox", "searchbox", "spinbutton", "combobox"), "choose": ("combobox", "listbox")}[step.do]
    want = clean(step.on).casefold()
    rows = [r for r in page["refs"] if (r["role"] in roles if roles else r["role"] not in ("textbox", "searchbox", "spinbutton", "heading", "generic", "img"))]
    return next((r for r in rows if r["name"].casefold() == want), None) or next((r for r in rows if want in r["name"].casefold()), None)


# ------------------------------------------------------------------ pictures

def jpeg_size(data: bytes) -> tuple[int, int]:
    i = 2
    while i < len(data) - 9:
        if data[i] != 0xFF:
            break
        kind, n = data[i + 1], struct.unpack(">H", data[i + 2:i + 4])[0]
        if 0xC0 <= kind <= 0xCF and kind not in (0xC4, 0xC8, 0xCC):
            h, w = struct.unpack(">HH", data[i + 5:i + 9])
            return w, h
        i += 2 + n
    return 1280, 800


def as_svg(jpeg: bytes) -> str:
    """The picture inside an SVG file, so it goes wherever the diagrams of a document go."""
    w, h = jpeg_size(jpeg)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
            f'<image width="{w}" height="{h}" href="data:image/jpeg;base64,{base64.b64encode(jpeg).decode()}"/></svg>\n')


# ------------------------------------------------------------------ what the pages are used for

def title_of(p: dict) -> str:
    """A name for a screen: what it calls itself."""
    return (p["headings"][0] if p.get("headings") else "") or p.get("title") or p.get("path") or "Screen"


def opened(pages: list[dict]) -> list[dict]:
    """Pages that showed something. A page that asked for a sign-in or failed is no evidence about the feature."""
    return [p for p in pages if p.get("ok")]


def on_screen(reqs: list[dict], pages: list[dict], common: set[str]) -> dict[str, dict]:
    """For each requirement, the screen that shows most of its words. Words on a screen do not prove that something works, and the
    result says so; a requirement about speed or security is not looked for."""
    words = [(p, gap.stems(" ".join([p.get("title") or "", *p["headings"], *p["buttons"], *(f["name"] for f in p["fields"]), *(ln["name"] for ln in p["links"]), *p["text"]])))
             for p in opened(pages)]
    out = {}
    for r in reqs:
        if r["type"] == "non_functional":
            continue
        want = {w for w in gap.stems(r["statement"]) - common if not w.isdigit()}
        best, score = None, 0
        for p, have in words:
            n = len(want & have)
            if n > score:
                best, score = p, n
        seen = bool(best) and score >= 2 and score >= 0.5 * len(want)
        out[r["req_id"]] = {"seen": seen, "text": r["statement"],
                            **({"screen": title_of(best), "path": best["path"], "role": best["role"], "portal": best["portal"], "svg": best.get("svg")} if seen else {})}
    return out


SEEN, UNSEEN = "Its words are on a screen", "Not on the opened screens"


def gap_note(ui: dict | None) -> str:
    """One sentence for the report: was the portal opened or not?"""
    if not ui or not ui.get("used"):
        return "This analysis was made without Playwright: the running portal was not opened, so nothing here says what its screens show."
    if ui.get("error"):
        return f"The running portal could not be used: {ui['error']} Nothing here says what its screens show."
    return (f"{ui['screens']} screen(s) of the running portal were opened with Playwright on {ui['at'][:10]}. The words of each requirement were looked up on them. "
            "That shows where to look; it does not prove that a function works, or that it is missing.")


def gap_table(items: list[dict], ui: dict) -> list[dict]:
    rows = []
    for g in items:
        r = (ui.get("results") or {}).get(g["requirement"].removeprefix("REQ:"))
        if r and r["text"] == g["text"]:
            rows.append([g["requirement"].removeprefix("REQ:"), g["text"], SEEN if r["seen"] else UNSEEN, f"{r['screen']} ({r['path']}, {r['role']})" if r["seen"] else "–"])
    return [{"type": "table", "headers": ["Requirement", "Statement", "On screen", "Screen"], "rows": rows}] if rows else []


def gap_section(items: list[dict], ui: dict | None) -> dict:
    """The part GAP analysis of the document made with Playwright: each requirement in the code and on the portal."""
    if not items or not ui or not ui.get("used") or ui.get("error"):
        blocks = [docbuild.para("No GAP analysis with Playwright was finished when this version was made.")]
    else:
        seen, rows = ui.get("results") or {}, []
        for g in items:
            r = seen.get(g["requirement"].removeprefix("REQ:"))
            r = r if r and r["text"] == g["text"] else None
            rows.append([g["requirement"].removeprefix("REQ:"), g["text"], docbuild.GAP_TEXT[docbuild.effective_class(g)] + (f". {docbuild.dismissed_text(g)}" if g.get("dismissed") else ""),
                         "Not looked up" if r is None else f"{SEEN}: {r['screen']} ({r['path']}, {r['role']})" if r["seen"] else UNSEEN])
        blocks = [*docbuild.j_sections(items, [])["summary"], docbuild.para(gap_note(ui)), docbuild.para("Use the results as a list to check, not as proof."),
                  {"type": "table", "headers": ["Requirement", "Statement", "In the code", "On the portal"], "rows": rows}]
    return {"key": "ui-gap", "title": "GAP analysis", "blocks": blocks, "llm": False}


# ------------------------------------------------------------------ the user manual with screens

def _some(names: list[str], n: int = 12) -> str:
    names = [f"“{x}”" for x in names if len(x) > 1]
    return ", ".join(names[:n]) + (f" and {len(names) - n} more" if len(names) > n else "")


def screen_blocks(p: dict) -> list[dict]:
    """One screen as a reader of the manual needs it."""
    out = [docbuild.para(f"Address: {p['path']}. Seen as: {p['role']}.")]
    if p.get("svg"):
        out.append({"type": "picture", "key": p["svg"].removesuffix(".svg"), "title": title_of(p), "svg": p["svg"]})
    if p["fields"]:
        out.append(docbuild.bullet("You can fill in or choose: " + ", ".join(f"“{f['name']}” ({f['kind']})" for f in p["fields"][:12]) + "."))
    if p["buttons"]:
        out.append(docbuild.bullet(f"Buttons and tabs: {_some(p['buttons'])}."))
    if rest := [h for h in p["headings"][1:]]:
        out.append(docbuild.bullet(f"Parts of the screen: {_some(rest)}."))
    if links := list(dict.fromkeys(ln["name"] for ln in p["links"] if ln.get("about") and ln["name"])):
        out.append(docbuild.bullet(f"From here you can open: {_some(links, 8)}."))
    return out


def step_text(s: dict) -> str:
    return {"open": f"Open {s['on']}.", "click": f"Choose “{clean(s['on'])}”.", "type": f"Fill in “{clean(s['on'])}”" + (f", for example {clean(s['value'])}." if s["value"] else "."),
            "choose": f"In “{clean(s['on'])}”, choose “{clean(s['value'])}”."}[s["do"]]


def manual_sections(pages: list[dict]) -> list[dict]:
    good = opened(pages)
    steps, screens = [p for p in good if p.get("step")], [p for p in good if not p.get("step")]
    out = []
    if steps:
        blocks, last = [], None
        for p in steps:
            blocks.append({"type": "step", "text": f"{step_text(p['step'])} The screen “{title_of(p)}” appears." if title_of(p) != last else step_text(p["step"]), "citations": []})
            if p.get("svg"):
                blocks.append({"type": "picture", "key": p["svg"].removesuffix(".svg"), "title": f"Step {len([b for b in blocks if b['type'] == 'step'])}: {title_of(p)}", "svg": p["svg"]})
            last = title_of(p)
        out.append({"key": "ui-steps", "title": "Step by step, with pictures", "blocks": blocks, "llm": False})
    names: dict[str, int] = {}
    for i, p in enumerate(screens, 1):
        t = title_of(p)
        names[t] = names.get(t, 0) + 1
        out.append({"key": f"ui-{i}", "title": f"Screen: {t}" + (f" ({names[t]})" if names[t] > 1 else ""), "blocks": screen_blocks(p), "llm": False})
    if good:
        out.append({"key": "ui-list", "title": "Screens in this manual", "llm": False, "blocks": [
            docbuild.para("These screens were opened in the running portal and read automatically. Compare them with the portal when it has changed."),
            {"type": "table", "headers": ["Screen", "Address", "Portal", "Seen as"], "rows": [[title_of(p), p["path"], p["portal"], p["role"]] for p in screens or steps]}]})
    return out


# ------------------------------------------------------------------ the check of the screens

def check_report(pages: list[dict], endpoints: list[dict], network: bool) -> dict:
    """What a tester wants to know: which pages opened, what failed on them, and which calls the code does not explain."""
    from app.domain.code import normalize_path
    rows = [{"screen": title_of(p), "path": p["path"], "portal": p["portal"], "role": p["role"], "ok": bool(p.get("ok")) and not p["problems"], "problems": p["problems"],
             "step": step_text(p["step"]) if p.get("step") else None} for p in pages]
    out = {"rows": rows, "good": sum(r["ok"] for r in rows), "total": len(rows), "calls": None}
    if network:
        known = [(e["method"], normalize_path(e["path"])) for e in endpoints]
        seen = {}
        for p in pages:
            for c in p.get("calls") or []:
                path = normalize_path(c["path"])
                hit = any(m == c["method"] and _matches(path, k) for m, k in known)
                seen[(c["method"], c["path"])] = {**c, "in_code": hit}
        out["calls"] = sorted(seen.values(), key=lambda c: (c["in_code"], c["path"]))
    return out


def _matches(seen: str, known: str) -> bool:
    """A call in the browser may have a prefix of the gateway before the path in the code; a {name} stands for any one part."""
    a, b = seen.strip("/").split("/"), known.strip("/").split("/")
    return len(a) >= len(b) > 0 and b != [""] and all(y.startswith("{") or x == y for x, y in zip(a[-len(b):], b))
