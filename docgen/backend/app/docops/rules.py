"""What the rule-based checks (drift, contract, debt) share: the shape of a finding, the documents it makes out of date,
the dependencies a manifest declares, and Markdown tables for their reports. No model is asked.
"""
from __future__ import annotations

import json
import re

from app.docops.core import FeatureFacts, sections_citing
from app.domain.code import normalize_path

SEVERITIES = ("high", "medium", "low")
MANIFESTS = ("package.json", "requirements.txt", "pyproject.toml", "pom.xml", "build.gradle", "build.gradle.kts", "go.mod",
             "Gemfile", "composer.json")
SKIP_DIRS = ("node_modules/", "vendor/", "dist/", "build/", ".git/", "target/", "__pycache__/")


def api_key(method: str, path: str) -> str:
    """Comparable key of an operation: GET /api/events/{param}."""
    return f"{method.upper()} {normalize_path(path)}"


def finding(fid: str, kind: str, severity: str, title: str, detail: str, features: list[FeatureFacts],
            evidence: dict | None = None, documents: list[dict] | None = None) -> dict:
    """One finding in the form of the check contract. The first feature names it; documents may come from several."""
    first = features[0] if features else None
    return {"id": fid, "kind": kind, "severity": severity, "title": title, "detail": detail,
            "feature_id": first.id if first else None, "feature": first.label if first else None,
            "evidence": evidence or {}, "documents": documents or []}


def documents_for(features: list[FeatureFacts], codes: tuple[str, ...], reason: str, ids: set[str] | None = None,
                  words: tuple[str, ...] = ()) -> list[dict]:
    """The latest documents with these codes of these features. Sections: those citing `ids`, else those whose title has
    one of `words`."""
    out, seen = [], set()
    for ff in features:
        for v in ff.documents:
            if v.code not in codes or (ff.id, v.code) in seen:
                continue
            seen.add((ff.id, v.code))
            secs = sections_citing(v, ids or set())
            if not secs and words:
                secs = [s.get("title") or s.get("key") for s in (v.content or {}).get("sections", [])
                        if any(w in (s.get("title") or "").lower() for w in words)]
            out.append({"feature_id": ff.id, "feature": ff.label, "code": v.code, "title": v.title, "reason": reason,
                        "sections": secs[:8]})
    return out


def result(status: str, target: str, summary: str, findings: list[dict], **stats) -> dict:
    order = {s: i for i, s in enumerate(SEVERITIES)}
    findings = sorted(findings, key=lambda f: (order.get(f["severity"], 9), f["id"]))
    counts = {s: sum(1 for f in findings if f["severity"] == s) for s in SEVERITIES}
    return {"status": status, "target": target, "summary": summary, "stats": {**stats, **counts, "findings": len(findings)},
            "findings": findings}


def status_of(findings: list[dict]) -> str:
    return "findings" if findings else "ok"


def counted(findings: list[dict]) -> str:
    """"2 findings (1 high, 1 medium)"."""
    parts = [f"{n} {s}" for s in SEVERITIES if (n := sum(1 for f in findings if f["severity"] == s))]
    return f"{len(findings)} finding{'s' if len(findings) != 1 else ''}" + (f" ({', '.join(parts)})" if parts else "")


# ------------------------------------------------------------------ manifests

def is_manifest(path: str) -> bool:
    low = path.lower()
    return low.rsplit("/", 1)[-1] in {m.lower() for m in MANIFESTS} and not any(s in low for s in SKIP_DIRS)


