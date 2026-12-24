"""The logo of an organisation, its part of public addresses, and the menu of each project."""
import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.domain import logo
from app.main import create_app
from tests.test_again import library, to_review
from tests.test_people import login
from tests.test_stage1_api import BODY
from tests.test_tenants import two  # noqa: F401


def picture(kind="PNG", size=(900, 300), colour=(10, 60, 120)):
    out = io.BytesIO()
    Image.new("RGB", size, colour).save(out, kind)
    return out.getvalue()


def test_a_logo_is_read_and_written_again():
    for kind in logo.FORMATS:
        png, mark = logo.read(picture(kind))
        im = Image.open(io.BytesIO(png))
        assert im.format == "PNG" and im.size == (480, 160) and len(mark) == 12
    for bad in (b"", b"<svg xmlns='http://www.w3.org/2000/svg'><script>1</script></svg>", picture("GIF"), picture(size=(8, 8)), b"\x89PNG\r\n\x1a\n broken", b"x" * (logo.MOST_BYTES + 1)):
        with pytest.raises(ValueError):
            logo.read(bad)


def test_logo_of_an_organisation(two):  # noqa: F811
    ben = login(TestClient(two.app), "ben")
    assert two.ada.get("/api/auth/me").json()["organisation"]["logo"] is None
    assert two.ada.put("/api/organisation/logo", content=b"no picture").status_code == 422
    assert two.ada.put("/api/organisation/logo", content=b"x" * (logo.MOST_BYTES + 1)).status_code == 413
    url = two.ada.put("/api/organisation/logo", content=picture()).json()["logo"]
    r = ben.get(url)
    assert r.status_code == 200 and r.headers["content-type"] == "image/png" and ben.get("/api/auth/me").json()["organisation"]["logo"] == url
    assert two.ada.get(f"/api/projects/{two.theirs['id']}/site").json()["organisation"] == {"name": "Acme", "logo": url}
    # the other organisation does not see it; who runs the platform does, and may change it
    owen = login(TestClient(two.app), "owen")
    assert owen.get(url).status_code == 404 and TestClient(two.app).get(url).status_code == 401
    assert two.root.get(url).status_code == 200
    assert ben.put("/api/organisation/logo", content=picture()).status_code == 403
    assert two.ada.put(f"/api/platform/organisations/{two.acme}/logo", content=picture()).status_code == 403
    new = two.root.put(f"/api/platform/organisations/{two.acme}/logo", content=picture(colour=(200, 0, 0))).json()["logo"]
    assert new != url and two.root.get("/api/platform").json()["organisations"][1]["logo"] == new
    assert two.root.delete(f"/api/platform/organisations/{two.acme}/logo").json() == {"logo": None} and ben.get(new).status_code == 404
    assert [e["action"] for e in two.ada.get("/api/organisation/activity").json()["events"]][:3] == ["organisation.logo_removed", "organisation.logo", "organisation.logo"]


def test_menu_of_each_project(two):  # noqa: F811
    ws = two.theirs["id"]
    more = two.ada.post("/api/workspaces", json={**BODY, "name": "Another"}).json()["id"]
    m = two.ada.get("/api/organisation/menu").json()
    assert {p["id"] for p in m["projects"]} == {ws, more} and all(p["off"] == [] for p in m["projects"])
    put = lambda who=two.ada, **b: who.put("/api/organisation/menu", json=b)  # noqa: E731
    put(project_ids=[ws], item="pipeline", on=False)
    off = {p["id"]: p["off"] for p in put(item="gap", on=False).json()["projects"]}
    assert off == {ws: ["pipeline", "gap"], more: ["gap"]}
    assert {w["id"]: w["menu_off"] for w in two.ada.get("/api/workspaces").json()} == off
    assert {p["id"]: p["off"] for p in put(item="gap", on=True).json()["projects"]} == {ws: ["pipeline"], more: []}
    assert put(project_ids=[two.ws], item="gap", on=False).status_code == 404       # of the other organisation
    assert put(item="nothing", on=False).status_code == 422
    # a Delivery tab is hidden the same way, one project or all
    assert "delivery.finance" in [t["key"] for t in two.ada.get("/api/organisation/menu").json()["tabs"]]
    off = {p["id"]: p["off"] for p in put(project_ids=[ws], item="delivery.finance", on=False).json()["projects"]}
    assert off == {ws: ["pipeline", "delivery.finance"], more: []}
    assert {p["id"]: p["off"] for p in put(project_ids=[ws], item="delivery.finance", on=True).json()["projects"]} == {ws: ["pipeline"], more: []}
    assert put(item="delivery.overview", on=False).status_code == 422          # Overview and Settings always stay
    ben = login(TestClient(two.app), "ben")
    assert put(ben, item="gap", on=False).status_code == 403
    # saving the project leaves its menu alone
    assert two.ada.put(f"/api/workspaces/{ws}", json=two.theirs | {"name": "Renamed"}).json()["menu_off"] == ["pipeline"]


