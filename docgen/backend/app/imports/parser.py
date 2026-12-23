"""Step 2 parser: turns a pasted list (names, Jira keys, Jira URLs, mixed, tabular) into feature entries.

Deliberately deterministic, with no LLM: an exact parser cannot invent a Jira key or merge two features
on a hunch. Everything here is a plain top-level function so it can run in the process pool.

Rules
* Never drop input silently. Anything that is not a feature is kept with status "not_a_feature" and a reason.
* Merge only on exact identity: the same Jira key, or the same normalized name. Similar-looking names are
  flagged as possible duplicates for a person to decide in step 3, never merged here.
* A name given with two different Jira keys is a conflict, flagged for review, never resolved by guessing.
"""
from __future__ import annotations

import csv
import io
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from difflib import SequenceMatcher
from urllib.parse import parse_qs, urlparse

MAX_TEXT_CHARS = 500_000
MAX_LINES = 5_000
MAX_NAME_LEN = 150

KEY_RE = re.compile(r"(?<![A-Za-z0-9])([A-Za-z][A-Za-z0-9]{1,9}-\d{1,7})(?![A-Za-z0-9-])")
STRICT_KEY_RE = re.compile(r"^[A-Z][A-Z0-9]{1,9}-\d{1,7}$")
URL_RE = re.compile(r"https?://[^\s<>\"'\t]+", re.IGNORECASE)
BULLET_RE = re.compile(r"^\s*(?:[-*•▪◦·–—>]+|\(?\d{1,4}[.)]|\[[ xX✓✔]?\]|[☐☑✓✔])\s+")
EDGE_PUNCT = " \t-–—:|,;.()[]{}\"'`*_#>"

HEADER_ROLES = {
    "name": {"feature", "feature name", "name", "title", "summary", "feature title", "epic", "epic name"},
    "key": {"jira", "key", "jira key", "issue", "issue key", "ticket", "jira id", "id", "epic key"},
    "url": {"url", "link", "jira url", "jira link", "issue link"},
}


@dataclass
class Item:
    """One thing found in the input, before merging."""
    line: int | None
    raw: str
    source: str                   # paste | browse
    key: str | None = None
    name: str | None = None
    url: str | None = None
    kind: str = "name"            # key | name | name_and_key | unsupported_url | invalid
    note: str | None = None


@dataclass
class Entry:
    position: int
    kind: str
    status: str                   # ready | needs_review | not_a_feature
    name: str | None
    aliases: list[str]
    jira_key: str | None
    url: str | None
    raw_values: list[str]
    lines: list[int]
    sources: list[str]
    merged_count: int
    notes: list[str] = field(default_factory=list)
    possible_duplicate_of: list[int] = field(default_factory=list)
    included: bool = True


# ------------------------------------------------------------------ normalizing

def canon_name(name: str) -> str:
    n = unicodedata.normalize("NFKC", name).casefold()
    return re.sub(r"[^0-9a-zऀ-ॿ]+", "", n)   # keeps Devanagari letters too


def clean_name(text: str) -> str:
    text = BULLET_RE.sub("", text)
    text = re.sub(r"\s+", " ", text).strip(EDGE_PUNCT).strip()
    return text


def classify_url(url: str, jira_hosts: tuple[str, ...]) -> tuple[str | None, str | None]:
    """Return (jira_key, reason_if_not_a_feature)."""
    u = urlparse(url.rstrip(".,;)"))
    host = (u.hostname or "").lower()
    is_atlassian = host.endswith(".atlassian.net") or host in jira_hosts
    if is_atlassian and "/wiki/" in u.path:
        return None, "Confluence page. Pages are added as sources in step 6, not as features."
    if is_atlassian:
        m = re.search(r"/browse/([A-Za-z][A-Za-z0-9]{1,9}-\d{1,7})", u.path)
        if m:
            return m.group(1).upper(), None
        sel = parse_qs(u.query).get("selectedIssue")
        if sel and STRICT_KEY_RE.match(sel[0].upper()):
            return sel[0].upper(), None
        return None, "Jira link without an issue key (board, filter or dashboard). Paste the issue link instead."
    if "github.com" in host or "bitbucket" in host or "gitlab" in host:
        return None, "Repository link. Repositories are mapped in step 6."
    if "postman" in host:
        return None, "Postman link. Collections are added in step 6."
    return None, "Not a Jira link."


