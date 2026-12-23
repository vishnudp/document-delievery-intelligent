"""Test automation intelligence (Engineering Intelligence, area D): what the automated tests actually show.

Where the results come from, all read and counted, never run and never given to a model:
* reports uploaded on Engineering → Test automation (POST …/test-automation/upload): Playwright JSON, Cypress mochawesome JSON, Newman JSON,
  JUnit XML (Selenium, pytest, any JUnit writer), TestNG XML, BrowserStack Automate sessions (JSON), and load tests: JMeter JTL (CSV or XML)
  and k6 summary JSON. The format is recognised from the content when the tool is not given. A preview comes first; apply=true records;
* the connector "BrowserStack" (Import → Connectors): the sessions of the latest (or a named) Automate build (app/tools/eng_tests.py);
* the CI runs of automated test orchestration (app/delivery/intel/pipeline_tests.py), whose JUnit reports go through qa.import_report.

Each functional result becomes a test result (di_test_runs) of the case with the same automation reference, so the QA status of the
sprint (app/delivery/test_progress.py) and the release gates count it like any other; unknown tests become automated cases, linked to the
story their name mentions (DDMD-12). Each result keeps the run it came from (run_ref), its duration and its evidence (error, stack excerpt,
screenshot, trace and video links, browser, device, build): links only, never files. Load results become di_load_results per label.
The same file uploaded twice adds nothing twice: a result is new only when its case has no result from that run.

Safety of uploads: at most 14 MB, XML without any DOCTYPE or entity declaration, CSV at most MAX_SAMPLES rows, JSON parsed as data.
"""
from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import math
import re
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Any

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_actor, get_container, get_db
from app.container import Container
from app.delivery import config, connectors, insights, qa
from app.delivery import work as w
from app.delivery.api import project
from app.delivery.api_more import _gate, _see
from app.delivery.insights import Col, Ctx, Note, Report, Section, Tile
from app.delivery.intel.pipeline_base import parse_time
from app.delivery.models import DiCodeChange, DiDeployment, DiLoadResult, DiPeriod, DiTestCase, DiTestRun, DiWorkItem, utcnow
from app.models import Workspace
from app.pipeline.engine import audit

MODULE = "test_automation"
MAX_BYTES = 14 * 1024 * 1024
MAX_TESTS = 5000
MAX_SAMPLES = 500_000
STACK = 2000

_L = ("platform", "tenant", "business_unit", "project")
config.register(config.Key("testing.load_p95_ms", "Load tests: the slowest 95th percentile response time allowed (ms)", "float", 1000.0, _L, "Test automation",
                           minimum=1, maximum=600_000, help="A load test label whose p95 is above this is too slow."))
config.register(config.Key("testing.load_error_rate", "Load tests: the largest share of failed requests allowed", "float", 0.01, _L, "Test automation",
                           minimum=0, maximum=1, help="0.01: a label with more than 1% failed samples fails."))

TOOLS = ("playwright", "cypress", "selenium", "junit", "testng", "pytest", "newman", "browserstack", "jmeter", "k6")
LOAD_TOOLS = ("jmeter", "k6")
TITLES = {"playwright": "Playwright", "cypress": "Cypress", "selenium": "Selenium", "junit": "JUnit", "testng": "TestNG", "pytest": "pytest",
          "newman": "Newman", "browserstack": "BrowserStack", "jmeter": "JMeter", "k6": "k6"}
UI_TOOLS = ("playwright", "cypress", "selenium", "browserstack")
AUTOMATED = tuple(t for t in TOOLS if t not in LOAD_TOOLS)          # sources of automated functional results


class Unreadable(ValueError):
    """The file is not a report this module can read; the message says why, for the person who uploaded it."""


# ------------------------------------------------------------------ reading files safely

def _clip(s: Any, n: int = 1000) -> str:
    return str(s or "").strip()[:n]


def _ms(v: Any, scale: float = 1.0) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return round(x * scale, 1) if math.isfinite(x) and x >= 0 else None


def safe_xml(raw: bytes) -> ET.Element:
    """Parses XML only when it declares no DOCTYPE and no entity: those are how files make a parser read other files or blow up."""
    head = raw.upper()
    if b"<!DOCTYPE" in head or b"<!ENTITY" in head:
        raise Unreadable("The report contains declarations (DOCTYPE or ENTITY) that are not allowed.")
    try:
        return ET.fromstring(raw)
    except ET.ParseError as e:
        raise Unreadable(f"The XML could not be read: {e}") from e


def _json(raw: bytes) -> Any:
    try:
        return json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise Unreadable(f"This is not a JSON file: {e}") from e
    except RecursionError as e:
        raise Unreadable("The JSON is nested too deeply.") from e


def result(ref: str, title: str, res: str, duration_ms: float | None = None, error: str = "", evidence: dict | None = None) -> dict:
    """One result in the common shape every parser returns. ref (suite > title) is the automation reference of the test case."""
    ev = {k: v for k, v in (evidence or {}).items() if v not in (None, "", [], {})}
    if ev.get("stack"):
        ev["stack"] = _clip(ev["stack"], STACK)
    return {"ref": _clip(ref, 300), "title": _clip(title or ref, 500), "result": res, "duration_ms": duration_ms, "error": _clip(error, 1000), "evidence": ev}


def _merge(rows: list[dict]) -> list[dict]:
    """The same test twice in one report (repeats, or the same name in two suites) counts once: its last result, flaky when an earlier
    one failed and the last passed."""
    out: dict[str, dict] = {}
    for r in rows:
        prev = out.get(r["ref"])
        if prev is not None and prev["result"] == "failed" and r["result"] == "passed":
            r["evidence"] = {**r["evidence"], "flaky": True, "error": prev["error"] or prev["evidence"].get("error", "")}
        out[r["ref"]] = r
    return list(out.values())


# ------------------------------------------------------------------ functional reports

def parse_playwright(data: dict) -> list[dict]:
    """Playwright's JSON reporter: suites (nested) → specs → tests (one per project, that is browser) → results (one per attempt).
    The last attempt is the result; a test that failed and then passed on a retry is flaky. Attachments named screenshot, trace and
    video give the links (their paths as written by Playwright)."""
    out: list[dict] = []

    def walk(suite: dict, path: list[str]) -> None:
        here = path + ([suite.get("title")] if suite.get("title") and suite.get("title") != suite.get("file") else [])
        for spec in suite.get("specs") or []:
            for t in spec.get("tests") or []:
                tries = t.get("results") or []
                last = tries[-1] if tries else {}
                st = last.get("status") or ("skipped" if t.get("status") == "skipped" else "")
                res = ("passed" if st == "passed" else "skipped" if st in ("skipped", "") else "failed")
                if t.get("expectedStatus") == "failed" and st == "failed":      # test.fail(): failing is what it expects
                    res = "passed"
                bad = next((x for x in tries if x.get("status") not in ("passed", "skipped")), None) or {}
                err = bad.get("error") or (bad.get("errors") or [{}])[0] or {}
                files = {}
                for a in (bad or last).get("attachments") or []:
                    name = (a.get("name") or "").lower()
                    kind = "screenshot" if "screenshot" in name or (a.get("contentType") or "").startswith("image/") else \
                        "trace" if "trace" in name else "video" if "video" in name or (a.get("contentType") or "").startswith("video/") else ""
                    if kind and a.get("path") and kind not in files:
                        files[kind] = _clip(a["path"], 500)
                browser = t.get("projectName") or ""
                title = spec.get("title") or ""
                ref = " > ".join(x for x in [spec.get("file") or suite.get("file") or "", *here, title] if x)
                ref = ref + (f" [{browser}]" if browser else "")
                flaky = res == "passed" and any(x.get("status") in ("failed", "timedOut", "interrupted") for x in tries[:-1])
                out.append(result(ref, title, res, _ms(last.get("duration")), _clip(err.get("message")) if res == "failed" else "",
                                  {"stack": err.get("stack") if res == "failed" else "", "browser": browser, "retries": len(tries) - 1 if len(tries) > 1 else None,
                                   "flaky": flaky or None, "error": _clip(err.get("message")) if flaky else "", **files}))
        for s in suite.get("suites") or []:
            walk(s, here)

    for s in data.get("suites") or []:
        walk(s, [])
    return _merge(out)


def _context_files(ctx: Any) -> dict:
    """mochawesome's context: a JSON string or a list of {title, value}; image and video paths in it become links."""
    if isinstance(ctx, str):
        try:
            ctx = json.loads(ctx)
        except json.JSONDecodeError:
            pass
    vals = ctx if isinstance(ctx, list) else [ctx]
    files: dict[str, str] = {}
    for v in vals:
        v = v.get("value") if isinstance(v, dict) else v
        for s in (v if isinstance(v, list) else [v]):
            if not isinstance(s, str):
                continue
            low = s.lower()
            if low.endswith((".png", ".jpg", ".jpeg")) and "screenshot" not in files:
                files["screenshot"] = _clip(s, 500)
            elif low.endswith((".mp4", ".webm")) and "video" not in files:
                files["video"] = _clip(s, 500)
    return files


def parse_cypress(data: dict) -> list[dict]:
    """Cypress with the mochawesome reporter: results (one per spec file) → suites (nested) → tests with state passed, failed, pending
    or skipped, duration, err.message and err.estack; screenshots and videos from the test's context."""
    out: list[dict] = []

    def tests(node: dict, file: str, path: list[str]) -> None:
        for t in node.get("tests") or []:
            st = (t.get("state") or ("passed" if t.get("pass") else "failed" if t.get("fail") else "skipped")).lower()
            res = "passed" if st == "passed" else "failed" if st == "failed" else "skipped"
            err = t.get("err") or {}
            title = t.get("title") or ""
            ref = " > ".join(x for x in [file, *path, title] if x)
            out.append(result(ref, title, res, _ms(t.get("duration")), _clip(err.get("message")) if res == "failed" else "",
                              {"stack": err.get("estack") if res == "failed" else "", **_context_files(t.get("context"))}))
        for s in node.get("suites") or []:
            tests(s, file, path + ([s.get("title")] if s.get("title") else []))

    for r in data.get("results") or []:
        tests(r, r.get("file") or r.get("fullFile") or "", [r["title"]] if r.get("title") else [])
    return _merge(out)


def _url(u: Any) -> str:
    if isinstance(u, str):
        return u
    if isinstance(u, dict):
        if u.get("raw"):
            return u["raw"]
        host = ".".join(u.get("host") or []) if isinstance(u.get("host"), list) else str(u.get("host") or "")
        path = "/".join(str(x) for x in u.get("path") or []) if isinstance(u.get("path"), list) else str(u.get("path") or "")
        return f"{u.get('protocol') + '://' if u.get('protocol') else ''}{host}/{path}".rstrip("/")
    return ""


