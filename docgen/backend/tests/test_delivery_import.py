"""Delivery Intelligence: spreadsheets as a source (upload, mapping, preview, errors, apply only after approval, provenance,
conflicts, missing rows), estimate history and reasons, variance reasons, delete flows, and the delivery forecast."""
from __future__ import annotations

import base64
import io
import zipfile

import pytest

from tests.test_delivery_foundation import DEV, PM, di, post  # noqa: F401  (di is a fixture)
from tests.test_delivery_hierarchy import get, item, patch, period

CSV = """ID,Summary,Issue Type,Status,Epic Link,Sprint,Story Points,Original Estimate,Assignee
E-1,Payments,Epic,Open,,,,,
S-1,Card payment,Story,In Progress,E-1,S1,5,16,dev
S-2,Refunds,Story,To Do,E-1,S1,3,8,
S-2,Refunds again,Story,To Do,E-1,S1,3,8,
S-3,Broken row,Story,Nonsense,E-9,Sprint 99,lots,,
T-1,=HYPERLINK("x"),Task,Done,S-1,,,4,dev
"""


def b64(text: str | bytes) -> str:
    return base64.b64encode(text.encode() if isinstance(text, str) else text).decode()


def xlsx(rows: list[list[str]], sheet="Backlog") -> bytes:
    def cell(r, c, v):
        ref = f"{chr(65 + c)}{r + 1}"
        if isinstance(v, (int, float)):
            return f'<c r="{ref}"><v>{v}</v></c>'
        return f'<c r="{ref}" t="inlineStr"><is><t>{v}</t></is></c>'
    body = "".join(f'<row r="{r + 1}">' + "".join(cell(r, c, v) for c, v in enumerate(row)) + "</row>" for r, row in enumerate(rows))
    m = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    rel = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("xl/workbook.xml", f'<workbook {m} {rel}><sheets><sheet name="{sheet}" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Target="worksheets/sheet1.xml" Type="x"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml", f"<worksheet {m}><sheetData>{body}</sheetData></worksheet>")
    return buf.getvalue()


@pytest.fixture
def imp(di):  # noqa: F811
    d = di
    r = d.client.put(f"{d.base}/config/module.spreadsheets.enabled", json={"value": True})
    assert r.status_code == 200, r.text
    d.q = period(d, kind="quarter", name="Q1", starts_on="2026-01-01", ends_on="2026-03-31")
    d.s1 = period(d, kind="sprint", name="S1", parent_id=d.q, starts_on="2026-01-05", ends_on="2026-01-16", capacity_hours=80)
    return d


def upload(d, text, name="backlog.csv", user=PM, status=201, **more):
    r = d.client.post(f"{d.base}/imports/uploads", json={"file_name": name, "content_base64": b64(text), **more}, headers={"X-User": user})
    assert r.status_code == status, r.text
    return r.json()


def approve(d, dec_id, status=200):
    r = d.client.post(f"{d.base}/decisions/{dec_id}/decide", json={"verdict": "approve"})
    assert r.status_code == status, r.text
    return r.json()


def test_upload_maps_validates_and_previews_without_touching_the_hub(imp):
    d = imp
    out = upload(d, CSV)
    src, run = out["source"], out["run"]
    assert src["mapping"]["title"] == "Summary" and src["mapping"]["key"] == "ID" and src["mapping"]["parent"] == "Epic Link"
    assert src["mapping"]["story_points"] == "Story Points" and src["mapping"]["estimate_hours"] == "Original Estimate"
    assert run["status"] == "previewed"
    assert run["counts"] | {} == run["counts"] and {k: run["counts"][k] for k in ("new", "duplicate", "error")} == {"new": 4, "duplicate": 1, "error": 1}
    bad = next(r for r in run["rows"] if r["key"] == "S-3")
    fields = {e["field"] for e in bad["errors"]}
    assert {"Status", "Parent ID", "Sprint or phase", "Story points"} <= fields
    assert get(d, "/items")["items"] == []                                 # nothing written before the approval
    csv = d.client.get(f"{d.base}/imports/runs/{run['id']}/errors.csv")
    assert csv.status_code == 200 and "S-3" in csv.text and "Sprint 99" in csv.text and "attachment" in csv.headers["content-disposition"]
    # team members may not import; switching the module off removes it
    upload(d, CSV, user=DEV, status=403)
    d.client.put(f"{d.base}/config/module.spreadsheets.enabled", json={"value": False})
    upload(d, CSV, status=409)


def test_apply_only_after_approval_with_provenance_and_estimates(imp):
    d = imp
    run = upload(d, CSV)["run"]
    dec = post(d, f"/imports/runs/{run['id']}/propose", {}, user=PM, status=201).json()
    assert dec["action"] == "import.apply" and dec["status"] in ("proposed", "open", "waiting", "pending")
    assert get(d, "/items")["items"] == []
    approve(d, dec["id"])
    res = get(d, f"/imports/runs/{run['id']}")["run"]
    assert res["status"] == "applied" and res["result"]["created"] == 4 and res["result"]["failed"] == []
    items = {i["key"]: i for i in get(d, "/items")["items"]}
    assert set(items) == {"E-1", "S-1", "S-2", "T-1"}
    s1, t1 = items["S-1"], items["T-1"]
    assert s1["parent_id"] == items["E-1"]["id"] and s1["period_id"] == d.s1 and s1["quarter_id"] == d.q and s1["status"] == "in_progress"
    assert t1["parent_id"] == s1["id"] and t1["period_id"] == d.s1 and t1["title"].startswith("=HYPERLINK")   # stored as text, never run
    detail = get(d, f"/items/{s1['id']}")
    assert detail["sources"][0]["file"] == "backlog.csv" and detail["sources"][0]["row"] == 3
    assert [e["kind"] for e in detail["estimates"]] == ["original"] and detail["estimates"][0]["source"] == "import"


def test_second_upload_finds_changes_keeps_empty_cells_and_handles_missing_rows(imp):
    d = imp
    run = upload(d, CSV)["run"]
    approve(d, post(d, f"/imports/runs/{run['id']}/propose", {}, user=PM, status=201).json()["id"])
    src = get(d, "/imports")["sources"][0]
    r = d.client.put(f"{d.base}/imports/sources/{src['id']}", json={**{k: src[k] for k in ("name", "mapping", "key_column", "defaults")},
                                                                    "missing_policy": "archive"}, headers={"X-User": PM})
    assert r.status_code == 200, r.text
    v2 = "ID,Summary,Issue Type,Status,Epic Link,Sprint,Story Points,Original Estimate,Assignee\n" \
         "E-1,Payments,Epic,Open,,,,,\nS-1,Card payment,Story,Done,E-1,S1,5,,dev\nT-1,Link,Task,Done,S-1,,,4,dev\n"
    out = upload(d, v2, source_id=src["id"])["run"]
    c = out["counts"]
    assert (c["unchanged"], c["changed"], c["missing"]) == (1, 2, 1)       # S-2 is gone; the empty estimate of S-1 is not a change
    s1 = next(r for r in out["rows"] if r["key"] == "S-1")
    assert s1["changes"] == {"status": ["in_progress", "done"]}
    # someone changes T-1 in the hub after the preview: that row is a conflict, the rest applies
    t1 = next(i for i in get(d, "/items")["items"] if i["key"] == "T-1")
    patch(d, f"/items/{t1['id']}", {"priority": "high"})
    dec = post(d, f"/imports/runs/{out['id']}/propose", {}, user=PM, status=201).json()
    approve(d, dec["id"])
    res = get(d, f"/imports/runs/{out['id']}")["run"]["result"]
    assert res["updated"] == 1 and res["missing"] == 1 and [x["key"] for x in res["conflicts"]] == ["T-1"]
    keys = {i["key"]: i for i in get(d, "/items", )["items"]}
    assert keys["S-1"]["status"] == "done" and "S-2" not in keys                  # archived, not deleted
    archived = d.client.get(f"{d.base}/items", params={"archived": True}).json()["items"]
    assert any(i["key"] == "S-2" for i in archived)
    # a source with an upload waiting for a decision cannot be deleted; afterwards it can, and the items stay
    v3 = upload(d, CSV, source_id=src["id"])["run"]
    dec3 = post(d, f"/imports/runs/{v3['id']}/propose", {}, user=PM, status=201).json()
    assert d.client.delete(f"{d.base}/imports/sources/{src['id']}", headers={"X-User": PM}).status_code == 409
    d.client.post(f"{d.base}/decisions/{dec3['id']}/decide", json={"verdict": "reject", "reason": "not now"})
    assert get(d, f"/imports/runs/{v3['id']}")["run"]["status"] == "rejected"
    assert d.client.delete(f"{d.base}/imports/sources/{src['id']}", headers={"X-User": PM}).status_code == 200
    assert any(i["key"] == "S-1" for i in get(d, "/items")["items"])


def test_xlsx_upload_and_bad_files(imp):
    d = imp
    data = xlsx([["Key", "Title", "Type", "Size", "Points"], ["X-1", "From Excel", "Story", "M", 5], ["X-2", "Second", "Bug", "L", 3.0]])
    out = upload(d, data, name="plan.xlsx")["run"]
    assert out["sheet"] == "Backlog" and out["counts"]["new"] == 2 and out["counts"]["error"] == 0
    x1 = next(r for r in out["rows"] if r["key"] == "X-1")["normalised"]
    assert x1["tshirt_size"] == "M" and x1["story_points"] == 5
    upload(d, b"not a zip", name="plan.xlsx", status=422)
    upload(d, b"\xd0\xcf\x11\xe0old", name="plan.xls", status=422)
    bomb = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><workbook/>'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/workbook.xml", bomb)
    upload(d, buf.getvalue(), name="bad.xlsx", status=422)


def test_committed_estimates_need_a_reason_and_keep_their_history(imp):
    d = imp
    s = item(d, "Story", "story", tshirt_size="M", estimate_hours=16, period_id=d.s1)
    patch(d, f"/items/{s['id']}", {"estimate_hours": 18})                     # still planning: no reason needed
    patch(d, f"/periods/{d.s1}", {"status": "active"}, user=PM)
    r = d.client.patch(f"{d.base}/items/{s['id']}", json={"estimate_hours": 24})
    assert r.status_code == 422 and "underestimated" in r.json()["detail"]
    r = d.client.patch(f"{d.base}/items/{s['id']}", json={"estimate_hours": 24, "estimate_reason": "guess"})
    assert r.status_code == 422
    patch(d, f"/items/{s['id']}", {"estimate_hours": 24, "estimate_reason": "technical_discovery", "estimate_note": "old API"})
    patch(d, f"/items/{s['id']}", {"title": "Story renamed"})                 # not an estimate: no reason, no new row
    h = get(d, f"/items/{s['id']}")["estimates"]
    assert [(e["kind"], e["estimate_hours"], e["reason"]) for e in h] == [("original", 16, ""), ("revision", 18, "refinement"),
                                                                          ("revision", 24, "technical_discovery")]
    assert h[0]["size_hours"] == 16 and h[2]["period_status"] == "active" and h[2]["note"] == "old API"
    # variance reasons: add from the configured list, remove
    r = post(d, f"/items/{s['id']}/variance", {"category": "bad luck"}, user=DEV)
    assert r.status_code == 422
    v = post(d, f"/items/{s['id']}/variance", {"category": "dependency_delay", "hours": 6, "note": "waited for the bank"}, user=DEV, status=201).json()
    assert get(d, f"/items/{s['id']}")["variance_reasons"][0]["category"] == "dependency_delay"
    assert d.client.delete(f"{d.base}/variance/{v['id']}", headers={"X-User": DEV}).status_code == 200
    assert get(d, f"/items/{s['id']}")["variance_reasons"] == []


def test_delete_flows_refuse_what_history_needs(imp):
    d = imp
    spare = period(d, kind="sprint", name="Spare", parent_id=d.q, starts_on="2026-02-02", ends_on="2026-02-13")
    assert d.client.delete(f"{d.base}/periods/{d.q}", headers={"X-User": PM}).status_code == 409          # has sprints
    s = item(d, "Story", "story", period_id=spare)
    assert d.client.delete(f"{d.base}/periods/{spare}", headers={"X-User": PM}).status_code == 409        # holds an item
    plain = item(d, "Typo", "story")
    assert d.client.delete(f"{d.base}/items/{plain['id']}", headers={"X-User": DEV}).status_code == 200
    assert d.client.get(f"{d.base}/items/{plain['id']}").status_code == 404
    wl = post(d, f"/items/{s['id']}/worklogs", {"hours": 3, "on_date": "2026-02-03", "category": "development"}, user=DEV, status=201).json()
    r = d.client.delete(f"{d.base}/items/{s['id']}", headers={"X-User": DEV})
    assert r.status_code == 409 and "Archive" in r.json()["detail"]
    # effort: its owner may change or remove it, others may not
    assert d.client.patch(f"{d.base}/worklogs/{wl['id']}", json={"hours": 4}, headers={"X-User": "someone"}).status_code == 403
    r = d.client.patch(f"{d.base}/worklogs/{wl['id']}", json={"hours": 4}, headers={"X-User": DEV})
    assert r.status_code == 200 and r.json()["hours"] == 4
    assert d.client.delete(f"{d.base}/worklogs/{wl['id']}", headers={"X-User": DEV}).status_code == 200
    assert d.client.delete(f"{d.base}/items/{s['id']}", headers={"X-User": DEV}).status_code == 200
    assert d.client.delete(f"{d.base}/periods/{spare}", headers={"X-User": PM}).status_code == 200
    # a running sprint is closed, not deleted
    patch(d, f"/periods/{d.s1}", {"status": "active"}, user=PM)
    assert d.client.delete(f"{d.base}/periods/{d.s1}", headers={"X-User": PM}).status_code == 409


def test_forecast_is_grey_without_history_and_coloured_with_it(imp):
    d = imp
    d.client.put(f"{d.base}/config/module.estimation.enabled", json={"value": True})
    d.client.put(f"{d.base}/config/module.forecasting.enabled", json={"value": True})
    out = post(d, "/agents/delivery_forecast/runs", {"params": {"period_id": d.q}}, user=DEV, status=201).json()["output"]
    health = next(m for m in out["metrics"] if m["key"] == "forecast.health")
    assert health["inputs"]["health"] == "grey" and out["confidence"] == "insufficient"
    # two closed sprints with 40 h done each; 200 h left in the quarter ending 2026-03-31 does not fit
    s2 = period(d, kind="sprint", name="S2", parent_id=d.q, starts_on="2026-01-19", ends_on="2026-01-30")
    for sp in (d.s1, s2):
        for n in range(2):
            x = item(d, f"Done {n}", "story", estimate_hours=20, period_id=sp)
            patch(d, f"/items/{x['id']}", {"status": "done"})
        dec = post(d, "/decisions", {"action": "period.close", "title": "Close the sprint", "payload": {"period_id": sp}}, user=PM, status=201).json()
        approve(d, dec["id"])
    for n in range(5):
        item(d, f"Open {n}", "story", estimate_hours=40, quarter_id=d.q)
    out = post(d, "/agents/delivery_forecast/runs", {"params": {"period_id": d.q}}, user=DEV, status=201).json()["output"]
    m = {x["key"]: x for x in out["metrics"]}
    assert m["forecast.velocity_h"]["value"] == 40 and m["forecast.remaining_h"]["value"] == 200 and m["forecast.sprints_left"]["value"] == 5
    assert m["forecast.health"]["inputs"]["health"] in ("red", "amber", "green")
    assert out["assumptions"] and out["limitations"]
