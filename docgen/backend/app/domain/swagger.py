"""Swagger / OpenAPI files as a source: reading one from a link or a file, removing secrets, and its operations.

A link may be the file itself or the Swagger UI page that shows it. The server opens links that people type, so addresses
inside its own network are refused unless SWAGGER_PRIVATE_HOSTS names them.
"""
from __future__ import annotations

import asyncio
import copy
import hashlib
import html
import ipaddress
import json
import re
from urllib.parse import parse_qs, unquote, urljoin, urlsplit, urlunsplit

import httpx
import yaml

from app.domain.postman import SECRET_KEYS
from app.domain.postman import requests_of as postman_requests

METHODS = ("get", "post", "put", "patch", "delete", "head", "options")
MAX_BYTES = 8 * 1024 * 1024
MAX_REQUESTS = 14
USUAL = ("v3/api-docs", "v2/api-docs", "openapi.json", "swagger.json", "swagger/v1/swagger.json", "api-docs", "api-json", "openapi.yaml", "swagger.yaml")
HIDDEN = "[REDACTED]"
_TOKEN = re.compile(r"(?i)\b(?:bearer|basic)\s+[A-Za-z0-9+/_.=-]{8,}|\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]*)?")


class _Loader(yaml.SafeLoader):
    """Plain data only. An anchor can make a small file huge, so anchors are refused; a date stays the text it is."""

    def compose_node(self, parent, index):
        if self.check_event(yaml.events.AliasEvent):
            raise ValueError("The file uses YAML anchors, which are not read. Export it as JSON.")
        return super().compose_node(parent, index)


_Loader.yaml_implicit_resolvers = {k: [(t, r) for t, r in v if t != "tag:yaml.org,2002:timestamp"]
                                   for k, v in yaml.SafeLoader.yaml_implicit_resolvers.items()}


def is_spec(d) -> bool:
    return isinstance(d, dict) and bool(d.get("openapi") or d.get("swagger")) and isinstance(d.get("paths"), dict)


def parse(text: str):
    """JSON or YAML as plain data. ValueError when it is neither."""
    if len(text) > MAX_BYTES:
        raise ValueError(f"The file is larger than {MAX_BYTES // (1024 * 1024)} MB.")
    try:
        return json.loads(text)
    except (ValueError, RecursionError):
        pass
    try:
        return json.loads(json.dumps(yaml.load(text, _Loader)))   # noqa: S506 - _Loader is a SafeLoader
    except (yaml.YAMLError, TypeError, RecursionError) as e:
        raise ValueError("The file is neither valid JSON nor valid YAML.") from e


# ------------------------------------------------------------------ secrets

def redact(spec: dict) -> tuple[dict, int]:
    """Takes credentials out of examples and defaults, and tokens out of any text. Names of fields stay."""
    n = 0

    def hide(v):
        nonlocal n
        if v in (None, "", HIDDEN) or isinstance(v, bool):
            return v
        n += 1
        return HIDDEN

    def walk(v, example: bool):
        nonlocal n
        if isinstance(v, list):
            return [walk(x, example) for x in v]
        if isinstance(v, str):
            new, k = _TOKEN.subn(HIDDEN, v)
            n += k
            return new
        if not isinstance(v, dict):
            return v
        secret_param = isinstance(v.get("name"), str) and "in" in v and SECRET_KEYS.search(v["name"])
        out = {}
        for k, x in v.items():
            inside = example or k in ("example", "examples", "default", "x-example")
            if isinstance(x, (str, int, float)) and ((example and SECRET_KEYS.search(str(k))) or (secret_param and k in ("example", "default", "x-example"))):
                out[k] = hide(x)
            elif k == "properties" and isinstance(x, dict) and not example:
                out[k] = {p: ({**walk(s, False), **{e: hide(s[e]) for e in ("example", "default") if e in s and not isinstance(s[e], (dict, list))}}
                              if isinstance(s, dict) and SECRET_KEYS.search(p) else walk(s, False)) for p, s in x.items()}
            else:
                out[k] = walk(x, inside)
        return out

    return walk(copy.deepcopy(spec), False), n


