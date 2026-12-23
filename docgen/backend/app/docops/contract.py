"""API contract monitoring: the specification a deployed API serves compared with the approved one.

The approved specification is the OpenAPI that step 11 built for each feature and Gate C approved, together with any Swagger
file uploaded to the run. The deployed one is given as a file, a link, or the name of a Delivery Intelligence environment whose
address serves it. Operations, parameters, required request fields and response codes are compared; each difference names the
features whose code has the operation and proposes their API documentation and LLD. Rule-based: no model is asked.
"""
from __future__ import annotations

import asyncio

from sqlalchemy import func, select

from app.docops.core import Facts, FeatureFacts
from app.docops.rules import api_key, counted, documents_for, finding, findings_table, report, result, status_of
from app.domain import swagger

KIND = "contract"
TITLE = "API contract"
TRIGGER = "api_contract"
CODES = ("D", "G")


# ------------------------------------------------------------------ specifications as comparable operations (pure)

def operations(spec: dict) -> dict[str, dict]:
    """{GET /api/events/{param}: {method, path, params: {"query:dept": required}, body: [required fields] | None,
    statuses: [codes], deprecated}}. Path parameters are left out: their names may differ between files."""
    out: dict[str, dict] = {}
    if not swagger.is_spec(spec):
        return out
    deprecated = deprecated_keys(spec)
    for r in swagger.requests_of(spec):
        k = api_key(r["method"], r["url"])
        sp = r.get("spec") or {}
        params = {f"{p['in']}:{p['name']}": bool(p.get("required")) for p in sp.get("parameters", []) if p.get("in") != "path"}
        body = None
        if sp.get("body"):
            schema = next(iter(sp["body"].values())).get("schema") or {}
            body = sorted(schema.get("required") or [])
        out.setdefault(k, {"method": r["method"], "path": r["url"], "params": params, "body": body,
                           "statuses": sorted(s for s in sp.get("responses", {}) if s != "default"), "deprecated": k in deprecated})
    return out


def deprecated_keys(spec: dict) -> set[str]:
    """Operations the file marks deprecated (OpenAPI `deprecated: true`)."""
    out = set()
    base = swagger._base(spec).rstrip("/")
    for path, item in (spec.get("paths") or {}).items():
        item = swagger._ref(spec, item)
        for m in swagger.METHODS:
            if isinstance(item.get(m), dict) and item[m].get("deprecated") is True:
                out.add(api_key(m, f"{base}{path}"))
    return out


def merge(specs: list[tuple[dict, list[str]]]) -> dict[str, dict]:
    """Several specifications as one: the first description of an operation wins; the features of all are kept."""
    out: dict[str, dict] = {}
    for spec, feature_ids in specs:
        for k, op in operations(spec).items():
            cur = out.setdefault(k, {**op, "features": []})
            cur["features"] = list(dict.fromkeys([*cur["features"], *feature_ids]))
    return out


# ------------------------------------------------------------------ comparison (pure)

def differences(approved: dict[str, dict], deployed: dict[str, dict]) -> list[dict]:
    """Every difference: {kind, severity, key, what, approved, deployed}."""
    out = []
    for k in sorted(set(approved) - set(deployed)):
        out.append(_d("not_deployed", "high", k, "documented but not deployed", approved[k], None))
    for k in sorted(set(deployed) - set(approved)):
        out.append(_d("undocumented", "medium", k, "deployed but not documented", None, deployed[k]))
    for k in sorted(set(approved) & set(deployed)):
        a, d = approved[k], deployed[k]
        for p in sorted(set(d["params"]) - set(a["params"])):
            req = d["params"][p]
            out.append(_d("added_parameter", "high" if req else "low", k,
                          f"new {'required' if req else 'optional'} parameter {_param(p)}", a, d, p))
        for p in sorted(set(a["params"]) - set(d["params"])):
            out.append(_d("removed_parameter", "medium", k, f"parameter {_param(p)} removed", a, d, p))
        for p in sorted(set(a["params"]) & set(d["params"])):
            if d["params"][p] and not a["params"][p]:
                out.append(_d("parameter_now_required", "high", k, f"parameter {_param(p)} is now required", a, d, p))
        out += _body_differences(k, a, d)
        if a["statuses"] and d["statuses"] and set(a["statuses"]) != set(d["statuses"]):
            gone, new = sorted(set(a["statuses"]) - set(d["statuses"])), sorted(set(d["statuses"]) - set(a["statuses"]))
            what = "; ".join(x for x in (f"no longer answers {', '.join(gone)}" if gone else "",
                                         f"now answers {', '.join(new)}" if new else "") if x)
            out.append(_d("changed_responses", "medium", k, f"response codes changed: {what}", a, d))
    return out


