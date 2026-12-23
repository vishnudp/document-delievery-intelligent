"""Usage and cost: counting, what a request was for, figures and reasons, prices, the log importer and Langfuse."""
from datetime import date, datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from app import langfuse, usage_backfill
from app.domain import metrics
from app.llm import usage
from app.llm.prices import price_list
from app.llm.providers.base import LLMRequest, LLMResponse
from app.main import create_app
from app.models import DocumentVersion, Feature, LLMCall, PipelineRun, StageEvent, StageRun, Workspace

T = datetime(2026, 12, 16, 14, 0, tzinfo=timezone.utc)


def req(system="rules " * 100, user="evidence " * 100, *more):
    return LLMRequest(system=system, messages=[{"role": "user", "content": user}, *more])


def resp(**u):
    return LLMResponse(text="answer " * 10, model="m", provider="p", usage=u)


def test_each_provider_is_counted_in_its_own_words():
    assert usage.counted({"prompt_tokens": 100, "completion_tokens": 7}) == (100, 7, None)
    assert usage.counted({"prompt_tokens": 100, "completion_tokens": 7, "prompt_tokens_details": {"cached_tokens": 60}}) == (100, 7, 60)
    assert usage.counted({"input_tokens": 10, "output_tokens": 5, "cache_read_input_tokens": 80, "cache_creation_input_tokens": 3}) == (93, 5, 80)
    assert usage.counted({}) == (None, None, None)