# ------------------------------------------------------------------ operations

def _ref(spec: dict, v, depth: int = 0):
    """What a reference inside the file points to. References to other files are not followed."""
    while isinstance(v, dict) and isinstance(v.get("$ref"), str) and depth < 10:
        depth += 1
        node = spec
        if not v["$ref"].startswith("#/"):
            return {}
        for part in v["$ref"][2:].split("/"):
            part = unquote(part).replace("~1", "/").replace("~0", "~")
            node = node.get(part) if isinstance(node, dict) else None
        v = node
    return v if isinstance(v, dict) else {}


_PLAIN = ("format", "description", "pattern", "example", "title")


def _schema(spec: dict, v, depth: int = 4) -> dict:
    """A schema without references, in the OpenAPI 3.0 form. Levels below `depth` are left open."""
    v = _ref(spec, v)
    typ = v.get("type")
    out: dict = {}
    if isinstance(typ, list):      # 3.1: ["string", "null"]
        if "null" in typ:
            out["nullable"] = True
        typ = next((t for t in typ if t != "null"), None)
    if typ == "file":
        return {"type": "string", "format": "binary"}
    if typ in ("string", "number", "integer", "boolean", "object", "array"):
        out["type"] = typ
    else:
        out.pop("nullable", None)
    out |= {k: v[k] for k in _PLAIN if isinstance(v.get(k), str) or (k == "example" and k in v)}
    if isinstance(v.get("enum"), list) and v["enum"]:
        out["enum"] = v["enum"]
    if depth > 0:
        props = v.get("properties")
        if isinstance(props, dict) and props:
            out["properties"] = {str(k): _schema(spec, p, depth - 1) for k, p in props.items()}
            need = [r for r in v.get("required") or [] if r in props] if isinstance(v.get("required"), list) else []
            if need:
                out["required"] = list(dict.fromkeys(need))
        for k in ("allOf", "oneOf", "anyOf"):
            if isinstance(v.get(k), list) and v[k]:
                out[k] = [_schema(spec, x, depth - 1) for x in v[k]]
        if isinstance(v.get("additionalProperties"), dict):
            out["additionalProperties"] = _schema(spec, v["additionalProperties"], depth - 1)
    if out.get("type") == "array":
        out["items"] = _schema(spec, v.get("items"), depth - 1) if depth > 0 else {}
    return out


def _content(spec: dict, content) -> dict:
    out = {}
    for mime, m in (content if isinstance(content, dict) else {}).items():
        if isinstance(m, dict):
            ex = m.get("example")
            if ex is None and isinstance(m.get("examples"), dict):
                ex = next((e["value"] for e in (_ref(spec, x) for x in m["examples"].values()) if "value" in e), None)
            out[mime] = {"schema": _schema(spec, m.get("schema")), **({"example": ex} if ex is not None else {})}
    return out


def _base(spec: dict) -> str:
    if spec.get("swagger"):
        return str(spec.get("basePath") or "")
    first = next((s for s in spec.get("servers") or [] if isinstance(s, dict)), {}) if isinstance(spec.get("servers"), list) else {}
    url = str(first.get("url") or "")
    for k, v in (first.get("variables") or {}).items() if isinstance(first.get("variables"), dict) else ():
        url = url.replace("{" + k + "}", str((v or {}).get("default", "")) if isinstance(v, dict) else "")
    return urlsplit(url).path