def _body_differences(k: str, a: dict, d: dict) -> list[dict]:
    if a["body"] is None and d["body"] is None:
        return []
    if a["body"] is None:
        return [_d("changed_body", "medium", k, "now takes a request body", a, d)]
    if d["body"] is None:
        return [_d("changed_body", "medium", k, "no longer takes a request body", a, d)]
    out = []
    for f in sorted(set(d["body"]) - set(a["body"])):
        out.append(_d("changed_body", "high", k, f"request field {f} is now required", a, d, f))
    for f in sorted(set(a["body"]) - set(d["body"])):
        out.append(_d("changed_body", "medium", k, f"request field {f} is no longer required", a, d, f))
    return out


def _d(kind: str, severity: str, key: str, what: str, a: dict | None, d: dict | None, part: str = "") -> dict:
    return {"kind": kind, "severity": severity, "key": key, "what": what, "part": part, "approved": a, "deployed": d}


def _param(p: str) -> str:
    where, _, name = p.partition(":")
    return f"{name} ({where})"


def features_of(facts: Facts, key: str, fallback: list[str] = ()) -> list[FeatureFacts]:
    """Features whose analysed code has the operation; else the given ones; else those whose APIs share its path prefix."""
    hit = [ff for ff in facts.features if ff.analysis and key in {api_key(e["method"], e["path"]) for e in ff.analysis.endpoints}]
    if not hit:
        hit = [ff for ff in facts.features if ff.id in fallback]
    if not hit:
        pre = "/".join(key.split(" ", 1)[-1].split("/")[:3])
        hit = [ff for ff in facts.features if ff.analysis and pre in
               {"/".join(api_key(e["method"], e["path"]).split(" ", 1)[-1].split("/")[:3]) for e in ff.analysis.endpoints}]
    return hit


def contract_findings(facts: Facts, approved: dict[str, dict], deployed: dict[str, dict]) -> list[dict]:
    out = []
    for x in differences(approved, deployed):
        op = x["approved"] or x["deployed"]
        shown = f"{op['method'].upper()} {op['path']}"
        feats = features_of(facts, x["key"], (x["approved"] or {}).get("features", []))
        detail = f"{shown}: {x['what']}."
        if x["kind"] == "changed_responses":
            detail = f"{shown} answers {', '.join(x['approved']['statuses'])} in the approved specification and " \
                     f"{', '.join(x['deployed']['statuses'])} when deployed."
        out.append(finding(
            f"contract:{x['kind'].replace('_', '-')}:{shown}" + (f":{x['part']}" if x["part"] else ""), x["kind"], x["severity"],
            f"{shown} {x['what']}", detail, feats,
            {"api": shown, "approved": _brief(x["approved"]), "deployed": _brief(x["deployed"])},
            documents_for(feats, CODES, f"the deployed API differs: {shown} {x['what']}", {f"API:{shown}"})))
    return out


def _brief(op: dict | None) -> dict | None:
    return None if op is None else {k: op[k] for k in ("params", "body", "statuses", "deprecated") if k in op}


# ------------------------------------------------------------------ reading the specifications

