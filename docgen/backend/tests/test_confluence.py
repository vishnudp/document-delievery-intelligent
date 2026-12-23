"""Documents as Confluence pages (mock Confluence): only when allowed, only the version that was asked for, nothing overwritten by surprise."""
import xml.dom.minidom

import pytest
from fastapi.testclient import TestClient

from app.domain.confluence_pages import _code, storage
from app.main import create_app
from app.models import ConfluencePage
from app.tools import mock_data
from tests.flow import to_gate_b
from tests.test_again import library, to_review
from tests.test_stage1_api import BODY


@pytest.fixture(autouse=True)
def empty():
    mock_data.WRITTEN.clear()


def xhtml(text):
    """Confluence refuses a page that is not well-formed."""
    return xml.dom.minidom.parseString(f'<r xmlns:ac="a" xmlns:ri="b">{text.replace("&nbsp;", " ")}</r>')


def test_storage_format():
    md = """# Title

A & B <script>x</script>[^1] with `a < b` and **[the SRS](srs.md#x)**, [HLD](hld.md), [web](https://who.int?a=1&b=2).

![Flow](diagrams/e-1.svg)

| A | B |
|---|---|
| a \\| b | [KB-1](https://x/browse/KB-1)[^2] |

```json
{"a": "]]>[^1]"}
```

1. one
2. two

[^1]: Page "X" <https://who.int>
[^2]: KB-1
"""
    b = storage(md, "features/ai/overview.md", {"features/ai/hld.md": "https://c/hld"})
    xhtml(b.text)
    assert "<script" not in b.text and "Title" not in b.text and b.images == ["diagrams/e-1.svg"]
    assert '<ri:attachment ri:filename="e-1.png" />' in b.text and "<strong>the SRS</strong>" in b.text and '<a href="https://c/hld">HLD</a>' in b.text
    assert "a | b" in b.text and "<sup>[2]</sup>" in b.text and "<p>[2] KB-1</p>" in b.text and 'ac:name="language">json' in b.text
    assert "[^1]" in b.text       # inside code nothing is changed


def test_error_codes():
    assert _code("HTTPStatusError: Client error '403 Forbidden' for url 'https://x/wiki/api/v2/pages/14041'") == 403
    assert _code("404 Not Found (mock)") == 404 and _code("ConnectError: 404") == 0 and _code(None) == 0


def test_write_pages(make_container):
    with TestClient(create_app(make_container())) as client:
        run_id, ws = to_review(client)
        url = f"/api/projects/{ws}/confluence"
        docs = {d["code"]: d for d in library(client, ws)}
        a = docs["A"]
        assert client.get(url).json()["on"] is False
        assert client.post(f"{url}/pages", json={"version_id": a["id"]}).status_code == 403 and not mock_data.WRITTEN
        assert client.put(url, json={"on": True, "space": "NOPE"}).status_code == 422
        assert client.put(url, json={"on": True, "space": "docs", "parent": "https://x.atlassian.net/wiki/home"}).status_code == 422
        st = client.put(url, json={"on": True, "space": "docs"}).json()
        assert st["on"] and st["space"]["key"] == "DOCS" and not mock_data.WRITTEN
        # one document: its page under a page of the feature
        r = client.post(f"{url}/pages", json={"version_id": a["id"]})
        assert r.status_code == 200, r.text
        assert [p["title"] for p in mock_data.WRITTEN.values()] == ["Event Hub – Documentation", r.json()["title"]]
        top, (pid, page) = next(iter(mock_data.WRITTEN)), list(mock_data.WRITTEN.items())[1]
        assert page["parent_id"] == top and "Version 1 (draft, not approved)" in page["body"] and "Executive summary" in page["body"]
        xhtml(page["body"])
        assert r.json()["missing"] + r.json()["diagrams"] == 3 and len(page["files"]) == r.json()["diagrams"]
        # another version replaces the text of the same page
        client.put(f"/api/runs/{run_id}/documents/{a['id']}/markdown", json={"markdown": "# New\n\nShort text.", "comment": ""})
        rows = next(d for f in client.get(url).json()["features"] for d in f["documents"] if d["key"] == "overview" and d["page"])
        assert rows["page"]["version"] == 1 and len(rows["versions"]) == 2
        two = rows["versions"][0]["id"]
        assert client.post(f"{url}/pages", json={"version_id": two}).status_code == 200
        assert len(mock_data.WRITTEN) == 2 and "Short text." in page["body"] and page["version"] == 2
        # somebody edits the page there
        page["version"], page["body"] = 3, "by hand"
        r = client.post(f"{url}/pages", json={"version_id": a["id"]})
        assert r.status_code == 412 and page["body"] == "by hand"
        assert client.post(f"{url}/pages", json={"version_id": a["id"], "replace": True}).status_code == 200 and page["version"] == 4
        # a page with this title that the app did not write stays as it is
        mock_data.create_page("7002", "Event Hub – HLD", "theirs", None)
        r = client.post(f"{url}/pages", json={"version_id": docs["F"]["id"]})
        assert r.status_code == 502 and "did not write" in r.json()["detail"]
        # deleted in Confluence: written anew
        del mock_data.WRITTEN[pid]
        assert client.post(f"{url}/pages", json={"version_id": a["id"]}).status_code == 200
        client.put(url, json={"on": False})
        assert client.post(f"{url}/pages", json={"version_id": a["id"]}).status_code == 403 and client.get(url).json()["space"]["key"] == "DOCS"
        assert client.delete(f"/api/projects/{ws}").status_code == 200


def test_own_pages_are_no_sources(make_container):
    c = make_container()
    with TestClient(create_app(c)) as client:
        other = client.post("/api/workspaces", json={**BODY, "name": "Other"}).json()["id"]
        with c.session_factory() as db:
            db.add(ConfluencePage(workspace_id=other, master_id="m", space_id="1", page_id="91011", written_by="x"))
            db.commit()
        run_id, _ = to_gate_b(client, "Event Hub")
        ids = {s["external_id"] for f in client.get(f"/api/runs/{run_id}/sources").json()["features"] for s in f["sources"] if s["category"] == "confluence_page"}
        assert ids and "91011" not in ids
