"""Step 11: OpenAPI from implemented code plus what Swagger and Postman say about it, validated; and the comparison of both.

The code at the pinned commit is the source of truth for which operations exist. Postman adds names, descriptions and
example bodies; a Swagger file also adds parameters, schemas and responses. An operation found only there is NOT added to
the spec: it is reported, because it may have been removed or live in another repository. When no endpoint was found in
code at all, the spec is built from the Swagger file alone and every operation says so.
"""
from __future__ import annotations

import json
import re

from app.domain.code import display_path, normalize_path


def _schema_from_example(v):
    if isinstance(v, bool):
        return {"type": "boolean"}
    if isinstance(v, int):
        return {"type": "integer"}
    if isinstance(v, float):
        return {"type": "number"}
    if isinstance(v, list):
        return {"type": "array", "items": _schema_from_example(v[0]) if v else {}}
    if isinstance(v, dict):
        return {"type": "object", "properties": {k: _schema_from_example(x) for k, x in v.items()}}
    return {"type": "string"}


def _query_params(url: str) -> list[str]:
    q = url.split("?", 1)[1] if "?" in url else ""
    return [p.split("=")[0] for p in q.split("&") if p.split("=")[0]]


def build(feature: str, endpoints: list[dict], postman_requests: list[dict], version: str) -> tuple[dict, dict]:
    """Returns (openapi spec, reconciliation)."""
    pm, first = {}, {}
    for r in sorted(postman_requests, key=lambda r: not r.get("spec")):     # a Swagger file says more than a collection
        k = (r["method"], normalize_path(r["url"]))
        if k not in pm:
            pm[k] = first[k] = r
    for r in postman_requests:      # the code may not name the base path that the Swagger file gives
        if r.get("alt"):
            pm.setdefault((r["method"], normalize_path(r["alt"])), r)
    paths: dict = {}
    matched, only_code = [], []
    seen = set()
    for e in endpoints:
        k = (e["method"], normalize_path(e["path"]))
        if k in seen:
            continue
        seen.add(k)
        req = pm.get(k)
        op: dict = {
            "operationId": re.sub(r"[^A-Za-z0-9]+", "_", f"{e['method'].lower()}_{e['path']}").strip("_"),
            "summary": (req or {}).get("name") or f"{e['method']} {e['path']}",
            "responses": {s: {"description": f"HTTP {s} (seen in the handler)"} for s in e.get("statuses", ["200"])},
            "x-source": f"code and {_source(req).lower()}" if req else "code",
            "x-code-ref": f"{e['repo']}:{e['file']}:{e['line']}",
        }
        if req and req.get("description"):
            op["description"] = req["description"]
        told = (req or {}).get("spec") or {}
        in_path = [p for p in told.get("parameters", []) if p["in"] == "path"]
        params = [{"name": n, "in": "path", "required": True, "schema": {"type": "string"}}
                  for n in re.findall(r"\{(\w+)\}", e["path"])]
        params += [{"name": n, "in": "query", "required": False, "schema": {"type": "string"}}
                   for n in _query_params((req or {}).get("url", "")) if not n.startswith(":")]
        if len(in_path) == sum(p["in"] == "path" for p in params):      # the code's names, with what the file says about each
            params = [{**q, **p, "name": q["name"]} for p, q in zip(in_path, params)] + params[len(in_path):]
        params += [p for p in told.get("parameters", []) if p["in"] != "path"]
        if params:
            op["parameters"] = params
        if told.get("responses"):
            op["responses"] = {**op["responses"], **told["responses"]}
        if told.get("body") and e["method"] in ("POST", "PUT", "PATCH", "DELETE"):
            op["requestBody"] = {"content": told["body"]}
        elif req and req.get("body") and e["method"] in ("POST", "PUT", "PATCH"):
            try:
                ex = json.loads(req["body"])
                op["requestBody"] = {"content": {"application/json": {"schema": _schema_from_example(ex), "example": ex}}}
            except (ValueError, TypeError):
                pass
        paths.setdefault(e["path"], {})[e["method"].lower()] = op
        (matched if req else only_code).append({"method": e["method"], "path": e["path"],
                                                "code_ref": op["x-code-ref"], "code_section": e.get("code_section"),
                                                "postman": (req or {}).get("name"), "source": _source(req) if req else None})
    only_postman = [{"method": r["method"], "path": display_path(r["url"]), "postman": r["name"],
                     "folder": r.get("folder", ""), "source": _source(r), "responses": r.get("responses") or []}
                    for k, r in first.items() if k not in seen and not (r.get("alt") and (r["method"], normalize_path(r["alt"])) in seen)
                    and r.get("listed", True)]
    others = sum(1 for k, r in first.items() if k not in seen and not r.get("listed", True)
                 and (r["method"], normalize_path(r["alt"])) not in seen)
    if not endpoints:
        paths = _described(first.values())
    names = " or ".join(sorted({_source(r) for r in postman_requests}, reverse=True)) or "Postman"
    spec = {"openapi": "3.0.3",
            "info": {"title": f"{feature} API", "version": version,
                     "description": (f"Generated from the pinned code; descriptions and examples from {names}." if endpoints or not paths else
                                     "Taken from the Swagger file. Not checked against code.")},
            "paths": dict(sorted(paths.items()))}
    rec = {"matched": matched, "only_in_code": only_code, "only_in_postman": only_postman, "against": names, "others": others,
           "summary": f"{len(matched)} in both, {len(only_code)} only in code, {len(only_postman)} only in {names}"
                      + (f" ({others} more in the Swagger file, about other features)" if others else "")}
    return spec, rec


def _source(r: dict) -> str:
    return r.get("source", "Postman")


def _described(requests) -> dict:
    """The paths of a spec without code: what the Swagger file says."""
    paths: dict = {}
    for r in requests:
        if not r.get("spec") or not r.get("listed", True):
            continue
        told, path = r["spec"], display_path(r["url"])
        have = {p["name"]: p for p in told["parameters"] if p["in"] == "path"}
        params = [have.get(n) or {"name": n, "in": "path", "required": True, "schema": {"type": "string"}} for n in dict.fromkeys(re.findall(r"\{([^}]+)\}", path))]
        params += [p for p in told["parameters"] if p["in"] != "path"]
        paths.setdefault(path, {})[r["method"].lower()] = {
            "operationId": re.sub(r"[^A-Za-z0-9]+", "_", f"{r['method'].lower()}_{path}").strip("_"), "summary": r["name"],
            **({"description": r["description"]} if r.get("description") else {}),
            **({"parameters": params} if params else {}),
            **({"requestBody": {"content": told["body"]}} if told["body"] and r["method"] not in ("GET", "HEAD") else {}),
            "responses": told["responses"] or {"default": {"description": "Not described"}}, "x-source": "swagger"}
    return paths


def described(a) -> list[dict]:
    """The operations an API document is written from when no endpoint was found in code: those of the Swagger file."""
    if a is None or a.endpoints:
        return []
    return [x for x in (a.reconciliation or {}).get("only_in_postman", []) if x.get("source") == "Swagger"]


def validate(spec: dict) -> list[str]:
    try:
        from openapi_spec_validator import OpenAPIV30SpecValidator
    except ImportError:
        return ["openapi-spec-validator is not installed; the spec was not validated."]
    errs = []
    for e in OpenAPIV30SpecValidator(spec).iter_errors():
        loc = "/".join(str(p) for p in e.absolute_path)
        errs.append(f"{loc or 'spec'}: {e.message}")
    return errs[:50]
