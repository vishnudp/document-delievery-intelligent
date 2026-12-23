"""Nothing blocks a run, single documents, prompts of one feature, Rovo, newest branches."""
import asyncio
import json
import stat
import time

import pytest
from fastapi.testclient import TestClient

from app.domain import drawing, rovo_chat
from app.domain.branches import choose
from app.llm.config import LLMConfig, ModelConfig, ProviderConfig
from app.llm.providers.base import LLMRequest, ProviderError
from app.llm.providers.rovo import RovoProvider, settings_for
from app.llm.router import WorkspaceLLMPolicy
from app.main import create_app
from app.models import DocumentVersion, Feature, FeatureRepo, RequirementSet
from app.pipeline.handlers import stage16_preview
from app.prompts.guard import without_unsupported
from app.prompts.registry import PromptRegistry
from app.tools.github import GitHubIntegration
from tests.conftest import default_responder, llm_config
from tests.fake_llm import respond
from tests.flow import approve, start, to_gate_b
from tests.test_stage1_api import BODY, wait_for


def to_documents(client) -> tuple[str, str]:
    run_id, ws_id = to_gate_b(client, text="Event Hub")
    start(client, run_id, 11)
    start(client, run_id, 12)
    approve(client, run_id, 12)
    assert start(client, run_id, 13)["status"] == "completed"
    return run_id, ws_id


def finish(client, run_id) -> None:
    """From step 14 to approved documents."""
    for n in (14, 15):
        start(client, run_id, n)
    docs = client.get(f"/api/runs/{run_id}/documents").json()["documents"]
    r = client.post(f"/api/runs/{run_id}/gates/15/decision", json={"decision": "approve", "documents": [d["id"] for d in docs], "accept_problems": True})
    assert r.status_code == 200, r.text


def docs_of(client, run_id) -> dict[str, dict]:
    return {d["code"]: d for d in client.get(f"/api/runs/{run_id}/documents").json()["documents"]}


def text(client, run_id, code) -> str:
    return client.get(f"/api/runs/{run_id}/documents/{docs_of(client, run_id)[code]['id']}").json()["markdown"]


# ------------------------------------------------------------------ diagrams

GRAPH = {"nodes": [{"id": "a", "label": "Learner", "type": "person"}, {"id": "b", "label": 'Tutor "page"; {x}', "type": "screen"},
                   {"id": "c", "label": "Answer service", "type": "service"}, {"id": "lost", "label": "Nothing", "type": "data"}],
         "edges": [{"from": "a", "to": "b", "statement": "asks; a question", "citations": ["R1"]}, {"from": "b", "to": "c", "statement": "sends it", "citations": ["R2"]},
                   {"from": "c", "to": "b", "statement": "returns the answer", "citations": ["R2"]}, {"from": "b", "to": "nowhere", "statement": "x", "citations": ["R2"]}]}


@pytest.mark.parametrize("kind", list(drawing.KINDS))
def test_every_kind_of_diagram_is_drawn_from_nodes_and_edges(kind):
    m = drawing.mermaid(kind, GRAPH)
    assert m and "Nothing" not in m and "nowhere" not in m and "{x}" not in m
    assert drawing.mermaid(kind, {**GRAPH, "edges": GRAPH["edges"][:1]}) is None
    assert drawing.edge_citations(GRAPH) == ["R1", "R2"]


