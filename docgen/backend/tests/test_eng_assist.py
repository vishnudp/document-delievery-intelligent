"""C. Development assistance (app/delivery/intel/eng_assist.py): the brief of a story (documents, code, approach, tests, pull requests),
the context file for coding assistants, drafts by a local model only, permissions, the module switch and assistant routing."""
from __future__ import annotations

import json

import pytest
from sqlalchemy import select

from app.delivery.models import DiCodeChange
from tests.test_delivery_foundation import DEV, PM, di, post  # noqa: F401  (di is a fixture)
from tests.test_delivery_phases import ph  # noqa: F401  (ph is a fixture)
from tests.test_intel_code import change, insight, item, routes_to, section, tiles

AC = ["Given a signed-in learner When they open GET /api/v1/profile/{id} Then they see their name and email",
      "Given a profile When the learner saves a name longer than 80 characters Then the save is refused"]


@pytest.fixture
def assist(ph):  # noqa: F811
    d = ph
    for m in ("workbench", "code", "dev_assist"):
        r = d.client.put(f"{d.base}/config/module.{m}.enabled", json={"value": True})
        assert r.status_code == 200, (m, r.text)
    return d


def pipeline(d, story_key: str):
    """A minimal Documentation Pipeline run of the project: one feature with the story's Jira key, its code analysis, the code file's
    text (with a secret in it), and an approved LLD and HLD whose sections cite the endpoint and the Jira story."""
    from app.models import Analysis, DocumentVersion, Feature, PipelineRun, SourceDocument
    with d.c.session_factory() as db:
        run = PipelineRun(workspace_id=d.ws)
        db.add(run)
        db.flush()
        f = Feature(run_id=run.id, position=1, entry_ids=[], input_label="Learner profile", resolution="resolved", jira_key=story_key, name="Learner profile")
        db.add(f)
        db.flush()
        db.add(SourceDocument(run_id=run.id, baseline_id="b", feature_id=f.id, code="K1", title="o/api src/profile.py", kind="code", doc_type="code",
                              status="extracted", extractor="code-reader",
                              sections=[{"id": "K1#1", "heading": "src/profile.py lines 1-3",
                                         "text": "def get_profile(id):\n    TOKEN = 'ghp_abcdefghijklmnopqrstuvwxyz0123456789'\n    return db.get(Profile, id)"}]))
        db.add(SourceDocument(run_id=run.id, baseline_id="b", feature_id=f.id, code="D1", title=f"{story_key} Profile page", kind="jira_issue",
                              doc_type="other", status="extracted", extractor="jira", sections=[]))
        db.add(Analysis(run_id=run.id, feature_id=f.id, baseline_id="b", status="done", repos=[{"repo": "o/api"}],
                        files=[{"code": "K1", "repo": "o/api", "path": "src/profile.py", "sha": "abc", "why": "route file", "sections": []},
                               {"code": "K2", "repo": "o/api", "path": "src/util/strings.py", "sha": "abc", "why": "helper", "sections": []}],
                        endpoints=[{"method": "get", "path": "/api/v1/profile/{id}", "repo": "o/api", "file": "src/profile.py", "line": 1, "handler": "get_profile"},
                                   {"method": "get", "path": "/api/v1/health", "repo": "o/api", "file": "src/health.py", "line": 1, "handler": "health"}],
                        data_models=[{"name": "Profile", "repo": "o/api", "file": "src/models.py", "line": 3}],
                        client_calls=[{"method": "GET", "path": "/api/v1/profile/{pid}", "repo": "o/web", "file": "web/profile.ts", "line": 9}]))
        for code, key, title, secs in (
                ("G", "lld", "LLD: Learner profile", [{"key": "api", "title": "Profile API", "blocks": [{"type": "paragraph", "text": "Returns the profile.",
                                                                                                      "citations": ["API:GET /api/v1/profile/{id}"]}]},
                                                      {"key": "other", "title": "Logging", "blocks": [{"type": "paragraph", "text": "Logs go to stdout.",
                                                                                                    "citations": []}]}]),
                ("F", "hld", "HLD: Learner profile", [{"key": "ctx", "title": "Context", "blocks": [{"type": "paragraph", "text": "The page.", "citations": ["D1#1"]}]}]),
                ("A", "overview", "Overview", [{"key": "o", "title": "Overview", "blocks": [{"type": "paragraph", "text": "profile", "citations": ["D1#1"]}]}])):
            db.add(DocumentVersion(run_id=run.id, feature_id=f.id, code=code, doc_key=key, version=1, is_latest=True, status="approved", origin="model",
                                   title=title, content={"sections": secs}, inputs_fingerprint="x"))
        db.commit()