def parse_newman(data: dict) -> list[dict]:
    """Newman's JSON reporter: run.executions, one per request of the collection. A request fails when any of its assertions failed or
    the request itself failed; it is skipped when all its assertions were skipped. The response time is its duration."""
    run = data.get("run") or {}
    coll = ((data.get("collection") or {}).get("info") or {}).get("name") or "collection"
    out = []
    for ex in run.get("executions") or []:
        item = ex.get("item") or {}
        req = ex.get("request") or {}
        resp = ex.get("response") or {}
        asserts = ex.get("assertions") or []
        failed = [a for a in asserts if a.get("error")]
        req_err = ex.get("requestError")
        if req_err or failed:
            res = "failed"
        elif asserts and all(a.get("skipped") for a in asserts):
            res = "skipped"
        else:
            res = "passed"
        msg = (req_err or {}).get("message") if isinstance(req_err, dict) else (str(req_err) if req_err else "")
        msg = msg or "; ".join(f"{a.get('assertion')}: {(a.get('error') or {}).get('message', '')}" for a in failed)
        title = item.get("name") or _url(req.get("url"))
        out.append(result(f"{coll} > {title}", title, res, _ms(resp.get("responseTime")), msg,
                          {"request": f"{req.get('method') or ''} {_url(req.get('url'))}".strip(), "status_code": resp.get("code"),
                           "assertions": len(asserts), "failed_assertions": [_clip(a.get("assertion"), 200) for a in failed][:20],
                           "stack": "\n".join(_clip((a.get("error") or {}).get("stack"), 500) for a in failed)}))
    return _merge(out)


ATTACHMENT = re.compile(r"\[\[ATTACHMENT\|([^\]]{1,400})\]\]")


def parse_junit(root: ET.Element) -> list[dict]:
    """JUnit XML (Selenium, pytest, Playwright or Cypress with the junit reporter): each testcase, failed with a failure or error
    element, skipped with skipped. time is in seconds. Screenshots named as [[ATTACHMENT|path]] in system-out become links."""
    out = []
    for t in root.iter("testcase"):
        ref = f"{t.get('classname') or t.get('file') or ''} > {t.get('name') or ''}".strip(" >")
        bad = t.find("failure") if t.find("failure") is not None else t.find("error")
        res = "failed" if bad is not None else "skipped" if t.find("skipped") is not None else "passed"
        sysout = " ".join((x.text or "") for x in t.iter("system-out"))
        shot = ATTACHMENT.search(sysout)
        out.append(result(ref, t.get("name") or ref, res, _ms(t.get("time"), 1000),
                          (bad.get("message") or (bad.text or "").strip().split("\n")[0]) if bad is not None else "",
                          {"stack": (bad.text or "") if bad is not None else "", "screenshot": shot.group(1) if shot else ""}))
        if len(out) > MAX_TESTS:
            break
    return _merge(out)


def parse_testng(root: ET.Element) -> list[dict]:
    """TestNG's testng-results.xml: test-method elements with status PASS, FAIL or SKIP and duration-ms, under their class; set-up and
    tear-down methods (is-config) are left out."""
    out = []
    for cls in root.iter("class"):
        for m in cls.iter("test-method"):
            if (m.get("is-config") or "").lower() == "true":
                continue
            st = (m.get("status") or "").upper()
            res = "passed" if st == "PASS" else "failed" if st == "FAIL" else "skipped"
            exc = m.find("exception")
            msg = exc.findtext("message", "").strip() if exc is not None else ""
            out.append(result(f"{cls.get('name') or ''} > {m.get('name') or ''}".strip(" >"), m.get("description") or m.get("name") or "", res,
                              _ms(m.get("duration-ms")), (msg or (exc.get("class") if exc is not None else "")) if res == "failed" else "",
                              {"stack": exc.findtext("full-stacktrace", "") if exc is not None and res == "failed" else ""}))
            if len(out) > MAX_TESTS:
                return _merge(out)
    return _merge(out)


BS_RESULT = {"passed": "passed", "done": "passed", "completed": "passed", "failed": "failed", "error": "failed", "timeout": "failed", "unmarked": "passed"}


def sessions_of(data: Any) -> list[dict]:
    if isinstance(data, dict):
        data = data.get("sessions") or data.get("automation_sessions") or ([data] if data.get("automation_session") else [])
    return [(s.get("automation_session") if isinstance(s.get("automation_session"), dict) else s) for s in data or [] if isinstance(s, dict)]


def parse_browserstack(data: Any) -> list[dict]:
    """BrowserStack Automate sessions (the REST answer of builds/{id}/sessions.json, or the connector's): one result per session, that is
    one test on one browser or device. Status passed or done is passed; failed, error and timeout are failed; running sessions are left
    out. The reason is the error; the public session page and the video are the links."""
    out = []
    for s in sessions_of(data):
        res = BS_RESULT.get((s.get("status") or "").lower())
        if res is None:
            continue
        where = s.get("device") or " ".join(x for x in (s.get("browser"), s.get("browser_version")) if x) or s.get("os") or ""
        title = s.get("name") or s.get("hashed_id") or "session"
        out.append(result(f"{title} [{where}]" if where else title, title, res, _ms(s.get("duration"), 1000), _clip(s.get("reason")) if res == "failed" else "",
                          {"browser": s.get("browser") or "", "browser_version": s.get("browser_version") or "", "os": " ".join(x for x in (s.get("os"), s.get("os_version")) if x),
                           "device": s.get("device") or "", "session": s.get("public_url") or s.get("browser_url") or "", "video": s.get("video_url") or "",
                           "build": s.get("build_name") or "", "session_id": s.get("hashed_id") or ""}))
    return _merge(out)


# ------------------------------------------------------------------ load tests

def percentile(xs: list[float], p: float) -> float | None:
    """Nearest rank: the smallest value with at least p of the values at or below it."""
    if not xs:
        return None
    return round(xs[max(0, math.ceil(p * len(xs)) - 1)], 1)


def aggregate(samples: list[tuple[str, float, float | None, bool]]) -> list[dict]:
    """Samples (label, elapsed ms, start ms since 1970 or None, success) → one row per label: samples, errors, mean, p50/p90/p95/p99 by
    nearest rank, and throughput = samples ÷ wall-clock seconds (from the first start to the last end of that label)."""
    by: dict[str, list] = defaultdict(list)
    for s in samples:
        by[s[0]].append(s)
    out = []
    for label, xs in by.items():
        el = sorted(x[1] for x in xs)
        starts = [x[2] for x in xs if x[2] is not None]
        ends = [x[2] + x[1] for x in xs if x[2] is not None]
        secs = (max(ends) - min(starts)) / 1000 if starts else 0
        out.append({"label": _clip(label, 300) or "(no label)", "samples": len(xs), "errors": sum(1 for x in xs if not x[3]),
                    "mean_ms": round(sum(el) / len(el), 1), "p50_ms": percentile(el, 0.5), "p90_ms": percentile(el, 0.9),
                    "p95_ms": percentile(el, 0.95), "p99_ms": percentile(el, 0.99), "throughput": round(len(xs) / secs, 2) if secs > 0 else None,
                    "started_at": datetime.fromtimestamp(min(starts) / 1000, tz=timezone.utc) if starts else None,
                    "finished_at": datetime.fromtimestamp(max(ends) / 1000, tz=timezone.utc) if ends else None})
    return sorted(out, key=lambda r: r["label"])


def _num(v: Any) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def parse_jtl_csv(text: str) -> list[dict]:
    """A JMeter JTL in CSV with its header row (the default: timeStamp, elapsed, label, responseCode, success, …). Rows past MAX_SAMPLES
    are refused rather than read."""
    csv.field_size_limit(100_000)
    rd = csv.DictReader(io.StringIO(text))
    cols = {c.strip(): c for c in rd.fieldnames or []}
    if "elapsed" not in cols or "label" not in cols:
        raise Unreadable("This CSV is not a JMeter JTL: it needs a header row with at least elapsed and label.")
    samples = []
    for n, row in enumerate(rd):
        if n >= MAX_SAMPLES:
            raise Unreadable(f"The file has more than {MAX_SAMPLES:,} samples. Upload an aggregate or a shorter run.")
        el = _num(row.get(cols["elapsed"]))
        if el is None:
            continue
        ok = (row.get(cols.get("success", ""), "true") or "true").strip().lower() == "true"
        samples.append((row.get(cols["label"]) or "", el, _num(row.get(cols.get("timeStamp", ""), "")), ok))
    if not samples:
        raise Unreadable("The JTL file has no samples.")
    return aggregate(samples)


def parse_jtl_xml(root: ET.Element) -> list[dict]:
    """A JMeter JTL in XML: the top-level httpSample and sample elements (t elapsed, lb label, s success, ts start). Their sub-results
    are already in them, so they are not counted again."""
    samples = []
    for e in list(root):
        if e.tag not in ("httpSample", "sample"):
            continue
        el = _num(e.get("t"))
        if el is None:
            continue
        samples.append((e.get("lb") or "", el, _num(e.get("ts")), (e.get("s") or "true").lower() == "true"))
        if len(samples) > MAX_SAMPLES:
            raise Unreadable(f"The file has more than {MAX_SAMPLES:,} samples.")
    if not samples:
        raise Unreadable("The JTL file has no samples.")
    return aggregate(samples)


K6_SUB = re.compile(r"^(http_req_duration|http_reqs|http_req_failed)\{(?:scenario|name):([^}]{1,200})\}$")


def parse_k6(data: dict) -> list[dict]:
    """A k6 summary (handleSummary JSON or --summary-export): http_req_duration's avg, med, p(90), p(95), p(99), http_reqs' count and rate,
    http_req_failed's passes (requests that failed). Sub-metrics per scenario (http_req_duration{scenario:x}) give one row each; without
    them the whole run is one row, "all requests"."""
    m = data.get("metrics") or {}
    vals = lambda x: (x or {}).get("values") or (x or {})  # noqa: E731  (both formats)
    rows: dict[str, dict] = defaultdict(dict)
    for name, metric in m.items():
        sub = K6_SUB.match(name)
        base, label = (sub.group(1), sub.group(2)) if sub else (name, "all requests")
        if base in ("http_req_duration", "http_reqs", "http_req_failed"):
            rows[label][base] = vals(metric)
    if any(k != "all requests" and "http_req_duration" in v for k, v in rows.items()):
        rows.pop("all requests", None)
    run_ms = _num(((data.get("state") or {}).get("testRunDurationMs")))
    out = []
    for label, v in rows.items():
        d = v.get("http_req_duration")
        if not d:
            continue
        reqs = v.get("http_reqs") or {}
        fail = v.get("http_req_failed") or {}
        samples = int(_num(reqs.get("count")) or (_num(fail.get("passes")) or 0) + (_num(fail.get("fails")) or 0))
        errors = int(_num(fail.get("passes")) or round((_num(fail.get("rate") or fail.get("value")) or 0) * samples))
        rate = _num(reqs.get("rate")) or (round(samples / (run_ms / 1000), 2) if run_ms and samples else None)
        out.append({"label": _clip(label, 300), "samples": samples, "errors": errors, "mean_ms": _num(d.get("avg")), "p50_ms": _num(d.get("med") or d.get("p(50)")),
                    "p90_ms": _num(d.get("p(90)")), "p95_ms": _num(d.get("p(95)")), "p99_ms": _num(d.get("p(99)")), "throughput": rate,
                    "started_at": None, "finished_at": None})
    if not out:
        raise Unreadable("The k6 summary has no http_req_duration metric.")
    return sorted(out, key=lambda r: r["label"])