def test_documents_have_diagrams_and_one_bad_statement_is_left_out(make_container):
    with TestClient(create_app(make_container())) as client:
        run_id, _ = to_documents(client)
        for code in "ACEFGH":
            assert docs_of(client, run_id)[code]["diagrams"], code
        assert "_What this diagram is drawn from:_[^" in text(client, run_id, "F")
    t = PromptRegistry.load().get("documents.section") if hasattr(PromptRegistry, "load") else make_container().prompts.get("documents.section")
    item = lambda s, c: {"kind": "paragraph", "statement": s, "citations": c, "confidence": "high"}  # noqa: E731
    answer = {"paragraphs": [item("Learners ask.", ["R1"]), item("It takes 5 minutes.", ["R1"]), item("They get an answer.", ["R1", "gone"])], "open_questions": []}
    data, report = without_unsupported(json.dumps(answer), t, {"R1"}, {"R1": "Learners ask and get an answer."})
    assert [p["statement"] for p in data["paragraphs"]] == ["Learners ask.", "They get an answer."] and data["paragraphs"][1]["citations"] == ["R1"]
    assert "left out" in report.warnings[0]
    assert without_unsupported(json.dumps({**answer, "paragraphs": answer["paragraphs"][1:2]}), t, {"R1"}, {"R1": "x"}) == (None, None)


# ------------------------------------------------------------------ one document

def job(client, run_id, n=15, want=("awaiting_review",)):
    for _ in range(1500):
        s = client.get(f"/api/runs/{run_id}").json()["stages"]
        if s[n - 1]["status"] in want and not any(x["status"] == "running" for x in s):
            return s
        time.sleep(0.02)
    raise AssertionError([(x["stage_no"], x["status"], x["error"]) for x in s if x["stage_no"] > 12])


def test_delete_one_document_and_create_only_that_one(make_container):
    box = make_container()
    with TestClient(create_app(box)) as client:
        run_id, ws = to_documents(client)
        finish(client, run_id)
        before = docs_of(client, run_id)
        mid = client.get("/api/library/features", params={"workspace_id": ws}).json()["features"]
        mid = next(m["id"] for m in mid if "Event Hub" in m["name"])
        url = f"/api/library/features/{mid}"
        assert "(hld.md)" in text(client, run_id, "A")
        assert client.post("/api/library/documents/delete", json={"ids": [before["F"]["id"], before["I"]["id"]]}).json()["deleted"] == 2
        overview = text(client, run_id, "A")
        assert "(hld.md)" not in overview and "(srs.md)" in overview           # no link to a page that is gone
        plan = client.get(f"{url}/write").json()
        have = {d["code"]: d["latest"] for d in plan["documents"]}
        assert have["F"] is None and have["I"] is None and have["C"]["version"] == 1 and plan["why_not"] is None and plan["busy_step"] is None
        assert client.post(f"{url}/write", json={"codes": ["Z9"]}).status_code == 422
        assert client.post(f"{url}/write", json={"codes": ["F"], "model": "online-x"}).status_code == 422     # the project allows no online model
        assert client.post(f"{url}/write", json={"codes": ["F"]}).status_code == 202
        job(client, run_id)
        after = docs_of(client, run_id)
        assert set(after) == set(before) - {"I"}                                # the other deleted one stays deleted
        assert after["F"]["version"] == 2 and after["F"]["status"] == "draft"   # its number is not used twice
        for code in set(after) - {"F"}:
            assert after[code]["id"] == before[code]["id"] and after[code]["status"] == "approved", code
        assert "(hld.md)" in text(client, run_id, "A")
        # an existing one again, with the same result stored as a new version
        assert client.post(f"{url}/write", json={"codes": ["C"]}).status_code == 202
        job(client, run_id)
        assert docs_of(client, run_id)["C"]["version"] == 2 and docs_of(client, run_id)["F"]["version"] == 2
        # others cite sections of the overview: another overview must not turn them into errors
        with box.session_factory() as db:
            d = db.get(DocumentVersion, docs_of(client, run_id)["F"]["id"])
            d.citations = [*d.citations, "DOC:A/capabilities"]
            db.commit()
        assert client.post(f"{url}/documents/A/paste", json={"markdown": "# Other\n\n## Something else\n\nText that explains the feature in other words."}).status_code == 201
        job(client, run_id)
        s16 = next(s for s in client.get(f"/api/runs/{run_id}").json()["stages"] if s["stage_no"] == 14)
        assert s16["status"] == "completed", s16["error"]
        assert any("no longer exists" in i["message"] for f in s16["output"]["features"].values() for i in f["documents"].get("F", []))


