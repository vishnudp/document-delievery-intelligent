"""Advanced level of the assistant: S1, a small local model phrases the answers by default, always checked; S2, embeddings kept on
disk and made when documents are published."""
from __future__ import annotations

import asyncio
import json

import pytest

from app.assistant import engine
from app.assistant.capabilities import Result
from app.delivery import config
from tests.conftest import default_responder

FACTS = Result(text="Sprint 3: 70 h committed, 12 h done, 58 h left. Likely done 2027-02-12.", definition="committed = estimate of the items in the sprint")
SAID: list[str] = []
ASKED: list[str] = []


def responder(alias, req):
    if req.system.startswith("You rephrase facts"):
        ASKED.append(alias)
        return SAID.pop(0)
    return default_responder(alias, req)


def _set(c, key, value):
    with c.session_factory() as db:
        config.set_value(db, "test", None, "platform", config.PLATFORM_ID, key, value)
        db.commit()


def _phrase(c, question="How is Sprint 3 going?"):
    with c.session_factory() as db:
        return asyncio.run(engine.phrase(c, db, None, question, FACTS))


def test_a_small_local_model_phrases_by_default_and_never_adds_a_figure(make_container):
    c = make_container(responder=responder)
    SAID.clear(), ASKED.clear()
    with c.session_factory() as db:
        assert config.value(db, "default", None, "assistant.use_model") is True
        assert config.value(db, "default", None, "assistant.model") == "local-fast"
        assert engine.model(c, db, None) == (engine.NO_MODEL, 20.0)        # not installed here: no phrasing, no slower model instead
    assert _phrase(c) == (FACTS.text, None) and ASKED == []

    _set(c, "assistant.model", "local-good")
    SAID.append(json.dumps({"text": "Sprint 3 has 58 h left of 70 h; 12 h are done. It is likely done on 12 Feb 2027."}))
    assert _phrase(c) == ("Sprint 3 has 58 h left of 70 h; 12 h are done. It is likely done on 12 Feb 2027.", "local-good")
    SAID.append(json.dumps({"text": "Sprint 3 is 85% done with 58 h left."}))                  # a figure that is not in the facts
    assert _phrase(c) == (FACTS.text, None)
    SAID.append(json.dumps({"text": "Sprint 3 is on track: 58 h are left."}))                  # a claim that is not in the facts
    assert _phrase(c) == (FACTS.text, None)
    SAID.append("Hmm, the user asks about Sprint 3. Let me think. 58 h are left.")             # no JSON: the text as it is, still checked
    assert _phrase(c)[1] == "local-good"
    SAID.append(json.dumps({"text": ""}))
    assert _phrase(c) == (FACTS.text, None)

    _set(c, "assistant.model", "online-x")                                                     # never an online model
    with c.session_factory() as db:
        assert engine.model(c, db, None)[0] == engine.NO_MODEL
    _set(c, "assistant.model", "local-good")
    _set(c, "assistant.phrase_seconds", 3)
    with c.session_factory() as db:
        assert engine.model(c, db, None) == ("local-good", 3.0)
    assert ASKED == ["local-good"] * 5


# ------------------------------------------------------------------ S2: embeddings on disk, made when documents are published

def _transport(calls, fail=False):
    import httpx

    def handler(req):
        body = json.loads(req.content)
        calls.append(body["input"])
        return httpx.Response(500) if fail else httpx.Response(200, json={"embeddings": [[1.0, float(len(t) % 5), 0.5] for t in body["input"]]})
    return httpx.MockTransport(handler)


def test_embeddings_are_kept_on_disk_across_restarts(tmp_path):
    from app.assistant import embed
    store, calls = str(tmp_path / "e" / "embeddings.db"), []
    first = embed.Embedder("http://ollama", "nomic-embed-text", transport=_transport(calls), store=store)
    v = asyncio.run(first.vectors(["alpha", "beta"], prefix="search_document: "))
    assert len(calls) == 1 and first.state()["stored"] == 2
    again, more = embed.Embedder("http://ollama", "nomic-embed-text", transport=_transport([], fail=True), store=store), []   # a restart; model gone
    got = asyncio.run(again.vectors(["alpha", "beta"], prefix="search_document: "))
    assert [x for row in got for x in row] == pytest.approx([x for row in v for x in row], abs=1e-6) and again.calls == 0   # float32 on disk
    other = embed.Embedder("http://ollama", "another-model", transport=_transport(more), store=store)                         # another model: its own
    asyncio.run(other.vectors(["alpha"]))
    assert len(more) == 1


