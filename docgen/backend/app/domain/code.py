"""Step 11: deterministic code reading. No LLM: endpoints, data models and API calls come from patterns in the
pinned source, each with file and line, so documents can cite exactly where something is implemented.

Covered: Express (incl. app.use mounts), NestJS, Spring, FastAPI/Flask, Django/SQLAlchemy/Pydantic, Mongoose,
JPA, SQL. Anything not recognised is not invented; it is simply not listed, and GAP analysis says so.
"""
from __future__ import annotations

import posixpath
import re

CODE_EXT = (".js", ".jsx", ".ts", ".tsx", ".mjs", ".py", ".java", ".kt", ".go", ".cs", ".rb", ".php", ".sql")
SKIP_DIRS = ("node_modules/", "dist/", "build/", "vendor/", ".git/", "coverage/", "__pycache__/", "target/", ".next/")
HINT_DIRS = {"routes", "route", "controllers", "controller", "api", "apis", "handlers", "models", "model", "entities",
             "entity", "schemas", "schema", "services", "service", "pages", "components", "resources", "endpoints",
             "router", "routers", "views", "migrations", "middleware"}
ENTRY_FILES = re.compile(r"(^|/)(app|server|main|index|application)\.(js|ts|mjs|py)$|Application\.java$", re.I)
STOPWORDS = {"tool", "tools", "service", "services", "feature", "module", "management", "system", "page", "pages",
             "with", "from", "and", "the", "for", "data"}
METHODS = ("get", "post", "put", "patch", "delete")
CHUNK_LINES = 60