def test_a_feature_without_analysis_says_what_to_do(make_container):
    with TestClient(create_app(make_container())) as client:
        run_id, ws = to_gate_b(client, text="Event Hub")
        mid = next(m["id"] for m in client.get("/api/library/features", params={"workspace_id": ws}).json()["features"] if "Event Hub" in m["name"])
        assert "steps 5 to 12" in client.get(f"/api/library/features/{mid}/write").json()["why_not"]
        assert client.post(f"/api/library/features/{mid}/write", json={"codes": ["C"]}).status_code == 409


# ------------------------------------------------------------------ prompts

def test_prompts_of_the_project_and_of_one_feature(make_container):
    seen = []

    def responder(alias, req):
        seen.append(req.system + req.messages[0]["content"])
        return default_responder(alias, req)

    with TestClient(create_app(make_container(responder))) as client:
        run_id, ws = to_documents(client)
        finish(client, run_id)
        p = client.get(f"/api/projects/{ws}/prompt").json()
        shown = next(d for d in p["document_types"] if d["code"] == "C")
        default = {s["key"]: s["guidance"] for s in shown["sections"]}
        r = client.put(f"/api/projects/{ws}/prompt", json={"text": p["text"], "sections": {"srs": {**default, "users": "Name every role of the state admins."}}})
        assert r.status_code == 200, r.text
        assert r.json()["sections"] == {"srs": {"users": "Name every role of the state admins."}}        # only the difference is kept
        mid = next(m["id"] for m in client.get("/api/library/features", params={"workspace_id": ws}).json()["features"] if "Event Hub" in m["name"])
        url = f"/api/library/features/{mid}"
        own = next(d for d in client.get(f"{url}/prompts").json()["documents"] if d["code"] == "C")
        assert next(s for s in own["sections"] if s["key"] == "users")["default"] == "Name every role of the state admins."
        body = {"extra": "Use British spelling.", "sections": {"behaviour": "Tell it as a story of one learner.", "users": "Name every role of the state admins."}}
        own = next(d for d in client.put(f"{url}/prompts/srs", json=body).json()["documents"] if d["code"] == "C")
        assert own["extra"] == "Use British spelling." and {s["key"] for s in own["sections"] if s["own"]} == {"behaviour"}
        assert next(d for d in client.get(f"{url}/write").json()["documents"] if d["code"] == "C")["changed_prompt"]
        seen.clear()
        client.post(f"{url}/write", json={"codes": ["C"]})
        job(client, run_id)
        asked = "\n".join(seen)
        assert "Name every role of the state admins." in asked and "Tell it as a story of one learner." in asked and "Use British spelling." in asked
        assert "Written with the prompt of this feature." in text(client, run_id, "C")
        own = next(d for d in client.put(f"{url}/prompts/srs", json={}).json()["documents"] if d["code"] == "C")
        assert not own["extra"] and not any(s["own"] for s in own["sections"])


# ------------------------------------------------------------------ Rovo Chat

ANSWER = """```markdown
# HLD

## Architecture overview
The portal asks the event service.

```mermaid
flowchart TB
  A --> B
```

## Data flow
## Not used
Text. See GET /api/unknown for more.
```"""


