"""The public documentation site as plain files.

The public site is not this app with fewer buttons. It is a folder of files that any web server can show: the reading part of
the docs site, and a copy of the documents that a project released. It has no database, no login and no way back into this app,
so nothing else can leak from it. It changes only when a person presses "Update the public site".

    public_site/current -> releases/<time>     the newest one; the link is changed in one go
        index.html                             leads to the only project, or names nothing when there are several
        <project>/                             one project, complete in itself: it can be shown under its own domain
            index.html, assets/                from `npm run build:docs`
            data/site.json, search.json, docs/<id>.json, diagrams/*.svg, logo-<mark>.png
        <organisation>/<project>/              the same, as soon as there is more than one organisation (`paths`)
    public_site/moved.json                     earlier addresses -> project. They lead to where the project is now

Each project has its own address, which is set in its settings. Its pages do not say that other projects exist.

Only approved versions of the chosen document types are copied. What is meant for the team is taken out of the text: the list of
sources, the note on how it was generated, Jira facts and columns, the gap analysis, open questions, and links to Jira, Confluence, GitHub and unpublished pages.
"""
from __future__ import annotations

import hashlib
import json
import os
import posixpath
import re
import shutil
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.domain.docbuild import UNKNOWN_TEXT
from app.domain.storage import run_dir
from app.models import DocumentVersion, Tenant, Workspace

DEFAULT = ["overview", "user_manual"]
NEVER = {"key_links"}                       # only links into the team's own tools
TEAM_SECTIONS = {"facts", "inventory", "trace", "documents", "questions", "decisions", "ui-gap"}      # keys in docspecs, of sections built from data
TEAM_WRITTEN = {"related", "gaps", "observations"}         # and of sections that were written: about Jira issues and open work
TEAM_HEADINGS = {"open questions", "sources"}
_lock = threading.Lock()


class NotBuilt(RuntimeError):
    pass


@dataclass
class Bundle:
    site: dict
    docs: dict[str, str] = field(default_factory=dict)          # id -> markdown
    diagrams: dict[str, Path] = field(default_factory=dict)     # file name -> source
    search: list[dict] = field(default_factory=list)
    logo: bytes | None = None                                   # of the organisation; its name is in `site`

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(json.dumps([self.site, self.docs, sorted(self.diagrams)], sort_keys=True, default=str).encode()).hexdigest()

    @property
    def pages(self) -> int:
        return len(self.docs)


# ------------------------------------------------------------------ the text of a public page

def clean(md: str, content: dict, path: str, public_paths: set[str], hosts: set[str]) -> str:
    note = content.get("provenance")
    md = "\n".join(ln for ln in md.splitlines() if not re.match(r"^\[\^\d+\]:", ln) and not (note and ln.strip() == f"_{note}_")
                   and not ln.startswith("The Implementation column compares each requirement with the code of")      # gap_sdd.NOTE
                   and not re.match(r"^_(Generated from approved|Written with Rovo)\b.*_$", ln.strip()))
    md = without_team_columns(re.sub(r"\[\^\d+\]", "", md))

    def link(m: re.Match) -> str:
        text, target = m.group(1), m.group(2).split(" ")[0].strip("<>")
        if target.startswith("#") or re.match(r"mailto:", target):
            return m.group(0)
        if re.match(r"[a-z][a-z0-9+.-]*:", target, re.I):
            return text if urlsplit(target).hostname in hosts else m.group(0)
        to = posixpath.normpath(posixpath.join(posixpath.dirname(path), target.split("#")[0]))
        return m.group(0) if to in public_paths else text
    md = re.sub(r"(?<!!)\[((?:[^\[\]]|\\\[|\\\])*)\]\(([^()\s]*(?:\([^()]*\)[^()\s]*)*(?: \"[^\"]*\")?)\)", link, md)
    md = re.sub(r"<?https?://([^\s/<>)\]|:]+)[^\s<>)\]|]*>?", lambda m: "(internal link)" if m.group(1).lower() in hosts else m.group(0), md)

    titles = {s["title"].casefold() for s in content.get("sections", []) if s.get("key") in (TEAM_WRITTEN if s.get("llm") else TEAM_SECTIONS)} | TEAM_HEADINGS
    out = []
    for part in re.split(r"(?m)^(?=## )", md):
        head, _, body = part.partition("\n")
        if not head.startswith("## "):
            out.append(part)
            continue
        body = "\n".join(ln for ln in body.splitlines() if ln.strip().lstrip("-* ").strip() != UNKNOWN_TEXT)
        if head[3:].strip().casefold() not in titles and body.strip(" \n-"):
            out.append(f"{head}\n{body.rstrip()}\n\n")
    return re.sub(r"\n{3,}", "\n\n", "".join(out)).strip() + "\n"


