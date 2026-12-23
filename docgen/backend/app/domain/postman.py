"""Postman collection handling: summary, and redaction of every credential-like value before storage."""
from __future__ import annotations

import copy
import hashlib
import json
import re

SECRET_KEYS = re.compile(r"(?i)(token|secret|password|passwd|api[_-]?key|authorization|cookie|client[_-]?secret|bearer)")
SECRET_VALUE = re.compile(r"(?i)^(bearer|basic)\s+\S+|^[A-Za-z0-9_\-]{24,}$|^ey[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+")


def redact_collection(col: dict) -> tuple[dict, int]:
    """Replace auth blocks, secret headers, secret variables and token-like values with [REDACTED]."""
    c = copy.deepcopy(col)
    n = 0

    def walk(node):
        nonlocal n
        if isinstance(node, dict):
            if "auth" in node and isinstance(node["auth"], dict):
                for typ, entries in list(node["auth"].items()):
                    if isinstance(entries, list):
                        for e in entries:
                            if isinstance(e, dict) and e.get("value") not in (None, "", "[REDACTED]"):
                                e["value"] = "[REDACTED]"
                                n += 1
            if {"key", "value"} <= node.keys() and isinstance(node.get("value"), str):
                if SECRET_KEYS.search(str(node["key"])) or SECRET_VALUE.search(node["value"].strip()):
                    if not node["value"].startswith("{{") and node["value"] != "[REDACTED]":
                        node["value"] = "[REDACTED]"
                        n += 1
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(c)
    return c, n


def unwrap(data: dict) -> dict:
    return data.get("collection", data) if isinstance(data, dict) else {}


def requests_of(col: dict) -> list[dict]:
    out: list[dict] = []

    def walk(items, folder):
        for it in items or []:
            if "item" in it:
                walk(it["item"], [*folder, it.get("name", "")])
            elif "request" in it:
                req = it["request"] if isinstance(it["request"], dict) else {"url": it["request"]}
                url = req.get("url")
                raw = url.get("raw") if isinstance(url, dict) else url
                body = (req.get("body") or {}).get("raw") if isinstance(req.get("body"), dict) else None
                out.append({"name": it.get("name", ""), "folder": " / ".join(f for f in folder if f),
                            "method": (req.get("method") or "GET").upper(), "url": raw or "",
                            "description": req.get("description") or it.get("description") or "",
                            "body": (body or "")[:2000],
                            "responses": [r.get("name", "") for r in it.get("response", []) or []]})

    walk(col.get("item"), [])
    return out


def summarize(col: dict) -> dict:
    if not isinstance(col, dict) or "info" not in col or "item" not in col:
        raise ValueError("This is not a Postman collection (v2.x): it needs 'info' and 'item'.")
    reqs = requests_of(col)
    folders = sorted({r["folder"] for r in reqs if r["folder"]})
    sha = hashlib.sha256(json.dumps(col, sort_keys=True).encode()).hexdigest()
    return {"name": col["info"].get("name") or "Untitled collection", "request_count": len(reqs),
            "folders": folders, "sha256": sha}


def uid_from_url(url: str) -> str | None:
    m = re.search(r"/collection/([0-9]+-[0-9a-f-]{36}|[0-9a-f-]{36})", url) or \
        re.search(r"[?&]collection=([0-9]+-[0-9a-f-]{36}|[0-9a-f-]{36})", url)
    return m.group(1) if m else None