def story(d, **extra):
    return item(d, "Learner profile page", "story", period_id=d.s1, status="in_progress", assignee=DEV, module="profile",
                custom={"acceptance_criteria": AC}, **extra)


def test_brief_documents_code_approach_tests_and_prs(assist):
    d = assist
    s = story(d, description="Show the profile. Behind the feature flag profile.v2. Use PROFILE_CACHE_TTL. Docs: https://wiki.example.com/profile")
    blocker = item(d, "Profile API contract", "story", period_id=d.s1, status="todo", assignee="lena")
    post(d, f"/items/{blocker['id']}/dependencies", {"to_item_id": s["id"], "kind": "blocks"}, user=DEV, status=201)
    other = item(d, "Profile avatar", "story", period_id=d.s1, status="done", module="profile")
    pipeline(d, s["key"])
    change(d, kind="pull_request", repo="o/api", ref="5", title=f"{s['key']} profile page", author=DEV, approvals=1, checks="passed", mergeable=True)
    change(d, kind="pull_request", repo="o/api", ref="3", title=f"{other['key']} avatar", status="merged", author="lena")
    with d.c.session_factory() as db:
        for x in db.scalars(select(DiCodeChange).where(DiCodeChange.project_id == d.ws)):
            x.paths = ["src/profile.py", "web/profile.ts"] if x.ref == "5" else ["src/avatar.py"]
        db.commit()

    r = insight(d, "story_brief")                      # default: the signed-in person's first open story of the sprint
    assert r["scope"]["item"] == s["key"], r["summary"]
    assert [x["criterion"] for x in section(r, "criteria")] == AC
    assert [(x["direction"], x["key"]) for x in section(r, "dependencies")] == [("blocked by", blocker["key"])]

    docs = section(r, "documents")
    lld = [x for x in docs if x["document"].startswith("LLD")]
    assert [x["section"] for x in lld] == ["Profile API"] and "named in the story" in lld[0]["why"]
    assert lld[0]["link"].startswith(f"#ws-{d.ws}/docs/")
    hld = [x for x in docs if x["document"].startswith("HLD")]
    assert hld and "cites the Jira story" in hld[0]["why"]
    assert not any(x["document"].startswith("Overview") for x in docs)          # only SRS/API/context/HLD/LLD/SDD
    assert any(x["kind"] == "link" and "wiki.example.com" in x["link"] for x in docs)

    code = {(x["kind"], x["what"]): x for x in section(r, "code")}
    assert "named in the story" in code[("file", "src/profile.py")]["why"] and "changed for this story by pull request 5" in code[("file", "src/profile.py")]["why"]
    assert code[("endpoint", "GET /api/v1/profile/{id}")]["source"] == "pipeline analysis"
    assert ("endpoint", "GET /api/v1/health") not in code
    assert "this story" in code[("file", "web/profile.ts")]["why"]
    assert "same module" in code[("file", "src/avatar.py")]["why"]
    assert code[("call", "GET /api/v1/profile/{pid}")]["why"] == "calls an endpoint of this story"

    steps = [x["step"] for x in section(r, "approach")]
    assert "Change endpoint GET /api/v1/profile/{id}" in steps and "Clear the blockers" in steps
    assert any(x.startswith("Configuration") for x in steps) and "Configuration PROFILE_CACHE_TTL" in steps
    assert any("Check the caller" in x for x in steps)
    tests = section(r, "tests")
    assert tests[0]["test"] == "test_they_see_their_name_and_email" and tests[0]["then"] == "assert they see their name and email"
    assert tests[0]["when"].startswith("they open GET")
    assert tests[1]["test"] == "test_the_save_is_refused"
    assert any(t["test"].endswith("_unknown_id_returns_404") for t in tests) and any(t["test"] == "test_boundary_around_80" for t in tests)

    prs = section(r, "prs")
    assert [(p["ref"], p["state"]) for p in prs] == [("5", "ready")]
    t = tiles(r)
    assert t["criteria"] == 2 and t["open_prs"] == 1 and t["tests"] == len(tests)
    assert not any("acceptance criteria" in f["statement"] for f in r["findings"])
    assert any(blocker["key"] in f["statement"] for f in r["findings"])
    assert r["proposals"] == []

    # chosen by key; markdown report
    r2 = insight(d, "story_brief", item_key=s["key"].lower())
    assert r2["scope"]["item"] == s["key"]
    md = d.client.get(f"{d.base}/insights/story_brief/report", params={"item_key": s["key"]})
    assert md.status_code == 200 and "## Unit tests to write" in md.text and "Implementation approach (suggestion)" in md.text