def test_passages_are_embedded_when_documents_are_published(make_container, monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from app.assistant import embed, knowledge
    from app.main import create_app
    from tests.test_stage1_api import BODY
    calls = []
    e = embed.Embedder("http://ollama", "nomic-embed-text", transport=_transport(calls), store=str(tmp_path / "embeddings.db"))
    monkeypatch.setattr(embed, "embedder", lambda settings=None: e)
    c = make_container()
    with TestClient(create_app(c)) as client:
        ws = client.post("/api/workspaces", json={**BODY, "name": "Warm"}).json()["id"]
        base = f"/api/projects/{ws}/delivery"
        for m in ("delivery", "meetings"):
            assert client.put(f"{base}/config/module.{m}.enabled", json={"value": True}).status_code == 200
        assert client.post(f"{base}/meetings", json={"title": "Payments review", "held_on": "2026-12-01", "notes": "The bank gateway times out."}).status_code == 201
        assert asyncio.run(knowledge.warm(c, ws)) >= 1 and e.state()["stored"] >= 1
        n = len(calls)
        asyncio.run(knowledge.warm(c, ws))
        assert len(calls) == n                                               # already there: the model is not asked again


# ------------------------------------------------------------------ S3: free-form analytics as a checked query

def test_a_rephrased_answer_never_names_an_item_key_that_is_not_in_the_facts():
    """A model that shortens DDMD-38 to DDMD-3 keeps every digit of the facts, so the check of numbers lets it pass; the key check does not."""
    facts = json.dumps({"answer": "1 open critical or high defect(s) block Release 1.0: DDMD-38.", "rows": [{"item": "DDMD-26"}, {"item": "DDMD-50"}]})
    assert engine.new_keys("Open critical defects (DDMD-3: 1)", facts) == ["DDMD-3"]
    assert engine.new_keys("DDMD-38 and DDMD-50 block the release", facts) == []
    assert engine.new_keys("INC-5 is linked", facts, "Is INC-5 linked to a release?") == []       # named in the question


from tests.test_assistant import chat, world  # noqa: E402,F401  (world is a fixture)


def test_free_form_analytics_is_a_checked_query_inside_the_project(world):  # noqa: F811
    pia, dev = world.u["pia"], world.u["dev"]
    a = chat(pia, "How many stories by status?", world.portal)
    assert a["intent"] == "analytics.query" and a["outcome"] == "answered"
    rows = {r["status"]: r["items"] for r in a["data"]["rows"]}
    assert rows == {"done": 9, "todo": 2} or rows.get("done") == 9, rows                 # the nine finished stories, and the open ones
    assert "Query: number of work items where kind is story grouped by status" in a["data"]["definition"]
    a = chat(pia, "Total estimate of stories by sprint", world.portal)
    assert {r["sprint"]: r["sum estimate h"] for r in a["data"]["rows"]}.get("Sprint 1") == 24        # Payment API 16 h + Bank gateway 8 h
    a = chat(pia, "How many open bugs per priority?", world.portal)
    assert a["data"]["rows"] == [{"priority": "critical", "items": 1}]
    a = chat(dev, "Total hours logged per person", world.portal)                     # effort per person is restricted data: refused
    assert a["outcome"] == "denied" and "restricted" in a["text"]


def test_a_query_read_by_the_model_is_checked_before_it_runs(world):  # noqa: F811
    from app.assistant.capabilities import Ask
    from app.delivery import analytics as an
    from app.delivery.assistant import _analytics
    said = []

    async def model(system, user, schema):
        said.append(user)
        return said_next.pop(0), "local-good"
    with world.c.session_factory() as db:
        ask = lambda text: Ask(db=db, settings=world.c.settings, tenant_id="default", user="pia", project_id=world.portal,  # noqa: E731
                               may=frozenset({"see"}), text=text, words=text.lower(), ask_model=model)
        said_next = [{"entity": "items", "measure": "count", "group_by": ["priority"], "filters": [{"field": "status", "op": "is", "value": "open"}]}]
        r = asyncio.run(_analytics(ask("Which priority has the most unfinished work?")))
        assert {x["priority"]: x["items"] for x in r.rows} == {"(none)": 2, "critical": 1} and "the local model local-good" in r.definition
        assert "where status is not done, cancelled" in r.definition and r.confidence == "medium"
        said_next = [{"entity": "items", "measure": "sum", "field": "salary", "group_by": ["assignee"]}]       # not on the list: not run
        r = asyncio.run(_analytics(ask("What do the developers earn?")))
        assert r.outcome == "clarify" and "added up only by estimate, story points, remaining" in r.text
        said_next = [{"entity": "users; DROP TABLE di_work_items", "measure": "count"}]                          # not even a query
        r = asyncio.run(_analytics(ask("Which sprint is the busiest?")))
        assert r.outcome == "clarify" and len(said) == 3
        assert an.by_rules("which sprint is the busiest") is None
        # effort per person by the analytics path too: only with people_insights
        r = asyncio.run(_analytics(ask("Total hours logged by person")))
        assert r.outcome == "unavailable" and "people_insights" in r.text and len(said) == 3      # read by rules, refused before running
        allowed = Ask(db=db, settings=world.c.settings, tenant_id="default", user="dora", project_id=world.portal,
                      may=frozenset({"see", "people_insights"}), text="Total hours logged by person", words="total hours logged by person")
        assert asyncio.run(_analytics(allowed)).rows == [{"person": "dev", "sum hours h": 270}]


# ------------------------------------------------------------------ S4: correlation ids, and a conversation memory that expires

def test_every_request_has_a_correlation_id_that_follows_the_answer(world):  # noqa: F811
    from sqlalchemy import select

    from app.assistant.models import AsMessage, AsToolCall
    from app.models import AuditEvent
    pia = world.u["pia"]
    r = pia.get("/api/auth/me")
    assert len(r.headers["x-request-id"]) == 16
    assert pia.get("/api/auth/me", headers={"X-Request-ID": "gw-123.abc"}).headers["x-request-id"] == "gw-123.abc"
    assert pia.get("/api/auth/me", headers={"X-Request-ID": "bad id; drop"}).headers["x-request-id"] != "bad id; drop"
    cid = pia.post("/api/assistant/conversations", json={}).json()["id"]
    r = pia.post(f"/api/assistant/conversations/{cid}/messages", json={"text": "What is the delivery status?", "page": {"project_id": world.portal}},
                 headers={"X-Request-ID": "trace-42"})
    assert r.status_code == 201 and r.headers["x-request-id"] == "trace-42" and r.json()["ref"] == "trace-42"
    with world.c.session_factory() as db:
        assert {m.correlation_id for m in db.scalars(select(AsMessage).where(AsMessage.conversation_id == cid))} == {"trace-42"}
        assert {t.correlation_id for t in db.scalars(select(AsToolCall).where(AsToolCall.message_id == r.json()["id"]))} == {"trace-42"}
        asked = [e for e in db.scalars(select(AuditEvent).where(AuditEvent.action == "as.asked")) if e.detail.get("message") == r.json()["id"]]
        assert asked and asked[0].detail["request_id"] == "trace-42"


def test_the_memory_of_a_conversation_expires(world):  # noqa: F811
    from datetime import timedelta

    from app.assistant.models import AsConversation
    from app.delivery.models import utcnow
    from tests.test_assistant import say
    pia = world.owen                                                              # owen may open Portal and Vault
    first = chat(pia, "What is the delivery status?", world.portal)
    assert first["outcome"] == "answered"
    again = say(pia, first["cid"], "Which stories are delayed?")                  # within the time: the project of before
    assert again["outcome"] == "answered" and again["scope"]["project_id"] == world.portal
    with world.c.session_factory() as db:
        conv = db.get(AsConversation, first["cid"])
        conv.last_at = utcnow() - timedelta(minutes=31)
        db.commit()
    later = say(pia, first["cid"], "Which stories are delayed?")                  # 31 minutes later: which project?
    assert later["outcome"] == "clarify" and "Which project" in later["text"]
    with world.c.session_factory() as db:
        conv = db.get(AsConversation, first["cid"])
        conv.last_at = utcnow() - timedelta(minutes=31)
        db.commit()
    fresh = say(pia, first["cid"], "Portal")                                       # the waiting question expired too
    assert "waited more than 30 minutes" in fresh["text"]


# ------------------------------------------------------------------ S5: wording for executives and vendor teams; S1 end to end

def test_answers_are_worded_for_executives_and_vendor_teams(world):  # noqa: F811
    from app.assistant.capabilities import Result as R
    pia = world.u["pia"]
    long = R(text="Sprint 1 has 24 h committed. 0 h are done. 2 items are open. The forecast is grey.", rows=[{"a": i} for i in range(8)])
    assert engine.styled(long, "executive") == "Sprint 1 has 24 h committed. The forecast is grey. The details are in the table below."
    assert engine.styled(long, "vendor").startswith("For your team's commitments: sprint 1 has 24 h committed.")
    assert engine.styled(long, "standard") == long.text
    plain = chat(pia, "What is the delivery status?", world.portal)
    cid = plain["cid"]
    ex = pia.post(f"/api/assistant/conversations/{cid}/messages", json={"text": "What is the delivery status?", "page": {"project_id": world.portal},
                                                                    "style": "executive"}).json()
    assert ex["data"]["style"] == "executive" and len(ex["text"]) <= len(plain["text"])          # already two sentences here
    assert ex["data"]["next"][0] in ("How is our portfolio doing?", "Will we finish the quarter on time?")
    assert pia.post(f"/api/assistant/conversations/{cid}/messages", json={"text": "status", "style": "boss"}).status_code == 422
    # a role of the organisation can get the wording by default; the person can still choose
    assert pia.get("/api/assistant/state", params={"project_id": world.portal}).json()["style"] == "standard"
    _set(world.c, "assistant.vendor_roles", ["project_manager"])
    st = pia.get("/api/assistant/state", params={"project_id": world.portal}).json()
    assert st["style"] == st["style_by_role"] == "vendor" and st["suggestions"][0] == "What is in the current sprint?"
    assert chat(pia, "What is the delivery status?", world.portal)["text"].startswith("For your team's commitments:")
    assert pia.get("/api/assistant/state", params={"project_id": world.portal, "style": "standard"}).json()["style"] == "standard"


def test_phrasing_by_the_local_model_reaches_the_answer(world):  # noqa: F811
    pia = world.u["pia"]
    assert not chat(pia, "What is the delivery status?", world.portal)["text"].startswith("Phrased:")      # local-fast is not here: as it is
    _set(world.c, "assistant.model", "local-good")
    a = chat(pia, "What is the delivery status?", world.portal)
    assert a["text"].startswith("Phrased: ") and a["model"] == "local-good"