def test_text_sent_again_is_seen_and_a_silent_model_is_estimated():
    m = usage.Meter()
    first = m.measure("a", req(), resp(prompt_tokens=300, completion_tokens=20), [{"text": "evidence " * 50}])
    again = m.measure("a", req(user="evidence " * 100 + "and one more question"), resp(prompt_tokens=310, completion_tokens=20), [])
    other = m.measure("b", req(), resp(), [])
    assert (first.repeated, first.source, first.parts["sources"]) == (0, "model", 450)
    assert 290 < again.repeated < 310
    assert (other.repeated, other.source, other.input) == (0, "estimate", -(-len("rules " * 100 + "\n" + "evidence " * 100) // 4))


def test_counting_never_stops_a_step():
    assert usage.Meter().measure("a", req(), resp(prompt_tokens="many", completion_tokens=1), []).input is None


def test_prices():
    p = price_list()
    assert p.find("gpt-6.2-sol-2026-10-01").id == "gpt-6.2-sol" and p.find("qwen2.5:14b-instruct") is None and p.find(None) is None
    opus, flash, haiku = p.find("claude-opus-5-5"), p.find("gemini-3.8-flash"), p.find("claude-haiku-5-5")
    assert opus.cost(1_000_000, 100_000) == pytest.approx((4, 2))
    assert opus.cost(1_000_000, 0, 900_000, writes=True)[0] == pytest.approx(0.1 * 5 + 0.9 * 0.2)
    assert flash.on(date(2026, 12, 31)).input == 0.75 and flash.on(date(2027, 1, 1)).input == 1.5
    assert haiku.on(T.date(), 100_000).input == 0.1 and haiku.on(T.date(), 100_001).input == 0.5


@pytest.fixture
def filled(make_container):
    """A document with three sections (one asked twice), a second one that is being written, and an answer from the cache."""
    c = make_container()
    with c.session_factory() as db:
        w = Workspace(name="P", platform="X", docs_site_url="https://x.example")
        db.add(w)
        db.flush()
        run = PipelineRun(workspace_id=w.id)
        db.add(run)
        db.flush()
        f = Feature(run_id=run.id, position=1, input_label="AI Tutor", name="AI Tutor", resolution="manual", master_id="m" * 36)
        db.add_all([f, StageRun(run_id=run.id, stage_no=13, stage_key="generate", status="running")])
        db.flush()
        base = dict(run_id=run.id, stage_no=13, prompt_id="documents.section", prompt_version="1", model_alias="local-good", provider="ollama", model_id="qwen", guard_ok=True,
                    latency_ms=10_000, tokens_from="model", feature_id=f.id, master_id=f.master_id, attempt=1)
        a = dict(doc_code="A", doc_key="overview")
        for n, (section, sent, again, attempt) in enumerate([("One", 8000, 0, 1), ("Two", 8000, 7900, 1), ("Three", 8000, 7900, 1), ("Three", 8600, 8000, 2)]):
            db.add(LLMCall(**base | a | dict(section=section, input_tokens=sent, output_tokens=300, repeated_tokens=again, attempt=attempt, guard_ok=n != 2, at=T + timedelta(minutes=n),
                                             parts={"instructions": 4000, "sources": 12000, "task": 500, "corrections": 0})))
        db.flush()
        v = DocumentVersion(run_id=run.id, feature_id=f.id, master_id=f.master_id, code="A", doc_key="overview", version=3, status="draft", origin="model", title="Overview", inputs_fingerprint="x")
        db.add(v)
        db.flush()
        usage.belongs_to(db, v)
        db.add(LLMCall(**base | dict(doc_code="C", doc_key="requirements", section="Scope", input_tokens=2000, output_tokens=100, at=T + timedelta(minutes=9))))
        db.add(LLMCall(**base | a | dict(section="One", cache_hit=True, provider="cache", latency_ms=0, at=T + timedelta(minutes=10), tokens_from=None)))
        db.commit()
        c.ids = {"run": run.id, "ws": w.id, "feature": f.id, "version": v.id}
    return c


def test_figures_ranking_and_reasons(filled):
    with filled.session_factory() as db:
        p = metrics.page(db, price_list(), "default", None, None, None, None)
        assert (p["total"]["requests"], p["total"]["from_cache"], p["total"]["input"], p["total"]["output"], p["total"]["rejected"]) == (5, 1, 34600, 1300, 1)
        assert p["total"]["paid"] == {"usd": 0.0, "requests": 0, "unpriced": 0}
        first, second = p["ranking"]["version"]["rows"]
        assert first["label"].endswith("version 3") and first["tokens"] == 33800 and second["label"].endswith("being written now")
        assert "23,800 of the 32,600 input tokens" in first["why"][0]["text"]
        assert any("evidence" in w["text"] for w in first["why"]) and any("asked for again" in w["text"] for w in first["why"])
        tokens = [w["tokens"] for w in first["why"]]
        assert tokens == sorted(tokens, reverse=True)
        assert [r["label"] for r in p["ranking"]["section"]["rows"]][0] == "Three"
        done = next(d for d in p["documents"] if d["version"] == 3)
        assert [s["section"] for s in done["sections"]] == ["One", "Two", "Three"] and done["state"] == "draft"
        opus = next(c for c in p["costs"] if c["id"] == "claude-opus-5-5")
        assert opus["input"] == pytest.approx(34600 * 4 / 1e6) and opus["output"] == pytest.approx(1300 * 20 / 1e6)
        assert opus["input_cached"] < opus["input"] and opus["per_document"] == pytest.approx(32600 * 4 / 1e6 + 1200 * 20 / 1e6)
        only = metrics.page(db, price_list(), "default", filled.ids["ws"], "m" * 36, "requirements", None)
        assert only["total"]["tokens"] == 2100 and len(only["documents_types"]) == 2


def test_an_online_model_has_a_real_cost(filled):
    with filled.session_factory() as db:
        db.add(LLMCall(prompt_id="x", prompt_version="1", model_alias="online", provider="openai_compatible", model_id="gpt-6.2-sol", input_tokens=10_000, output_tokens=1000, cached_tokens=4000, at=T))
        db.add(LLMCall(prompt_id="x", prompt_version="1", model_alias="rovo", provider="rovo", model_id="auto", input_tokens=10, output_tokens=10, at=T))
        db.commit()
        paid = metrics.page(db, price_list(), "default", None, None, None, None)["total"]["paid"]
        assert paid["usd"] == pytest.approx((6000 * 2 + 4000 * 0.1 + 1000 * 10) / 1e6) and (paid["requests"], paid["unpriced"]) == (2, 1)


LOG = """2026-12-16T19:14:36+05:30 pc ollama[1]: slot   operator(): id  0 | task 349 | new prompt, n_ctx_slot = 16384, n_keep = 4, task.n_tokens = 8473
2026-12-16T19:14:36+05:30 pc ollama[1]: slot   operator(): id  0 | task 349 | cached n_tokens = 8407, memory_seq_rm [8407, end)
2026-12-16T19:15:36+05:30 pc ollama[1]: slot   operator(): id  0 | task 349 | cached n_tokens = 8470, memory_seq_rm [8470, end)
2026-12-16T19:19:48+05:30 pc ollama[1]: slot print_timing: id  0 | task 349 | prompt eval time =   17462.08 ms /    66 tokens (  264.58 ms per token,     3.78 tokens per second)
2026-12-16T19:19:48+05:30 pc ollama[1]: slot print_timing: id  0 | task 349 |        eval time =  294248.56 ms /   307 tokens (  958.46 ms per token,     1.04 tokens per second)
2026-12-16T19:19:48+05:30 pc ollama[1]: slot      release: id  0 | task 349 | stop processing: n_tokens = 8779, truncated = 0
2026-12-16T19:19:48+05:30 pc ollama[1]: [GIN] 2026/12/16 - 19:19:48 | 200 |         5m11s |       127.0.0.1 | POST     "/api/chat"
""".splitlines()


def test_old_requests_are_filled_in_from_the_log(filled):
    (e,) = usage_backfill.parse(LOG)
    assert (e.input, e.cached, e.output, e.seconds) == (8473, 8407, 307, 312)
    end = datetime(2026, 12, 16, 13, 49, 48, tzinfo=timezone.utc)
    with filled.session_factory() as db:
        run, fid = filled.ids["run"], filled.ids["feature"]
        old = dict(run_id=run, stage_no=13, prompt_id="documents.section", prompt_version="1", model_alias="local-good", provider="ollama", guard_ok=True)
        db.add(StageEvent(run_id=run, stage_no=13, message="x", at=end - timedelta(seconds=312), data={"item": {"id": f"{fid}:A", "state": "working", "detail": "section 2 of 30: Background"}}))
        db.add_all([hit := LLMCall(**old, latency_ms=312_018, at=end), miss := LLMCall(**old, latency_ms=5_000, at=end)])
        db.commit()
        assert usage_backfill.fill(db, [e], {"local-good": "good:1"}) == (1, 1)
        assert (hit.input_tokens, hit.output_tokens, hit.repeated_tokens, hit.tokens_from, hit.section, hit.doc_key, hit.model_id) == (8473, 307, 8407, "log", "Background", "overview", "good:1")
        assert miss.input_tokens is None


def test_only_administrators_see_the_page(filled, settings):
    with TestClient(create_app(filled)) as http:
        assert http.get("/api/admin/metrics").json()["total"]["requests"] == 5
        assert http.get("/api/admin/metrics/langfuse").json() == {"on": False, "missing": ["LANGFUSE_HOST", "LANGFUSE_PROJECT_ID", "LANGFUSE_SECRET_KEY"]}
    from app.api.auth import create
    settings.auth_mode = "password"
    with filled.session_factory() as db:
        create(db, "boss", "Boss", "long-enough-1", True, "test")
        create(db, "ann", "Ann", "long-enough-1", False, "test")
        from app.models import WorkspaceMember
        db.add(WorkspaceMember(workspace_id=filled.ids["ws"], user="ann", display_name="Ann", roles=["admin"]))
        db.commit()
    with TestClient(create_app(filled)) as http:
        assert http.get("/api/admin/metrics").status_code == 401
        for user, code in (("ann", 403), ("boss", 200)):
            assert http.post("/api/auth/login", json={"user": user, "password": "long-enough-1"}).status_code == 200
            assert http.get("/api/admin/metrics").status_code == code and http.get("/api/admin/metrics/langfuse").status_code == 403       # Langfuse is the platform's


async def test_langfuse_gets_each_request_once_and_no_text(filled, monkeypatch):
    got, broken = [], [True]

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/public/otel/v1/traces":
            if broken[0]:
                return httpx.Response(500)
            got.append(request)
            return httpx.Response(200, json={})
        return httpx.Response(200, json={"data": [{"providedModelName": "qwen", "count_count": "5", "p50_latency": 10000}]})

    s = filled.settings
    s.langfuse_host, s.langfuse_project_id, s.langfuse_secret_key = "http://langfuse.test", "docgen", "sk-lf-test"
    real = langfuse.client
    monkeypatch.setattr(langfuse, "client", lambda s: httpx.AsyncClient(transport=httpx.MockTransport(answer), base_url=s.langfuse_host, auth=real(s).auth))
    with pytest.raises(httpx.HTTPStatusError):
        await langfuse.send(filled)
    broken[0] = False
    assert await langfuse.send(filled) == 6 and await langfuse.send(filled) == 0      # what failed is sent later, and only once
    import json
    spans = json.loads(got[0].content)["resourceSpans"][0]["scopeSpans"][0]["spans"]
    assert len({x["spanId"] for x in spans}) == 6 and len({x["traceId"] for x in spans}) == 2
    a = {x["key"]: x["value"] for x in spans[1]["attributes"]}
    assert json.loads(a["langfuse.observation.usage_details"]["stringValue"]) == {"input": 8000, "input_cached_tokens": 0, "output": 300, "total": 8300}
    assert a["langfuse.observation.metadata.version"] == {"intValue": "3"} and a["langfuse.observation.metadata.section"] == {"stringValue": "Two"}
    assert int(spans[1]["endTimeUnixNano"]) - int(spans[1]["startTimeUnixNano"]) == 10_000_000_000
    assert got[0].headers["authorization"].startswith("Basic ")
    st = await langfuse.state(filled, 7)
    assert st["waiting"] == 0 and st["models"][0]["requests"] == 5.0 and "sk-lf" not in json.dumps(st)


def test_the_steps_record_what_each_request_is_for(make_container):
    from sqlalchemy import select

    from tests.flow import approve, start, to_gate_b
    c = make_container()
    with TestClient(create_app(c)) as client:
        run_id, _ = to_gate_b(client)
        assert start(client, run_id, 11)["status"] == "completed"
        start(client, run_id, 12)
        approve(client, run_id, 12)
        assert start(client, run_id, 13)["status"] == "completed"
        with c.session_factory() as db:
            calls = db.scalars(select(LLMCall).where(LLMCall.run_id == run_id, LLMCall.cache_hit.is_(False))).all()
            docs = [x for x in calls if x.stage_no == 13]
            versions = {v.id: v for v in db.scalars(select(DocumentVersion).where(DocumentVersion.run_id == run_id))}
            assert docs and all(x.input_tokens and x.output_tokens and x.tokens_from == "estimate" and x.section and x.master_id for x in docs)
            assert all((v := versions[x.document_version_id]).feature_id == x.feature_id and v.code == x.doc_code and v.doc_key == x.doc_key for x in docs)
            assert all(x.feature_id for x in calls if x.stage_no == 9)
        p = client.get("/api/admin/metrics").json()
        assert len({(d["feature"], d["document"]) for d in p["documents"] if d["is_document"]}) > 2 and all(d["version"] == 1 for d in p["documents"] if d["is_document"])


def test_each_part_of_the_platform_has_its_own_figures_and_reasons(filled):
    """Delivery Intelligence and the Assistant record their model calls too, so the parts can be compared, and each says why."""
    from app.llm import spend

    class Model:
        alias, provider = "local-fast", "ollama"
    notes = "Ben will add tests by 8 January. " * 200
    spend.record(filled, "default", "delivery", filled.ids["ws"], "delivery.meeting_actions", req(system="Find actions.", user=notes),
                 resp(prompt_tokens=1800, completion_tokens=120), Model(), 4000)
    spend.record(filled, "default", "assistant", None, "assistant.route_question", req(system="Route.", user="status of the project?"), resp(), Model(), 300)
    with filled.session_factory() as db:
        p = metrics.page(db, price_list(), "default", None, None, None, None)
        parts = {x["part"]: x for x in p["parts"]}
        assert [x["part"] for x in p["parts"]] == ["docs", "delivery", "assistant"]          # the largest first
        assert parts["docs"]["tokens"] == 35900 and parts["delivery"]["tokens"] == 1920
        assert parts["delivery"]["purposes"][0]["label"] == "Meetings: actions read from the notes"
        assert any("meeting notes" in w["text"] for w in parts["delivery"]["why"])
        assert parts["assistant"]["requests"] == 1 and parts["assistant"]["estimated"] == 1     # the model did not count: estimated, and said so
        assert parts["delivery"]["projects"][0]["label"] == "P"
        assert round(sum(x["share"] for x in p["parts"]), 2) == 1.0
        only = metrics.page(db, price_list(), "default", None, None, None, None, part="delivery")
        assert only["total"]["tokens"] == 1920 and only["part"] == "delivery" and len(only["parts"]) == 3
        assert only["ranking"]["step"]["rows"][0]["label"] == "Meetings: actions read from the notes"
        assert metrics.page(db, price_list(), "default", None, None, None, None, part="docs")["total"]["tokens"] == 35900


def test_recording_a_call_never_stops_the_work(filled):
    from app.llm import spend

    class Broken:
        def session_factory(self):
            raise RuntimeError("no database")
    spend.record(Broken(), "default", "delivery", None, "delivery.ai", req(), resp(), None, 1)     # no error