def test_public_addresses_with_one_and_several_organisations(make_container, settings, tmp_path):
    web = tmp_path / "web"
    (web / "assets").mkdir(parents=True)
    (web / "docs.html").write_text("<title>docs</title>")
    settings.public_frontend_dir, settings.public_site_dir = str(web), str(tmp_path / "public")
    with TestClient(create_app(make_container())) as client:
        run_id, ws = to_review(client)
        a = next(d for d in library(client, ws) if d["code"] == "A")
        client.post(f"/api/runs/{run_id}/documents/{a['id']}/review", json={"decision": "approve", "accept_problems": True})
        client.patch("/api/organisation", json={"name": "iGOT Platform", "address": "igot"})
        url = f"/api/projects/{ws}/public-site"
        st = client.put(url, json={"on": True, "documents": ["overview"], "address": "igot"}).json()
        assert st["url"] == "/public/igot/" and st["base"] == "/public/"
        at = lambda p: client.get(f"/public/{p}")  # noqa: E731
        site = at("igot/data/site.json").json()
        assert "organisation" not in site
        # a second organisation: the address names both, what was released stays, and the old link leads on
        acme = client.post("/api/platform/organisations", json={"name": "Acme Ltd."}).json()
        assert acme["address"] == "acme-ltd" and acme["several"]
        st = client.get(url).json()
        assert st["url"] == "/public/igot/igot/" and st["base"] == "/public/igot/" and st["address"] == "igot" and not st["changed"]
        assert at("igot/igot/data/site.json").json() == site and 'data-to="igot/"' in at("igot/").text and at("igot/go.js").status_code == 200
        assert "url=igot/igot/" in at("").text
        # it has a project with the same address
        client.post("/api/auth/organisation", json={"id": acme["id"]})
        other = client.post("/api/workspaces", json={**BODY, "name": "iGOT"}).json()["id"]
        assert client.get(f"/api/projects/{other}/public-site").json()["base"] == "/public/acme-ltd/"
        assert client.put(f"/api/projects/{other}/public-site", json={"on": True, "documents": ["overview"]}).json()["url"] == "/public/acme-ltd/igot/"
        assert "own address" in at("").text and "acme" not in at("").text and "igot" not in at("").text.lower()
        assert "url=igot/" in at("acme-ltd/").text and at("igot/igot/data/site.json").json() == site
        # another address for the organisation
        assert client.patch(f"/api/platform/organisations/{acme['id']}", json={"address": "igot"}).status_code == 409
        assert client.patch(f"/api/platform/organisations/{acme['id']}", json={"address": "a/b"}).status_code == 422
        assert client.patch(f"/api/platform/organisations/{acme['id']}", json={"address": "acme"}).json()["address"] == "acme"
        assert at("acme/igot/data/site.json").status_code == 200 and 'data-to="../../acme/igot/"' in at("acme-ltd/igot/").text
        # the logo is on the public site after the next update
        client.post("/api/auth/organisation", json={"id": "default"})
        client.put("/api/organisation/logo", content=picture())
        assert client.get(url).json()["changed"] and "organisation" not in at("igot/igot/data/site.json").json()
        assert not client.put(url, json={"on": True, "documents": ["overview"]}).json()["changed"]
        o = at("igot/igot/data/site.json").json()["organisation"]
        assert o["name"] == "iGOT Platform" and at(f"igot/igot/{o['logo']}").content[:4] == b"\x89PNG"
        assert client.get(f"{url}/site.zip").headers["content-disposition"].endswith('"igot-igot-docs-site.zip"')
        # one organisation again: the short address is back, and the long one leads to it. No project of Acme is left over
        settings.public_frontend_dir = str(tmp_path / "gone")        # the reading part is not needed to move a site
        client.delete(f"/api/projects/{other}")
        assert at("acme/igot/").status_code == 404 and at("acme-ltd/igot/").status_code == 404
        assert client.delete(f"/api/platform/organisations/{acme['id']}").status_code == 200
        assert client.get(url).json()["url"] == "/public/igot/" and "<title>docs" in at("igot/").text and 'data-to="../"' in at("igot/igot/").text
        assert at(f"igot/{o['logo']}").status_code == 200