def requests_of(spec: dict) -> list[dict]:
    """The operations in the form of Postman requests, with what only a specification knows under "spec"."""
    out = []
    base = _base(spec).rstrip("/")
    old = bool(spec.get("swagger"))
    for path, item in spec["paths"].items():
        item = _ref(spec, item)
        for method in METHODS:
            op = item.get(method)
            if not isinstance(op, dict):
                continue
            params = {}
            for p in [*(item.get("parameters") or []), *(op.get("parameters") or [])]:
                p = _ref(spec, p)
                if p.get("name") and p.get("in"):
                    params[(p["in"], p["name"])] = p
            listed = []
            for (where, name), p in params.items():
                if where in ("query", "header", "path", "cookie") and not (where == "header" and name.lower() in ("accept", "content-type", "authorization")):
                    listed.append({"name": name, "in": where, "required": where == "path" or bool(p.get("required")),
                                   **({"description": p["description"]} if isinstance(p.get("description"), str) else {}),
                                   "schema": _schema(spec, p.get("schema") or ({k: v for k, v in p.items() if k != "description"} if old else {}))})
            body: dict = {}
            if old:
                mimes = op.get("consumes") or spec.get("consumes") or ["application/json"]
                whole = next((p for (w, _), p in params.items() if w == "body"), None)
                form = {n: p for (w, n), p in params.items() if w == "formData"}
                if whole:
                    body = {mimes[0]: {"schema": _schema(spec, whole.get("schema"))}}
                elif form:
                    mime = "multipart/form-data" if any(p.get("type") == "file" for p in form.values()) else "application/x-www-form-urlencoded"
                    body = {mime: {"schema": {"type": "object", "properties": {n: _schema(spec, {k: v for k, v in p.items() if k != "required"}) for n, p in form.items()}}}}
            else:
                body = _content(spec, _ref(spec, op.get("requestBody")).get("content"))
            answers = {}
            for code, r in (op.get("responses") or {}).items() if isinstance(op.get("responses"), dict) else ():
                r = _ref(spec, r)
                content = ({"application/json": {"schema": _schema(spec, r["schema"])}} if r.get("schema") else {}) if old else _content(spec, r.get("content"))
                if re.fullmatch(r"[1-5](\d\d|XX)|default", str(code)):
                    answers[str(code)] = {"description": str(r.get("description") or f"HTTP {code}"), **({"content": content} if content else {})}
            tags = [str(t) for t in op.get("tags") or []] if isinstance(op.get("tags"), list) else []
            example = next((m["example"] for m in body.values() if "example" in m), None)
            out.append({"name": str(op.get("summary") or op.get("operationId") or f"{method.upper()} {path}"), "folder": " / ".join(tags[:1]),
                        "method": method.upper(), "url": f"{base}{path}", "alt": str(path), "description": str(op.get("description") or ""),
                        "body": json.dumps(example, ensure_ascii=False)[:2000] if example is not None else "", "responses": list(answers),
                        "source": "Swagger", "id": str(op.get("operationId") or ""),
                        "spec": {"parameters": listed, "body": body, "responses": answers}})
    return out


def operations_of(content: dict) -> list[dict]:
    """The requests of a stored collection or the operations of a stored Swagger file."""
    return requests_of(content) if is_spec(content) else postman_requests(content)


def about(ops: list[dict], terms: list[str]) -> list[dict]:
    """The operations that mention one of the feature's words. A platform's Swagger file describes far more than one feature."""
    return [o for o in ops if any(t in f"{o['url']} {o['name']} {o['folder']} {o.get('id', '')} {o['description']}".lower() for t in terms)]


def summarize(spec: dict) -> dict:
    if not is_spec(spec):
        raise ValueError("This is not a Swagger or OpenAPI file: it needs 'openapi' or 'swagger', and 'paths'.")
    try:
        ops = requests_of(spec)
    except (AttributeError, TypeError, KeyError, IndexError) as e:
        raise ValueError("The Swagger file could not be understood. Check it in the Swagger editor.") from e
    if not ops:
        raise ValueError("This Swagger file describes no operations.")
    info = spec["info"] if isinstance(spec.get("info"), dict) else {}
    return {"name": (f"{info.get('title') or 'API'}" + (f" {info['version']}" if info.get("version") else ""))[:300], "request_count": len(ops),
            "folders": sorted({o["folder"] for o in ops if o["folder"]}), "sha256": hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()}


