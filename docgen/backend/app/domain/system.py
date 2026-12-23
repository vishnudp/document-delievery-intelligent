"""The whole system across several repositories, for platform topics such as System Diagram (step 11).

A product feature reads the files that mention it. A topic has no such words, so it reads a spread of every
repository: build and deployment files, routes, data models, and the code that calls other services.

* Technologies (databases, queues, sign-in ...) come from build and configuration files. Only the name of the
  technology with its file and line is kept: these files can hold passwords, so their text is never stored or
  sent to a model.
* Every line in the diagram has a reason in `basis`. Solid lines were seen in code; dotted lines are described in
  the notes or documents the user gave, or are calls whose target is not in the chosen repositories.
"""
from __future__ import annotations

import re

from app.domain.code import CODE_EXT, SKIP_DIRS, is_routes_file, normalize_path
from app.domain.diagrams import _id, _label

MANIFEST = re.compile(
    r"(^|/)(package\.json|pom\.xml|build\.gradle(\.kts)?|build\.sbt|requirements[\w.-]*\.txt|pyproject\.toml|pipfile|go\.mod|"
    r"(docker-)?compose[\w.-]*\.ya?ml|application[\w.-]*\.(ya?ml|properties|conf)|[\w.-]*resource\.properties|"
    r"values[\w.-]*\.ya?ml|nginx[\w.-]*\.conf)$", re.I)
TESTS = re.compile(r"(^|/)(tests?|__tests__|e2e|mocks?|fixtures)/|\.(spec|test)\.\w+$|(^|/)test_\w+\.py$|Tests?\.java$", re.I)
GROUPS = [   # one file of each in turn, so that no part of a large repository crowds out the others
    ("build or configuration file", lambda p, parts: bool(MANIFEST.search(p))),
    ("routes", lambda p, parts: is_routes_file(p) or bool(parts & {"route", "routes", "router", "routers", "controller", "controllers",
                                                                   "endpoints", "handlers", "api", "apis", "resources"})),
    ("data model", lambda p, parts: p.lower().endswith(".sql") or bool(parts & {"model", "models", "entity", "entities", "schema",
                                                                               "schemas", "migrations", "repository", "dao"})),
    ("service", lambda p, parts: bool(parts & {"service", "services", "client", "clients", "pages", "views", "components"})),
    ("other code", lambda p, parts: True),
]
MAX_MANIFESTS = 20

_w = lambda *names: r"(?<![a-z0-9])(?:" + "|".join(names) + r")(?![a-z0-9])"  # noqa: E731
TECH: list[tuple[str, str, str]] = [   # name, layer, pattern
    ("PostgreSQL", "store", _w("postgres", "postgresql", r"psycopg2?") + r'|"pg"\s*:'),
    ("MySQL", "store", _w("mysql2?", "mariadb", "pymysql")),
    ("Oracle Database", "store", _w(r"ojdbc\d*", "cx_oracle", "oracledb")),
    ("MongoDB", "store", _w("mongodb", "mongoose", "pymongo", "mongo")),
    ("Cassandra", "store", _w("cassandra")),
    ("YugabyteDB", "store", _w("yugabyte", "yugabytedb")),
    ("Neo4j", "store", _w("neo4j")),
    ("Elasticsearch", "store", _w("elasticsearch", "elastic")),
    ("OpenSearch", "store", _w("opensearch")),
    ("Redis", "store", _w("redis", "ioredis", "jedis", "lettuce")),
    ("ClickHouse", "store", _w("clickhouse")),
    ("Apache Druid", "store", _w("druid")),
    ("Amazon S3", "store", _w(r"aws-java-sdk-s3", r"client-s3", "boto3", "minio")),
    ("Azure Blob Storage", "store", _w(r"azure-storage(?:-blob)?", r"storage-blob")),
    ("Google Cloud Storage", "store", _w(r"google-cloud-storage", r"cloud/storage")),
    ("Apache Kafka", "queue", _w("kafka", "kafkajs")),
    ("RabbitMQ", "queue", _w("rabbitmq", "amqplib", "amqp")),
    ("Keycloak", "access", _w("keycloak")),
    ("Kong", "gateway", _w("kong")),
    ("NGINX", "gateway", _w("nginx")),
    ("Firebase", "external", _w("firebase", "fcm")),
]
TECH_RE = [(name, layer, re.compile(pat, re.I)) for name, layer, pat in TECH]
TECH_LAYER = {name: layer for name, layer, _ in TECH}

LAYERS = [("frontend", "Frontend"), ("mobile", "Mobile app"), ("gateway", "API gateway"), ("access", "Sign-in"),
          ("backend", "Backend"), ("shared", "Shared libraries"), ("data", "Data"), ("queue", "Messaging"), ("store", "Databases and storage"),
          ("external", "External services"), ("infra", "Infrastructure"), ("other", "Other")]