_TEAM_COLUMN = re.compile(r"(?:sources|jira (?:issue|key)s?|epic or story)", re.I)
_GAP_COLUMN = {"implementation", "code evidence"}       # of the requirement traceability, filled by the GAP analysis


def _cells(line: str) -> list[str]:
    return [x.strip() for x in re.split(r"(?<!\\)\|", line.strip().removeprefix("|").removesuffix("|"))]


def without_team_columns(md: str) -> str:
    """Tables without the columns that only name Jira issues or sources, or show results of the GAP analysis."""
    out, drop, code = [], set(), False
    lines = md.splitlines()
    for i, ln in enumerate(lines):
        code ^= ln.startswith("```")
        if code or not ln.startswith("|"):
            drop = set()
            out.append(ln)
            continue
        if i == 0 or not lines[i - 1].startswith("|"):
            head = _cells(ln)
            drop = {n for n, h in enumerate(head) if _TEAM_COLUMN.fullmatch(h) or (h.lower() in _GAP_COLUMN and "Requirement" in head)}
            if len(drop) == len(head):
                drop = set()
        out.append("| " + " | ".join(x for n, x in enumerate(_cells(ln)) if n not in drop) + " |" if drop else ln)
    return "\n".join(out)


def internal_hosts(s: Settings) -> set[str]:
    hosts = {h for u in (s.jira_base_url, s.confluence_base_url) if u and (h := urlsplit(u).hostname)}
    return hosts | {"github.com", "raw.githubusercontent.com", "localhost", "127.0.0.1"}


# ------------------------------------------------------------------ what is on it

def build(db: Session, site: dict, keys: list[str], s: Settings) -> Bundle:
    """`site`: the docs site of the project with approved documents (app/api/site.py)."""
    from app.api.site import sections_of
    keys = set(keys) - NEVER
    feats = [{**f, "jira_key": None, "summary": f["summary"] if "overview" in keys else None, "documents": [dict(d) for d in f["documents"] if d["key"] in keys]}
             for f in site["features"]]
    feats = [f for f in feats if f["documents"]]
    for f in feats:
        f["updated_at"] = max(d["updated_at"] for d in f["documents"])
    parents = {f["id"]: f for f in [*site["features"], *site["empty"]]}
    above, shown = {}, {f["id"] for f in feats}
    for f in feats:       # a parent without public documents is a heading
        at = f.get("parent_id")
        while at in parents and at not in above:
            p = parents[at]
            if at not in shown:
                above[at] = {k: p.get(k) for k in ("id", "name", "category", "parent_id", "place")}
            at = p.get("parent_id")
    paths = {d["path"] for f in feats for d in f["documents"] if d["path"]}
    hosts = internal_hosts(s)
    b = Bundle(site={})
    rows = {v.id: v for v in db.scalars(select(DocumentVersion).where(DocumentVersion.id.in_([d["id"] for f in feats for d in f["documents"]])))}
    for f in feats:
        for d in f["documents"]:
            v = rows[d["id"]]
            md = clean(v.markdown, v.content or {}, d["path"] or "", paths, hosts)
            for g in v.diagrams or []:
                if g.get("svg") and f"diagrams/{g['svg']}" in md and (src := run_dir(v.run_id, "diagrams") / g["svg"]).exists():
                    name = f"{v.run_id[:8]}-{g['svg']}"
                    md = md.replace(f"](diagrams/{g['svg']})", f"](diagrams/{name})")
                    b.diagrams[name] = src
            d["run_id"], d["status"] = "", "approved"
            b.docs[d["id"]] = md
            b.search += [{"feature_id": f["id"], "key": d["key"], "heading": h, "text": t} for h, t in sections_of(md)]
    b.site = {"project": site["project"], "features": feats, "empty": list(above.values()),
              "totals": {"features": sum(f["category"] == "product" for f in feats), "topics": sum(f["category"] != "product" for f in feats),
                         "documents": len(b.docs), "diagrams": sum(d["diagrams"] for f in feats for d in f["documents"])}}
    t = db.get(Tenant, db.get(Workspace, site["project"]["id"]).tenant_id)
    if t.logo_mark and t.logo:
        b.logo = t.logo
        b.site["organisation"] = {"name": t.name, "logo": f"data/logo-{t.logo_mark}.png"}
    return b