def test_brief_without_criteria_or_documents_says_so(assist):
    d = assist
    s = item(d, "Export the attendance report", "story", period_id=d.s1, status="todo", assignee=DEV)
    r = insight(d, "story_brief", item_key=s["key"])
    statements = " ".join(f["statement"] for f in r["findings"])
    assert "no acceptance criteria" in statements and "No approved document" in statements
    assert section(r, "tests") == [] and tiles(r)["criteria"] == 0
    assert d.client.get(f"{d.base}/insights/story_brief", params={"item_key": "NOPE-1"}).status_code == 404
    # nobody's story: an empty brief, not an error
    r = d.client.get(f"{d.base}/insights/story_brief", headers={"X-User": "lena"}).json()
    assert r["records"] == 0 and "No open story" in r["summary"]


def test_acceptance_criteria_from_the_description():
    from app.delivery.intel.eng_assist import criteria
    from app.delivery.models import DiWorkItem
    i = DiWorkItem(key="X-1", title="t", custom={}, description="Intro.\n\nAcceptance criteria:\n- The list is sorted\n- [ ] Empty list shows a hint\n\nNotes")
    assert criteria(i) == ["The list is sorted", "Empty list shows a hint"]
    i = DiWorkItem(key="X-2", title="t", custom={}, description="Given a user when they sign in then they see the home page.")
    assert criteria(i) == ["Given a user when they sign in then they see the home page"]
    i = DiWorkItem(key="X-3", title="t", custom={"acceptance_criteria": "1. First\n2. Second"}, description="")
    assert criteria(i) == ["First", "Second"]


def test_context_file_has_headers_and_no_secrets(assist):
    d = assist
    s = story(d, description="Call https://bot:hunter2@git.example.com/repo with password=hunter2 and token: ghp_abcdefghijklmnopqrstuvwxyz0123456789 "
                             "Authorization: Bearer abcdefghijklmnop1234")
    pipeline(d, s["key"])
    r = d.client.get(f"{d.base}/assist/{s['key']}/context.md", headers={"X-User": DEV})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/markdown")
    assert f'{s["key"].lower()}-context.md' in r.headers["content-disposition"]
    t = r.text
    assert t.startswith("---\ndescription:")
    for where in (".github/copilot-instructions.md", f".cursor/rules/{s['key'].lower()}.mdc", "CLAUDE.md"):
        assert where in t
    assert "holds no secrets" in t and "do not commit, push or merge" in t
    assert f"# {s['key']}: Learner profile page" in t and "## Relevant documents" in t
    # the description is not in the brief, but criteria and URLs are; scrub everything anyway
    assert "hunter2" not in t and "ghp_abc" not in t and "abcdefghijklmnop1234" not in t
    from app.delivery.intel.eng_assist import scrub
    x = scrub("https://bot:hunter2@git.example.com/r password=hunter2 api_key: \"abc\" ghp_abcdefghijklmnopqrstuvwxyz0123 Bearer abcdefghijklmnop1234 AKIAABCDEFGHIJKLMNOP")
    assert "hunter2" not in x and "abc\"" not in x and "ghp_" not in x and "abcdefghijklmnop1234" not in x and "AKIA" not in x
    assert "https://git.example.com/r" in x
    assert d.client.get(f"{d.base}/assist/NOPE-9/context.md").status_code == 404


def _responder(seen: list):
    def respond(alias, req):
        seen.append((alias, req))
        return json.dumps({"draft": "1. Change get_profile in src/profile.py.\n2. Add the tests."})
    return respond