LAYER_TITLE = dict(LAYERS)
KINDS = ["user", *LAYER_TITLE]


def select_files(files: list[dict], terms: list[str], max_files: int) -> list[dict]:
    groups: list[list[dict]] = [[] for _ in GROUPS]
    for f in files:
        p = f["path"]
        low = p.lower()
        if any(s in low or low.startswith(s) for s in SKIP_DIRS) or TESTS.search(p) or f.get("size", 0) > 200_000:
            continue
        if not (low.endswith(CODE_EXT) or MANIFEST.search(p) or is_routes_file(p)):
            continue
        parts = set(re.split(r"[/._-]", low))
        i = next(n for n, (_, test) in enumerate(GROUPS) if test(p, parts))
        groups[i].append({**f, "why": GROUPS[i][0], "rank": (not any(t in low for t in terms), p.count("/"), p)})
    for g in groups:
        g.sort(key=lambda f: f["rank"])
    groups[0] = groups[0][:MAX_MANIFESTS]
    out: list[dict] = []
    while len(out) < max_files and any(groups):
        for g in groups:
            if g and len(out) < max_files:
                out.append(g.pop(0))
    return out


def technologies(files: list[dict]) -> list[dict]:
    """First build or configuration file that names each technology: [{name, layer, file, line}]."""
    found: dict[str, dict] = {}
    for f in files:
        if not MANIFEST.search(f["path"]):
            continue
        for n, line in enumerate(f["text"].splitlines(), 1):
            if line.strip().startswith(("#", "//", "<!--", "*", "description", '"description"')):
                continue
            for name, layer, rx in TECH_RE:
                if name not in found and rx.search(line):
                    found[name] = {"name": name, "layer": layer, "file": f["path"], "line": n}
    return list(found.values())


def _norm(t: str) -> str:
    return re.sub(r"[^a-z0-9]", "", t.lower())


