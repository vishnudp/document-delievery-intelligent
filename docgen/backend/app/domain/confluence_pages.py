"""Writes one version of a document to a Confluence page.

Nothing is written unless an administrator or documentation lead allowed it for the project (Workspace.confluence) and a person
then asks for exactly this version of this document.

    <the page chosen in the settings>
        AI Tutor – Documentation
            AI Tutor – HLD            one page per document. Another version replaces the text; Confluence keeps the history.

Pages that this app did not write are never touched, and a page that somebody changed in Confluence only when the person says so.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import html
import posixpath
import re
from dataclasses import dataclass, field
from pathlib import Path

from markdown_it import MarkdownIt
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain import catalog
from app.domain.storage import run_dir
from app.models import ConfluencePage, DocumentVersion, MasterFeature, PipelineRun, Workspace

_lock = asyncio.Lock()      # two requests must not both create the page of a feature
STATUS = {"approved": "approved", "published": "approved"}


class CannotWrite(RuntimeError):
    """What went wrong, for the person."""


class ChangedThere(CannotWrite):
    """Somebody edited the page in Confluence."""


# ------------------------------------------------------------------ Markdown -> storage format

@dataclass
class Body:
    text: str = ""
    images: list[str] = field(default_factory=list)      # paths in the Markdown


_MARK = "{}"
attr = lambda s: html.escape(s, quote=True)  # noqa: E731


def image_name(path: str) -> str:
    return Path(path).stem + ".png"


def code_macro(text: str, lang: str = "") -> str:
    lang = f'<ac:parameter ac:name="language">{attr(lang)}</ac:parameter>' if re.fullmatch(r"(json|yaml|sql|java|javascript|typescript|python|xml|bash|text)", lang) else ""
    return f'<ac:structured-macro ac:name="code">{lang}<ac:plain-text-body><![CDATA[{text.replace("]]>", "]]]]><![CDATA[>")}]]></ac:plain-text-body></ac:structured-macro>\n'


def storage(md: str, path: str, pages: dict[str, str]) -> Body:
    """`path`: of the document in the docs site. `pages`: path of a document -> address of its page in Confluence.
    Links to documents that are not in Confluence become plain text."""
    out = Body()
    notes: list[tuple[str, str]] = []
    lines, fenced = [], False
    for ln in md.splitlines():
        fenced ^= ln.lstrip().startswith("```")
        if not fenced and (m := re.match(r"^\[\^(\w+)\]:\s*(.*)$", ln)):
            notes.append((m.group(1), m.group(2)))
            continue
        lines.append(ln if fenced else re.sub(r"\[\^(\w+)\]", lambda m: _MARK.format(m.group(1)), ln))
    text = re.sub(r"\A\s*# .*\n?", "", "\n".join(lines))      # Confluence shows the title itself
    mi = MarkdownIt("commonmark", {"html": False, "xhtmlOut": True}).enable(["table", "strikethrough"])
    opened: list[bool] = []

    def link_open(self, tokens, i, options, env):
        href = tokens[i].attrGet("href") or ""
        if not re.match(r"(https?|mailto):", href, re.I):
            to = posixpath.normpath(posixpath.join(posixpath.dirname(path), href.split("#")[0])) if href and not href.startswith("#") else ""
            href = pages.get(to, "")
        opened.append(bool(href))
        return f'<a href="{attr(href)}">' if href else ""

    def image(self, tokens, i, options, env):
        src, alt = tokens[i].attrGet("src") or "", tokens[i].content
        if re.match(r"https?:", src, re.I):
            return f'<ac:image ac:alt="{attr(alt)}"><ri:url ri:value="{attr(src)}" /></ac:image>'
        out.images.append(src)
        return f'<ac:image ac:alt="{attr(alt)}" ac:width="900"><ri:attachment ri:filename="{attr(image_name(src))}" /></ac:image>'
    mi.add_render_rule("link_open", link_open)
    mi.add_render_rule("link_close", lambda self, tokens, i, options, env: "</a>" if opened.pop() else "")
    mi.add_render_rule("image", image)
    mi.add_render_rule("fence", lambda self, tokens, i, options, env: code_macro(tokens[i].content.rstrip("\n"), tokens[i].info.strip()))
    mi.add_render_rule("code_block", lambda self, tokens, i, options, env: code_macro(tokens[i].content.rstrip("\n")))
    body = mi.render(text)
    body = re.sub("(\\w+)", r"<sup>[\1]</sup>", body)
    if notes:
        body += "<h2>Sources</h2>" + "".join(f"<p>[{n}] {mi.renderInline(t)}</p>" for n, t in notes)
    out.text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", body)
    return out


# ------------------------------------------------------------------ images

def drawings(v: DocumentVersion) -> tuple[str, dict[str, str]]:
    """The text with an image in place of every diagram that is not drawn yet, and the Mermaid source of each image."""
    md, sources = v.markdown, {}
    for d in v.diagrams or []:
        if not d.get("mermaid"):
            continue
        name = d.get("svg") or f"{d['key']}-{hashlib.sha1(d['mermaid'].encode()).hexdigest()[:10]}.svg"
        sources[name] = d["mermaid"]
        md = md.replace(f"```mermaid\n{d['mermaid']}\n```", f"![{d.get('title', '')}](diagrams/{name})")
    return md, sources


async def picture(c, v: DocumentVersion, path: str, sources: dict[str, str]) -> tuple[str, bytes] | None:
    """A diagram as PNG, because Confluence shows SVG files unreliably. (type, content)"""
    from app.pipeline.render import cli_config, find_cli, render_one
    folder, name = run_dir(v.run_id, "diagrams"), posixpath.basename(path)
    png = folder / image_name(name)
    source, cli = sources.get(name), find_cli(c.settings.mermaid_cli)
    if not png.exists() and source and cli:
        await render_one(cli, [*cli_config(folder, c.settings.mermaid_puppeteer_config), "-s", "2"], source, folder, png.name)
    return ("image/png", png.read_bytes()) if png.exists() else None


# ------------------------------------------------------------------ Confluence

def _code(error: str | None) -> int:
    """The HTTP status in an error of the client ("Client error '403 Forbidden' for url ..."). The address holds digits too."""
    m = re.search(r"'(\d{3}) |^(?:\w+: )?(\d{3}) ", error or "")
    return int(m.group(1) or m.group(2)) if m else 0


def _why(error: str | None, doing: str) -> str:
    e, code = error or "", _code(error)
    if code == 401:
        return f"Confluence refused the account of this app while {doing}. Check the email and the token of Confluence under Organisation, Connections."
    if code == 403:
        return f"The Confluence account of this app has no permission for {doing}. Ask an administrator of the space to allow it to add pages and attachments."
    if code == 404:
        return f"Confluence did not find the space or page while {doing}. It may be deleted, or the account of this app may not see it."
    if code == 409:
        return f"Confluence reported a conflict while {doing}: somebody changed the page at the same moment. Try again."
    return f"Confluence did not accept {doing}: {e[:300]}"


async def _call(c, tool: str, doing: str, write: bool = False, **args) -> dict:
    r = await c.tools.call(f"confluence.{tool}", args, allow_write=write, refresh=True)
    if not r.ok:
        raise CannotWrite(_why(r.error, doing))
    return r.data or {}


def link(c, webui: str) -> str:
    return webui if webui.startswith("http") or not webui else (c.settings.confluence_base_url or "").rstrip("/") + "/wiki" + webui


async def find_space(c, key: str) -> dict:
    """The space with this key. It is refused when this account may not add pages to it."""
    s = None
    for k in dict.fromkeys((key, key.upper())):
        s = s or next((s for s in (await _call(c, "list_spaces", "looking for the space", key=k)).get("results", []) if s["key"] == k), None)
    if s is None:
        raise CannotWrite(f"There is no Confluence space {key}, or the account of this app cannot see it.")
    may = (await _call(c, "space_operations", "reading the permissions of the space", space_id=str(s["id"]))).get("operations", [])
    if not any(o.get("operation") == "create" and o.get("targetType") == "page" for o in may):
        raise CannotWrite(f"The Confluence account of this app may read the space {s['key']} but not add pages to it. Ask an administrator of the space to allow it.")
    return {"id": str(s["id"]), "key": s["key"], "name": s["name"]}


async def find_parent(c, space: dict, text: str) -> dict | None:
    """The page under which the documents go, from its address or id."""
    if not text.strip():
        return None
    m = re.fullmatch(r"\d+", text.strip()) or re.search(r"/pages/(?:edit-v2/)?(\d+)", text) or re.search(r"[?&]pageId=(\d+)", text)
    if not m:
        raise CannotWrite("This is not the address of a Confluence page. Open the page, and copy its address from the browser.")
    pid = m.group(m.lastindex or 0)
    p = await _call(c, "get_page", "opening the parent page", page_id=pid)
    if str(p.get("spaceId") or space["id"]) != space["id"]:
        raise CannotWrite(f"The parent page is not in the space {space['key']}.")
    return {"id": pid, "title": p.get("title", ""), "url": link(c, (p.get("_links") or {}).get("webui", ""))}


async def _current(c, row: ConfluencePage | None, space_id: str) -> dict | None:
    """The page as it is in Confluence now. None: never written, deleted there, or in another space than the one chosen now."""
    if row is None or row.space_id != space_id:
        return None
    r = await c.tools.call("confluence.get_page", {"page_id": row.page_id}, refresh=True)
    if not r.ok and _code(r.error) != 404:
        raise CannotWrite(_why(r.error, "reading the page"))
    return r.data if r.ok and r.data.get("status", "current") == "current" else None


def _row(db: Session, mid: str, key: str) -> ConfluencePage | None:
    return db.scalar(select(ConfluencePage).where(ConfluencePage.master_id == mid, ConfluencePage.doc_key == key))


async def _put(c, db: Session, ws: Workspace, m: MasterFeature, key: str, title: str, body: str, parent: str, actor: str, message: str, replace: bool) -> ConfluencePage:
    space = ws.confluence["space"]["id"]
    row = _row(db, m.id, key)
    page = await _current(c, row, space)
    if page is None:
        if (await _call(c, "find_page", "looking for a page with the same title", space_id=space, title=title)).get("results"):
            raise CannotWrite(f"The space already has a page \"{title}\" that this app did not write. Rename or move it in Confluence, then try again.")
        page = await _call(c, "create_page", "creating the page", True, space_id=space, title=title, body=body, **({"parent_id": parent} if parent else {}))
    else:
        now = int(page["version"]["number"])
        if now != row.page_version and not replace:
            raise ChangedThere(f"Somebody changed the page \"{page.get('title', title)}\" in Confluence after this app wrote it. Writing again replaces these changes; "
                               "Confluence keeps them in the history of the page.")
        page = await _call(c, "update_page", "changing the page", True, page_id=row.page_id, title=title, body=body, version=now + 1, message=message)
    if row is None:
        row = ConfluencePage(workspace_id=ws.id, master_id=m.id, doc_key=key)
        db.add(row)
    row.space_id, row.page_id, row.page_version, row.written_by = space, str(page["id"]), int(page["version"]["number"]), actor
    row.url = link(c, (page.get("_links") or {}).get("webui", "")) or row.url or ""
    db.commit()      # the page exists now, whatever happens next
    return row


async def write(c, db: Session, ws: Workspace, v: DocumentVersion, actor: str, replace: bool = False) -> dict:
    """Write this version. Returns the page and what could not be brought along."""
    own = ws.confluence or {}
    if not own.get("on") or not own.get("space"):
        raise CannotWrite("Writing to Confluence is not allowed for this project. An administrator can allow it in the settings, under Confluence.")
    m = db.get(MasterFeature, v.master_id) if v.master_id else None
    if m is None:
        raise CannotWrite("This document belongs to no feature of the list, so it has no place in Confluence.")
    cat = catalog.for_workspace(db, ws.id)
    key = v.doc_key or v.code
    title = f"{m.name} – {cat.by_code.get(v.code, {}).get('title', v.title)}"[:250]
    async with _lock:
        top = _row(db, m.id, "")
        if await _current(c, top, own["space"]["id"]) is None:
            children = '<p>The documents of this feature, written by the documentation app.</p><ac:structured-macro ac:name="children" />'
            top = await _put(c, db, ws, m, "", f"{m.name} – Documentation"[:250], children, (own.get("parent") or {}).get("id", ""), actor, "", True)
        rows = db.execute(select(DocumentVersion.content["path"].as_string(), ConfluencePage.url).join(
            ConfluencePage, ConfluencePage.version_id == DocumentVersion.id).where(ConfluencePage.workspace_id == ws.id)).all()
        md, sources = drawings(v)
        b = storage(md, (v.content or {}).get("path") or "", {p: u for p, u in rows if p and u})
        missing, files = [], {}
        for path in dict.fromkeys(b.images):
            if got := await picture(c, v, path, sources):
                files[image_name(path)] = got
            else:
                missing.append(path)
        for path in missing:      # a broken picture says less than its name
            b.text = re.sub(rf'<ac:image ac:alt="([^"]*)" ac:width="900"><ri:attachment ri:filename="{re.escape(attr(image_name(path)))}" /></ac:image>', r"<em>Diagram: \1</em>", b.text)
        state = STATUS.get(v.status, "draft, not approved")
        panel = (f'<ac:structured-macro ac:name="{"info" if v.status in STATUS else "warning"}"><ac:rich-text-body><p>Version {v.version} ({state}), written by the documentation app. '
                 "Change the document there: the next version replaces the text of this page.</p></ac:rich-text-body></ac:structured-macro>\n")
        row = await _put(c, db, ws, m, key, title, panel + b.text, top.page_id, actor, f"Version {v.version} ({state})", replace)
        row.version_id, row.version = v.id, v.version
        db.commit()
        for name, (mime, content) in files.items():
            await _call(c, "attach_file", "attaching the diagrams", True, page_id=row.page_id, name=name, mime=mime, base64_content=base64.b64encode(content).decode())
    return {"url": row.url, "title": title, "missing": len(missing), "diagrams": len(files)}


def workspace_of(db: Session, v: DocumentVersion) -> str:
    return db.get(PipelineRun, v.run_id).workspace_id