def approved_spec(db, facts: Facts) -> tuple[dict[str, dict], list[str]]:
    """The operations of the approved specification and where they come from."""
    from app.models import PostmanCollection
    specs, names = [], []
    for ff in facts.features:
        if ff.analysis and swagger.is_spec(ff.analysis.openapi or {}) and ff.analysis.openapi.get("paths"):
            specs.append((ff.analysis.openapi, [ff.id]))
            names.append(f"OpenAPI of {ff.label}")
    ids = {ff.id for ff in facts.features}
    for p in db.scalars(select(PostmanCollection).where(PostmanCollection.run_id == facts.run.id,
                                                        PostmanCollection.included.is_(True))):
        if swagger.is_spec(p.content or {}):
            specs.append((p.content, [p.feature_id] if p.feature_id in ids else []))
            names.append(f"uploaded {p.name}")
    return merge(specs), names


async def deployed_spec(container, db, facts: Facts, params: dict) -> tuple[dict | None, str, str]:
    """(specification, target, error)."""
    hosts = getattr(container.settings, "swagger_private_hosts", "")
    if params.get("spec"):
        try:
            spec = await asyncio.to_thread(swagger.parse, params["spec"])
        except ValueError as e:
            return None, "uploaded specification", str(e)
        return spec, "uploaded specification", ""
    url, target = params.get("url"), params.get("url") or ""
    if not url and params.get("environment"):
        target = params["environment"]
        env = _environment(db, facts.run.workspace_id, params["environment"])
        if env is None:
            return None, target, f"There is no environment called {target} in Delivery Intelligence for this project."
        if not env.url:
            return None, target, f"The environment {env.name} has no address."
        url = env.url
    if not url:
        return None, "nothing given", "Give the deployed API specification: a link, an environment or the file."
    try:
        spec = await swagger.read(url, hosts, transport=params.get("transport"))
    except ValueError as e:
        return None, target, str(e)
    return spec, target, ""


def _environment(db, workspace_id: str, name: str):
    try:
        from app.delivery.models import DiEnvironment
    except ImportError:   # pragma: no cover
        return None
    return db.scalar(select(DiEnvironment).where(DiEnvironment.project_id == workspace_id,
                                                 func.lower(DiEnvironment.name) == name.strip().lower()))


async def check(container, db, facts: Facts, **params) -> dict:
    """Compares the deployed specification (params spec, url or environment) with the approved one."""
    spec, target, error = await deployed_spec(container, db, facts, params)
    if error:
        return result("failed", target, f"The deployed specification could not be read: {error}", [])
    if not swagger.is_spec(spec):
        return result("failed", target, "The deployed specification is not a Swagger or OpenAPI file: it needs 'openapi' or "
                                        "'swagger', and 'paths'.", [])
    approved, sources = approved_spec(db, facts)
    if not approved:
        return result("failed", target, "The approved run has no API specification to compare with.", [])
    try:
        deployed = operations(spec)
    except (AttributeError, TypeError, KeyError, IndexError):
        return result("failed", target, "The deployed specification could not be understood. Check it in the Swagger editor.", [])
    findings = contract_findings(facts, approved, deployed)
    same = len(set(approved) & set(deployed))
    if findings:
        summary = (f"Compared {len(approved)} approved and {len(deployed)} deployed operations ({same} in both): "
                   f"{counted(findings)}.")
    else:
        summary = f"The deployed API matches the approved specification: {len(approved)} operations compared."
    return result(status_of(findings), target, summary, findings, approved_operations=len(approved),
                  deployed_operations=len(deployed), in_both=same) | {"sources": sources}


def markdown(res: dict) -> str:
    groups = [("Operations", ("not_deployed", "undocumented")),
              ("Parameters and request bodies", ("added_parameter", "removed_parameter", "parameter_now_required", "changed_body")),
              ("Responses", ("changed_responses",))]
    body: list[str] = []
    if res.get("sources"):
        body += [f"Approved specification: {', '.join(res['sources'])}.", ""]
    for title, kinds in groups:
        rows = [f for f in res.get("findings", []) if f["kind"] in kinds]
        if rows:
            body += [f"## {title}", "", *findings_table(rows), ""]
    if not res.get("findings") and res.get("status") != "failed":
        body.append("The deployed API matches the approved specification.")
    return report("API contract report", res, body)
