"""Finds a feature's existing documentation in the docs site repository (step 4).

The iGOT docs site is a static site built from a Git repository. DOCS_REPO and DOCS_FEATURES_PATH say where
feature pages live. Matching a feature to a folder or page is a suggestion with a stated method, and the user
confirms or corrects it. Nothing is assumed when the repository is not configured or not readable.
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher

from app.domain.documents import classify_filename
from app.imports.parser import canon_name


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def acronym(text: str) -> str:
    return "".join(w[0] for w in re.findall(r"[A-Za-z0-9]+", text)).lower()


def match_entries(entries: list[dict], name: str | None, key: str | None) -> list[dict]:
    """Rank folder/page entries against a feature. Returns candidates with confidence and method."""
    out = []
    target = canon_name(name or "")
    for e in entries:
        base = e["name"].rsplit(".", 1)[0] if e["type"] == "file" else e["name"]
        c = canon_name(base)
        if not c:
            continue
        if key and key.lower() in base.lower():
            out.append({**e, "confidence": 1.0, "method": f"name contains {key}"})
        elif target and c == target:
            out.append({**e, "confidence": 1.0, "method": "same name"})
        elif name and c == acronym(name) and len(c) >= 3:
            out.append({**e, "confidence": 0.7, "method": f"matches the initials of '{name}'"})
        elif target:
            r = SequenceMatcher(None, c, target).ratio()
            if r >= 0.8:
                out.append({**e, "confidence": round(r, 2), "method": f"similar name ({int(r * 100)}%)"})
    return sorted(out, key=lambda x: -x["confidence"])


async def inspect_location(tools, repo: str, entry: dict) -> dict[str, dict]:
    """Which document types exist at a matched folder or page, with last-changed dates."""
    files = []
    if entry["type"] == "dir":
        r = await tools.call("git.list_dir", {"repo": repo, "path": entry["path"]})
        if r.ok:
            files = [f for f in r.data["entries"] if f["type"] == "file"]
    else:
        files = [entry]
    docs: dict[str, dict] = {}
    for f in files:
        code = classify_filename(f["name"]) if entry["type"] == "dir" else None
        lc = await tools.call("git.last_commit_for_path", {"repo": repo, "path": f["path"]})
        info = {"path": f["path"], "url": f.get("html_url"),
                "last_updated": (lc.data or {}).get("date") if lc.ok else None,
                "sha": (lc.data or {}).get("sha") if lc.ok else None}
        if code:
            docs.setdefault(code, info)
        else:
            docs.setdefault("page", info)  # a single page; which document types it covers is unknown
    return docs


async def find_existing(tools, repo: str | None, base_path: str, name: str | None, key: str | None,
                        listing_cache: dict) -> dict:
    if not repo:
        return {"status": "not_checked", "detail": "This project has no documentation repository, so existing documentation was not checked."}
    if base_path not in listing_cache:
        listing_cache[base_path] = await tools.call("git.list_dir", {"repo": repo, "path": base_path})
    listing = listing_cache[base_path]
    if not listing.ok:
        return {"status": "error", "detail": f"Could not read {repo}/{base_path}: {listing.error}"}
    cands = match_entries(listing.data["entries"], name, key)
    if not cands:
        return {"status": "not_found", "detail": f"No page or folder in {repo}/{base_path} matches this feature.",
                "candidates": [], "mock": listing.mock}
    best = cands[0]
    docs = await inspect_location(tools, repo, best)
    return {"status": "found", "match": {k: best[k] for k in ("name", "path", "type", "html_url", "confidence", "method")},
            "documents": docs, "candidates": [{k: c[k] for k in ("name", "path", "type", "confidence", "method")}
                                              for c in cands[:5]],
            "confirmed": best["confidence"] >= 1.0, "mock": listing.mock,
            "detail": f"Matched {best['path']} ({best['method']})."}