# ------------------------------------------------------------------ recognising the format

def detect(raw: bytes) -> str:
    """The tool a report comes from, from its content: XML by its root element, JSON by its keys, CSV by its header row."""
    head = raw[:4096].decode("utf-8-sig", errors="replace").lstrip()
    if head.startswith("<"):
        m = re.search(r"<(?!\?|!--)([A-Za-z_][\w.-]*)", head)
        tag = m.group(1) if m else ""
        return {"testng-results": "testng", "testResults": "jmeter"}.get(tag, "junit")
    if head.startswith(("{", "[")):
        data = _json(raw)
        if isinstance(data, list) or (isinstance(data, dict) and ("sessions" in data or "automation_session" in data or "automation_sessions" in data)):
            return "browserstack"
        if not isinstance(data, dict):
            raise Unreadable("The JSON is not a test report.")
        if isinstance(data.get("run"), dict) and "executions" in data["run"]:
            return "newman"
        if isinstance(data.get("metrics"), dict) and any(k.startswith("http_req") for k in data["metrics"]):
            return "k6"
        if "suites" in data and ("config" in data or "expected" in (data.get("stats") or {})):
            return "playwright"
        if "results" in data and isinstance(data.get("results"), list):
            return "cypress"
        raise Unreadable("The JSON is not a report this page knows: Playwright, Cypress (mochawesome), Newman, BrowserStack or k6.")
    first = head.split("\n", 1)[0]
    if "elapsed" in first and "label" in first:
        return "jmeter"
    raise Unreadable("The format of the file is not known. Choose the tool, or upload JUnit XML, TestNG XML, a JSON report or a JMeter JTL.")


def parse(raw: bytes, tool: str = "auto") -> dict:
    """Reads a report: {tool, kind: tests | load, results: [...], load: [...], started: datetime | None}. Nothing in it is run."""
    if len(raw) > MAX_BYTES:
        raise Unreadable("The file is larger than 14 MB. Split it.")
    if not raw.strip():
        raise Unreadable("The file is empty.")
    if tool in ("", "auto"):
        tool = detect(raw)
    started = None
    results: list[dict] = []
    load: list[dict] = []
    xml_ok = raw.lstrip(b"\xef\xbb\xbf \r\n\t")[:1] == b"<"
    if tool in ("junit", "selenium", "pytest") or (tool in ("playwright", "cypress") and xml_ok):
        root = safe_xml(raw)
        if root.tag == "testng-results":
            results = parse_testng(root)
        else:
            results = parse_junit(root)
            started = parse_time(next((s.get("timestamp") for s in root.iter("testsuite") if s.get("timestamp")), None))
    elif tool == "testng":
        root = safe_xml(raw)
        results = parse_testng(root)
        started = parse_time(next((s.get("started-at") for s in root.iter("suite") if s.get("started-at")), None))
    elif tool == "playwright":
        data = _json(raw)
        results = parse_playwright(data if isinstance(data, dict) else {})
        started = parse_time((data.get("stats") or {}).get("startTime")) if isinstance(data, dict) else None
    elif tool == "cypress":
        data = _json(raw)
        results = parse_cypress(data if isinstance(data, dict) else {})
        started = parse_time((data.get("stats") or {}).get("start")) if isinstance(data, dict) else None
    elif tool == "newman":
        data = _json(raw)
        results = parse_newman(data if isinstance(data, dict) else {})
        started = parse_time(((data.get("run") or {}).get("timings") or {}).get("started")) if isinstance(data, dict) else None
    elif tool == "browserstack":
        data = _json(raw)
        results = parse_browserstack(data)
        started = parse_time(next((s.get("created_at") for s in sessions_of(data) if s.get("created_at")), None))
    elif tool == "jmeter":
        if xml_ok:
            load = parse_jtl_xml(safe_xml(raw))
        else:
            try:
                load = parse_jtl_csv(raw.decode("utf-8-sig"))
            except UnicodeDecodeError as e:
                raise Unreadable("The JTL file is not text.") from e
    elif tool == "k6":
        data = _json(raw)
        load = parse_k6(data if isinstance(data, dict) else {})
    else:
        raise Unreadable(f"The tool is one of {', '.join(TOOLS)}, or auto.")
    if tool in LOAD_TOOLS:
        started = min((r["started_at"] for r in load if r.get("started_at")), default=None)
    elif not results:
        raise Unreadable("The report has no tests.")
    if len(results) > MAX_TESTS:
        raise Unreadable(f"The report has more than {MAX_TESTS} tests. Split it.")
    return {"tool": tool, "kind": "load" if tool in LOAD_TOOLS else "tests", "results": results, "load": load, "started": started}


# ------------------------------------------------------------------ recording what a report shows

def _stories(db: Session, project_id: str) -> dict[str, DiWorkItem]:
    return {i.key.upper(): i for i in db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == project_id, DiWorkItem.archived.is_(False)))}


def _day(started: datetime | None) -> date:
    """The day a report ran: when it says so and that is not in the future, else today."""
    d = started.date() if started else date.today()
    return min(d, date.today())


def apply_results(db: Session, tenant_id: str, project_id: str, actor: str, parsed: dict, run_ref: str, environment: str = "qa",
                  release_id: str | None = None, write: bool = False, day: date | None = None) -> dict:
    """Previews (write=False) or records the results of a parsed report. A test matches the case with the same automation reference;
    an unknown one becomes an automated case, linked to the first story its name mentions. A result is new only when its case has no
    result from the same run (run_ref) yet, so the same file twice adds nothing twice. Load rows are new when their run has no row with
    that label. Returns {rows, load, counts}."""
    envs = config.value(db, tenant_id, project_id, "qa.environments")
    if environment not in envs:
        raise HTTPException(422, f"Environment is one of {', '.join(envs)} (setting qa.environments).")
    qa._release(db, project_id, release_id)
    tool = parsed["tool"]
    day = day or _day(parsed.get("started"))
    cases = {c.automation_ref: c for c in db.scalars(select(DiTestCase).where(DiTestCase.project_id == project_id, DiTestCase.automation_ref != ""))}
    have = set(db.execute(select(DiTestRun.case_id).where(DiTestRun.project_id == project_id, DiTestRun.run_ref == run_ref)).scalars())
    items = _stories(db, project_id)
    counts: Counter = Counter()
    rows = []
    for r in parsed["results"]:
        c = cases.get(r["ref"])
        story = next((items[k] for k in insights.item_keys(r["ref"]) if k in items), None)
        state = "new case" if c is None else "recorded already" if c.id in have else "result"
        counts[r["result"]] += 1
        counts[state] += 1
        counts["flaky"] += bool(r["evidence"].get("flaky"))
        rows.append({"ref": r["ref"], "title": r["title"], "result": r["result"], "duration_ms": r["duration_ms"], "error": r["error"],
                     "story": story.key if story else "", "case": c.key if c else "", "status": state, "flaky": bool(r["evidence"].get("flaky")),
                     "browser": r["evidence"].get("device") or r["evidence"].get("browser") or ""})
        if not write or state == "recorded already":
            continue
        if c is None:
            c = qa.save_case(db, tenant_id, project_id, actor, qa.CaseIn(title=r["title"].ljust(3, "."), kind="automated", automation_ref=r["ref"],
                                                                         item_id=story.id if story else None))
            cases[r["ref"]] = c
            rows[-1]["case"] = c.key
        elif story and not c.item_id:
            c.item_id = story.id
        run = qa.record(db, c, actor, qa.RunIn(result=r["result"], release_id=release_id, environment=environment, executed_on=day, note=r["error"]),
                        source=tool if tool in AUTOMATED else "junit")
        run.duration_ms, run.run_ref = r["duration_ms"], run_ref[:300]
        run.evidence = {**r["evidence"], **({"error": r["error"]} if r["error"] else {})} or None
        have.add(c.id)
    load_rows = []
    if parsed["load"]:
        known = set(db.scalars(select(DiLoadResult.label).where(DiLoadResult.project_id == project_id, DiLoadResult.run_ref == run_ref)))
        for x in parsed["load"]:
            state = "recorded already" if x["label"] in known else "new"
            counts[f"load {state}"] += 1
            load_rows.append({**{k: v for k, v in x.items() if k not in ("started_at", "finished_at")}, "status": state})
            if write and state == "new":
                db.add(DiLoadResult(tenant_id=tenant_id, project_id=project_id, release_id=release_id, run_ref=run_ref[:300], tool=tool, environment=environment,
                                    created_by=actor, **x))
                known.add(x["label"])
    if write:
        db.flush()
    return {"rows": rows, "load": load_rows, "counts": dict(counts)}


def run_ref_of(tool: str, file_name: str, raw: bytes) -> str:
    """Which run a file is: the tool, the file name and the first 12 characters of the SHA-256 of its bytes. The same file is the same run."""
    return f"{tool}:{file_name[:200]}:{hashlib.sha256(raw).hexdigest()[:12]}"


# ------------------------------------------------------------------ routes: upload

class UploadIn(BaseModel):
    file_name: str = Field(min_length=1, max_length=300)
    content_base64: str = Field(min_length=1, max_length=20_000_000)
    tool: str = Field(default="auto", pattern="^(auto|" + "|".join(TOOLS) + ")$")
    release_id: str | None = None
    environment: str = Field(default="qa", max_length=40)
    apply: bool = False