def manifest_deps(path: str, text: str) -> dict[str, dict]:
    """Dependencies a manifest declares: {name: {version, line}}. Unknown formats give nothing."""
    name = path.rsplit("/", 1)[-1].lower()
    try:
        if name in ("package.json", "composer.json"):
            return _json_deps(text, ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies")
                              if name == "package.json" else ("require", "require-dev"))
        if name == "requirements.txt":
            return _lines(text, r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)(?:\[[^\]]*\])?\s*([=<>!~][^;#\s]*)?", skip="-#")
        if name == "pyproject.toml":
            out = _lines(text, r"\s*['\"]([A-Za-z0-9][A-Za-z0-9._-]*)(?:\[[^\]]*\])?\s*([=<>!~][^;'\"]*)?['\"]\s*,?\s*$")
            out |= _lines(text, r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*=\s*['\"]([^'\"]*)['\"]\s*$", only_after="dependencies]")
            out.pop("python", None)
            return out
        if name == "pom.xml":
            return _pom(text)
        if name.startswith("build.gradle"):
            return _lines(text, r"\s*\w*(?:[Ii]mplementation|[Aa]pi|[Cc]ompile\w*|[Rr]untimeOnly)\s*\(?\s*['\"]([\w.-]+:[\w.-]+)(?::([^'\"]+))?['\"]")
        if name == "go.mod":
            return _lines(text, r"\s*(?:require\s+)?([a-z0-9.-]+\.[a-z]{2,}/[\w./-]+)\s+(v[\w.+-]+)")
        if name == "gemfile":
            return _lines(text, r"\s*gem\s+['\"]([\w.-]+)['\"](?:\s*,\s*['\"]([^'\"]+)['\"])?")
    except (ValueError, AttributeError, TypeError):
        return {}
    return {}


def _line_of(text: str, needle: str) -> int:
    pos = text.find(needle)
    return text.count("\n", 0, pos) + 1 if pos >= 0 else 1


def _json_deps(text: str, keys: tuple[str, ...]) -> dict[str, dict]:
    data = json.loads(text)
    out = {}
    for k in keys:
        for n, v in (data.get(k) or {}).items() if isinstance(data.get(k), dict) else ():
            out[n] = {"version": str(v), "line": _line_of(text, f'"{n}"')}
    return out


def _lines(text: str, pattern: str, skip: str = "#", only_after: str | None = None) -> dict[str, dict]:
    out, on = {}, only_after is None
    for n, ln in enumerate(text.splitlines(), 1):
        if only_after is not None and ln.strip().startswith("["):
            on = ln.strip().endswith(only_after)
            continue
        if not on or not ln.strip() or ln.strip()[0] in skip:
            continue
        m = re.match(pattern, ln)
        if m:
            out[m.group(1)] = {"version": (m.group(2) or "").strip(), "line": n}
    return out


def _pom(text: str) -> dict[str, dict]:
    out = {}
    for m in re.finditer(r"<dependency>(.*?)</dependency>", text, re.S):
        g = re.search(r"<groupId>([^<]+)</groupId>", m.group(1))
        a = re.search(r"<artifactId>([^<]+)</artifactId>", m.group(1))
        v = re.search(r"<version>([^<]+)</version>", m.group(1))
        if g and a:
            out[f"{g.group(1).strip()}:{a.group(1).strip()}"] = {"version": v.group(1).strip() if v else "",
                                                                 "line": text.count("\n", 0, m.start()) + 1}
    return out


# ------------------------------------------------------------------ Markdown

def cell(v) -> str:
    return str(v if v is not None else "").replace("|", "\\|").replace("\n", " ").strip()


def table(head: list[str], rows: list[list]) -> list[str]:
    return ["| " + " | ".join(head) + " |", "|" + "---|" * len(head), *("| " + " | ".join(cell(c) for c in r) + " |" for r in rows)]


def report(title: str, result_: dict, body: list[str]) -> str:
    """Heading, summary and figures, then the body, then the documents to update."""
    st = result_.get("stats") or {}
    out = [f"# {title}", "", f"Target: {result_.get('target') or 'not given'}", "",
           f"Status: {result_.get('status')}", "", result_.get("summary") or "", ""]
    figures = ", ".join(f"{k.replace('_', ' ')}: {v}" for k, v in st.items() if isinstance(v, (int, float)))
    if figures:
        out += [f"Figures: {figures}.", ""]
    while body and not body[-1]:
        body = body[:-1]
    out += body
    docs = {(d["feature"], d["code"]): d for f in result_.get("findings", []) for d in f.get("documents", [])}
    if docs:
        out += ["", "## Documents to update", ""]
        out += table(["Feature", "Document", "Reason", "Sections"],
                     [[d["feature"], f"{d['code']} {d['title']}", d["reason"], ", ".join(d.get("sections") or []) or "-"]
                      for d in docs.values()])
    return "\n".join(out).rstrip() + "\n"


def findings_table(findings: list[dict], evidence_of=None) -> list[str]:
    if not findings:
        return ["Nothing found."]
    return table(["Severity", "Finding", "Feature", "Detail", "Documents"],
                 [[f["severity"], f["title"], f.get("feature") or "-", (evidence_of(f) if evidence_of else f["detail"]),
                   ", ".join(sorted({d["code"] for d in f.get("documents", [])})) or "-"] for f in findings])