def test_request_for_rovo_chat_and_its_answer(make_container):
    with TestClient(create_app(make_container())) as client:
        run_id, ws = to_documents(client)
        finish(client, run_id)
        mid = next(m["id"] for m in client.get("/api/library/features", params={"workspace_id": ws}).json()["features"] if "Event Hub" in m["name"])
        url = f"/api/library/features/{mid}/documents/F"
        r = client.get(f"{url}/rovo-request").json()
        assert r["can_save"] and r["jira_keys"] and r["jira_keys"][0] in r["text"] and "## Architecture overview" in r["text"] and "Mermaid" in r["text"]
        assert "INPUTS" not in r["text"] and "mock-org/event-service (branch develop)" in r["text"]
        before = docs_of(client, run_id)
        v = client.post(f"{url}/paste", json={"markdown": ANSWER})
        assert v.status_code == 201, v.text
        job(client, run_id)
        now = docs_of(client, run_id)
        assert now["F"]["version"] == 2 and now["F"]["origin"] == "human" and now["F"]["models"] == ["rovo-chat"] and now["F"]["status"] == "draft"
        assert all(i["severity"] == "warning" for i in now["F"]["issues"]) and {c: d["id"] for c, d in now.items() if c != "F"} == {c: d["id"] for c, d in before.items() if c != "F"}
        md = text(client, run_id, "F")
        assert md.count("# ") >= 4 and md.startswith("# Event Hub") and "Written with Rovo Chat" in md and "```mermaid" in md
        # running step 13 again does not replace what a person brought
        client.post(f"/api/runs/{run_id}/stages/13/reopen")
        start(client, run_id, 13)
        assert docs_of(client, run_id)["F"]["id"] == now["F"]["id"]


def test_answer_is_split_into_sections():
    md = rovo_chat.parse(ANSWER)
    assert md.startswith("# HLD") and not md.endswith("```")
    assert [(s["title"], len(s["blocks"])) for s in rovo_chat.sections(md)] == [("Architecture overview", 1), ("Data flow", 0), ("Not used", 1)]


# ------------------------------------------------------------------ Rovo as a model

TOOL = """#!/usr/bin/env python3
import json, pathlib, sys
args = sys.argv[1:]
if args[:2] == ["auth", "status"]:
    sys.exit(0 if not pathlib.Path(__file__).with_name("signed-out").exists() else 1)
if args[:2] == ["auth", "login"]:
    assert args[2] == "--email" and args[4:] == ["--token"], args
    token = sys.stdin.read().strip()
    with pathlib.Path(__file__).with_name("logins").open("a") as f: f.write(args[3] + " " + token + "\\n")
    if token == "bad": print("Error: token bad was refused"); sys.exit(1)
    pathlib.Path(__file__).with_name("signed-out").unlink(missing_ok=True)
    sys.exit(0)
assert args[0] == "run" and args[1] == "--config-file", args
if pathlib.Path(__file__).with_name("signed-out").exists():
    print("Error: not authenticated, run auth login"); sys.exit(1)
if pathlib.Path(__file__).with_name("switched-off").exists():
    print("── You can't access Rovo Dev CLI in this organization ──\\nTo use it, ask your administrator to enable it.\\nPin BILLING_CLOUD_ID\\n✗ Error: failed to execute the command"); sys.exit(1)
pathlib.Path(__file__).with_name("site").write_text(__import__("os").environ.get("BILLING_CLOUD_ID", ""))
request = pathlib.Path("request.md").read_text()
assert [p.name for p in pathlib.Path(".").iterdir()] == ["request.md"]
pathlib.Path(__file__).with_name("last-request").write_text(request)
pathlib.Path("answer.json").write_text(json.dumps({"got": len(request)}))
print("\\x1b[32mdone\\x1b[0m")
"""


@pytest.fixture
def tool(tmp_path):
    p = tmp_path / "bin" / "rovo"
    p.parent.mkdir()
    p.write_text(TOOL)
    p.chmod(p.stat().st_mode | stat.S_IXUSR)
    return p


MODEL = ModelConfig(alias="rovo", provider="rovo", model="auto", locality="online", whole_document=True, source_chars=50_000)