# ------------------------------------------------------------------ rows

def _is_header(cells: list[str]) -> dict[int, str] | None:
    roles: dict[int, str] = {}
    for i, c in enumerate(cells):
        c2 = c.strip().casefold()
        for role, names in HEADER_ROLES.items():
            if c2 in names:
                roles[i] = role
    return roles if roles and len(roles) >= max(1, len([c for c in cells if c.strip()]) // 2) else None


def split_rows(text: str, split_commas: bool) -> tuple[list[tuple[int, list[str]]], dict[int, str] | None, str]:
    """Return (rows as (line_no, cells), header roles or None, layout)."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    numbered = [(i + 1, ln) for i, ln in enumerate(lines) if ln.strip()]
    if not numbered:
        return [], None, "empty"

    tabbed = sum(1 for _, ln in numbered if "\t" in ln)
    if tabbed >= max(1, len(numbered) // 2):
        rows = [(n, ln.split("\t")) for n, ln in numbered]
        roles = _is_header(rows[0][1])
        return (rows[1:] if roles else rows), roles, "table (tab separated)"

    first_cells = next(csv.reader([numbered[0][1]]))
    roles = _is_header(first_cells) if len(first_cells) >= 2 else None
    if roles:
        body = [(n, next(csv.reader([ln]))) for n, ln in numbered[1:]]
        return body, roles, "table (CSV with header)"

    rows: list[tuple[int, list[str]]] = []
    for n, ln in numbered:
        if split_commas:
            urls: list[str] = []
            protected = URL_RE.sub(lambda m: urls.append(m.group(0)) or f"\x00{len(urls) - 1}\x00", ln)
            parts = [p for p in re.split(r"[,;]", protected)]
            parts = [re.sub(r"\x00(\d+)\x00", lambda m: urls[int(m.group(1))], p) for p in parts]
            rows.append((n, [p for p in parts if p.strip()]))
        else:
            rows.append((n, [ln]))
    return rows, None, "list"


# ------------------------------------------------------------------ items

def _items_from_row(line: int, cells: list[str], roles: dict[int, str] | None,
                    jira_hosts: tuple[str, ...]) -> list[Item]:
    keys: list[tuple[str, str | None, str]] = []      # (key, url, raw)
    names: list[tuple[str, str]] = []                 # (name, raw)
    others: list[Item] = []

    for idx, cell in enumerate(cells):
        raw = cell.strip()
        if not raw:
            continue
        role = roles.get(idx) if roles else None
        rest = raw
        for url in URL_RE.findall(raw):
            key, reason = classify_url(url, jira_hosts)
            if key:
                keys.append((key, url, raw))
            else:
                others.append(Item(line, url, "paste", url=url, kind="unsupported_url", note=reason))
            rest = rest.replace(url, " ")
        if role == "name":
            nm = clean_name(rest)
            if nm:
                names.append((nm, raw))
            continue
        for m in KEY_RE.finditer(rest):
            keys.append((m.group(1).upper(), None, raw))
        rest = KEY_RE.sub(" ", rest)
        nm = clean_name(rest)
        if nm:
            if role == "key":
                others.append(Item(line, raw, "paste", kind="invalid", note="Expected a Jira key in this column."))
            else:
                names.append((nm, raw))

    items: list[Item] = []
    uniq_keys = list(dict.fromkeys(k for k, _, _ in keys))
    if len(uniq_keys) == 1 and len(names) == 1:
        k = uniq_keys[0]
        url = next((u for kk, u, _ in keys if kk == k and u), None)
        items.append(Item(line, " | ".join(dict.fromkeys([names[0][1], *[r for _, _, r in keys]])), "paste",
                          key=k, name=names[0][0], url=url, kind="name_and_key"))
    else:
        for k, url, raw in keys:
            items.append(Item(line, raw, "paste", key=k, url=url, kind="key"))
        for nm, raw in names:
            items.append(Item(line, raw, "paste", name=nm, kind="name"))
        if len(uniq_keys) > 1 and names:
            for it in items:
                it.note = "Several keys and names on one line; they were kept separate. Check the pairing in step 3."
    items.extend(others)

    for it in items:
        if it.kind in ("name", "name_and_key") and it.name:
            if not re.search(r"[^\W\d_]", it.name):
                it.kind, it.note = "invalid", "No letters, so this cannot be a feature name."
                it.name = None
            elif len(it.name) > MAX_NAME_LEN:
                it.note = f"Longer than {MAX_NAME_LEN} characters; this looks like a sentence, not a feature name."
    return items


def parse_items(text: str, split_commas: bool = True, browse_items: list[dict] | None = None,
                jira_hosts: tuple[str, ...] = ()) -> dict:
    """CPU step 1: text -> items. Runs in a worker process."""
    rows, roles, layout = split_rows(text, split_commas)
    items: list[Item] = []
    for line, cells in rows:
        items.extend(_items_from_row(line, cells, roles, jira_hosts))
    for b in browse_items or []:
        key = str(b.get("key", "")).upper()
        if STRICT_KEY_RE.match(key):
            items.append(Item(None, f"{key} {b.get('summary', '')}".strip(), "browse", key=key,
                              name=(b.get("summary") or None), kind="name_and_key" if b.get("summary") else "key"))
    return {"items": [asdict(i) for i in items], "lines_read": len(rows) + (1 if roles else 0),
            "layout": layout, "header_roles": {str(k): v for k, v in (roles or {}).items()}}


# ------------------------------------------------------------------ merge

def merge_items(raw_items: list[dict]) -> list[Entry]:
    items = [Item(**d) for d in raw_items]
    name_keys: dict[str, set[str]] = {}
    for it in items:
        if it.key and it.name:
            name_keys.setdefault(canon_name(it.name), set()).add(it.key)

    groups: dict[str, list[Item]] = {}
    order: list[str] = []
    flags: dict[str, list[str]] = {}

    def put(gid: str, it: Item) -> None:
        if gid not in groups:
            groups[gid] = []
            order.append(gid)
        groups[gid].append(it)

    for it in items:
        if it.kind in ("unsupported_url", "invalid"):
            put(f"x:{it.kind}:{(it.url or canon_name(it.raw) or it.raw).lower()}", it)
        elif it.key:
            put(f"k:{it.key}", it)
        else:
            c = canon_name(it.name or "")
            keys = name_keys.get(c, set())
            if len(keys) == 1:
                put(f"k:{next(iter(keys))}", it)
            else:
                put(f"n:{c}", it)
                if len(keys) > 1:
                    flags.setdefault(f"n:{c}", []).append(
                        f"This name was also given with different Jira keys ({', '.join(sorted(keys))}). "
                        "Pick the right one in step 3.")

    for c, keys in name_keys.items():
        if len(keys) > 1:
            for k in keys:
                flags.setdefault(f"k:{k}", []).append(
                    f"The same name is paired with other keys too ({', '.join(sorted(keys - {k}))}). "
                    "Check which key is the feature in step 3.")

    entries: list[Entry] = []
    for pos, gid in enumerate(order, start=1):
        its = groups[gid]
        by_canon: dict[str, str] = {}
        for i in its:
            if i.name:
                by_canon.setdefault(canon_name(i.name), i.name)
        names = list(by_canon.values())
        key = next((i.key for i in its if i.key), None)
        url = next((i.url for i in its if i.url), None)
        notes = list(dict.fromkeys([n for n in (i.note for i in its) if n] + flags.get(gid, [])))
        if gid.startswith("x:"):
            kind, status = its[0].kind, "not_a_feature"
        else:
            kind = "name_and_key" if key and names else ("jira_key" if key else "name")
            status = "needs_review" if (flags.get(gid) or any(i.note for i in its)) else "ready"
        if len(names) > 1:
            notes.append(f"Merged {len(names)} spellings: {', '.join(names)}.")
        entries.append(Entry(
            position=pos, kind=kind, status=status, name=names[0] if names else None, aliases=names[1:],
            jira_key=key, url=url, raw_values=list(dict.fromkeys(i.raw for i in its)),
            lines=sorted({i.line for i in its if i.line is not None}),
            sources=sorted({i.source for i in its}), merged_count=len(its) - 1, notes=notes,
            included=status != "not_a_feature",
        ))
    return entries


# ------------------------------------------------------------------ similar names (process pool)

def similar_pairs(names: list[tuple[int, str]], start: int, stop: int, threshold: float = 0.88) -> list[tuple[int, int, float]]:
    """CPU step 2: compare names[start:stop] against every later name. Runs as one chunk per worker."""
    canon = [(p, canon_name(n)) for p, n in names]
    out: list[tuple[int, int, float]] = []
    for i in range(start, min(stop, len(canon))):
        pi, a = canon[i]
        if len(a) < 4:
            continue
        sm = SequenceMatcher(None, a, autojunk=False)
        for j in range(i + 1, len(canon)):
            pj, b = canon[j]
            if len(b) < 4 or a == b or abs(len(a) - len(b)) > max(len(a), len(b)) * (1 - threshold):
                continue
            sm.set_seq2(b)
            if sm.real_quick_ratio() >= threshold and sm.quick_ratio() >= threshold:
                r = sm.ratio()
                if r >= threshold:
                    out.append((pi, pj, round(r, 3)))
    return out


def apply_similar(entries: list[Entry], pairs: list[tuple[int, int, float]]) -> int:
    by_pos = {e.position: e for e in entries}
    for a, b, r in pairs:
        ea, eb = by_pos[a], by_pos[b]
        if ea.jira_key and eb.jira_key and ea.jira_key != eb.jira_key:
            continue  # two different issues with similar titles are normal
        for x, y in ((ea, eb), (eb, ea)):
            if y.position not in x.possible_duplicate_of:
                x.possible_duplicate_of.append(y.position)
                where = f"line {y.lines[0]}" if y.lines else "browse"
                x.notes.append(f"Looks similar to '{y.name}' ({where}, {int(r * 100)}% match). Not merged; "
                               "decide in step 3.")
            if x.status == "ready":
                x.status = "needs_review"
    return len(pairs)


def name_index(entries: list[Entry]) -> list[tuple[int, str]]:
    return [(e.position, e.name) for e in entries if e.name and e.status != "not_a_feature"]


def stats_for(entries: list[Entry], items_found: int, lines_read: int, layout: str, browse_count: int) -> dict:
    feats = [e for e in entries if e.status != "not_a_feature"]
    return {
        "lines_read": lines_read,
        "layout": layout,
        "items_found": items_found,
        "from_browse": browse_count,
        "entries": len(entries),
        "features": len(feats),
        "duplicates_merged": sum(e.merged_count for e in feats),
        "ready": sum(1 for e in entries if e.status == "ready"),
        "needs_review": sum(1 for e in entries if e.status == "needs_review"),
        "not_a_feature": sum(1 for e in entries if e.status == "not_a_feature"),
        "possible_duplicates": sum(1 for e in entries if e.possible_duplicate_of),
        "with_jira_key": sum(1 for e in feats if e.jira_key),
        "name_only": sum(1 for e in feats if not e.jira_key),
        "included": sum(1 for e in entries if e.included),
    }


def parse_and_merge(text: str, split_commas: bool = True, browse_items: list[dict] | None = None,
                    jira_hosts: tuple[str, ...] = (), fuzzy_limit: int = 500) -> dict:
    """Single-process path used by the live preview."""
    p = parse_items(text, split_commas, browse_items, jira_hosts)
    entries = merge_items(p["items"])
    idx = name_index(entries)
    if len(idx) <= fuzzy_limit:
        apply_similar(entries, similar_pairs(idx, 0, len(idx)))
    st = stats_for(entries, len(p["items"]), p["lines_read"], p["layout"], len(browse_items or []))
    st["similarity_checked"] = len(idx) <= fuzzy_limit
    return {"entries": [asdict(e) for e in entries], "stats": st, "header_roles": p["header_roles"]}