# ------------------------------------------------------------------ where it is

def several(db: Session) -> bool:
    return (db.scalar(select(func.count()).select_from(Tenant)) or 0) > 1


def above(db: Session, ws: Workspace) -> str:
    """What comes before the address of a project: nothing, or its organisation when there are several."""
    return f"{db.get(Tenant, ws.tenant_id).address}/" if several(db) else ""


def paths(db: Session) -> dict[str, str]:
    """Where each project with an address belongs."""
    orgs = dict(db.execute(select(Tenant.id, Tenant.address)).all())
    rows = db.execute(select(Workspace.id, Workspace.tenant_id, Workspace.public_site)).all()
    return {w: (f"{orgs[t]}/" if len(orgs) > 1 else "") + site["address"] for w, t, site in rows if (site or {}).get("address") and t in orgs}


# ------------------------------------------------------------------ files

def folder(s: Settings) -> Path:
    return Path(s.public_site_dir).resolve()


def frontend(s: Settings) -> Path | None:
    p = Path(s.public_frontend_dir).resolve()
    return p if (p / "docs.html").exists() else None


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60].strip("-") or "docs"


def free(name: str, taken) -> str:
    """`name`, or with a number behind it."""
    return next(x for x in (name, *(f"{name}-{n}" for n in range(2, 100_000))) if x not in taken)


def _places(root: Path) -> dict[str, str]:
    """Project -> its folder in a release."""
    return {json.loads(p.read_text(encoding="utf-8")).get("project"): p.parent.parent.relative_to(root).as_posix()
            for pattern in ("*/data/published.json", "*/*/data/published.json") for p in root.glob(pattern)}


def published(s: Settings, ws_id: str) -> dict | None:
    root = folder(s) / "current"
    at = _places(root).get(ws_id)
    return {**json.loads((root / at / "data" / "published.json").read_text(encoding="utf-8")), "address": at} if at else None


def _json(p: Path, data) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, default=lambda x: x.isoformat()), encoding="utf-8")