def test_rovo_command_line_tool(tool):
    p = RovoProvider(ProviderConfig(type="rovo_cli", command=str(tool), timeout_s=20))
    req = LLMRequest(system="RULES", messages=[{"role": "user", "content": "Write it"}], json_schema={}, temperature=0, max_tokens=10)
    assert p.unavailable() is None and json.loads(asyncio.run(p.complete(MODEL, req)).text) == {"got": len("RULES\n\nWrite it")}
    assert asyncio.run(p.health(MODEL)) == (True, "Rovo answered a test question")
    tool.with_name("signed-out").touch()
    assert not asyncio.run(p.health(MODEL))[0]
    with pytest.raises(ProviderError, match="auth login"):
        asyncio.run(p.complete(MODEL, req))
    assert "not installed" in RovoProvider(ProviderConfig(type="rovo_cli", command="no-such-tool rovodev")).unavailable()
    perms = settings_for(MODEL, tool.parent)["toolPermissions"]
    assert perms["default"] == "deny" and perms["bash"]["default"] == "deny"


def test_rovo_switched_off_by_the_organisation(tool, monkeypatch):
    """Being signed in is not enough. The reason is shown, and Rovo is not asked again for every document."""
    monkeypatch.setenv("BILLING_CLOUD_ID", "cloud-1")
    p = RovoProvider(ProviderConfig(type="rovo_cli", command=str(tool), timeout_s=20))
    assert asyncio.run(p.health(MODEL))[0] and tool.with_name("site").read_text() == "cloud-1" and p.unavailable() is None
    off = tool.with_name("switched-off")
    off.touch()
    ok, why = asyncio.run(p.health(MODEL))
    assert not ok and "switched off" in why and "switched off" in p.unavailable()
    assert p.setup()["installed"] and "switched off" in p.setup()["refused"]
    off.unlink()
    assert asyncio.run(p.health(MODEL))[0] and p.unavailable() is None       # "Check again" after it was switched on


def test_rovo_signs_in_with_the_token_of_the_environment(tool, monkeypatch):
    p = RovoProvider(ProviderConfig(type="rovo_cli", command=str(tool), timeout_s=20))
    req = LLMRequest(system="RULES", messages=[{"role": "user", "content": "Write it"}], json_schema={}, temperature=0, max_tokens=10)
    tool.with_name("signed-out").touch()
    monkeypatch.setenv("ROVO_API_TOKEN", "good")
    with pytest.raises(ProviderError, match="ROVO_EMAIL is missing"):
        asyncio.run(p.complete(MODEL, req))
    monkeypatch.setenv("ROVO_EMAIL", "a@example.com")
    assert p.setup() == {"installed": True, "refused": None, "email_set": True, "token_set": True}
    for _ in range(2):
        asyncio.run(p.complete(MODEL, req))
    assert tool.with_name("logins").read_text() == "a@example.com good\n"        # once, not for every document
    monkeypatch.setenv("ROVO_API_TOKEN", "bad")
    ok, why = asyncio.run(p.health(MODEL))
    assert not ok and "could not sign in" in why and "bad" not in why and "***" in why


def test_the_project_chooses_who_writes_the_documents(make_container):
    c, _ = with_rovo(make_container, lambda alias, req: "{}")
    names = lambda **o: [m.alias for m in c.router.resolve("long_document", WorkspaceLLMPolicy(**o)).candidates]  # noqa: E731
    assert names(allow_online=True) == ["rovo", "local-good"] and names(allow_online=False) == ["local-good"]
    assert names(allow_online=True, route_overrides={"long_document": "rovo"}) == ["rovo", "local-good"]
    assert names(allow_online=True, route_overrides={"long_document": "local-good"}) == ["local-good"]      # never Rovo instead


def with_rovo(make_container, answer):
    """A container whose documents are written by a whole-document model first."""
    c = make_container()
    cfg = llm_config()
    raw = cfg.model_dump()
    raw["providers"]["rovo"] = {"type": "fake"}
    raw["models"]["rovo"] = {"provider": "rovo", "model": "auto", "locality": "online", "whole_document": True, "source_chars": 60_000}
    raw["routes"]["long_document"] = ["rovo", "local-good"]
    c.router.config = LLMConfig.model_validate(raw)
    provider = type(c.router.providers["fake_local"])(c.router.config.providers["rovo"], answer)
    c.router.providers["rovo"] = provider
    return c, provider


