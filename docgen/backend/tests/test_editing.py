"""A person changes the text of a document: no model is asked, at any time, and nothing a person wrote is lost."""
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.domain.validate_docs import drop_unused_sources
from app.main import create_app
from app.models import DocumentVersion, Feature, MasterFeature, StageRun
from tests.test_stage1_api import BODY

TEXT = "# Overview\n\n## Summary\n\nFirst statement.[^1]\n\nSecond statement.[^2]\n\n---\n\n[^1]: D1: BRD\n[^2]: D2: FRS\n"


def finished_document(c, client) -> tuple[str, str]:
    """One approved document of a run in which every step is finished."""
    run_id = client.post("/api/workspaces", json=BODY).json()["latest_run_id"]
    ws = client.get(f"/api/runs/{run_id}").json()["workspace_id"]
    with c.session_factory() as db:
        m = MasterFeature(workspace_id=ws, name="AI Tutor", canon="ai tutor", category="feature")
        db.add(m)
        db.flush()
        f = Feature(run_id=run_id, master_id=m.id, position=1, input_label="AI Tutor", resolution="manual", name="AI Tutor", documents=["A"])
        db.add(f)
        db.flush()
        v = DocumentVersion(run_id=run_id, feature_id=f.id, master_id=m.id, code="A", doc_key="overview", version=1, is_latest=True, status="approved",
                            origin="model", title="Overview", inputs_fingerprint="x", markdown=TEXT, content={"sections": [], "citation_labels": {}},
                            diagrams=[], citations=[], open_questions=[], models=[], issues=[])
        db.add(v)
        for s in db.scalars(select(StageRun).where(StageRun.run_id == run_id)):
            s.status, s.output = "completed", {"done": True}
        db.commit()
        return run_id, v.id


def test_a_document_can_be_edited_at_any_time_without_a_model(make_container):
    """After everything was approved: a draft beside the approved version, or approved in one go. Sources of removed text go too."""
    c = make_container()
    with TestClient(create_app(c)) as client:
        run_id, v = finished_document(c, client)
        url = f"/api/runs/{run_id}/documents"
        full = client.get(f"{url}/{v}").json()
        assert full["can_edit"] and full["can_approve"] and full["status"] == "approved"

        new = client.put(f"{url}/{v}/markdown", json={"markdown": full["markdown"].replace("Second statement.[^2]\n\n", ""), "comment": "Shorter"})
        assert new.status_code == 200, new.text
        new = new.json()
        assert new["status"] == "draft" and new["origin"] == "human" and new["version"] == 2 and "[^2]" not in new["markdown"] and "[^1]: " in new["markdown"]
        with c.session_factory() as db:
            assert db.get(DocumentVersion, v).status == "approved"      # readers keep it
            assert db.scalar(select(StageRun.status).where(StageRun.run_id == run_id, StageRun.stage_no == 15)) == "ready"
        assert not client.get(f"{url}/{v}").json()["can_edit"]
        assert client.put(f"{url}/{v}/markdown", json={"markdown": full["markdown"]}).status_code == 409      # no longer the newest
        assert client.post(f"{url}/{new['id']}/review", json={"decision": "approve"}).json()["status"] == "approved"

        again = client.put(f"{url}/{new['id']}/markdown", json={"markdown": new["markdown"] + "\nOne more line.\n", "approve": True}).json()
        assert again["status"] == "approved" and again["version"] == 3
        wrong = client.put(f"{url}/{again['id']}/markdown", json={"markdown": again["markdown"] + "\nA claim.[^9]\n", "approve": True}).json()
        assert wrong["status"] == "draft" and any("[^9]" in i["message"] for i in wrong["issues"])
        # an identifier that left the approved requirements after the document was written is not the fault of this edit
        with c.session_factory() as db:
            d = db.get(DocumentVersion, wrong["id"])
            d.markdown, d.issues = "# T\n\nOld AI-TUTOR-FR-900 here.\n", []
            db.commit()
        kept = client.put(f"{url}/{wrong['id']}/markdown", json={"markdown": "# T\n\nOld AI-TUTOR-FR-900 here. New AI-TUTOR-FR-901 here.\n"}).json()
        assert [i["message"][:16] for i in kept["issues"]] == ["AI-TUTOR-FR-901 "]

        with c.session_factory() as db:
            db.scalar(select(StageRun).where(StageRun.run_id == run_id, StageRun.stage_no == 13)).status = "running"
            db.commit()
        busy = client.put(f"{url}/{kept['id']}/markdown", json={"markdown": "# T\n\nAnything at all.\n"})
        assert busy.status_code == 409 and "Step 13" in busy.json()["detail"]
        assert drop_unused_sources("# A\n\nText.\n\n---\n\n[^1]: D1\n", "Text.[^1]") == "# A\n\nText.\n"