_PAGE = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">{head}<title>Documentation</title>
<body style="font-family:system-ui,sans-serif;max-width:40rem;margin:15vh auto;padding:0 1rem"><h1>Documentation</h1><p>{text}</p>"""
_GO = "location.replace(document.currentScript.dataset.to + location.search + location.hash);\n"       # a link to a page inside keeps its end


def front_page(addresses: list[str]) -> str:
    """Above the projects. It never lists them."""
    if len(addresses) == 1:
        return _PAGE.format(head=f'<meta http-equiv="refresh" content="0; url={addresses[0]}/">', text=f'<a href="{addresses[0]}/">Open the documentation</a>')
    return _PAGE.format(head="", text="Each project has its own address. Please use the link you were given." if addresses else "No documents have been released yet.")


def _lead(at: Path, to: str) -> None:
    """A page that leads on, for an address that was used before."""
    at.mkdir(parents=True, exist_ok=True)
    (at / "go.js").write_text(_GO, encoding="utf-8")
    (at / "index.html").write_text(_PAGE.format(head=f'<script src="go.js" data-to="{to}/"></script><noscript><meta http-equiv="refresh" content="0; url={to}/"></noscript>',
                                                text=f'The documentation has moved. <a href="{to}/">Open it</a>'), encoding="utf-8")


def _moved(root: Path) -> dict[str, str]:
    p = root / "moved.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def remove(s: Settings, ws_id: str, where: dict[str, str]) -> None:
    """The project was deleted: it leaves the public site, even when the reading part cannot be built again now."""
    write(s, ws_id, None, where)


def arrange(s: Settings, where: dict[str, str]) -> None:
    """Addresses have changed, for example because there is a second organisation now. What was released stays as it is; only its place changes."""
    with _lock:
        have = _places(folder(s) / "current")
        if any(where.get(w, at) != at for w, at in have.items()):
            _renew(s, have, where)


def write(s: Settings, ws_id: str, b: Bundle | None, where: dict[str, str]) -> None:
    """Replace one project in the public site. None: take it off. `where`: see `paths`. Readers see the old site or the new one, never half of each."""
    if b is not None and frontend(s) is None:
        raise NotBuilt("The reading part of the public site is not built yet. Run `npm run build:docs` in the frontend folder once.")
    with _lock:
        have = _places(folder(s) / "current")
        if b is not None or ws_id in have:
            _renew(s, have, where, ws_id, b)


def _renew(s: Settings, have: dict[str, str], where: dict[str, str], ws_id: str | None = None, b: Bundle | None = None) -> None:
    root, web, stamp = folder(s), frontend(s), datetime.now(timezone.utc)
    now, new = root / "current", root / "releases" / stamp.strftime("%Y%m%d-%H%M%S-%f")
    new.mkdir(parents=True)

    def program(to: Path) -> None:
        to.parent.mkdir(exist_ok=True)
        shutil.copytree(web, to)
        (to / "docs.html").rename(to / "index.html")
    places = {w: where.get(w, at) for w, at in have.items() if w != ws_id}
    for w, at in places.items():      # the other projects stay as they were released
        old = now / have[w]
        if web is None:
            (new / at).parent.mkdir(exist_ok=True)
            shutil.copytree(old, new / at, ignore=lambda d, names, top=str(old): [n for n in names if n not in ("index.html", "assets", "data")] if d == top else [])
        else:
            program(new / at)
            shutil.copytree(old / "data", new / at / "data")
    if b:
        places[ws_id] = where[ws_id]
        program(new / places[ws_id])
        data = new / places[ws_id] / "data"
        _json(data / "site.json", b.site)
        _json(data / "search.json", b.search)
        _json(data / "published.json", {"at": stamp, "fingerprint": b.fingerprint, "project": ws_id})
        for vid, md in b.docs.items():
            _json(data / "docs" / f"{vid}.json", {"markdown": md})
        (data / "diagrams").mkdir(exist_ok=True)
        for name, src in b.diagrams.items():
            shutil.copyfile(src, data / "diagrams" / name)
        if b.logo:
            (new / b.site["organisation"]["logo"].replace("data/", f"{places[ws_id]}/data/", 1)).write_bytes(b.logo)
    # addresses that were used before lead on, unless a project is there now
    moved = {**_moved(root), **{at: w for w, at in have.items()}}
    moved = {at: w for at, w in moved.items() if w in places and at not in places.values()}
    for at in {p.split("/")[0] for p in places.values() if "/" in p}:
        (new / at / "index.html").write_text(front_page([p.split("/")[1] for p in places.values() if p.startswith(f"{at}/")]), encoding="utf-8")
    for at, w in moved.items():
        _lead(new / at, posixpath.relpath(places[w], at))
    (new / "index.html").write_text(front_page(sorted(places.values())), encoding="utf-8")
    _json(root / "moved.json", moved)
    link = root / f".next-{new.name}"
    link.symlink_to(Path("releases") / new.name)
    os.replace(link, now)
    for old in sorted((root / "releases").iterdir())[:-2]:
        shutil.rmtree(old, ignore_errors=True)