@project.post("/test-automation/upload")
def upload_report(ws_id: str, body: UploadIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Reads an automated test report: Playwright JSON, Cypress mochawesome JSON, Newman JSON, JUnit XML (Selenium, pytest…), TestNG XML,
    BrowserStack sessions JSON, or a load test (JMeter JTL CSV or XML, k6 summary JSON). tool is auto (recognised from the content) or one
    of the tools. With apply=false it only previews: counts, new cases, failures and load rows. With apply=true the results are recorded as
    test results (source = the tool) and load rows as load results; the same file again adds nothing twice. Nothing in the file is run.
    Returns {tool, kind, run_ref, rows, load, counts, applied}."""
    ws = _gate(db, c, ws_id, actor, "qa_work", "upload test automation reports", MODULE)
    try:
        raw = base64.b64decode(body.content_base64, validate=True)
    except ValueError as e:
        raise HTTPException(422, "The file could not be read.") from e
    try:
        parsed = parse(raw, body.tool)
    except Unreadable as e:
        raise HTTPException(413 if "larger than" in str(e) or "more than" in str(e) else 422, str(e)) from None
    ref = run_ref_of(parsed["tool"], body.file_name, raw)
    out = apply_results(db, ws.tenant_id, ws.id, actor, parsed, ref, body.environment, body.release_id, write=body.apply)
    if body.apply:
        audit(db, "di.test_automation.uploaded", tenant_id=ws.tenant_id, workspace_id=ws.id, actor=actor, file=body.file_name, tool=parsed["tool"], run_ref=ref,
              **{k.replace(" ", "_"): v for k, v in out["counts"].items()})
        db.commit()
    else:
        db.rollback()
    return {"tool": parsed["tool"], "kind": parsed["kind"], "run_ref": ref, **out, "applied": body.apply}


@project.get("/test-automation/load-runs")
def load_runs(ws_id: str, limit: int = 20, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """Lists the recorded load test runs, newest first, each with its labels (samples, errors, mean and percentiles in ms, throughput a
    second) and whether each label is within testing.load_p95_ms and testing.load_error_rate. Returns {runs: [...]}."""
    ws = _see(db, c, ws_id, MODULE)
    p95, err = config.value(db, ws.tenant_id, ws.id, "testing.load_p95_ms"), config.value(db, ws.tenant_id, ws.id, "testing.load_error_rate")
    runs: dict[str, dict] = {}
    for x in db.scalars(select(DiLoadResult).where(DiLoadResult.project_id == ws.id).order_by(DiLoadResult.created_at.desc(), DiLoadResult.label)):
        r = runs.setdefault(x.run_ref, {"run_ref": x.run_ref, "tool": x.tool, "environment": x.environment, "release_id": x.release_id,
                                        "recorded_at": x.created_at.isoformat(), "by": x.created_by, "labels": []})
        r["labels"].append({**load_view(x), "state": load_state(x, p95, err)})
    return {"runs": list(runs.values())[:max(1, min(limit, 200))], "thresholds": {"p95_ms": p95, "error_rate": err}}


def load_view(x: DiLoadResult) -> dict:
    return {"id": x.id, "label": x.label, "samples": x.samples, "errors": x.errors, "error_rate": insights.ratio(x.errors, x.samples), "mean_ms": x.mean_ms,
            "p50_ms": x.p50_ms, "p90_ms": x.p90_ms, "p95_ms": x.p95_ms, "p99_ms": x.p99_ms, "throughput": x.throughput}


def load_state(x: DiLoadResult, p95: float, err: float) -> str:
    slow = x.p95_ms is not None and x.p95_ms > p95
    bad = x.samples and x.errors / x.samples > err
    return "slow and failing" if slow and bad else "slow" if slow else "errors" if bad else "ok"


# ------------------------------------------------------------------ test case generation (rules, no model)

GWT = re.compile(r"\bgiven\b(?P<g>.*?)\bwhen\b(?P<w>.*?)\bthen\b(?P<t>.*)", re.I | re.S)
BULLET = re.compile(r"^\s*(?:[-*•]|\d+[.)]|\[[ xX]\])\s*")
INPUT = re.compile(r"\b(enters?|entered|inputs?|fields?|forms?|types?|uploads?|e-?mail|password|names?|values?|submits?|fills?|search\w*|selects?|dates?|amounts?|numbers?|phone|text)\b", re.I)
PERMISSION = re.compile(r"\b(permissions?|roles?|admin\w*|(un)?authori[sz]ed|access|only|logged in|signed in|sign in|log in|owners?|managers?)\b", re.I)
LIMIT = re.compile(r"\b(limits?|maximum|minimum|max|min|at most|at least|up to|more than|less than|fewer than|exceed\w*|characters?|between)\b", re.I)
NUMBER = re.compile(r"(?<![\w.,])(\d{1,6})(?![\w.,]|\s*%)")


def criteria_of(i: DiWorkItem) -> list[str]:
    """The acceptance criteria of an item: custom["acceptance_criteria"] (a list or text), else the part of the description after
    "Acceptance criteria", else its Given … When … Then scenarios or its checklist. Text is split into one criterion per scenario
    (a new Given) or per line or bullet; at most 30."""
    ac = (i.custom or {}).get("acceptance_criteria")
    if isinstance(ac, list):
        return [_clip(x, 2000) for x in ac if str(x).strip()][:30]
    text = str(ac or "").strip()
    if not text:
        desc = i.description or ""
        m = re.search(r"acceptance criteria\s*:?\s*(.*)", desc, re.I | re.S)
        if m:
            text = re.split(r"\n\s*(?:#+\s|\*\*)?(?:notes?|out of scope|design|links?)\b", m.group(1), maxsplit=1, flags=re.I)[0]
        elif GWT.search(desc):
            text = desc
        else:
            text = "\n".join(x for x in desc.splitlines() if re.match(r"^\s*(?:[-*]\s*)?\[[ xX]\]", x))
    if not text.strip():
        return []
    if re.search(r"\bgiven\b", text, re.I) and re.search(r"\bthen\b", text, re.I):
        parts = [p.strip() for p in re.split(r"(?=\bgiven\b)", text, flags=re.I) if GWT.search(p)]
        return [re.sub(r"\s+", " ", BULLET.sub("", p)).strip()[:2000] for p in parts][:30]
    lines = [BULLET.sub("", x).strip() for x in text.splitlines()]
    return [x[:2000] for x in lines if len(x) >= 3][:30]


def _short(s: str, n: int = 110) -> str:
    s = re.sub(r"\s+", " ", s).strip().rstrip(".")
    return s if len(s) <= n else s[: n - 1].rsplit(" ", 1)[0] + "…"


def propose_cases(i: DiWorkItem, existing: set[str]) -> list[dict]:
    """Rule-based test cases for one item, from its acceptance criteria:
    * each criterion gives a positive case: Given/When/Then become its steps and Then the expected result;
    * a criterion about input (enter, field, form, upload, email…) gives the negative cases "invalid input" and "empty input"; one about
      limits (at most, maximum, up to…) gives "invalid input" too; one about permission (role, admin, only, signed in…) gives
      "without permission";
    * each number in a criterion (at most 3) gives a boundary case: the values n − 1, n and n + 1.
    exists: a case with that title is linked to the item already."""
    out = []
    for n, crit in enumerate(criteria_of(i), start=1):
        m = GWT.search(crit)
        g, wh, th = ((m.group("g").strip(" ,"), m.group("w").strip(" ,"), m.group("t").strip(" ,.")) if m else ("", "", ""))
        about = _short(th or crit)
        act = wh or crit

        def add(variant: str, title: str, steps: str, expected: str, priority: str) -> None:
            out.append({"item_id": i.id, "item_key": i.key, "criterion": crit, "variant": variant, "title": title[:500], "steps": steps,
                        "expected": expected, "priority": priority, "kind": "manual", "exists": title[:500] in existing})
        pre = f"1. Given {g}\n" if g else "1. Set up what the story needs (data, user, page).\n"
        add("positive", f"{i.key} AC{n}: {about}", f"{pre}2. When {act}\n3. Check the outcome.", th or crit,
            i.priority if i.priority in ("low", "medium", "high", "critical") else "medium")
        negs = []
        if INPUT.search(crit) or LIMIT.search(crit):
            negs.append(("invalid input", f"{act}, with invalid input (wrong format or type, a value outside what is allowed)",
                         "The input is refused with a clear message, and nothing is saved or changed."))
        if INPUT.search(crit):
            negs.append(("empty input", f"{act}, leaving the required input empty", "The missing input is pointed out, and nothing is saved or changed."))
        if PERMISSION.search(crit):
            negs.append(("without permission", f"{act}, as a user without the permission or role it needs",
                         "Access is refused: nothing is shown or changed that the user may not see or change."))
        for label, step, expected in negs:
            add("negative", f"{i.key} AC{n} ({label}): {about}", f"{pre}2. When {step}\n3. Check the outcome.", expected, "medium")
        nums = list(dict.fromkeys(int(x) for x in NUMBER.findall(crit)))[:3]
        for k in nums:
            add("boundary", f"{i.key} AC{n} (boundary {k}): {about}",
                f"{pre}2. Where the criterion says {k}, try {max(k - 1, 0)}, {k} and {k + 1}: {_short(crit, 300)}\n3. Check each outcome.",
                f"Values on the allowed side of {k} are accepted and the others refused, exactly at the edge the criterion sets.", "medium")
    return out


class GenerateIn(BaseModel):
    item_id: str | None = None
    period_id: str | None = None


@project.post("/test-automation/generate")
def generate_cases(ws_id: str, body: GenerateIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Proposes test cases from acceptance criteria, by rules (no model): for one item (item_id), or for the stories and requirements of a
    sprint (period_id; neither: the running sprint). A preview only: nothing is saved until POST …/generate/apply with the cases a person
    picked. Returns {cases: [...], without_criteria: [...], period}."""
    ws = _gate(db, c, ws_id, actor, "qa_work", "generate test cases", MODULE)
    from app.delivery import test_progress
    per = None
    if body.item_id:
        items = [w.item(db, ws.id, body.item_id)]
    else:
        per = test_progress.sprint(db, ws.id, body.period_id)
        items = list(db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == ws.id, DiWorkItem.period_id == per.id, DiWorkItem.archived.is_(False),
                                                         DiWorkItem.kind.in_(("story", "requirement", "feature", "task"))).order_by(DiWorkItem.key)))
    have: dict[str, set[str]] = defaultdict(set)
    for cid, title in db.execute(select(DiTestCase.item_id, DiTestCase.title).where(DiTestCase.project_id == ws.id, DiTestCase.item_id.in_([i.id for i in items]))):
        have[cid].add(title)
    out, without = [], []
    for i in items:
        got = propose_cases(i, have[i.id])
        out += got
        if not got:
            without.append({"item_id": i.id, "item_key": i.key, "title": i.title})
    db.rollback()
    return {"cases": out, "without_criteria": without, "period": {"id": per.id, "name": per.name} if per else None}


class PickedCase(BaseModel):
    item_id: str
    title: str = Field(min_length=3, max_length=500)
    steps: str = Field(default="", max_length=20_000)
    expected: str = Field(default="", max_length=10_000)
    priority: str = Field(default="medium", pattern="^(low|medium|high|critical)$")


class ApplyIn(BaseModel):
    cases: list[PickedCase] = Field(min_length=1, max_length=500)