def outline(spec: dict, ops: list[dict], listed: list[dict]) -> dict:
    """The section that introduces the file among the sources."""
    info = spec["info"] if isinstance(spec.get("info"), dict) else {}
    lines = [f"{info.get('title') or 'API'}, version {info.get('version') or 'not given'}. {len(ops)} operations, {len(listed)} of them about this feature.",
             str(info.get("description") or "")]
    return {"name": "About this API", "folder": "", "text": "\n".join(x for x in lines if x)}


# ------------------------------------------------------------------ reading from a link

async def check_address(url: str, private: set[str] = frozenset(), setting: str | None = "SWAGGER_PRIVATE_HOSTS", instead: str = " Download the Swagger file and upload it here instead.") -> None:
    u = urlsplit(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ValueError("The link must start with http:// or https://.")
    if u.username or u.password:
        raise ValueError("Remove the user name and password from the link. For an API that needs a sign-in, download the file and upload it here.")
    if u.hostname.lower() in private:
        return
    try:
        found = await asyncio.get_running_loop().getaddrinfo(u.hostname, u.port or (443 if u.scheme == "https" else 80))
    except (OSError, UnicodeError) as e:
        raise ValueError(f"The address {u.hostname} was not found.") from e
    for f in found:
        ip = ipaddress.ip_address(f[4][0].split("%")[0])
        if not (getattr(ip, "ipv4_mapped", None) or ip).is_global:
            only = f", and the app opens such addresses only when {setting} in backend/.env names them." if setting else "."
            raise ValueError(f"{u.hostname} is inside a private network{only}{instead}")


class _Reader:
    def __init__(self, client: httpx.AsyncClient, private: set[str]):
        self.client, self.private, self.left = client, private, MAX_REQUESTS

    async def get(self, url: str) -> tuple[int, str, str]:
        """Status, address after redirects, text. Every address is checked, also the ones it is sent to."""
        for _ in range(5):
            if self.left <= 0:
                raise ValueError("No Swagger file was found at this link.")
            self.left -= 1
            await check_address(url, self.private)
            async with self.client.stream("GET", url) as r:
                if r.is_redirect and r.headers.get("location"):
                    url = urljoin(url, r.headers["location"])
                    continue
                buf = bytearray()
                async for chunk in r.aiter_bytes():
                    buf += chunk
                    if len(buf) > MAX_BYTES:
                        raise ValueError(f"The file is larger than {MAX_BYTES // (1024 * 1024)} MB.")
                return r.status_code, url, bytes(buf).decode("utf-8", "replace")
        raise ValueError("The link is redirected too often.")


def _several(found: list[tuple[str, str]]) -> ValueError:
    return ValueError("This page shows several APIs. Add the link of each one you need: " + ", ".join(f"{n} ({u})" for n, u in found[:12]))


def _named(page: str, at: str) -> list[str]:
    """Addresses of specifications that a Swagger UI or Redoc page, its script or its configuration names."""
    page = html.unescape(page)
    if block := re.search(r"[\"']?\burls[\"']?\s*:\s*\[(.*?)\]", page, re.S):
        found = []
        for o in re.findall(r"\{[^{}]*\}", block[1]):
            u, n = (re.search(rf"[\"']?\b{k}[\"']?\s*:\s*[\"']([^\"']+)", o) for k in ("url", "name"))
            if u:
                found.append((n[1] if n else u[1], urljoin(at, u[1])))
        if len(found) > 1:
            raise _several(found)
        if found:
            return [found[0][1]]
    names = re.findall(r"[\"']?\b(?:configUrl|url)[\"']?\s*[:=]\s*[\"']([^\"']+)[\"']", page) + re.findall(r"spec-url\s*=\s*[\"']([^\"']+)", page)
    names += re.findall(r"[\"']([^\"'\s<>]*(?:swagger|openapi|api-docs|spec)[^\"'\s<>]*\.(?:json|ya?ml))[\"']", page)
    own = urlsplit(at).hostname
    return [u for u in dict.fromkeys(urljoin(at, n) for n in names) if own == "petstore.swagger.io" or urlsplit(u).hostname != "petstore.swagger.io"]


def _embedded(page: str):
    """The specification that some servers write into the page's script."""
    if m := re.search(r"[\"']?(?:swaggerDoc|spec)[\"']?\s*:\s*(?=\{)", page):
        try:
            return json.JSONDecoder().raw_decode(page, m.end())[0]
        except (ValueError, RecursionError):
            return None
    return None


async def read(url: str, private_hosts: str | None = None, transport: httpx.AsyncBaseTransport | None = None) -> dict:
    """The specification at a link. ValueError with what to do when there is none."""
    private = {h.strip().lower() for h in (private_hosts or "").split(",") if h.strip()}
    try:
        async with httpx.AsyncClient(timeout=15, transport=transport, headers={"Accept": "application/json, application/yaml, text/html;q=0.8, */*;q=0.5"}) as c:
            return await asyncio.wait_for(_find(_Reader(c, private), url.strip()), 60)
    except (httpx.HTTPError, httpx.InvalidURL) as e:
        raise ValueError(f"The link could not be opened ({type(e).__name__}). Check the address, or upload the Swagger file.") from e
    except asyncio.TimeoutError as e:      # not the built-in one before Python 3.11
        raise ValueError("The server took too long to answer. Upload the Swagger file instead.") from e


async def _find(r: _Reader, url: str) -> dict:
    u = urlsplit(url)
    q = parse_qs(u.query)
    tried: set[str] = set()
    closed = False

    async def look(address: str, deep: int) -> dict | None:
        nonlocal closed
        address = address.split("#")[0]
        if address in tried:
            return None
        tried.add(address)
        status, at, text = await r.get(address)
        if status in (401, 403):
            closed = True
        if status >= 400:
            return None
        if not text.lstrip().startswith("<"):
            try:
                d = await asyncio.to_thread(parse, text)
            except ValueError:
                d = None
            if is_spec(d):
                return d
            if isinstance(d, dict) and not (d.get("url") or d.get("urls") or d.get("configUrl")):
                return None
        d = _embedded(text)
        if is_spec(d):
            return d
        if deep > 0:
            scripts = [urljoin(at, s) for s in re.findall(r"<script[^>]+src\s*=\s*[\"']([^\"']+)", text) if re.search(r"init", s, re.I)]
            for nxt in [*_named(text, at), *scripts]:
                if found := await look(nxt, deep - 1):
                    return found
        return None

    for k in ("url", "configUrl"):
        if q.get(k) and (found := await look(urljoin(url, q[k][0]), 2)):
            return found
    if found := await look(url, 3):
        return found
    # the page did not say where its file is: the usual places, under the same path first
    path = re.split(r"/(?:swagger|docs|redoc|api-docs|index\.html)", u.path, maxsplit=1)[0].rstrip("/")
    root = lambda p: urlunsplit((u.scheme, u.netloc, p, "", ""))  # noqa: E731
    places = [f"{u.path.rstrip('/')}-json", *(f"{p}/{x}" for p in dict.fromkeys((path, "")) for x in USUAL)]
    for p in places:
        if r.left <= 0:
            break
        if found := await look(root(p), 1):
            return found
    if closed:
        raise ValueError("The server asks for a sign-in before it shows this API. Download the Swagger file and upload it here.")
    raise ValueError("No Swagger or OpenAPI file was found at this link. Open the Swagger page, copy the link of the JSON or YAML file "
                     "shown under its title, or upload that file.")
