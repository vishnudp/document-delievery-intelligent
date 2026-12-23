"""The master prompt names the feature it is used for, and the model fills tables whose rows are checked like sentences."""
import re

from fastapi.testclient import TestClient

from app.domain import drawing, project, public_site
from app.domain.docspecs import SPECS
from app.main import create_app
from app.prompts.guard import check_output, without_unsupported
from app.prompts.registry import PromptRegistry
from tests.conftest import default_responder
from tests.flow import start
from tests.test_options import finish, job, text, to_documents


def test_placeholders():
    out = project.fill("<FeatureName> on <Platform>\n<JiraIssues>\n<JiraKeys>", "Moderated Assessment", "HLD", ["KB-1", "KB-2"], platform="iGOT",
                       issues=[{"key": "KB-1", "summary": "Create it", "type": "Epic", "status": "Done"}])
    assert out == "Moderated Assessment on iGOT\n- KB-1: Create it (Epic, Done)\n- KB-2\nKB-1, KB-2"


def test_no_prompt_is_written_for_one_feature_only():
    """Everything is phrased for any feature: its name comes from the placeholder."""
    for spec in SPECS.values():
        for s in spec:
            assert "oderated" not in s["title"] + s.get("guidance", "") and "<" not in re.sub("<FeatureName>", "", s["title"] + s.get("guidance", ""))


def test_rows_are_checked(settings):
    t = PromptRegistry(settings.prompts_dir).get("documents.section").model_copy(update={"output_schema": drawing.table_schema(2)})
    row = lambda a, b, c: {"cells": [a, b], "citations": c}  # noqa: E731
    answer = lambda rows: __import__("json").dumps({"rows": rows, "paragraphs": [], "open_questions": []})  # noqa: E731
    src, titles = {"D1#1": "It was released in Q7."}, {"D1#1": "KB-12 Event Hub"}
    assert check_output(answer([row("KB-12", "Q7", ["D1#1"])]), t, {"D1#1"}, src, titles)[1].ok
    assert "no citation" in check_output(answer([row("KB-12", "Q7", [])]), t, {"D1#1"}, src, titles)[1].errors[0]
    bad = [row("KB-12", "Q7", ["D1#1"]), row("KB-12", "Live for 40 ministries", ["D1#1"])]
    assert "'40' does not appear" in check_output(answer(bad), t, {"D1#1"}, src, titles)[1].errors[0]
    assert len(without_unsupported(answer(bad), t, {"D1#1"}, src, 0.5, titles)[0]["rows"]) == 1


def test_master_prompt_of_one_feature(make_container):
    seen = []

    def responder(alias, req):
        if "Write the section" in req.system:
            seen.append((req.system, req.messages[0]["content"]))
        return default_responder(alias, req)

    with TestClient(create_app(make_container(responder))) as client:
        run_id, ws = to_documents(client)
        assert any("## Event Hub – Evolution and Consumption Overview Summary" in s for s, _ in seen)
        assert not any("<FeatureName>" in s + u for s, u in seen) and any("Compare Event Hub with" in u for _, u in seen)
        over = text(client, run_id, "A")
        assert "# Event Hub – Evolution and Consumption Overview Summary" in over and "## Event Hub: ecosystem" in over
        assert "| Release or quarter | Epic or story |" in over and "## Jira and document traceability matrix" in over and "Issue of the feature" in over
        content = {"sections": [{"key": x["key"], "title": x["title"].replace("<FeatureName>", "Event Hub"), "llm": x["llm"]} for x in SPECS["A"]]}
        public = public_site.clean(over, content, "features/event-hub/overview.md", set(), {"mock.atlassian.net"})
        assert "## Evolution timeline" in public and "## Business objectives" in public and "| Release or quarter | Original requirement |" in public
        assert not any(x in public for x in ("## Jira and document", "## Sources and Jira", "gap analysis", "## Additional related", "Jira issue |", "atlassian"))
        finish(client, run_id)
        mid = next(m["id"] for m in client.get("/api/library/features", params={"workspace_id": ws}).json()["features"] if "Event Hub" in m["name"])
        url = f"/api/library/features/{mid}/prompts"
        m = client.get(url).json()["master"]
        assert "Event Hub" in m["default"] and "<FeatureName>" not in m["default"] and "<DocumentName>" in m["default"] and m["own"] is None
        assert client.put(url, json={"text": m["default"]}).json()["master"]["own"] is None             # nothing changed
        mine = "Write <DocumentName> for <FeatureName>. Put the learners first."
        assert client.put(url, json={"text": mine}).json()["master"]["own"] == mine
        seen.clear()
        client.post(url.replace("/prompts", "/write"), json={"codes": ["C"]})
        job(client, run_id)
        assert seen and all("Write SRS for Event Hub. Put the learners first." in s and "Senior Product Analyst" not in s for s, _ in seen)
        assert "Written with the prompt of this feature." in text(client, run_id, "C")
        assert client.put(url, json={"text": ""}).json()["master"]["own"] is None


def test_public_tables_have_no_jira_column():
    md = "| Area | Before | Jira issue | Sources |\n|---|---|---|---|\n| Use | a \\| b | KB-1 | [^1] |\n\ntext\n"
    assert public_site.without_team_columns(md) == "| Area | Before |\n| --- | --- |\n| Use | a \\| b |\n\ntext"