@project.post("/test-automation/generate/apply", status_code=201)
def apply_generated(ws_id: str, body: ApplyIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Saves the generated test cases a person picked, as manual cases linked to their item (a case with the same title on the same item
    is not added twice). Returns {saved: [...], already: n}."""
    ws = _gate(db, c, ws_id, actor, "qa_work", "save generated test cases", MODULE)
    saved, already = [], 0
    for x in body.cases:
        w.item(db, ws.id, x.item_id)
        if db.scalar(select(DiTestCase.id).where(DiTestCase.project_id == ws.id, DiTestCase.item_id == x.item_id, DiTestCase.title == x.title.strip())):
            already += 1
            continue
        tc = qa.save_case(db, ws.tenant_id, ws.id, actor, qa.CaseIn(title=x.title.strip(), item_id=x.item_id, kind="manual", priority=x.priority,
                                                                    steps=x.steps, expected=x.expected))
        saved.append(qa.case_view(tc))
    audit(db, "di.test_automation.generated", tenant_id=ws.tenant_id, workspace_id=ws.id, actor=actor, saved=len(saved), already=already)
    db.commit()
    return {"saved": saved, "already": already}


# ------------------------------------------------------------------ defect evidence

def _run(db: Session, project_id: str, run_id: str) -> DiTestRun:
    r = db.get(DiTestRun, run_id)
    if r is None or r.project_id != project_id:
        raise HTTPException(404, "Result not found.")
    return r


def _aware(x: datetime | None) -> datetime | None:
    return None if x is None else x if x.tzinfo else x.replace(tzinfo=timezone.utc)


def evidence_pack(db: Session, r: DiTestRun) -> dict:
    """Everything a developer needs about one automated result: the test, the error and an excerpt of the stack, the screenshot, trace,
    video and session links, browser and device, environment, the version deployed there when it ran, and the code changes merged (or
    commits pushed) for the story since the case last passed (or in the 14 days before, when it never passed), by the story keys they name."""
    tc = db.get(DiTestCase, r.case_id)
    item = db.get(DiWorkItem, tc.item_id) if tc and tc.item_id else None
    ev = dict(r.evidence or {})
    keys = [item.key] if item else insights.item_keys(tc.automation_ref if tc else "", tc.title if tc else "")
    last_pass = db.scalar(select(DiTestRun).where(DiTestRun.case_id == r.case_id, DiTestRun.result == "passed", DiTestRun.created_at < r.created_at)
                          .order_by(DiTestRun.created_at.desc()).limit(1))
    since = _aware(last_pass.created_at) if last_pass else _aware(r.created_at) - timedelta(days=14)
    until = _aware(r.created_at)
    changes = []
    for x in db.scalars(select(DiCodeChange).where(DiCodeChange.project_id == r.project_id).order_by(DiCodeChange.opened_at)):
        when = _when(x)
        if when is None or not (since < when <= until) or not set(keys) & set(x.item_keys or []):
            continue
        changes.append({"kind": x.kind.replace("_", " "), "ref": x.ref, "title": x.title, "author": x.author, "at": when.isoformat(), "url": x.url})
    dep = db.scalar(select(DiDeployment).where(DiDeployment.project_id == r.project_id, DiDeployment.environment == r.environment,
                                               DiDeployment.status == "succeeded", DiDeployment.deployed_at <= r.created_at)
                    .order_by(DiDeployment.deployed_at.desc()).limit(1))
    links = {k: ev[k] for k in ("screenshot", "trace", "video", "session", "build_url") if ev.get(k)}
    pack = {"run_id": r.id, "result": r.result, "executed_on": r.executed_on.isoformat(), "environment": r.environment, "source": r.source,
            "tool": TITLES.get(r.source, r.source), "run_ref": r.run_ref or "", "duration_ms": r.duration_ms, "defect_id": r.defect_id,
            "test": {"case_id": tc.id if tc else None, "key": tc.key if tc else "", "title": tc.title if tc else "", "ref": tc.automation_ref if tc else ""},
            "item": {"id": item.id, "key": item.key, "title": item.title} if item else None,
            "error": ev.get("error") or r.note or "", "stack": _clip(ev.get("stack"), STACK), "links": links,
            "browser": " ".join(x for x in (ev.get("browser"), ev.get("browser_version")) if x), "device": ev.get("device") or "", "os": ev.get("os") or "",
            "build": ev.get("build") or "", "flaky": bool(ev.get("flaky")), "retries": ev.get("retries"),
            "deployment": {"version": dep.version, "build_ref": dep.build_ref, "at": _aware(dep.deployed_at).isoformat()} if dep else None,
            "last_passed": last_pass.executed_on.isoformat() if last_pass else None, "code_changes": changes, "story_keys": keys}
    pack["markdown"] = pack_markdown(pack)
    return pack


def pack_markdown(p: dict) -> str:
    t = p["test"]
    out = [f"## {t['key']} {p['result']}: {t['title']}", "",
           f"- Test: `{t['ref']}` ({p['tool']})" if t["ref"] else f"- Test: {t['title']} ({p['tool']})",
           f"- Run: {p['run_ref'] or 'recorded by hand'}, {p['executed_on']}, environment {p['environment']}"
           + (f", {p['duration_ms']:g} ms" if p["duration_ms"] is not None else "")]
    if p["item"]:
        out.append(f"- Story: {p['item']['key']} {p['item']['title']}")
    if p["browser"] or p["device"] or p["os"]:
        out.append(f"- Browser/device: {', '.join(x for x in (p['browser'], p['device'], p['os']) if x)}")
    if p["deployment"]:
        d = p["deployment"]
        out.append(f"- Deployed in {p['environment']}: {d['version'] or 'a version'}" + (f" (build {d['build_ref']})" if d["build_ref"] else "") + f" at {d['at'][:16].replace('T', ' ')}")
    if p["build"]:
        out.append(f"- Build: {p['build']}")
    if p["flaky"]:
        out.append(f"- Passed only after {p['retries'] or 'a'} retry: possibly flaky.")
    out.append(f"- Last passed: {p['last_passed'] or 'never (as far as recorded)'}")
    if p["error"]:
        out += ["", "### Error", "", p["error"]]
    if p["stack"]:
        out += ["", "### Stack (excerpt)", "", "```", p["stack"], "```"]
    if p["links"]:
        out += ["", "### Evidence", ""] + [f"- {k}: {v}" for k, v in p["links"].items()]
    out += ["", "### Code changes since it last passed", ""]
    out += [f"- {c['kind']} {c['ref']}: {c['title']} ({c['author']}, {c['at'][:10]}){' ' + c['url'] if c['url'] else ''}" for c in p["code_changes"]] or \
        ["- none recorded for " + (", ".join(p["story_keys"]) or "this test (no story linked)")]
    return "\n".join(out)


@project.get("/test-automation/evidence/{run_id}")
def evidence(ws_id: str, run_id: str, db: Session = Depends(get_db), c: Container = Depends(get_container)):
    """The evidence pack of one test result (meant for a failed automated one): test, error, stack excerpt, screenshot/trace/video links,
    browser and device, environment and the version deployed there, and the code changes for its story since it last passed, with the
    same in Markdown. Read only."""
    ws = _see(db, c, ws_id, MODULE)
    return evidence_pack(db, _run(db, ws.id, run_id))


class DefectIn(BaseModel):
    priority: str = Field(default="high", pattern="^(low|medium|high|critical)$")


@project.post("/test-automation/evidence/{run_id}/defect", status_code=201)
def evidence_defect(ws_id: str, run_id: str, body: DefectIn, db: Session = Depends(get_db), c: Container = Depends(get_container), actor: str = Depends(get_actor)):
    """Raises a defect from a failed result, as recording a failed result with raise_defect does (a bug "<case> fails: <title>", under its
    story, in its release, linked to the result), with the evidence pack as its description. Refused when the result did not fail or has
    a defect already. Returns {defect: {id, key, title}, pack}."""
    ws = _gate(db, c, ws_id, actor, "qa_work", "raise defects", "qa")
    r = _run(db, ws.id, run_id)
    if r.result != "failed":
        raise HTTPException(409, "Only a failed result raises a defect.")
    if r.defect_id:
        raise HTTPException(409, "This result has a defect already.")
    pack = evidence_pack(db, r)
    bug = raise_defect(db, r, actor, pack["markdown"], body.priority)
    audit(db, "di.test_automation.defect", tenant_id=ws.tenant_id, workspace_id=ws.id, actor=actor, run=r.id, defect=bug.key)
    db.commit()
    return {"defect": {"id": bug.id, "key": bug.key, "title": bug.title}, "pack": {**pack, "defect_id": bug.id}}


def raise_defect(db: Session, r: DiTestRun, actor: str, description: str, priority: str = "high") -> DiWorkItem:
    """The defect of a failed result, made the way qa.record makes it when a failed result is recorded with raise_defect."""
    tc = db.get(DiTestCase, r.case_id)
    ws = db.get(Workspace, r.project_id)
    bug = DiWorkItem(tenant_id=r.tenant_id, project_id=r.project_id, key=w._next_key(db, r.tenant_id, r.project_id, ws.name), kind="bug",
                     title=f"{tc.key} fails: {tc.title}"[:500], description=description, status="todo", priority=priority, release_id=r.release_id,
                     created_by=actor, source_system="native", custom={"found_by_test": tc.key, "environment": r.environment, "test_run": r.id})
    if tc.item_id and (parent := db.get(DiWorkItem, tc.item_id)) and parent.kind in ("epic", "story", "requirement"):
        bug.parent_id = parent.id
        bug.quarter_id = parent.quarter_id
    db.add(bug)
    db.flush()
    r.defect_id = bug.id
    return bug


# ------------------------------------------------------------------ the insight

class Params(BaseModel):
    days: int = Field(default=14, ge=1, le=365, description="How many days back")
    environment: str = Field(default="", max_length=40, description="Only results of this environment")
    release_id: str | None = Field(default=None, description="Only results of this release")


def kind_of(source: str, ref: str, run_ref: str) -> str:
    """The type of an automated result: Regression when its test or run names regression; else UI for browser tools, API for Newman,
    Other for the rest (JUnit, TestNG, pytest)."""
    if re.search(r"regression", f"{ref} {run_ref}", re.I):
        return "Regression"
    return "UI" if source in UI_TOOLS else "API" if source == "newman" else "Other"


def normalise(msg: str) -> str:
    """An error message with what changes from run to run taken out (numbers, quoted values, addresses, ids), so equal failures group."""
    s = (msg or "").strip().split("\n")[0].lower()
    s = re.sub(r"https?://\S+", "<url>", s)
    s = re.sub(r"(['\"`]).*?\1", "<value>", s)
    s = re.sub(r"\b[0-9a-f]{8,}\b", "<id>", s)
    s = re.sub(r"\d+(\.\d+)?", "<n>", s)
    return re.sub(r"\s+", " ", s)[:160]


def _when(x: DiCodeChange) -> datetime | None:
    """When a code change reached the code: a pull request when it was merged, a commit when it was pushed."""
    return _aware(x.merged_at) if x.kind == "pull_request" else _aware(x.opened_at) if x.kind == "commit" else None


def _changes_between(changes: list[DiCodeChange], keys: set[str], a: datetime, b: datetime) -> int:
    """Code changes that reached the code after a and up to b, naming one of the keys (any change when there are no keys)."""
    return sum(1 for x in changes if (t := _when(x)) and a < t <= b and (not keys or keys & set(x.item_keys or [])))


def compute(ctx: Ctx, p: Params) -> Report:
    db, pid = ctx.db, ctx.project_id
    since = ctx.today - timedelta(days=p.days)
    envs = config.value(db, ctx.tenant_id, pid, "qa.environments")
    t_p95, t_err = config.value(db, ctx.tenant_id, pid, "testing.load_p95_ms"), config.value(db, ctx.tenant_id, pid, "testing.load_error_rate")
    options = {"days": [{"value": d, "label": f"Last {d} days"} for d in (7, 14, 30, 90)],
               "environment": [{"value": "", "label": "All environments"}] + [{"value": e, "label": e} for e in envs],
               "release_id": [{"value": "", "label": "All releases"}] + insights.period_options(db, pid, ("release",))}
    scope = {"days": p.days, "environment": p.environment or "all"}
    if p.release_id:
        rel = db.get(DiPeriod, p.release_id)
        if rel is None or rel.project_id != pid:
            raise HTTPException(404, "Release not found.")
        scope["release"] = rel.name

    cases = {c.id: c for c in db.scalars(select(DiTestCase).where(DiTestCase.project_id == pid))}
    q = select(DiTestRun).where(DiTestRun.project_id == pid, DiTestRun.source.in_(AUTOMATED))
    if p.environment:
        q = q.where(DiTestRun.environment == p.environment)
    if p.release_id:
        q = q.where(DiTestRun.release_id == p.release_id)
    every = list(db.scalars(q.order_by(DiTestRun.executed_on, DiTestRun.created_at)))
    runs = [r for r in every if r.executed_on >= since]
    lq = select(DiLoadResult).where(DiLoadResult.project_id == pid)
    if p.environment:
        lq = lq.where(DiLoadResult.environment == p.environment)
    if p.release_id:
        lq = lq.where(DiLoadResult.release_id == p.release_id)
    loads = [x for x in db.scalars(lq.order_by(DiLoadResult.created_at)) if _aware(x.created_at).date() >= since]
    items = {i.id: i for i in db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == pid))}
    changes = list(db.scalars(select(DiCodeChange).where(DiCodeChange.project_id == pid, DiCodeChange.kind.in_(("pull_request", "commit")))))
    if not runs and not loads:
        return Report(summary=f"No automated test results in the last {p.days} days. Upload a Playwright, Cypress, Newman, JUnit, TestNG or BrowserStack "
                              "report, or a JMeter or k6 load test, below; or pull the BrowserStack connector.", scope=scope, options=options, records=0,
                      notes=["Nothing to go on: no automated results in the window."])

    counted = [r for r in runs if r.result in ("passed", "failed")]
    passed = sum(1 for r in counted if r.result == "passed")
    rate = insights.ratio(passed, len(counted))
    durs = [r.duration_ms for r in runs if r.duration_ms is not None]
    link = lambda r: f"#ws-{pid}/delivery/engineering/evidence/{r.id}"  # noqa: E731

    def case_row(r: DiTestRun, **more) -> dict:
        c = cases.get(r.case_id)
        it = items.get(c.item_id) if c and c.item_id else None
        return {"case": c.key if c else "", "title": c.title if c else "", "ref": c.automation_ref if c else "", "story": it.key if it else "",
                "tool": TITLES.get(r.source, r.source), "on": r.executed_on.isoformat(), "environment": r.environment, **more}

    # flaky: passed on a retry, or failed then passed on the same day or in the same run with no code change in between
    by_case: dict[str, list[DiTestRun]] = defaultdict(list)
    for r in every:
        by_case[r.case_id].append(r)
    flaky: dict[str, dict] = {}
    for cid, xs in by_case.items():
        c = cases.get(cid)
        keys = {items[c.item_id].key} if c and c.item_id and c.item_id in items else set(insights.item_keys(c.automation_ref if c else ""))
        for n, r in enumerate(xs):
            if r.executed_on < since or r.result != "passed":
                continue
            why = ""
            if (r.evidence or {}).get("flaky"):
                why = f"passed after {(r.evidence or {}).get('retries') or 'a'} retry"
            else:
                prev = next((x for x in reversed(xs[:n]) if x.result in ("passed", "failed")), None)
                if prev is not None and prev.result == "failed" and (prev.executed_on == r.executed_on or (prev.run_ref and prev.run_ref == r.run_ref)) \
                        and not _changes_between(changes, keys, _aware(prev.created_at), _aware(r.created_at)):
                    why = "failed, then passed the same day with no code change"
            if why:
                row = flaky.setdefault(cid, case_row(r, times=0, why=why, run_id=r.id))
                row["times"] += 1
    # regressions: the latest result failed and the one before it passed
    regressions, last_fail = [], {}
    for cid, xs in by_case.items():
        xs2 = [x for x in xs if x.result in ("passed", "failed")]
        if not xs2:
            continue
        last = xs2[-1]
        if last.executed_on >= since and last.result == "failed":
            last_fail[cid] = last
            if len(xs2) >= 2 and xs2[-2].result == "passed":
                c = cases.get(cid)
                keys = {items[c.item_id].key} if c and c.item_id and c.item_id in items else set(insights.item_keys(c.automation_ref if c else ""))
                n_changes = _changes_between(changes, keys, _aware(xs2[-2].created_at), _aware(last.created_at)) if keys else 0
                regressions.append(case_row(last, passed_on=xs2[-2].executed_on.isoformat(), error=(last.evidence or {}).get("error") or last.note,
                                            changes=n_changes, evidence=link(last)))

    # automation coverage of the running sprint
    from app.delivery import test_progress
    sprint = test_progress.active_sprint(db, pid, ctx.today)
    cover, cov_inputs = None, {}
    if sprint:
        ids = {i.id for i in items.values() if i.period_id == sprint.id and not i.archived}
        ids |= {i.id for i in items.values() if i.parent_id in ids and not i.archived}
        linked = [c for c in cases.values() if c.item_id in ids and not c.archived]
        auto = sum(1 for c in linked if c.kind == "automated")
        cover = insights.ratio(auto, len(linked))
        cov_inputs = {"sprint": sprint.name, "automated": auto, "cases": len(linked)}

    # load: the latest run
    by_run: dict[str, list[DiLoadResult]] = defaultdict(list)
    for x in loads:
        by_run[x.run_ref].append(x)
    latest_load = by_run[loads[-1].run_ref] if loads else []
    worst = max((x.p95_ms for x in latest_load if x.p95_ms is not None), default=None)
    load_bad = [x for x in latest_load if load_state(x, t_p95, t_err) != "ok"]

    # sections
    tool_rows = []
    for src, xs in sorted(Counter(r.source for r in runs).items()):
        sub = [r for r in runs if r.source == src]
        cn = [r for r in sub if r.result in ("passed", "failed")]
        ds = [r.duration_ms for r in sub if r.duration_ms is not None]
        tool_rows.append({"tool": TITLES.get(src, src), "results": len(sub), "passed": sum(1 for r in sub if r.result == "passed"),
                          "failed": sum(1 for r in sub if r.result == "failed"), "skipped": sum(1 for r in sub if r.result in ("skipped", "blocked")),
                          "rate": insights.ratio(sum(1 for r in cn if r.result == "passed"), len(cn)), "mean_ms": round(sum(ds) / len(ds), 1) if ds else None})
    type_rows = []
    kinds: dict[str, list[DiTestRun]] = defaultdict(list)
    for r in runs:
        c = cases.get(r.case_id)
        kinds[kind_of(r.source, c.automation_ref if c else "", r.run_ref or "")].append(r)
    for k in ("UI", "API", "Regression", "Other"):
        sub = kinds.get(k) or []
        if sub:
            cn = [r for r in sub if r.result in ("passed", "failed")]
            type_rows.append({"type": k, "results": len(sub), "passed": sum(1 for r in cn if r.result == "passed"), "failed": sum(1 for r in cn if r.result == "failed"),
                              "rate": insights.ratio(sum(1 for r in cn if r.result == "passed"), len(cn))})
    if loads:
        type_rows.append({"type": "Load", "results": sum(x.samples for x in loads), "passed": sum(x.samples - x.errors for x in loads),
                          "failed": sum(x.errors for x in loads), "rate": insights.ratio(sum(x.samples - x.errors for x in loads), sum(x.samples for x in loads))})

    fails_in_window = [r for r in runs if r.result == "failed"]
    clusters: dict[str, list[DiTestRun]] = defaultdict(list)
    for r in last_fail.values():
        clusters[normalise((r.evidence or {}).get("error") or r.note) or "(no message)"].append(r)
    cluster_rows = [{"error": k, "tests": len(v), "cases": [cases[r.case_id].key for r in v if r.case_id in cases][:20],
                     "tools": sorted({TITLES.get(r.source, r.source) for r in v}), "example": link(v[0])}
                    for k, v in sorted(clusters.items(), key=lambda kv: -len(kv[1]))][:20]

    slow: dict[str, list[float]] = defaultdict(list)
    for r in runs:
        if r.duration_ms is not None:
            slow[r.case_id].append(r.duration_ms)
    slow_rows = []
    for cid, ds in sorted(slow.items(), key=lambda kv: -sum(kv[1]) / len(kv[1]))[:10]:
        last = by_case[cid][-1]
        slow_rows.append(case_row(last, mean_ms=round(sum(ds) / len(ds), 1), max_ms=max(ds), runs=len(ds)))

    ui: dict[tuple, list[DiTestRun]] = defaultdict(list)
    for r in runs:
        ev = r.evidence or {}
        if ev.get("browser") or ev.get("device"):
            ui[(ev.get("browser") or "", ev.get("device") or "", ev.get("os") or "")].append(r)
    ui_rows = []
    for (br, dev, os_), xs in sorted(ui.items()):
        cn = [r for r in xs if r.result in ("passed", "failed")]
        ui_rows.append({"browser": br, "device": dev or "desktop", "os": os_, "tools": sorted({TITLES.get(r.source, r.source) for r in xs}), "results": len(xs),
                        "failed": sum(1 for r in cn if r.result == "failed"), "rate": insights.ratio(sum(1 for r in cn if r.result == "passed"), len(cn))})

    api_last: dict[str, DiTestRun] = {}
    for r in runs:
        if r.source == "newman":
            api_last[r.case_id] = r
    api_rows = [case_row(r, request=(r.evidence or {}).get("request", ""), status_code=(r.evidence or {}).get("status_code"), ms=r.duration_ms,
                         result=r.result, failed_assertions=(r.evidence or {}).get("failed_assertions") or [], evidence=link(r) if r.result == "failed" else "")
                for r in api_last.values()]

    load_rows = []
    for ref, xs in list(by_run.items())[-5:][::-1]:
        for x in xs:
            load_rows.append({"run": ref, "tool": TITLES.get(x.tool, x.tool), "environment": x.environment, "label": x.label, "samples": x.samples,
                              "error_rate": insights.ratio(x.errors, x.samples), "mean_ms": x.mean_ms, "p95_ms": x.p95_ms, "p99_ms": x.p99_ms,
                              "throughput": x.throughput, "target_ms": t_p95, "state": load_state(x, t_p95, t_err)})

    no_defect = [case_row(r, error=(r.evidence or {}).get("error") or r.note, evidence=link(r)) for r in last_fail.values() if not r.defect_id]

    tiles = [
        Tile(key="results", label="Automated results", value=len(runs), hint=f"last {p.days} days; {len({r.run_ref for r in runs if r.run_ref})} run(s)",
             formula="test results recorded from automation tools (Playwright, Cypress, Selenium, JUnit, TestNG, pytest, Newman, BrowserStack) in the window"),
        Tile(key="pass_rate", label="Pass rate", value=rate, format="pct", tone="" if rate is None else "good" if rate >= 0.95 else "warn" if rate >= 0.8 else "bad",
             hint=f"{passed} of {len(counted)}", formula="automated results passed ÷ results passed or failed in the window"),
        Tile(key="flaky", label="Flaky tests", value=len(flaky), tone="warn" if flaky else "good",
             formula="tests that passed on a retry, or failed and then passed on the same day or in the same run with no code change for their story in between"),
        Tile(key="regressions", label="Regressions", value=len(regressions), tone="bad" if regressions else "good",
             formula="tests whose latest result failed and whose result before it passed"),
        Tile(key="coverage", label="Automation coverage", value=cover, format="pct", inputs=cov_inputs,
             tone="" if cover is None else "good" if cover >= 0.7 else "warn" if cover >= 0.4 else "bad",
             hint=f"{cov_inputs.get('automated', 0)} of {cov_inputs.get('cases', 0)} cases of {cov_inputs['sprint']}" if cov_inputs else "no running sprint",
             formula="automated test cases ÷ test cases linked to the items of the running sprint (and their children)"),
        Tile(key="mean_ms", label="Mean test duration (ms)", value=round(sum(durs) / len(durs), 1) if durs else None, hint=f"of {len(durs)} timed results",
             formula="mean of the durations the reports give"),
        Tile(key="load_p95", label="Load p95 (ms)", value=worst, tone="" if worst is None else "bad" if load_bad else "good",
             hint=f"target {t_p95:g} ms; {len(load_bad)} label(s) over" if latest_load else "no load test in the window",
             formula="the highest 95th percentile response time of any label in the latest load test run, against testing.load_p95_ms",
             inputs={"target_ms": t_p95, "error_rate": t_err}),
    ]
    findings = [Note(statement=f"Regression: {x['case']} ({x['title']}) passed on {x['passed_on']} and fails now"
                               + (f", after {x['changes']} code change(s) for {x['story']}." if x["changes"] else "."), severity="problem",
                     ref=f"test_case:{x['case']}", ref_text=x["ref"] or x["title"]) for x in regressions[:5]]
    findings += [Note(statement=f"Flaky: {x['case']} ({x['title']}) {x['why']}.", severity="warning", ref=f"test_case:{x['case']}", ref_text=x["ref"])
                 for x in list(flaky.values())[:5]]
    findings += [Note(statement=f"Load test: {x.label} p95 {x.p95_ms:g} ms against {t_p95:g} ms" if x.p95_ms and x.p95_ms > t_p95 else
                      f"Load test: {x.label} failed {x.errors} of {x.samples} samples", severity="problem", ref=f"load_result:{x.id}", ref_text=x.run_ref)
                 for x in load_bad[:5]]
    findings += [Note(statement=f"{len(cl)} tests fail with the same error: {k}", severity="warning") for k, cl in clusters.items() if len(cl) >= 2][:3]
    if no_defect:
        findings.append(Note(statement=f"{len(no_defect)} failing automated test(s) have no defect yet.", severity="info"))
    proposals = []
    if no_defect:
        proposals.append(insights.Proposal(action="advice", title=f"Raise defects with evidence for {len(no_defect)} failing test(s)",
                                           summary="Their latest result failed and no defect is linked: " + "; ".join(f"{x['case']} {x['title']}" for x in no_defect[:10])
                                                   + ". Open each evidence pack and raise the defect from it.",
                                           payload={"runs": [x["evidence"].rsplit("/", 1)[-1] for x in no_defect]},
                                           evidence=[insights.Evidence(ref=f"test_case:{x['case']}", text=x["error"][:200] or x["title"]) for x in no_defect[:10]], risk="low"))
    if flaky:
        proposals.append(insights.Proposal(action="advice", title=f"Quarantine and fix {len(flaky)} flaky test(s)",
                                           summary="They pass and fail without a code change, so their failures stop meaning anything: "
                                                   + "; ".join(f"{x['case']} {x['title']}" for x in list(flaky.values())[:10])
                                                   + ". Move them out of the gating suite until they are stable.",
                                           payload={"cases": [x["case"] for x in flaky.values()]},
                                           evidence=[insights.Evidence(ref=f"test_case:{x['case']}", text=x["why"]) for x in list(flaky.values())[:10]], risk="low"))
    if regressions:
        proposals.append(insights.Proposal(action="advice", title=f"Look at {len(regressions)} regression(s)",
                                           summary="These tests passed before and fail now: " + "; ".join(f"{x['case']} {x['title']}" for x in regressions[:10])
                                                   + ". Check the code changes since they last passed (in each evidence pack).",
                                           payload={"cases": [x["case"] for x in regressions]},
                                           evidence=[insights.Evidence(ref=f"test_case:{x['case']}", text=x["error"][:200] or x["title"]) for x in regressions[:10]], risk="low"))
    notes = []
    if any(not r.duration_ms for r in runs):
        notes.append("Results from JUnit reports of the Quality page or from CI carry no duration or evidence; upload the tool's own report for those.")
    if cover is None and sprint:
        notes.append(f"No test cases are linked to the items of {sprint.name}, so automation coverage cannot be worked out.")
    summary = (f"{len(runs)} automated result(s) in the last {p.days} days" + (f", {insights.pct(rate)} passed" if rate is not None else "")
               + f"; {len(regressions)} regression(s), {len(flaky)} flaky test(s), {len(no_defect)} failing without a defect."
               + (f" Latest load test: p95 {worst:g} ms against {t_p95:g} ms." if worst is not None else ""))
    evid = Col(key="evidence", label="Evidence", format="link")
    base_cols = [Col(key="case", label="Case"), Col(key="title", label="Test"), Col(key="story", label="Story"), Col(key="tool", label="Tool")]
    sections = [
        Section(key="by_tool", title="By tool", ask=r"by tool|playwright|cypress|selenium|newman|junit|testng", columns=[
            Col(key="tool", label="Tool"), Col(key="results", label="Results", format="num"), Col(key="passed", label="Passed", format="num"),
            Col(key="failed", label="Failed", format="num"), Col(key="skipped", label="Skipped", format="num"), Col(key="rate", label="Pass rate", format="pct"),
            Col(key="mean_ms", label="Mean ms", format="num")], rows=tool_rows),
        Section(key="by_type", title="By type", description="UI (browser tools), API (Newman), regression (named so) and load (samples of the load tests).",
                ask=r"by type|\bui\b|\bapi\b", columns=[Col(key="type", label="Type"), Col(key="results", label="Results", format="num"),
                                                     Col(key="passed", label="Passed", format="num"), Col(key="failed", label="Failed", format="num"),
                                                     Col(key="rate", label="Pass rate", format="pct")], rows=type_rows),
        Section(key="regressions", title="Regressions", description="Passed in their previous run, fail now.", ask=r"regress",
                columns=[*base_cols, Col(key="passed_on", label="Last passed", format="date"), Col(key="on", label="Failed", format="date"),
                         Col(key="error", label="Error"), Col(key="changes", label="Code changes since", format="num"), evid], rows=regressions, empty="No regressions."),
        Section(key="flaky", title="Flaky tests", ask=r"flak", columns=[*base_cols, Col(key="why", label="Why"), Col(key="times", label="Times", format="num"),
                                                                       Col(key="on", label="Last", format="date")], rows=list(flaky.values()), empty="No flaky tests."),
        Section(key="clusters", title="Failure clusters", description="Tests whose latest result failed, grouped by their error with numbers and values taken out.",
                ask=r"cluster|same error|common (error|failure)", columns=[Col(key="error", label="Error"), Col(key="tests", label="Tests", format="num"),
                                                                       Col(key="cases", label="Cases", format="list"), Col(key="tools", label="Tools", format="list"),
                                                                       Col(key="example", label="Example", format="link")], rows=cluster_rows, empty="Nothing fails."),
        Section(key="slowest", title="Slowest tests", ask=r"slow", columns=[*base_cols, Col(key="mean_ms", label="Mean ms", format="num"),
                                                                           Col(key="max_ms", label="Max ms", format="num"), Col(key="runs", label="Runs", format="num")],
                rows=slow_rows, empty="No durations in the window."),
        Section(key="ui", title="UI validation by browser and device", description="BrowserStack sessions and Playwright projects.",
                ask=r"browser|device|browserstack|ui validation|mobile", columns=[
                    Col(key="browser", label="Browser"), Col(key="device", label="Device"), Col(key="os", label="OS"), Col(key="tools", label="Tools", format="list"),
                    Col(key="results", label="Results", format="num"), Col(key="failed", label="Failed", format="num"), Col(key="rate", label="Pass rate", format="pct")],
                rows=ui_rows, empty="No results name a browser or device."),
        Section(key="api", title="API tests (Newman)", description="The latest result of each request of the Postman collections.",
                ask=r"\bapi\b|newman|postman|contract", columns=[
                    Col(key="title", label="Request"), Col(key="request", label="Call"), Col(key="status_code", label="Status"), Col(key="ms", label="ms", format="num"),
                    Col(key="result", label="Result", format="status"), Col(key="failed_assertions", label="Failed assertions", format="list"), evid],
                rows=api_rows, empty="No Newman results in the window."),
        Section(key="load", title="Load tests", description=f"The latest load runs per label, against p95 {t_p95:g} ms and {insights.pct(t_err)} errors "
                                                            "(settings testing.load_p95_ms and testing.load_error_rate).",
                ask=r"load|performance|jmeter|k6|p95|throughput", columns=[
                    Col(key="run", label="Run"), Col(key="label", label="Label"), Col(key="environment", label="Environment"), Col(key="samples", label="Samples", format="num"),
                    Col(key="error_rate", label="Errors", format="pct"), Col(key="mean_ms", label="Mean ms", format="num"), Col(key="p95_ms", label="p95 ms", format="num"),
                    Col(key="p99_ms", label="p99 ms", format="num"), Col(key="throughput", label="Per second", format="num"), Col(key="state", label="State", format="status")],
                rows=load_rows, empty="No load tests in the window."),
        Section(key="no_defect", title="Failing without a defect", description="Open the evidence pack to raise the defect with everything attached.",
                ask=r"defect|evidence|without a (bug|defect)", columns=[*base_cols, Col(key="on", label="Failed", format="date"), Col(key="error", label="Error"), evid],
                rows=no_defect, empty="Every failing test has a defect."),
    ]
    return Report(summary=summary, scope=scope, tiles=tiles, sections=sections, findings=findings, notes=notes, records=len(runs) + len(loads),
                  options=options, proposals=proposals)


INSIGHT = insights.register(insights.Insight(
    key="test_automation", title="Test automation intelligence", module=MODULE, tab="engineering", order=55, group="tests", Params=Params, compute=compute,
    description="Test Automation Intelligence: results of Playwright, Cypress, Selenium, Newman, BrowserStack and load tests: regressions, flaky tests, "
                "failure clusters, coverage and defect evidence.",
    how=["Reads the automated test results (uploaded reports, the BrowserStack connector, JUnit reports from CI) and the load test results of the window.",
         "Counts the results and the pass rate per tool and per type (UI, API, regression, load), and the mean duration the reports give.",
         "Finds regressions (the latest result failed, the one before passed) and flaky tests (passed on a retry, or failed then passed on the same "
         "day or run with no code change for the story in between).",
         "Groups failures by their error message with numbers and values taken out, lists the slowest tests, the results per browser and device, "
         "and the Newman requests with their status and failed assertions.",
         "Compares each load test label with testing.load_p95_ms and testing.load_error_rate, and works out automation coverage: automated cases ÷ "
         "cases linked to the running sprint.",
         "Lists failing tests without a defect, each with a link to its evidence pack (error, stack, screenshot, trace, video, browser, build and "
         "the code changes since it last passed), from which a person raises the defect."],
    runs=["By hand on Engineering → Test automation", "From the assistant (“which tests are flaky?”, “how did the load test do?”)",
          "As an agent in workflows or on a schedule", "Through MCP as delivery_test_automation"],
    proposes="Advice (into Decisions, with propose=true): raise defects with evidence for failing tests; quarantine flaky tests; look at regressions.",
    phrases=(r"\bflaky tests?\b", r"\btests? (are|is|were|was) flaky\b", r"\bregressions\b", r"\b(new|any|which) regressions?\b", r"\bload tests?\b", r"\bperformance tests?\b", r"\bjmeter\b", r"\bk6\b",
             r"\bplaywright\b", r"\bcypress\b", r"\bnewman\b", r"\bbrowserstack\b", r"\btest automation\b", r"\bautomation coverage\b",
             r"\bdefect evidence\b", r"\bautomated tests?\b.*\b(no|without a) (defects?|bugs?)\b", r"\bevidence pack\b", r"\bfailure clusters?\b", r"\bslowest tests?\b", r"\bp95\b.*\b(load|test)\b"),
    examples=("Which tests are flaky?", "Are there any new regressions?", "How did the last load test do?", "Show the Playwright results by browser.",
              "What is our automation coverage this sprint?", "Which failing automated tests have no defect yet?", "Show the Newman API test results."),
    suggestions=("Which tests are flaky?", "Are there any new regressions?"), weight=1.4))


# ------------------------------------------------------------------ the connector "BrowserStack"

def _apply_browserstack(db: Session, tenant_id: str, project_id: str, actor: str, source, data: dict, mock: bool) -> dict:
    cfg = (source.defaults or {}).get("connector") or {}
    build = (data.get("build") or {}).get("hashed_id") or cfg.get("build") or "latest"
    results = parse_browserstack(data.get("sessions") or [])
    if not results:
        return {"summary": "The build has no finished sessions.", "counts": {}, "notes": []}
    started = parse_time(next((s.get("created_at") for s in data.get("sessions") or [] if s.get("created_at")), None))
    env = cfg.get("environment") or "qa"
    try:
        out = apply_results(db, tenant_id, project_id, actor, {"tool": "browserstack", "results": results, "load": [], "started": started},
                            f"browserstack:{build}", env, None, write=True)
    except HTTPException as e:
        return {"summary": str(e.detail), "counts": {}, "notes": [str(e.detail)]}
    cn = out["counts"]
    audit(db, "di.test_automation.pulled", tenant_id=tenant_id, workspace_id=project_id, actor=actor, source=source.id, build=build, mock=mock,
          **{k.replace(" ", "_"): v for k, v in cn.items()})
    new = cn.get("new case", 0) + cn.get("result", 0)
    return {"summary": f"{new} BrowserStack session result(s) recorded ({cn.get('failed', 0)} failed), {cn.get('recorded already', 0)} recorded already.",
            "counts": cn, "notes": []}


connectors.register_kind(connectors.Kind(
    kind="browserstack", title="BrowserStack", tool="browserstack.sessions", brings="test results", integration="browserstack",
    args=lambda cfg: {"limit": 100, **({"build": cfg["build"]} if cfg.get("build") else {})},
    count=lambda d: len(d.get("sessions") or []), apply=_apply_browserstack,
    hint="The sessions of the latest (or a named) BrowserStack Automate build, as automated test results per browser and device. "
         "Uses the server's BROWSERSTACK_USERNAME and BROWSERSTACK_ACCESS_KEY.",
    fields={"build": "build id (optional; empty: the latest build)", "environment": "environment the build tested, e.g. qa (optional)"}))


# ------------------------------------------------------------------ demonstration data

def _pw_report(stories: list[str], fail_checkout: bool) -> dict:
    """A small Playwright JSON report: sign-in passes, search passed only on a retry (flaky), checkout fails when asked (a regression)."""
    def test(project: str, tries: list[tuple[str, int, str]]) -> dict:
        return {"projectName": project, "expectedStatus": "passed", "status": "expected",
                "results": [{"status": st, "duration": ms, "retry": n, **({"error": {"message": err, "stack": f"Error: {err}\n    at tests/{project}.spec.ts:42:7"}} if err else {}),
                             "attachments": [{"name": "screenshot", "contentType": "image/png", "path": f"test-results/{project}-{n}/failed.png"},
                                             {"name": "trace", "contentType": "application/zip", "path": f"test-results/{project}-{n}/trace.zip"}] if err else []}
                            for n, (st, ms, err) in enumerate(tries)]}
    s1, s2, s3 = (stories + stories + stories)[:3]
    checkout = [("failed", 5400, "Timed out 5000ms waiting for getByText('Payment confirmed')")] if fail_checkout else [("passed", 3100, "")]
    return {"config": {}, "stats": {"expected": 3}, "suites": [{"title": "web.spec.ts", "file": "web.spec.ts", "specs": [
        {"title": f"{s1} signs in with email and password", "file": "web.spec.ts", "tests": [test("chromium", [("passed", 1800, "")]), test("firefox", [("passed", 2100, "")])]},
        {"title": f"{s2} finds a course by title", "file": "web.spec.ts",
         "tests": [test("chromium", [("failed", 2600, "locator.click: element is not attached to the DOM"), ("passed", 1500, "")])]},
        {"title": f"{s3} pays with a saved card", "file": "web.spec.ts", "tests": [test("chromium", checkout)]}]}]}


def _newman_report(stories: list[str]) -> dict:
    s1 = stories[0] if stories else ""
    ex = lambda name, method, path, code, ms, fail="": {  # noqa: E731
        "item": {"name": name}, "request": {"method": method, "url": {"protocol": "https", "host": ["api", "example", "invalid"], "path": path.split("/")}},
        "response": {"code": code, "responseTime": ms},
        "assertions": [{"assertion": "Status code is 200", **({"error": {"name": "AssertionError", "message": fail}} if fail else {})}, {"assertion": "Body matches the schema"}]}
    return {"collection": {"info": {"name": "Learning portal API"}}, "run": {"executions": [
        ex(f"{s1} GET course".strip(), "GET", "v1/courses/12", 200, 140), ex("POST enrolment", "POST", "v1/enrolments", 201, 220),
        ex("GET certificate", "GET", "v1/certificates/7", 500, 910, "expected response to have status code 200 but got 500")]}}


def _jtl(start_ms: int) -> str:
    rows = ["timeStamp,elapsed,label,responseCode,responseMessage,threadName,success,bytes"]
    for n in range(200):
        for label, base, spread, fail_every in (("GET /courses", 180, 400, 0), ("POST /enrolments", 420, 1500, 40)):
            el = base + (n * 37) % spread
            ok = not (fail_every and n % fail_every == 0)
            rows.append(f"{start_ms + n * 250},{el},{label},{'200' if ok else '500'},{'OK' if ok else 'Server Error'},Users 1-{n % 10},{'true' if ok else 'false'},512")
    return "\n".join(rows) + "\n"


def demo(db: Session, tenant_id: str, project_id: str, actor: str = "demo") -> dict:
    """Adds demonstration automated results: two Playwright runs (yesterday all well; today a flaky test passed on a retry and a
    regression in checkout), a Newman run with a failing request, BrowserStack sessions on two devices and a JMeter load test, naming
    the project's own stories. Does nothing when the project has demonstration results already."""
    from app.tools import eng_tests as tools
    if db.scalar(select(DiTestRun.id).where(DiTestRun.project_id == project_id, DiTestRun.run_ref.like("demo:%")).limit(1)):
        return {"added": 0, "note": "The project has demonstration test automation results already."}
    envs = config.value(db, tenant_id, project_id, "qa.environments")
    env = "qa" if "qa" in envs else envs[0]
    items = list(db.scalars(select(DiWorkItem).where(DiWorkItem.project_id == project_id, DiWorkItem.archived.is_(False), DiWorkItem.kind.in_(("story", "requirement")))
                            .order_by(DiWorkItem.created_at, DiWorkItem.key)))
    stories = [i.key for i in items[:3]]
    today = date.today()
    added = 0
    plan = [(today - timedelta(days=1), "demo:playwright:yesterday", {"tool": "playwright", "results": parse_playwright(_pw_report(stories, False)), "load": []}),
            (today, "demo:playwright:today", {"tool": "playwright", "results": parse_playwright(_pw_report(stories, True)), "load": []}),
            (today, "demo:newman:today", {"tool": "newman", "results": parse_newman(_newman_report(stories)), "load": []}),
            (today, "demo:browserstack:demo-build-42", {"tool": "browserstack", "results": parse_browserstack(tools._sessions({})["sessions"]), "load": []})]
    start = int(datetime.combine(today, datetime.min.time(), tzinfo=timezone.utc).timestamp() * 1000) + 9 * 3600 * 1000
    plan.append((today, "demo:jmeter:today", {"tool": "jmeter", "results": [], "load": parse_jtl_csv(_jtl(start))}))
    for day, ref, parsed in plan:
        out = apply_results(db, tenant_id, project_id, actor, {**parsed, "started": None}, ref, env, None, write=True, day=day)
        added += sum(1 for r in out["rows"] if r["status"] != "recorded already") + sum(1 for r in out["load"] if r["status"] == "new")
    audit(db, "di.test_automation.demo", tenant_id=tenant_id, workspace_id=project_id, actor=actor, added=added)
    db.flush()
    return {"added": added}
