"""Test automation intelligence (app/delivery/intel/eng_tests.py): the parsers of every report format, the upload preview and record,
the QA status counting what was recorded, test case generation, the evidence pack and its defect, the insight's figures, the
BrowserStack connector in mock mode, the demonstration data and the permissions."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app.delivery.intel import eng_tests as et
from app.delivery.models import DiCodeChange, DiDeployment, DiLoadResult, DiTestCase, DiTestRun, DiWorkItem
from app.models import Workspace
from tests.test_delivery_foundation import DEV, PM, di, post  # noqa: F401  (di is a fixture)
from tests.test_delivery_hierarchy import get, item
from tests.test_delivery_phases import QA, b64, ph  # noqa: F401  (ph is a fixture)

VIEWER = "vic"
TODAY = date.today()
YESTERDAY = TODAY - timedelta(days=1)


@pytest.fixture
def ta(ph):  # noqa: F811
    d = ph
    assert d.client.put(f"/api/workspaces/{d.ws}/members", json={"user": VIEWER, "display_name": VIEWER, "roles": ["read_only"]}).status_code == 200
    r = d.client.put(f"{d.base}/config/module.test_automation.enabled", json={"value": True})
    assert r.status_code == 200, r.text
    return d


def tiles(rep) -> dict:
    return {t["key"]: t["value"] for t in rep["tiles"]}


def section(rep, key) -> list[dict]:
    return next(s for s in rep["sections"] if s["key"] == key)["rows"]


def ins(d, **params):
    r = d.client.get(f"{d.base}/insights/test_automation", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def upload(d, name, content, apply=False, user=QA, status=200, **kw):
    text = content if isinstance(content, str) else json.dumps(content)
    r = d.client.post(f"{d.base}/test-automation/upload", json={"file_name": name, "content_base64": b64(text), "apply": apply, **kw}, headers={"X-User": user})
    assert r.status_code == status, r.text
    return r.json()


# ------------------------------------------------------------------ sample reports (small, inline)

def playwright(day: date, checkout_fails: bool, key: str = "") -> dict:
    def t(project, tries):
        return {"projectName": project, "expectedStatus": "passed", "status": "expected", "results": [
            {"status": st, "duration": ms, "retry": n, **({"error": {"message": err, "stack": "Error: " + err + "\n    at web.spec.ts:9:3"}} if err else {}),
             "attachments": ([{"name": "screenshot", "contentType": "image/png", "path": f"shots/{n}.png"}, {"name": "trace", "contentType": "application/zip", "path": f"traces/{n}.zip"},
                              {"name": "video", "contentType": "video/webm", "path": f"videos/{n}.webm"}] if err else [])}
            for n, (st, ms, err) in enumerate(tries)]}
    checkout = [("failed", 5000, "Timed out 5000ms waiting for getByText('Paid 12')")] if checkout_fails else [("passed", 3000, "")]
    return {"config": {}, "stats": {"startTime": f"{day.isoformat()}T09:00:00.000Z", "expected": 3}, "suites": [
        {"title": "web.spec.ts", "file": "web.spec.ts", "specs": [], "suites": [{"title": "shop", "file": "web.spec.ts", "specs": [
            {"title": f"{key} signs in".strip(), "file": "web.spec.ts", "tests": [t("chromium", [("passed", 1000, "")]), t("firefox", [("passed", 1200, "")])]},
            {"title": "searches", "file": "web.spec.ts", "tests": [t("chromium", [("failed", 900, "element detached"), ("passed", 800, "")])]},
            {"title": f"{key} checks out".strip(), "file": "web.spec.ts", "tests": [t("chromium", checkout)]}]}]}]}


CYPRESS = {"stats": {"start": "2026-12-20T10:00:00.000Z", "passPercent": 50}, "results": [{"file": "cypress/e2e/cart.cy.js", "title": "", "tests": [], "suites": [
    {"title": "Cart", "tests": [
        {"title": "adds an item", "fullTitle": "Cart adds an item", "state": "passed", "duration": 640, "err": {}},
        {"title": "removes an item", "fullTitle": "Cart removes an item", "state": "failed", "duration": 4100,
         "err": {"message": "AssertionError: expected 2 to equal 1", "estack": "AssertionError: expected 2 to equal 1\n at cart.cy.js:20"},
         "context": json.dumps([{"title": "screenshot", "value": "screenshots/cart -- removes an item (failed).png"}, "videos/cart.cy.js.mp4"])},
        {"title": "applies a coupon", "state": "pending", "duration": 0}], "suites": []}]}]}

NEWMAN = {"collection": {"info": {"name": "Shop API"}}, "run": {"timings": {"started": int(datetime.now(timezone.utc).timestamp() * 1000) - 3_600_000}, "executions": [
    {"item": {"name": "GET product"}, "request": {"method": "GET", "url": {"protocol": "https", "host": ["api", "shop", "invalid"], "path": ["products", "1"]}},
     "response": {"code": 200, "responseTime": 120}, "assertions": [{"assertion": "status 200"}]},
    {"item": {"name": "POST order"}, "request": {"method": "POST", "url": {"raw": "https://api.shop.invalid/orders"}}, "response": {"code": 500, "responseTime": 900},
     "assertions": [{"assertion": "status 201", "error": {"name": "AssertionError", "message": "expected 500 to equal 201"}}, {"assertion": "has id"}]},
    {"item": {"name": "GET skipped"}, "request": {"method": "GET", "url": "https://api.shop.invalid/x"}, "response": {"code": 200, "responseTime": 50},
     "assertions": [{"assertion": "a", "skipped": True}]}]}}

JUNIT = """<?xml version="1.0"?><testsuites><testsuite name="selenium" timestamp="2026-12-20T08:00:00">
<testcase classname="LoginTest" name="opens" time="1.5"/>
<testcase classname="LoginTest" name="refuses a wrong password" time="2.25"><failure message="Expected error banner">stack line 1
stack line 2</failure><system-out>[[ATTACHMENT|/tmp/shot.png]]</system-out></testcase>
<testcase classname="LoginTest" name="later" time="0"><skipped/></testcase></testsuite></testsuites>"""

TESTNG = """<?xml version="1.0" encoding="UTF-8"?><testng-results><suite name="S" started-at="2026-12-20T08:00:00Z"><test name="T">
<class name="com.shop.CartTest">
<test-method status="PASS" name="setUp" is-config="true" duration-ms="5"/>
<test-method status="PASS" name="addsItem" duration-ms="120"/>
<test-method status="FAIL" name="removesItem" duration-ms="300"><exception class="java.lang.AssertionError"><message>expected 1 but was 2</message>
<full-stacktrace>java.lang.AssertionError: expected 1 but was 2</full-stacktrace></exception></test-method>
<test-method status="SKIP" name="coupon" duration-ms="0"/></class></test></suite></testng-results>"""

BROWSERSTACK = [{"automation_session": {"hashed_id": "a1", "name": "checkout", "status": "passed", "duration": 30, "browser": "chrome", "browser_version": "120",
                                        "os": "Windows", "os_version": "11", "device": None, "public_url": "https://bs.invalid/a1", "created_at": "2026-12-20T10:00:00Z"}},
                {"automation_session": {"hashed_id": "a2", "name": "checkout", "status": "failed", "reason": "Button not found", "duration": 45,
                                        "browser": "safari", "os": "ios", "os_version": "17", "device": "iPhone 15", "video_url": "https://bs.invalid/a2.mp4"}},
                {"automation_session": {"hashed_id": "a3", "name": "search", "status": "running"}}]

JTL_CSV = "timeStamp,elapsed,label,responseCode,responseMessage,threadName,success,bytes\n" + "\n".join(
    f"{1766300000000 + n * 100},{(n + 1) * 10},{'GET /a' if n < 10 else 'POST /b'},200,OK,t,{'false' if n == 12 else 'true'},10" for n in range(20)) + "\n"

JTL_XML = """<?xml version="1.0" encoding="UTF-8"?><testResults version="1.2">
<httpSample t="100" lb="home" s="true" ts="1766300000000" rc="200"><httpSample t="50" lb="home-0" s="true" ts="1766300000000"/></httpSample>
<httpSample t="300" lb="home" s="false" ts="1766300001000" rc="500"/>
<sample t="900" lb="login flow" s="true" ts="1766300002000"/></testResults>"""

K6 = {"metrics": {"http_req_duration": {"type": "trend", "values": {"avg": 210.5, "med": 180, "p(90)": 400, "p(95)": 520, "max": 900}},
                  "http_reqs": {"type": "counter", "values": {"count": 1000, "rate": 33.3}},
                  "http_req_failed": {"type": "rate", "values": {"rate": 0.02, "passes": 20, "fails": 980}}}}

EVIL = """<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol"><!ENTITY lol2 "&lol;&lol;&lol;">]>
<testsuite><testcase classname="a" name="&lol2;"/></testsuite>"""


# ------------------------------------------------------------------ parsers

def test_playwright_parser_finds_browsers_retries_and_attachments():
    rs = {r["ref"]: r for r in et.parse(json.dumps(playwright(TODAY, True)).encode())["results"]}
    assert set(rs) == {"web.spec.ts > shop > signs in [chromium]", "web.spec.ts > shop > signs in [firefox]", "web.spec.ts > shop > searches [chromium]",
                       "web.spec.ts > shop > checks out [chromium]"}
    flaky = rs["web.spec.ts > shop > searches [chromium]"]
    assert flaky["result"] == "passed" and flaky["evidence"]["flaky"] and flaky["evidence"]["retries"] == 1 and flaky["duration_ms"] == 800
    bad = rs["web.spec.ts > shop > checks out [chromium]"]
    assert bad["result"] == "failed" and "Timed out" in bad["error"] and bad["evidence"]["screenshot"] == "shots/0.png"
    assert bad["evidence"]["trace"] == "traces/0.zip" and bad["evidence"]["video"] == "videos/0.webm" and bad["evidence"]["browser"] == "chromium"
    assert "web.spec.ts:9:3" in bad["evidence"]["stack"]


def test_cypress_newman_junit_testng_and_browserstack_parsers():
    p = et.parse(json.dumps(CYPRESS).encode())
    assert p["tool"] == "cypress" and p["started"].date() == date(2026, 12, 20)
    rs = {r["title"]: r for r in p["results"]}
    assert rs["adds an item"]["result"] == "passed" and rs["applies a coupon"]["result"] == "skipped"
    assert rs["removes an item"]["ref"] == "cypress/e2e/cart.cy.js > Cart > removes an item" and rs["removes an item"]["error"].startswith("AssertionError")
    assert rs["removes an item"]["evidence"]["screenshot"].endswith("(failed).png") and rs["removes an item"]["evidence"]["video"] == "videos/cart.cy.js.mp4"

    p = et.parse(json.dumps(NEWMAN).encode())
    rs = {r["title"]: r for r in p["results"]}
    assert p["tool"] == "newman" and [rs[k]["result"] for k in ("GET product", "POST order", "GET skipped")] == ["passed", "failed", "skipped"]
    assert rs["POST order"]["duration_ms"] == 900 and rs["POST order"]["evidence"]["status_code"] == 500 and "expected 500" in rs["POST order"]["error"]
    assert rs["GET product"]["evidence"]["request"] == "GET https://api.shop.invalid/products/1" and rs["POST order"]["ref"] == "Shop API > POST order"

    p = et.parse(JUNIT.encode(), "selenium")
    rs = {r["ref"]: r for r in p["results"]}
    assert p["tool"] == "selenium" and rs["LoginTest > opens"]["duration_ms"] == 1500 and rs["LoginTest > later"]["result"] == "skipped"
    f = rs["LoginTest > refuses a wrong password"]
    assert f["result"] == "failed" and f["error"] == "Expected error banner" and f["evidence"]["screenshot"] == "/tmp/shot.png" and "stack line 2" in f["evidence"]["stack"]
    assert et.parse(JUNIT.encode())["tool"] == "junit"

    p = et.parse(TESTNG.encode())
    assert p["tool"] == "testng" and {r["ref"]: r["result"] for r in p["results"]} == {
        "com.shop.CartTest > addsItem": "passed", "com.shop.CartTest > removesItem": "failed", "com.shop.CartTest > coupon": "skipped"}

    p = et.parse(json.dumps(BROWSERSTACK).encode())
    rs = {r["ref"]: r for r in p["results"]}
    assert p["tool"] == "browserstack" and set(rs) == {"checkout [chrome 120]", "checkout [iPhone 15]"}          # running sessions are left out
    assert rs["checkout [iPhone 15]"]["error"] == "Button not found" and rs["checkout [iPhone 15]"]["evidence"]["video"] == "https://bs.invalid/a2.mp4"
    assert rs["checkout [chrome 120]"]["duration_ms"] == 30000 and rs["checkout [chrome 120]"]["evidence"]["session"] == "https://bs.invalid/a1"


def test_load_parsers_aggregate_per_label_by_nearest_rank():
    p = et.parse(JTL_CSV.encode())
    assert p["tool"] == "jmeter" and p["kind"] == "load"
    a, b = p["load"]
    assert (a["label"], a["samples"], a["errors"], a["mean_ms"], a["p50_ms"], a["p90_ms"], a["p95_ms"], a["p99_ms"]) == ("GET /a", 10, 0, 55.0, 50, 90, 100, 100)
    assert a["throughput"] == round(10 / ((1766300000900 + 100 - 1766300000000) / 1000), 2)
    assert (b["label"], b["samples"], b["errors"]) == ("POST /b", 10, 1)

    rows = {r["label"]: r for r in et.parse(JTL_XML.encode())["load"]}
    assert rows["home"]["samples"] == 2 and rows["home"]["errors"] == 1 and rows["home"]["p95_ms"] == 300 and "home-0" not in rows   # sub-results not counted
    assert rows["login flow"]["samples"] == 1

    (k,) = et.parse(json.dumps(K6).encode())["load"]
    assert (k["label"], k["samples"], k["errors"], k["p95_ms"], k["p50_ms"], k["throughput"]) == ("all requests", 1000, 20, 520, 180, 33.3)
    sub = {"metrics": {"http_req_duration{scenario:browse}": {"avg": 1, "p(95)": 2}, "http_reqs{scenario:browse}": {"count": 5, "rate": 1},
                       "http_req_duration": {"avg": 1, "p(95)": 3}}}
    assert [r["label"] for r in et.parse(json.dumps(sub).encode(), "k6")["load"]] == ["browse"]
    assert et.percentile([1, 2, 3, 4], 0.5) == 2 and et.percentile([5], 0.99) == 5


def test_unsafe_or_unknown_files_are_refused():
    with pytest.raises(et.Unreadable, match="DOCTYPE or ENTITY"):
        et.parse(EVIL.encode())
    with pytest.raises(et.Unreadable, match="DOCTYPE or ENTITY"):
        et.parse(EVIL.replace("<testsuite>", "<testResults>").encode(), "jmeter")
    with pytest.raises(et.Unreadable, match="not known"):
        et.parse(b"just some text")
    with pytest.raises(et.Unreadable, match="not a report"):
        et.parse(b'{"hello": 1}')
    with pytest.raises(et.Unreadable, match="JMeter JTL"):
        et.parse(b"a,b\n1,2\n", "jmeter")
    with pytest.raises(et.Unreadable, match="empty"):
        et.parse(b"   ")
    with pytest.raises(et.Unreadable, match="larger than 14 MB"):
        et.parse(b" " * (et.MAX_BYTES + 1))


# ------------------------------------------------------------------ upload, record, QA status

def test_upload_previews_then_records_once_and_the_qa_status_counts_it(ta):
    d = ta
    s = item(d, "Shop", "story", period_id=d.s1)
    rep = playwright(TODAY, True, s["key"])
    upload(d, "pw.json", rep, apply=True, user=PM, status=403)                    # not QA work
    upload(d, "pw.json", rep, apply=False, user=VIEWER, status=403)
    pre = upload(d, "pw.json", rep)
    assert pre["tool"] == "playwright" and not pre["applied"] and pre["counts"]["new case"] == 4 and pre["counts"]["failed"] == 1 and pre["counts"]["flaky"] == 1
    assert {r["story"] for r in pre["rows"] if s["key"] in r["ref"]} == {s["key"]}
    with d.c.session_factory() as db:
        assert db.scalar(select(func.count()).select_from(DiTestRun).where(DiTestRun.project_id == d.ws)) == 0      # a preview records nothing
    done = upload(d, "pw.json", rep, apply=True)
    assert done["applied"] and done["counts"]["new case"] == 4
    again = upload(d, "pw.json", rep, apply=True)
    assert again["counts"]["recorded already"] == 4 and "new case" not in again["counts"]
    with d.c.session_factory() as db:
        runs = list(db.scalars(select(DiTestRun).where(DiTestRun.project_id == d.ws)))
        assert len(runs) == 4 and {r.source for r in runs} == {"playwright"} and all(r.run_ref == done["run_ref"] for r in runs)
        bad = next(r for r in runs if r.result == "failed")
        assert bad.duration_ms == 5000 and bad.evidence["screenshot"] == "shots/0.png" and bad.executed_on == TODAY
        cases = list(db.scalars(select(DiTestCase).where(DiTestCase.project_id == d.ws)))
        assert all(c.kind == "automated" for c in cases) and sum(1 for c in cases if c.item_id == s["id"]) == 3
    # the QA status of the sprint counts the automated results of its story
    prog = d.client.get(f"{d.base}/qa/progress", params={"period_id": d.s1, "day": TODAY.isoformat()}).json()
    assert prog["totals"]["executed"] == 3 and prog["totals"]["passed"] == 2 and prog["totals"]["failed"] == 1, prog["totals"]
    # load tests: rows per label, once
    up = upload(d, "run.jtl", JTL_CSV, apply=True, environment="staging")
    assert up["kind"] == "load" and up["counts"]["load new"] == 2
    assert upload(d, "run.jtl", JTL_CSV, apply=True, environment="staging")["counts"]["load recorded already"] == 2
    lr = get(d, "/test-automation/load-runs")
    assert len(lr["runs"]) == 1 and {x["label"]: x["state"] for x in lr["runs"][0]["labels"]} == {"GET /a": "ok", "POST /b": "errors"}
    upload(d, "bad.xml", EVIL, status=422)
    upload(d, "x.json", NEWMAN, environment="mars", status=422)


# ------------------------------------------------------------------ the insight

def test_insight_finds_regressions_flaky_tests_clusters_load_and_coverage(ta):
    d = ta
    s = item(d, "Shop", "story", period_id=d.s1)
    patch = d.client.patch(f"{d.base}/periods/{d.s1}", json={"status": "active"}, headers={"X-User": PM})
    assert patch.status_code == 200, patch.text
    upload(d, "pw1.json", playwright(YESTERDAY, False, s["key"]), apply=True)
    upload(d, "pw2.json", playwright(TODAY, True, s["key"]), apply=True)
    upload(d, "api.json", NEWMAN, apply=True)
    upload(d, "bs.json", BROWSERSTACK, apply=True)
    upload(d, "k6.json", K6, apply=True)
    post(d, "/qa/cases", {"title": "Manual check of the shop", "item_id": s["id"]}, user=QA, status=201)
    r = ins(d)
    t = tiles(r)
    assert t["results"] == 4 + 4 + 3 + 2 and t["regressions"] == 1 and t["flaky"] == 1           # searches passed on a retry
    assert section(r, "flaky")[0]["times"] == 2                                                     # on both days
    assert t["pass_rate"] == round(9 / 12, 3) and t["load_p95"] == 520
    assert t["coverage"] == 0.75                                                                     # 3 automated of 4 cases of the sprint's story
    reg = section(r, "regressions")
    assert len(reg) == 1 and reg[0]["title"].endswith("checks out") and reg[0]["passed_on"] == YESTERDAY.isoformat()
    assert reg[0]["evidence"].startswith(f"#ws-{d.ws}/delivery/engineering/evidence/")
    tools = {x["tool"]: x for x in section(r, "by_tool")}
    assert tools["Playwright"]["results"] == 8 and tools["Newman"]["failed"] == 1 and tools["BrowserStack"]["results"] == 2
    types = {x["type"]: x for x in section(r, "by_type")}
    assert types["UI"]["results"] == 10 and types["API"]["results"] == 3 and types["Load"]["results"] == 1000
    ui = {(x["browser"], x["device"]) for x in section(r, "ui")}
    assert ("safari", "iPhone 15") in ui and ("chromium", "desktop") in ui and ("firefox", "desktop") in ui
    assert {x["title"]: x["status_code"] for x in section(r, "api")} == {"GET product": 200, "POST order": 500, "GET skipped": 200}
    load = section(r, "load")
    assert load[0]["state"] == "errors" and load[0]["p95_ms"] == 520                                # 2% failed against 1%
    assert len(section(r, "no_defect")) == 3 and len(section(r, "clusters")) == 3
    assert [(x["title"], x["mean_ms"]) for x in section(r, "slowest")[:2]] == [("checkout", 45000), ("checkout", 30000)]   # BrowserStack sessions
    assert {p["title"] for p in r["proposals"]} == {"Raise defects with evidence for 3 failing test(s)", "Quarantine and fix 1 flaky test(s)", "Look at 1 regression(s)"}
    only = ins(d, environment="staging")
    assert only["records"] == 0
    md = d.client.get(f"{d.base}/insights/test_automation/report").text
    assert "| Regressions | 1 |" in md and "## Load tests" in md
    out = post(d, "/agents/test_automation/runs", {"params": {"propose": True}}, user=DEV, status=201).json()["output"]
    assert out["decisions"]


def test_flaky_when_it_failed_then_passed_the_same_day_without_a_code_change(ta):
    d = ta
    fail = '<testsuite><testcase classname="cart" name="totals"><failure message="x"/></testcase></testsuite>'
    ok = '<testsuite><testcase classname="cart" name="totals"/></testsuite>'
    upload(d, "a.xml", fail, apply=True)
    upload(d, "b.xml", ok, apply=True)
    f = section(ins(d), "flaky")
    assert len(f) == 1 and f[0]["why"].startswith("failed, then passed the same day")
    assert tiles(ins(d))["regressions"] == 0


# ------------------------------------------------------------------ evidence and defects

def test_evidence_pack_and_defect(ta):
    d = ta
    s = item(d, "Shop", "story", period_id=d.s1)
    upload(d, "pw1.json", playwright(YESTERDAY, False, s["key"]), apply=True)
    with d.c.session_factory() as db:
        ws = db.get(Workspace, d.ws)
        db.add(DiCodeChange(tenant_id=ws.tenant_id, project_id=d.ws, kind="pull_request", repo="shop", ref="77", title=f"{s['key']} new checkout",
                            item_keys=[s["key"]], status="merged", author="dev", merged_at=datetime.now(timezone.utc),
                            opened_at=datetime.now(timezone.utc) - timedelta(hours=3), url="https://git.invalid/77"))
        db.add(DiDeployment(tenant_id=ws.tenant_id, project_id=d.ws, environment="qa", version="2.4.0", build_ref="b-99", status="succeeded"))
        db.commit()
    upload(d, "pw2.json", playwright(TODAY, True, s["key"]), apply=True)
    r = ins(d)
    assert section(r, "regressions")[0]["changes"] == 1
    run_id = section(r, "regressions")[0]["evidence"].rsplit("/", 1)[-1]
    pack = get(d, f"/test-automation/evidence/{run_id}")
    assert pack["result"] == "failed" and pack["item"]["key"] == s["key"] and pack["links"]["screenshot"] == "shots/0.png" and pack["links"]["trace"] == "traces/0.zip"
    assert pack["browser"] == "chromium" and pack["deployment"]["version"] == "2.4.0" and pack["last_passed"] == YESTERDAY.isoformat()
    assert [c["ref"] for c in pack["code_changes"]] == ["77"] and "### Code changes since it last passed" in pack["markdown"] and "Timed out" in pack["markdown"]
    post(d, f"/test-automation/evidence/{run_id}/defect", {}, user=VIEWER, status=403)
    bug = post(d, f"/test-automation/evidence/{run_id}/defect", {"priority": "critical"}, user=QA, status=201).json()["defect"]
    post(d, f"/test-automation/evidence/{run_id}/defect", {}, user=QA, status=409)                 # once
    with d.c.session_factory() as db:
        b = db.get(DiWorkItem, bug["id"])
        assert b.kind == "bug" and b.priority == "critical" and b.parent_id == s["id"] and "Timed out" in b.description and b.custom["test_run"] == run_id
        assert db.get(DiTestRun, run_id).defect_id == b.id
    assert len(section(ins(d), "no_defect")) == 0
    passed = next(x for x in get(d, "/qa")["cases"] if x["last"] and x["last"]["result"] == "passed")
    post(d, f"/test-automation/evidence/{passed['last']['id']}/defect", {}, user=QA, status=409)
    assert d.client.get(f"{d.base}/test-automation/evidence/nope").status_code == 404


# ------------------------------------------------------------------ test case generation

def test_generation_previews_cases_from_acceptance_criteria_and_saves_only_the_picked_ones(ta):
    d = ta
    gwt = item(d, "Upload a certificate", "story", period_id=d.s1, priority="high",
               description="As a learner I upload my certificate.\n\nAcceptance criteria:\nGiven I am signed in as a learner When I upload a PDF of at most 5 MB "
                           "Then the certificate is shown on my profile\nGiven I am on the upload page When I upload a 6 MB file Then I see a size error\n\nNotes: none")
    lst = item(d, "Course list", "story", period_id=d.s1, custom={"acceptance_criteria": ["Only admins can archive a course", "The list shows 20 courses a page"]})
    item(d, "No criteria", "story", period_id=d.s1, description="Just a title.")
    post(d, "/test-automation/generate", {"item_id": gwt["id"]}, user=VIEWER, status=403)
    one = post(d, "/test-automation/generate", {"item_id": gwt["id"]}, user=QA, status=200).json()["cases"]
    pos = [c for c in one if c["variant"] == "positive"]
    assert len(pos) == 2 and pos[0]["title"] == f"{gwt['key']} AC1: the certificate is shown on my profile" and pos[0]["priority"] == "high"
    assert pos[0]["steps"].startswith("1. Given I am signed in as a learner") and pos[0]["expected"] == "the certificate is shown on my profile"
    variants = {(c["title"].split(":")[0]) for c in one}
    assert f"{gwt['key']} AC1 (invalid input)" in variants and f"{gwt['key']} AC1 (empty input)" in variants
    assert f"{gwt['key']} AC1 (without permission)" in variants and f"{gwt['key']} AC1 (boundary 5)" in variants and f"{gwt['key']} AC2 (boundary 6)" in variants
    sprint = post(d, "/test-automation/generate", {"period_id": d.s1}, user=QA, status=200).json()
    assert sprint["period"]["name"] == "S1" and [x["title"] for x in sprint["without_criteria"]] == ["No criteria"]
    lc = [c for c in sprint["cases"] if c["item_id"] == lst["id"]]
    assert {c["variant"] for c in lc} == {"positive", "negative", "boundary"}
    assert any("(without permission)" in c["title"] for c in lc) and any("(boundary 20)" in c["title"] for c in lc)
    with d.c.session_factory() as db:
        assert db.scalar(select(func.count()).select_from(DiTestCase)) == 0                        # a preview saves nothing
    pick = [{k: c[k] for k in ("item_id", "title", "steps", "expected", "priority")} for c in pos]
    saved = post(d, "/test-automation/generate/apply", {"cases": pick}, user=QA, status=201).json()
    assert len(saved["saved"]) == 2 and saved["saved"][0]["kind"] == "manual" and saved["saved"][0]["item_id"] == gwt["id"]
    assert post(d, "/test-automation/generate/apply", {"cases": pick}, user=QA, status=201).json()["already"] == 2
    again = post(d, "/test-automation/generate", {"item_id": gwt["id"]}, user=QA, status=200).json()["cases"]
    assert sum(1 for c in again if c["exists"]) == 2


# ------------------------------------------------------------------ connector, demo, assistant

def test_browserstack_connector_in_mock_mode(ta):
    d = ta
    r = post(d, "/connectors", {"name": "BrowserStack", "kind": "browserstack", "settings": {"environment": "staging"}}, user=PM)
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    got = post(d, f"/connectors/{sid}/pull", {}, user=PM, status=201).json()
    assert got["mock"] and got["summary"].startswith("4 BrowserStack session result(s) recorded (1 failed)"), got
    again = post(d, f"/connectors/{sid}/pull", {}, user=PM, status=201).json()
    assert again["counts"]["recorded already"] == 4
    with d.c.session_factory() as db:
        runs = list(db.scalars(select(DiTestRun).where(DiTestRun.project_id == d.ws)))
        assert len(runs) == 4 and {r.source for r in runs} == {"browserstack"} and {r.environment for r in runs} == {"staging"}
        assert {(r.evidence or {}).get("device") for r in runs} == {None, "iPhone 15"}


def test_demo_adds_results_once_and_the_assistant_finds_the_insight(ta):
    d = ta
    for n in range(3):
        item(d, f"Story {n}", "story", period_id=d.s1)
    with d.c.session_factory() as db:
        ws = db.get(Workspace, d.ws)
        first = et.demo(db, ws.tenant_id, d.ws)
        db.commit()
        assert first["added"] > 10 and et.demo(db, ws.tenant_id, d.ws)["added"] == 0
        assert db.scalar(select(func.count()).select_from(DiLoadResult).where(DiLoadResult.project_id == d.ws)) == 2
    t = tiles(ins(d))
    assert t["regressions"] == 1 and t["flaky"] >= 1 and t["load_p95"] is not None

    from tests.test_intel_pipeline import routes
    for q in ("which tests are flaky", "are there any new regressions", "how did the last load test do", "show the jmeter results",
              "what is our automation coverage", "show the defect evidence", "show the browserstack sessions", "how did the playwright tests do"):
        assert routes(q) == "insight.test_automation", q
    for q in ("which test suites are failing", "did the regression suite run after the last deployment", "show the flaky automated tests"):
        assert routes(q) == "insight.test_orchestration", q
    for q in ("What is the regression coverage?", "Which test cases failed?"):
        assert routes(q.lower()) == "qa.status", q