def clean_label(t: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[<>`\"|\[\]{}]", " ", t)).strip()[:60]


def grounded(items: list[dict], texts: dict[str, str]) -> list[dict]:
    """Connections whose two ends are both named in the section that describes them."""
    out = []
    for it in items:
        text = _norm(" ".join(texts.get(c, "") for c in it["citations"]))
        a, b = clean_label(it["from"]), clean_label(it["to"])
        if _norm(a) and _norm(b) and _norm(a) != _norm(b) and _norm(a) in text and _norm(b) in text:
            out.append({**it, "from": a, "to": b})
    return out


def diagram(repos: list[dict], endpoints: list[dict], calls: list[dict], models: list[dict], described: list[dict]) -> dict:
    """repos: [{repo, kind, branch, tech, error?}]; described: [{from, from_kind, to, to_kind, label, source, quote}]."""
    nodes: dict[str, dict] = {}      # id -> {label, layer, shape}
    edges: dict[tuple[str, str, bool], list[str]] = {}   # (a, b, seen in code) -> labels
    basis: list[str] = []
    short = lambda r: r.split("/")[-1]  # noqa: E731

    for r in repos:
        lines = [short(r["repo"])] + ([f"branch {r['branch']}"] if r.get("branch") else []) + (["not readable"] if r.get("error") else [])
        nodes[f"r_{_id(r['repo'])}"] = {"label": "<br/>".join(clean_label(x) for x in lines), "shape": "box",
                                        "layer": r["kind"] if r["kind"] in LAYER_TITLE else "other"}
    rid = {r["repo"]: f"r_{_id(r['repo'])}" for r in repos}

    def tech(name: str, layer: str) -> str:
        i = f"t_{_id(name)}"
        nodes.setdefault(i, {"label": name, "layer": layer, "shape": "store" if layer == "store" else "box"})
        return i

    shared: dict[str, set[str]] = {}
    for r in repos:
        for t in r.get("tech") or []:
            edges.setdefault((rid[r["repo"]], tech(t["name"], t["layer"]), True), [])
            shared.setdefault(t["name"], set()).add(r["repo"])
            basis.append(f"{r['repo']} declares {t['name']} in {t['file']}:{t['line']}")
    stores: dict[tuple[str, str], list[str]] = {}
    for m in models:
        if m.get("store"):
            sql = [t["name"] for r in repos if r["repo"] == m["repo"] for t in r.get("tech") or []
                   if t["name"] in ("PostgreSQL", "MySQL", "Oracle Database", "YugabyteDB")]
            store = sql[0] if m["store"] == "SQL database" and len(sql) == 1 else m["store"]
            stores.setdefault((m["repo"], store), []).append(m["name"])
    for (repo, store), names in stores.items():
        edges[(rid[repo], tech(store, "store"), True)] = [f"{len(names)} data model{'s' if len(names) != 1 else ''}"]
        basis.append(f"{repo} defines {len(names)} data model(s) stored in {store}: {', '.join(names[:8])}{' …' if len(names) > 8 else ''}")
    for name, users in shared.items():
        if len(users) > 1:
            basis.append(f"{name} is declared by {len(users)} repositories and drawn once. The code does not show whether they "
                         "use the same installation.")

    ep_index = {(e["method"], normalize_path(e["path"])): e for e in endpoints}
    unmatched: dict[str, list[str]] = {}
    for c in calls:
        target = ep_index.get((c["method"], normalize_path(c["path"])))
        if target is None:
            unmatched.setdefault(c["repo"], []).append(c["path"])
        elif target["repo"] != c["repo"]:
            ops = edges.setdefault((rid[c["repo"]], rid[target["repo"]], True), [])
            op = f"{c['method']} {c['path']}"
            if op not in ops:
                ops.append(op)
                if len(ops) <= 5:
                    basis.append(f"{c['repo']} {c['file']}:{c['line']} calls {op}, implemented in {target['repo']} "
                                 f"{target['file']}:{target['line']}")
    for repo, paths in unmatched.items():
        paths = list(dict.fromkeys(paths))
        nodes.setdefault("x_apis", {"label": "Other APIs<br/>not in the chosen repositories", "layer": None, "shape": "box"})
        edges[(rid[repo], "x_apis", False)] = [f"{len(paths)} API path{'s' if len(paths) != 1 else ''}"]
        basis.append(f"{repo} calls {len(paths)} API path(s) that no chosen repository implements under the same path, for example "
                     f"{', '.join(paths[:3])}. A gateway may rename them, or their repository is not in the list.")

    by_name = {_norm(short(r["repo"])): rid[r["repo"]] for r in repos}

    def node(name: str, kind: str) -> str:
        if _norm(name) in by_name:
            return by_name[_norm(name)]
        hit = next((t for t, _, rx in TECH_RE if rx.search(name)), None) if len(name.split()) <= 2 else None
        if hit:
            return tech(hit, TECH_LAYER[hit])
        i = f"d_{_norm(name)}"
        kind = "store" if kind == "data" else kind if kind in KINDS else "other"
        nodes[i] = {"label": name, "layer": None if kind == "user" else kind,
                    "shape": "user" if kind == "user" else "store" if kind == "store" else "box"}
        by_name[_norm(name)] = i
        return i

    for d in described:
        a, b = node(d["from"], d["from_kind"]), node(d["to"], d["to_kind"])
        if a == b:
            continue
        if (a, b, True) not in edges:
            ls = edges.setdefault((a, b, False), [])
            label = clean_label(d.get("label") or "")
            if label and label not in ls:
                ls.append(label)
        basis.append(f"{d['from']} to {d['to']}: described in {d['source']}: \"{d['quote'][:200]}\"")

    fronts = [rid[r["repo"]] for r in repos if r["kind"] in ("frontend", "mobile")]
    if fronts and not any(n["shape"] == "user" for n in nodes.values()):
        nodes["users"] = {"label": "Users", "layer": None, "shape": "user"}
        for f in fronts:
            edges[("users", f, True)] = []
    connected = {x for a, b, _ in edges for x in (a, b)}
    alone = [r["repo"] for r in repos if rid[r["repo"]] not in connected]
    if alone:
        basis.append(f"No connection to or from {', '.join(alone)} was found, so {'it is' if len(alone) == 1 else 'they are'} shown "
                     "unconnected.")

    shape = {"box": ("[", "]"), "store": ("[(", ")]"), "user": ("([", "])")}
    draw = lambda i: f"{i}{shape[nodes[i]['shape']][0]}{_label(nodes[i]['label'])}{shape[nodes[i]['shape']][1]}"  # noqa: E731
    lines = ["flowchart LR"]
    lines += [f"  {draw(i)}" for i, n in nodes.items() if n["layer"] is None]
    for key, title in LAYERS:
        inside = [i for i, n in nodes.items() if n["layer"] == key]
        if inside:
            lines += [f"  subgraph g_{key}[{_label(title)}]", *(f"    {draw(i)}" for i in inside), "  end"]
    for (a, b, seen), ls in edges.items():
        text = "" if not ls else ls[0] if len(ls) == 1 else (f"{len(ls)} API calls" if seen else ", ".join(ls[:2]))
        arrow = "-->" if seen else "-.->"
        lines.append(f"  {a} {arrow}{f'|{_label(text)}|' if text else ''} {b}")
    return {"key": "components", "title": "System diagram", "mermaid": "\n".join(lines), "basis": basis,
            "dotted": any(not seen for _, _, seen in edges)}