def test_rovo_writes_whole_documents_and_the_own_model_takes_over(make_container, monkeypatch):
    down = []

    def answer(alias, req):
        return "__ERROR__" if down else respond(req.system, req.messages[0]["content"])

    c, rovo = with_rovo(make_container, answer)
    monkeypatch.setitem(BODY, "llm_policy", {"allow_online": True, "data_classification": "internal"})
    with TestClient(create_app(c)) as client:
        run_id, ws = to_gate_b(client, text="Event Hub")
        start(client, run_id, 11)
        start(client, run_id, 12)
        approve(client, run_id, 12)
        own = c.router.providers["fake_local"]
        n = len(own.calls)
        rovo.calls.clear()      # step 1 asked it a test question
        st = start(client, run_id, 13)
        assert st["status"] == "completed" and st["output"]["failed"] == 0, st
        docs = docs_of(client, run_id)
        assert len(rovo.calls) == sum(1 for d in docs.values() if d["models"]) and len(own.calls) == n       # one request for each document
        assert docs["F"]["models"] == ["rovo"] and docs["F"]["diagrams"] and "jira_issues" not in (rovo.calls[0][1].messages[0]["content"].split("INPUTS:")[1])
        finish(client, run_id)
        mid = next(m["id"] for m in client.get("/api/library/features", params={"workspace_id": ws}).json()["features"] if "Event Hub" in m["name"])
        down.append(1)
        client.post(f"/api/library/features/{mid}/write", json={"codes": ["F"], "feedback": "Shorter."})      # without a change no model would be asked
        job(client, run_id)
        assert docs_of(client, run_id)["F"]["models"] == ["local-good"] and docs_of(client, run_id)["F"]["version"] == 2
        assert any("did not answer" in w for w in client.get(f"/api/runs/{run_id}").json()["stages"][12]["warnings"])
        # asked for by name: no silent replacement
        client.post(f"/api/library/features/{mid}/write", json={"codes": ["F"], "model": "rovo", "feedback": "Longer."})
        s = job(client, run_id, 15)
        assert docs_of(client, run_id)["F"]["version"] == 2 and s[12]["output"]["failed"] == 1


# ------------------------------------------------------------------ nothing blocks

def test_steps_3_to_6_can_be_continued_without_every_answer(make_container):
    c = make_container()
    with TestClient(create_app(c)) as client:
        run_id = client.post("/api/workspaces", json=BODY).json()["latest_run_id"]
        ws = client.get(f"/api/runs/{run_id}").json()["workspace_id"]
        start(client, run_id, 1)
        assert client.post(f"/api/runs/{run_id}/stages/4/proceed").status_code == 409
        client.post(f"/api/runs/{run_id}/imports", json={"name": "d", "text": "Event Hub\nCompletely unknown thing"})
        wait_for(client, run_id, 2)
        client.post(f"/api/workspaces/{ws}/repositories", json={"full_name": "mock-org/event-service", "kind": "backend"})
        for n in (3, 4, 5, 6):
            assert start(client, run_id, n)["status"] == "awaiting_review", n
            if n == 5:
                fids = [f["id"] for f in client.get(f"/api/runs/{run_id}/features").json()["features"]]
                client.put(f"/api/runs/{run_id}/features/documents", json={"feature_ids": fids[1:], "mode": "custom", "documents": ["G"]})
                client.put(f"/api/runs/{run_id}/features/documents", json={"feature_ids": fids[:1], "mode": "custom", "documents": []})
            check = client.get(f"/api/runs/{run_id}/stages/{n}/check").json()
            assert check["can_proceed"] and (check["problems"] or n == 4), n
            r = client.post(f"/api/runs/{run_id}/stages/{n}/proceed")
            assert r.status_code == 200 and (r.json()["decided"] or n == 4), r.text
        docs = {f["name"]: f["documents"] for f in client.get(f"/api/runs/{run_id}/features").json()["features"]}
        assert any(set(d) == {"G", "F", "D", "C"} for d in docs.values()) and any(len(d) == 9 for d in docs.values()), docs
        with c.session_factory() as db:
            assert all(fr.selected_sha and not fr.needs_choice for fr in db.query(FeatureRepo).filter_by(included=True))
        assert start(client, run_id, 7)["status"] == "awaiting_review"
        assert any(a["action"] == "stage.proceeded" for a in client.get(f"/api/runs/{run_id}/audit").json())