def terms_for(name: str | None, *keys: str | None) -> list[str]:
    words = [w for w in re.findall(r"[a-z0-9]+", (name or "").lower()) if len(w) >= 4 and w not in STOPWORDS]
    stems = {w[:-1] if w.endswith("s") and len(w) > 4 else w for w in words}
    out = list(dict.fromkeys([*stems, *(re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-"),),
                              *(k.lower() for k in keys if k)]))
    return [t for t in out if t]


def select_files(files: list[dict], terms: list[str], max_files: int) -> list[dict]:
    """Rank paths: feature words in the path first, then typical API/model folders, then entry files."""
    scored = []
    for f in files:
        p = f["path"]
        low = p.lower()
        if not low.endswith(CODE_EXT) or any(s in low for s in SKIP_DIRS) or f.get("size", 0) > 200_000:
            continue
        parts = set(re.split(r"[/._-]", low))
        score, why = 0, []
        hit = [t for t in terms if t in low]
        if hit:
            score += 4 if any(re.search(r"(?<![a-z])" + re.escape(t), low) for t in hit) else 3      # "event" in events/, not in relevent
            why.append(f"path mentions {hit[0]}")
        if parts & HINT_DIRS:
            score += 1
            why.append("API, model or page folder")
        if ENTRY_FILES.search(p):
            score += 1
            why.append("application entry file (route mounts)")
        if score:
            scored.append({**f, "score": score, "why": ", ".join(why)})
    scored.sort(key=lambda f: (-f["score"], f["path"]))
    return scored[:max_files]


def is_routes_file(path: str) -> bool:
    """Play framework route tables: conf/routes and *.routes."""
    return bool(re.search(r"(^|/)(conf/routes|[\w.-]+\.routes)$", path, re.I))


def normalize_path(p: str) -> str:
    """Comparable form: no host or variables, no query, every parameter written {param}."""
    p = re.sub(r"^\{\{[^}]+\}\}", "", p.strip())
    p = re.sub(r"^[a-z]+://[^/]+", "", p)
    p = p.split("?")[0].split("#")[0]
    p = re.sub(r":(\w+)|\{\{?(\w+)\}?\}|<(?:\w+:)?(\w+)>", "{param}", p)
    p = "/" + p.strip("/")
    return re.sub(r"/+", "/", p)


def display_path(p: str) -> str:
    """OpenAPI style: /api/events/{id}."""
    p = re.sub(r"^\{\{[^}]+\}\}", "", p.strip())
    p = re.sub(r"^[a-z]+://[^/]+", "", p).split("?")[0]
    p = re.sub(r":(\w+)|\{\{(\w+)\}\}|<(?:\w+:)?(\w+)>", lambda m: "{" + (m.group(1) or m.group(2) or m.group(3)) + "}", p)
    p = "/" + p.strip("/")
    return re.sub(r"/+", "/", p)


def _join(prefix: str, path: str) -> str:
    if path in ("", "/"):
        return "/" + prefix.strip("/") if prefix else "/"
    return "/" + "/".join(x.strip("/") for x in (prefix, path) if x.strip("/"))


def _line_of(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def _statuses(lines: list[str], start: int) -> list[str]:
    """HTTP status codes used in the handler that starts at `start` (until the next route or 40 lines)."""
    codes: list[str] = []
    for i, ln in enumerate(lines[start:start + 40]):
        if i and re.search(r"\.(get|post|put|patch|delete)\(\s*['\"`]|@(Get|Post|Put|Patch|Delete)", ln):
            break
        codes += [c for t in re.findall(r"\bstatus\((\d{3})\)|status_code\s*=\s*(\d{3})", ln) for c in t if c]
        if re.search(r"\bres\.json\(|\breturn\s*\{", ln) and "status(" not in ln:
            codes.append("200")
    return list(dict.fromkeys(codes)) or ["200"]


def mounts(path: str, text: str) -> dict[str, str]:
    """Express app.use('/prefix', require('./routes/x')) -> {resolved file path without extension: prefix}."""
    out = {}
    base = posixpath.dirname(path)
    for m in re.finditer(r"\.use\(\s*['\"`]([^'\"`]+)['\"`]\s*,\s*require\(\s*['\"]([^'\"]+)['\"]\s*\)", text):
        target = posixpath.normpath(posixpath.join(base, m.group(2)))
        out[re.sub(r"\.(js|ts|mjs)$", "", target)] = m.group(1)
    return out


def endpoints_in(path: str, text: str, prefix: str = "") -> list[dict]:
    lines = text.splitlines()
    out: list[dict] = []
    low = path.lower()
    if is_routes_file(path):   # Play: GET  /v1/user/:id  controllers.UserController.get(id)
        for n, ln in enumerate(lines, 1):
            m = re.match(r"\s*(GET|POST|PUT|PATCH|DELETE)\s+(/\S*)\s+\S", ln)
            if m:
                p = re.sub(r"\$(\w+)<[^>]*>|\*(\w+)", lambda x: ":" + (x.group(1) or x.group(2)), m.group(2))
                out.append({"method": m.group(1), "path": display_path(p), "line": n, "framework": "play", "statuses": ["200"]})
    elif low.endswith((".js", ".ts", ".mjs", ".jsx", ".tsx")):
        ctrl = re.search(r"@Controller\(\s*['\"`]?([^'\"`)]*)", text)
        if ctrl:  # NestJS
            for m in re.finditer(r"@(Get|Post|Put|Patch|Delete)\(\s*(?:['\"`]([^'\"`]*)['\"`])?\s*\)", text):
                ln = _line_of(text, m.start())
                out.append({"method": m.group(1).upper(), "path": display_path(_join(ctrl.group(1), m.group(2) or "")),
                            "line": ln, "framework": "nestjs", "statuses": _statuses(lines, ln - 1)})
        else:  # Express / Koa / Fastify style
            for m in re.finditer(r"\b(\w+)\.(get|post|put|patch|delete)\(\s*['\"`](/[^'\"`]*)['\"`]", text):
                if m.group(1) in ("axios", "api", "http", "client", "request", "fetch", "$http", "res", "req"):
                    continue
                ln = _line_of(text, m.start())
                out.append({"method": m.group(2).upper(), "path": display_path(_join(prefix, m.group(3))),
                            "line": ln, "framework": "express", "statuses": _statuses(lines, ln - 1)})
    elif low.endswith(".py"):
        pre = re.search(r"APIRouter\([^)]*prefix\s*=\s*['\"]([^'\"]+)", text)
        p0 = pre.group(1) if pre else ""
        for m in re.finditer(r"@(\w+)\.(get|post|put|patch|delete)\(\s*['\"]([^'\"]+)['\"]", text):
            ln = _line_of(text, m.start())
            out.append({"method": m.group(2).upper(), "path": display_path(_join(p0, m.group(3))), "line": ln,
                        "framework": "fastapi", "statuses": _statuses(lines, ln - 1)})
        for m in re.finditer(r"@\w+\.route\(\s*['\"]([^'\"]+)['\"](?:\s*,\s*methods\s*=\s*\[([^\]]+)\])?", text):
            ln = _line_of(text, m.start())
            for meth in re.findall(r"['\"](\w+)['\"]", m.group(2) or "'GET'"):
                out.append({"method": meth.upper(), "path": display_path(m.group(1)), "line": ln, "framework": "flask",
                            "statuses": _statuses(lines, ln - 1)})
    elif low.endswith((".java", ".kt")):
        cls = re.search(r"@RequestMapping\(\s*(?:value\s*=\s*|path\s*=\s*)?['\"]([^'\"]+)['\"]\s*\)\s*(?:@\w+\s*)*\s*public\s+class", text)
        base = cls.group(1) if cls else ""
        for m in re.finditer(r"@(Get|Post|Put|Patch|Delete)Mapping(?:\(\s*(?:value\s*=\s*|path\s*=\s*)?['\"]([^'\"]*)['\"])?", text):
            ln = _line_of(text, m.start())
            out.append({"method": m.group(1).upper(), "path": display_path(_join(base, m.group(2) or "")), "line": ln,
                        "framework": "spring", "statuses": _statuses(lines, ln - 1)})
    for e in out:
        e["handler"] = lines[e["line"] - 1].strip()[:160]
    return out


_CALL = re.compile(r"\b(?:fetch|(?:axios|api|http|httpClient|client)(?:\.(get|post|put|patch|delete))?)\s*(?:<[^()]{0,200}?>)?\(\s*"
                   r"(?:(['\"`])(.*?)\2|([A-Za-z_$][\w$]*(?:\.[\w$]+)*))")
_CONST = re.compile(r"\b([A-Za-z_$][\w$]*)\s*[:=]\s*(?:\([^()]*\)\s*(?::\s*\w+\s*)?=>\s*)?(['\"`])([^'\"`\n]*)\2")


def client_calls_in(path: str, text: str) -> list[dict]:
    """Calls to /api/... or /apis/... Paths kept in constants of the same file are followed, as Angular services do:
    API = { LIST: `${BASE}/events` } and http.get<T>(API.LIST)."""
    const = {m.group(1): m.group(3) for m in _CONST.finditer(text)}
    lines = text.splitlines()
    out = []
    for m in _CALL.finditer(text):
        url = m.group(3) if m.group(2) else const.get(m.group(4).split(".")[-1], "")
        for _ in range(3):   # a constant can be built from other constants
            url = re.sub(r"\$\{([\w$.]+)\}", lambda x: const.get(x.group(1).split(".")[-1], x.group(0)), url)
        hit = re.match(r"(/apis?/[^?$]*)", url)
        if hit:
            n = _line_of(text, m.start())
            out.append({"method": (m.group(1) or "get").upper(), "path": display_path(hit.group(1)), "line": n,
                        "code": lines[n - 1].strip()[:160]})
    return out


def models_in(path: str, text: str) -> list[dict]:
    out = []
    for m in re.finditer(r"mongoose\.model\(\s*['\"](\w+)['\"]", text):
        schema = re.search(r"new\s+(?:mongoose\.)?Schema\(\s*\{(.*?)\n\}\s*\)", text, re.S)
        fields = re.findall(r"^\s{2}(\w+)\s*:", schema.group(1), re.M) if schema else []
        out.append({"name": m.group(1), "store": "MongoDB", "framework": "mongoose", "fields": fields,
                    "line": _line_of(text, m.start())})
    for m in re.finditer(r"@Entity[\s\S]{0,200}?class\s+(\w+)", text):
        out.append({"name": m.group(1), "store": "SQL database", "framework": "jpa",
                    "fields": re.findall(r"private\s+\w+(?:<[^>]+>)?\s+(\w+)\s*;", text), "line": _line_of(text, m.start())})
    for m in re.finditer(r"class\s+(\w+)\((?:Base|db\.Model|models\.Model|DeclarativeBase)\)\s*:", text):
        out.append({"name": m.group(1), "store": "SQL database", "framework": "orm",
                    "fields": re.findall(r"^\s{4}(\w+)\s*(?::\s*Mapped|=\s*(?:Column|models\.|mapped_column))", text, re.M),
                    "line": _line_of(text, m.start())})
    for m in re.finditer(r"class\s+(\w+)\(BaseModel\)\s*:", text):
        out.append({"name": m.group(1), "store": None, "framework": "pydantic",
                    "fields": re.findall(r"^\s{4}(\w+)\s*:", text[m.end():].split("\nclass ")[0], re.M),
                    "line": _line_of(text, m.start())})
    for m in re.finditer(r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?[`\"]?(\w+)", text, re.I):
        out.append({"name": m.group(1), "store": "SQL database", "framework": "sql", "fields": [],
                    "line": _line_of(text, m.start())})
    return out


def chunk_sections(repo: str, path: str, text: str) -> list[dict]:
    lines = text.splitlines()
    secs = []
    for i in range(0, max(len(lines), 1), CHUNK_LINES):
        part = lines[i:i + CHUNK_LINES]
        if not "".join(part).strip():
            continue
        secs.append({"heading": f"{repo} {path} lines {i + 1}-{i + len(part)}", "text": "\n".join(part),
                     "page": None, "line_start": i + 1, "line_end": i + len(part)})
    return secs


def analyze_repo_files(repo: str, kind: str, files: list[dict], terms: list[str], whole: bool = False) -> dict:
    """CPU part of step 11 for one repository. files: [{path, text, why}]. Runs in the process pool.
    `whole`: describe the repository, not one feature, so every file counts (see app/domain/system.py)."""
    tech = []
    if whole:
        from app.domain import system
        tech = system.technologies(files)
        files = [f for f in files if not system.MANIFEST.search(f["path"])]   # may hold passwords: never evidence
    mount = {}
    for f in files:
        mount.update(mounts(f["path"], f["text"]))
    kept, endpoints, models, calls = [], [], [], []
    for f in files:
        stem = re.sub(r"\.(js|ts|mjs)$", "", f["path"])
        eps = endpoints_in(f["path"], f["text"], mount.get(stem, ""))
        mods = models_in(f["path"], f["text"])
        cls = client_calls_in(f["path"], f["text"])
        low = f["text"].lower()
        mentions = [t for t in terms if t in low or t in f["path"].lower()]
        relevant = bool(mentions) or any(any(t in e["path"].lower() for t in terms) for e in eps) or \
            any(any(t in c["path"].lower() for t in terms) for c in cls) or \
            any(any(t in m["name"].lower() for t in terms) for m in mods)
        if not relevant and not whole:
            continue  # mounts above still use every scanned file; only feature-related files become evidence
        why = f["why"] + (f"; mentions {mentions[0]}" if mentions else "")
        kept.append({"path": f["path"], "why": why, "sections": chunk_sections(repo, f["path"], f["text"]),
                     "text_chars": len(f["text"])})
        for e in eps:
            endpoints.append({**e, "repo": repo, "file": f["path"]})
        for m in mods:
            models.append({**m, "repo": repo, "file": f["path"]})
        for c in cls:
            calls.append({**c, "repo": repo, "file": f["path"]})
    return {"files": kept, "endpoints": endpoints, "models": models, "calls": calls, "mounts": mount, "kind": kind,
            "tech": tech}
