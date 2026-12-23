"""The pending assistant phases: embeddings (local, cached, with a breaker and TF-IDF fallback)."""
from __future__ import annotations

import asyncio

import httpx

from app.assistant import embed, engine
from app.assistant.capabilities import load


def fake(vectors_of, fail=False):
    calls = []

    def handler(req: httpx.Request):
        import json
        body = json.loads(req.content)
        calls.append(body["input"])
        if fail:
            return httpx.Response(500, json={"error": "model not found"})
        return httpx.Response(200, json={"embeddings": [vectors_of(t) for t in body["input"]]})
    return httpx.MockTransport(handler), calls


def test_embeddings_are_cached_and_fall_back_when_the_model_is_missing():
    t, calls = fake(lambda s: [1.0, float(len(s) % 3), 0.5])
    e = embed.Embedder("http://ollama", "nomic-embed-text", transport=t)
    v = asyncio.run(e.vectors(["a", "bb", "a"]))
    assert len(v) == 3 and abs(sum(x * x for x in v[0]) - 1) < 1e-9 and v[0] == v[2]
    asyncio.run(e.vectors(["a", "bb"]))
    assert len(calls) == 1 and calls[0] == ["a", "bb"]                 # each text once, then from the cache
    bad, _ = fake(lambda s: [1.0], fail=True)
    e2 = embed.Embedder("http://ollama", "nomic-embed-text", transport=bad)
    assert asyncio.run(e2.vectors(["x"])) is None and not e2.available and e2.last_error   # breaker open: TF-IDF alone
    assert asyncio.run(e2.vectors(["y"])) is None


def test_routing_uses_embeddings_only_to_rescue_or_when_they_are_sure():
    caps = list(load().values())
    q = "How healthy is the codebase according to static analysis?"
    plain = engine.plan_routes(caps, q)[0]
    assert plain.cap.key != "quality.code"
    emb = {c.key: 0.4 for c in caps} | {"quality.code": 0.62}           # clearly this one
    got = engine.plan_routes(caps, q, emb)[0]
    assert got.cap.key == "quality.code" and got.confident and got.embedding == 0.62
    clear = "What is the SonarQube status?"                              # the wording settles it: embeddings change nothing
    assert engine.plan_routes(caps, clear, {c.key: 0.4 for c in caps} | {"finance.summary": 0.9})[0].cap.key == "quality.code"
    assert engine.plan_routes(caps, q, {})[0].cap.key == plain.cap.key   # without the model: as before


# ------------------------------------------------------------------ streaming, export, usage, breaker and queue

from tests.test_assistant import chat, ok, world  # noqa: E402,F401  (world is a fixture)


def test_streamed_answer_steps_then_text_then_the_message(world):  # noqa: F811
    pia = world.u["pia"]
    cid = ok(pia.post("/api/assistant/conversations", json={}), 201)["id"]
    with pia.stream("POST", f"/api/assistant/conversations/{cid}/messages/stream", json={"text": "What is the status of the current sprint?",
                                                                                          "page": {"project_id": world.portal}}) as r:
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
        raw = "".join(r.iter_text())
    import json
    events = [(b.split("\n")[0][7:], json.loads(b.split("\n")[1][6:])) for b in raw.strip().split("\n\n")]
    kinds = [k for k, _ in events]
    assert kinds[0] == "step" and "delta" in kinds and kinds[-1] == "done"
    steps = [d["step"] for k, d in events if k == "step"]
    assert steps[:2] == ["understanding", "routing"] and "reading" in steps
    text = "".join(d["text"] for k, d in events if k == "delta")
    done = events[-1][1]
    assert text == done["text"] and done["role"] == "assistant" and done["tokens"] == {"in": 0, "out": 0}
    saved = ok(pia.get(f"/api/assistant/conversations/{cid}/messages"))["messages"]
    assert saved[-1]["id"] == done["id"]                                 # the streamed answer is kept like any other


def test_conversation_export_markdown_and_json(world):  # noqa: F811
    pia = world.u["pia"]
    m = chat(pia, "Which decisions are waiting?", world.portal)
    md = pia.get(f"/api/assistant/conversations/{m['cid']}/export?format=md")
    assert md.status_code == 200 and md.headers["content-type"].startswith("text/markdown") and "attachment" in md.headers["content-disposition"]
    assert "**You**" in md.text and "**Assistant**" in md.text and "Which decisions are waiting?" in md.text
    js = ok(pia.get(f"/api/assistant/conversations/{m['cid']}/export?format=json"))
    assert [x["role"] for x in js["messages"]] == ["user", "assistant"]
    assert world.u["dev"].get(f"/api/assistant/conversations/{m['cid']}/export").status_code == 404      # not their conversation


def test_usage_shows_tokens_cost_and_load(world):  # noqa: F811
    from app.assistant.models import AsMessage
    m = chat(world.u["pia"], "Which decisions are waiting?", world.portal)
    with world.c.session_factory() as db:
        x = db.get(AsMessage, m["id"])
        x.model, x.tokens_in, x.tokens_out = "local-general", 1200, 80
        db.commit()
    u = ok(world.owen.get("/api/organisation/assistant/usage"))
    assert u["tokens"]["in"] >= 1200 and u["tokens"]["out"] >= 80 and u["tokens"]["cost_usd"] == 0.0           # local: no list price
    assert u["tokens"]["recent"][0]["tokens_in"] == 1200 and u["load"]["breaker"] in ("closed", "half_open") and "cached" in u["embeddings"]


def test_breaker_opens_and_queue_refuses_when_full():
    from app.assistant import load as lg
    b = lg.Breaker(failures=2, open_s=60)
    b.failed()
    assert b.allow()
    b.failed()
    assert not b.allow() and b.state == "open" and b.trips == 1
    b.opened_at -= 61
    assert b.state == "half_open" and b.allow()
    b.ok()
    assert b.state == "closed"
    q = lg.Bounded(limit=1, queue=1)

    async def scenario():
        gate = asyncio.Event()
        refused = []

        async def hold():
            async with q.slot():
                await gate.wait()

        async def try_one():
            try:
                async with q.slot():
                    pass
            except lg.Busy:
                refused.append(1)
        t1 = asyncio.create_task(hold())
        await asyncio.sleep(0)
        t2 = asyncio.create_task(hold())          # waits: queue of one
        await asyncio.sleep(0)
        await try_one()                           # a third would wait beyond the queue: refused at once
        gate.set()
        await asyncio.gather(t1, t2)
        return refused
    assert asyncio.run(scenario()) == [1] and q.refused == 1