def test_open_conflicts_become_questions(make_container):
    c = make_container()

    def leave(run_id):
        pass

    with TestClient(create_app(c)) as client:
        run_id, _ = to_gate_b(client, text="Event Hub", decide=leave)
        client.post(f"/api/runs/{run_id}/stages/10/reopen")
        with c.session_factory() as db:
            rs = db.query(RequirementSet).filter_by(run_id=run_id).first()
            rs.conflicts = [{"statement": "Two limits are given.", "requirements": ["X-1", "X-2"]}]
            db.commit()
        start(client, run_id, 10)
        url = f"/api/runs/{run_id}/gates/10/decision"
        assert client.post(url, json={"decision": "approve"}).status_code == 422
        assert client.post(url, json={"decision": "approve", "accept_problems": True}).status_code == 200
        with c.session_factory() as db:
            rs = db.query(RequirementSet).filter_by(run_id=run_id).first()
            assert rs.conflicts[0]["resolution"] == "open_question" and "Two limits are given." in rs.open_questions[-1]


def test_documents_with_errors_can_be_accepted(make_container):
    c = make_container()
    with TestClient(create_app(c)) as client:
        run_id, _ = to_documents(client)
        with c.session_factory() as db:
            v = db.query(DocumentVersion).filter_by(run_id=run_id, code="F", is_latest=True).one()
            v.origin = "human"       # edited by a person: drawing the diagrams does not write it again
            v.markdown += "\nSee GET /api/not-there for details.\n"
            db.delete(db.query(DocumentVersion).filter_by(run_id=run_id, code="I").one())
            db.commit()
        assert start(client, run_id, 14)["status"] == "failed"
        assert client.get(f"/api/runs/{run_id}/stages/14/check").json()["can_proceed"]
        r = client.post(f"/api/runs/{run_id}/stages/14/proceed").json()
        assert any("without User manual" in x for x in r["decided"]) and any("HLD keeps 1 known error" in x for x in r["decided"])
        with c.session_factory() as db:
            assert "I" not in db.query(Feature).filter_by(run_id=run_id).first().documents
        assert start(client, run_id, 15)["status"] == "awaiting_review"
        docs = docs_of(client, run_id)
        url = f"/api/runs/{run_id}/documents/{docs['F']['id']}/review"
        assert client.post(url, json={"decision": "approve"}).status_code == 422
        assert client.post(url, json={"decision": "approve", "accept_problems": True}).json()["status"] == "approved"
        body = {"decision": "approve", "documents": [d["id"] for d in docs.values()]}
        assert client.post(f"/api/runs/{run_id}/gates/15/decision", json=body).status_code == 422
        assert client.post(f"/api/runs/{run_id}/gates/15/decision", json={**body, "accept_problems": True}).status_code == 200


