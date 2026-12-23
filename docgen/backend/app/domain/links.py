"""Links to documents inside Jira issues: dedicated link fields, descriptions, other long text fields and comments."""
from __future__ import annotations

import base64
import re
from urllib.parse import unquote, urlsplit

from app.domain.extract import adf_text

_URL = re.compile(r"https?://[^\s<>\"'|\\\])}]+", re.I)
# places that hold documents this app has no access to; worth showing, so the file can be added by hand
_DOC_HOSTS = ("docs.google.com", "drive.google.com", "sharepoint.com", "onedrive.live.com", "1drv.ms", "dropbox.com",
              "figma.com", "sketch.com")
_NOT_EVIDENCE = re.compile(r"\b(test|rca|zoho)\b", re.I)


def host_of(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""


def page_id_from(url: str) -> str | None:
    """Confluence page id from a page, edit, draft or short (/wiki/x/...) link."""
    m = re.search(r"/pages/(?:edit-v2/|edit/)?(\d+)", url) or re.search(r"[?&](?:pageId|draftId)=(\d+)", url)
    if m:
        return m.group(1)
    m = re.search(r"/wiki/x/([A-Za-z0-9_-]{2,14})(?:[/?#]|$)", url)
    if not m:
        return None
    # a short link is the page id as little-endian bytes in URL-safe base64, without trailing zero bytes
    code = m.group(1).replace("-", "/").replace("_", "+")
    code = code.ljust((len(code) + 3) // 4 * 4, "A")
    return str(int.from_bytes(base64.b64decode(code), "little")) or None


def is_share_link(url: str) -> bool:
    """/l/cp/... links only say which page they mean when they are opened."""
    return bool(re.search(r"^https?://[^/]+/l/cp/[A-Za-z0-9_-]+", url))


def is_document_host(url: str) -> bool:
    h = host_of(url)
    return any(h == d or h.endswith("." + d) for d in _DOC_HOSTS)


def links_in(node) -> list[tuple[str, str]]:
    """(url, link text) for every link in plain text or Atlassian Document Format."""
    out: dict[str, str] = {}

    def add(url: str, text: str = ""):
        url = (url or "").strip().rstrip(".,;")
        if "." in host_of(url):   # skips placeholders such as https://NA
            out.setdefault(url, "" if text.strip().lower().startswith("http") else text.strip())

    def walk(n):
        if isinstance(n, str):
            for u in _URL.findall(n):
                add(u)
        elif isinstance(n, list):
            for x in n:
                walk(x)
        elif isinstance(n, dict):
            if n.get("type") in ("inlineCard", "blockCard", "embedCard"):
                add((n.get("attrs") or {}).get("url", ""))
            for m in n.get("marks") or []:
                if m.get("type") == "link":
                    add((m.get("attrs") or {}).get("href", ""), n.get("text", ""))
            if n.get("type") == "text":
                walk(n.get("text", ""))
            walk(n.get("content") or [])

    walk(node)
    return list(out.items())


def document_links(issue: dict, extra: list[dict]) -> list[dict]:
    """Every document link of an issue with where it was found. `extra`: the site's custom link and long text fields."""
    f = issue.get("fields") or {}
    out: dict[str, dict] = {}

    def add(value, where: str, field: str | None = None):
        for url, text in links_in(value):
            out.setdefault(url, {"url": url, "text": unquote(text)[:200], "where": where, "field": field})

    for x in sorted(extra, key=lambda x: x["kind"] != "url"):   # dedicated fields first: they say what the document is
        if f.get(x["id"]):
            add(f[x["id"]], f"the field '{x['name']}'", x["name"] if x["kind"] == "url" else None)
    add(f.get("description"), "the description")
    for c in (f.get("comment") or {}).get("comments") or []:
        add(c.get("body"), "a comment")
    return list(out.values())


def long_text(issue: dict, extra: list[dict]) -> list[dict]:
    """Text of the long custom fields (solution, acceptance criteria, scope), which holds requirements too."""
    f = issue.get("fields") or {}
    rows = [(x["name"], adf_text(f.get(x["id"])).strip()) for x in extra
            if x["kind"] == "textarea" and f.get(x["id"]) and not _NOT_EVIDENCE.search(x["name"])]
    return [{"heading": name, "text": text} for name, text in rows if text]