def test_draft_uses_only_a_local_model_and_stores_nothing(assist):
    d = assist
    s = story(d)
    pipeline(d, s["key"])
    seen: list = []
    local, online = d.c.router.providers["fake_local"], d.c.router.providers["fake_online"]
    local.responder = online.responder = _responder(seen)
    from app.models import AuditEvent
    r = post(d, f"/assist/{s['key']}/draft", {"task": "explain", "path": "src/profile.py", "note": "focus on errors"}, user=DEV)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["local"] is True and out["written_by_model"] is True and out["model"] == "local-good"
    assert "Written by the local model" in out["label"] and "Nothing is committed" in out["label"]
    assert out["draft"].startswith("1. Change get_profile")
    assert [a for a, _ in seen] == ["local-good"] and not online.calls
    prompt = seen[0][1].messages[-1]["content"]
    assert "def get_profile" in prompt and "ghp_abc" not in prompt and "focus on errors" in prompt and s["key"] in prompt
    with d.c.session_factory() as db:
        ev = db.scalars(select(AuditEvent).where(AuditEvent.workspace_id == d.ws, AuditEvent.action == "di.assist.drafted")).all()
        assert len(ev) == 1 and ev[0].actor == DEV and ev[0].detail["task"] == "explain" and ev[0].detail["model"] == "local-good"
        assert "draft" not in ev[0].detail and ev[0].detail["size"] == len(out["draft"])

    # a file known only from a pull request: not readable, said so
    change(d, kind="pull_request", repo="o/api", ref="8", title=f"{s['key']} more", author=DEV)
    with d.c.session_factory() as db:
        x = db.scalar(select(DiCodeChange).where(DiCodeChange.project_id == d.ws, DiCodeChange.ref == "8"))
        x.paths = ["src/other.py"]
        db.commit()
    r = post(d, f"/assist/{s['key']}/draft", {"task": "code", "path": "src/other.py"}, user=DEV)
    assert r.status_code == 200 and any("not available" in w for w in r.json()["warnings"])
    assert post(d, f"/assist/{s['key']}/draft", {"task": "code", "path": "/etc/passwd"}, user=DEV).status_code == 422
    assert post(d, f"/assist/{s['key']}/draft", {"task": "deploy"}, user=DEV).status_code == 422
    assert post(d, f"/assist/{s['key']}/draft", {"task": "tests", "note": "x" * 2001}, user=DEV).status_code == 422


def test_draft_refuses_without_a_local_model(assist):
    d = assist
    s = story(d)
    local, online = d.c.router.providers["fake_local"], d.c.router.providers["fake_online"]
    local.responder = lambda alias, req: "__ERROR__"           # the local model fails: never fall back to the online one
    online.responder = lambda alias, req: json.dumps({"draft": "from the online model"})
    r = post(d, f"/assist/{s['key']}/draft", {"task": "approach"}, user=DEV)
    assert r.status_code == 409 and "No local model answered" in r.json()["detail"] and not online.calls
    # switched off: refused before any model is asked
    local.calls.clear()
    assert d.client.put(f"{d.base}/config/ai.enabled", json={"value": False}).status_code == 200
    r = post(d, f"/assist/{s['key']}/draft", {"task": "approach"}, user=DEV)
    assert r.status_code == 409 and "ai.enabled" in r.json()["detail"] and not local.calls and not online.calls


def test_permissions_and_module_switch(assist):
    d = assist
    s = story(d)
    assert post(d, f"/assist/{s['key']}/draft", {"task": "approach"}, user="stranger").status_code == 403
    assert d.client.put(f"{d.base}/config/module.dev_assist.enabled", json={"value": False}).status_code == 200
    assert d.client.get(f"{d.base}/insights/story_brief", headers={"X-User": DEV}).status_code == 409
    assert d.client.get(f"{d.base}/assist/{s['key']}/context.md", headers={"X-User": DEV}).status_code == 409
    assert post(d, f"/assist/{s['key']}/draft", {"task": "approach"}, user=DEV).status_code == 409


def test_listed_in_group_assist_and_as_an_agent(assist):
    d = assist
    listed = {i["key"]: i for i in d.client.get(f"{d.base}/insights").json()["insights"]}
    x = listed["story_brief"]
    assert x["group"] == "assist" and x["tab"] == "engineering" and x["module"] == "dev_assist" and x["on"] is True
    from app.delivery.agents.base import AGENTS
    assert "story_brief" in AGENTS


@pytest.mark.parametrize("q,key", [
    ("what is the implementation approach for ddmd-12", "insight.story_brief"),
    ("give me a brief for story ddmd-12", "insight.story_brief"),
    ("which unit tests should i write for ddmd-12", "insight.story_brief"),
    ("show the relevant hld for ddmd-12", "insight.story_brief"),
    ("explain the existing code for ddmd-12", "insight.story_brief"),
    ("context file for ddmd-12", "insight.story_brief"),
    # the workbench and code intelligence keep theirs
    ("what needs my attention today", "insight.developer_workbench"),
    ("show the developer workbench", "insight.developer_workbench"),
    ("show my pull requests and their state", "insight.developer_workbench"),
    ("which stories are done without any code", "insight.code_intelligence"),
    ("which pull requests are ready to merge", "insight.code_review"),
])
def test_assistant_routes_development_assistance(q, key):
    assert routes_to(q) == key, (q, routes_to(q))