def test_finish_without_a_docs_repository(make_container, monkeypatch):
    monkeypatch.setattr(stage16_preview, "docs_repo", lambda s: None)
    with TestClient(create_app(make_container())) as client:
        run_id, _ = to_documents(client)
        finish(client, run_id)
        st = start(client, run_id, 16)
        assert st["status"] == "completed" and st["output"]["local_only"] and st["output"]["add"] == st["output"]["files"]
        s = client.get(f"/api/runs/{run_id}").json()["stages"]
        assert s[16]["status"] == "completed" and "no docs repository" in s[16]["output"]["reason"] and s[17]["status"] == "ready"
        assert client.get(f"/api/runs/{run_id}/publication/bundle.zip").status_code == 200
        assert start(client, run_id, 18)["status"] == "completed"
        assert "Not published" in client.get(f"/api/runs/{run_id}/report.md").text


def test_finish_without_publishing_although_there_is_a_repository(make_container):
    with TestClient(create_app(make_container())) as client:
        run_id, _ = to_documents(client)
        url = f"/api/runs/{run_id}/finish-without-publishing"
        assert client.post(url).status_code == 422          # nothing is approved yet
        finish(client, run_id)
        start(client, run_id, 16)
        assert start(client, run_id, 17)["status"] == "awaiting_review"
        assert client.post(url).json() == {"started": True}
        s = wait_for(client, run_id, 18)
        assert s["status"] == "completed"
        # publishing later is still possible
        assert client.post(f"/api/runs/{run_id}/stages/16/reopen").status_code == 200
        assert start(client, run_id, 16)["status"] == "completed"
        assert start(client, run_id, 17)["status"] == "awaiting_review"


# ------------------------------------------------------------------ branches

def test_every_branch_with_its_date_in_few_requests():
    pages = [[{"name": f"b{p}-{i}", "target": {"oid": "a" * 40, "committedDate": f"2026-0{p + 1}-01T00:00:00Z"}} for i in range(2)] for p in range(3)]

    class Http:
        asked = []

        async def query(self, path, body):
            n = int(body["variables"]["after"] or 0)
            self.asked.append(n)
            data = {"data": {"repository": {"refs": {"nodes": pages[n], "pageInfo": {"hasNextPage": n < 2, "endCursor": str(n + 1)}}}}}
            return type("R", (), {"json": lambda self: data})()

    gh = GitHubIntegration("x")
    gh.http = Http()
    r = asyncio.run(gh.branch_heads("o/r"))
    assert r.ok and len(r.data) == 6 and Http.asked == [0, 1, 2] and r.data[-1]["date"].startswith("2026-03")


def test_the_newest_branch_is_offered_and_named():
    rows = [{"name": "main", "sha": "1", "date": "2026-01-01"}, {"name": "release-4.8", "sha": "2", "date": "2026-06-01"}, {"name": "team/new-work", "sha": "3", "date": "2026-07-01"}]
    s = choose(rows, "main", ["kb-1"])
    assert s["selected"]["name"] == "release-4.8" and s["candidates"][0]["name"] == "team/new-work" and "'team/new-work' (2026-07-01)" in s["rationale"]


def test_branch_list_says_the_dates(make_container):
    with TestClient(create_app(make_container())) as client:
        run_id = client.post("/api/workspaces", json=BODY).json()["latest_run_id"]
        ws = client.get(f"/api/runs/{run_id}").json()["workspace_id"]
        r = client.post(f"/api/workspaces/{ws}/repositories", json={"full_name": "mock-org/event-service", "kind": "backend"}).json()
        b = client.get(f"/api/workspaces/{ws}/repositories/{r['id']}/branches").json()
        assert b["branches"][0] == "experiment/spike-cache" and b["dates"]["develop"].startswith("2026-11-27")


def test_every_diagram_class_has_a_prefix():
    """A bare `end` closes a block in Mermaid, so a class with that name breaks every process diagram."""
    g = {"nodes": [{"id": i, "label": i, "type": t} for i, t in (("a", "start"), ("b", "action"), ("c", "end"))],
         "edges": [{"from": a, "to": b, "statement": "then", "citations": []} for a, b in (("a", "b"), ("b", "c"))]}
    out = drawing.mermaid("process", g)
    assert ":::k-end" in out and "classDef k-end" in out and ":::end" not in out
