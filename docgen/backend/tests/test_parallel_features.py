"""Steps 9 and 13 work on every feature at once and take turns at the model."""
import asyncio
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import create_app
from app.models import StageEvent
from app.pipeline.turns import Turns, together
from tests.flow import approve, start, to_gate_b


async def test_turns_go_round_the_features():
    turns, order = Turns(1), []

    async def ask(feature, n):
        async with turns.take(feature):
            order.append(f"{feature}{n}")
            await asyncio.sleep(0)

    await together(ask(f, n) for f in "AB" for n in range(3))
    assert order == ["A0", "A1", "B0", "A2", "B1", "B2"] or order == ["A0", "B0", "A1", "B1", "A2", "B2"]


async def test_turns_survive_a_cancelled_request_and_limit_the_number():
    turns, now, most = Turns(2), 0, 0

    async def ask(i):
        nonlocal now, most
        async with turns.take(str(i)):
            now += 1
            most = max(most, now)
            await asyncio.sleep(0.01)
            now -= 1

    tasks = [asyncio.create_task(ask(i)) for i in range(8)]
    await asyncio.sleep(0.005)
    tasks[4].cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    assert most == 2
    await asyncio.wait_for(ask("after"), 1)      # no turn was lost


async def test_first_error_stops_the_rest():
    async def fail():
        raise ValueError("model is down")

    rest = asyncio.ensure_future(asyncio.sleep(60))
    with pytest.raises(ValueError):
        await together([fail(), rest])
    assert rest.cancelled()


def board(c, run_id, stage):
    with c.session_factory() as db:
        return [e.data["item"] for e in db.scalars(select(StageEvent).where(
            StageEvent.run_id == run_id, StageEvent.stage_no == stage).order_by(StageEvent.id)) if (e.data or {}).get("item")]


def test_a_model_server_that_queues_requests_gets_one_at_a_time(make_container):
    c = make_container()
    running, most = 0, 0
    local = c.router.providers["fake_local"]
    complete = local.complete

    async def slow(model, req, on_tokens=None):
        nonlocal running, most
        running += 1
        most = max(most, running)
        await asyncio.sleep(0.002)
        running -= 1
        return await complete(model, req, on_tokens)

    async def no(model):
        return False

    with TestClient(create_app(c)) as client:
        run_id, _ = to_gate_b(client)
        start(client, run_id, 11)
        start(client, run_id, 12)
        approve(client, run_id, 12)
        local.complete, local.parallel = slow, no
        assert start(client, run_id, 13)["status"] == "completed"
        assert most == 1
        with c.session_factory() as db:      # and the step says why
            said = [e.message for e in db.scalars(select(StageEvent).where(StageEvent.run_id == run_id, StageEvent.stage_no == 13))]
        assert any("OLLAMA_NUM_PARALLEL" in m for m in said) and any("one request at a time" in m and "waiting" in m for m in said)


@pytest.mark.parametrize("slots", [1, 2])
async def test_ollama_is_tried_with_two_requests(slots, monkeypatch):
    import httpx
    from app.llm.config import load_llm_config
    from app.llm.providers import ollama
    sem, asked = asyncio.Semaphore(slots), []

    class Body(httpx.AsyncByteStream):
        async def __aiter__(self):
            async with sem:
                for _ in range(4):
                    await asyncio.sleep(0.01)
                    yield b'{"message": {"content": "1"}}\n'
                yield b'{"done": true}\n'

    async def answer(request):
        if request.url.path == "/api/ps":
            return httpx.Response(200, json={"models": [{"name": model.model, "context_length": 12345}]})
        asked.append(json.loads(request.content))
        return httpx.Response(200, stream=Body())

    client = httpx.AsyncClient
    monkeypatch.setattr(ollama.httpx, "AsyncClient", lambda **k: client(transport=httpx.MockTransport(answer), **k))
    cfg = load_llm_config("app/llm/llm_config.yaml")
    model = next(m for m in cfg.models.values() if m.provider == "ollama")
    p = ollama.OllamaProvider(cfg.providers["ollama"])
    assert await p.parallel(model) is (slots == 2)
    assert {a["options"]["num_ctx"] for a in asked} == {12345}         # another size would load the model again
    await p.parallel(model)
    assert len(asked) == (2 if slots == 2 else 4)                      # "yes" is remembered, "no" is tried again


def test_generation_moves_every_feature_forward(make_container):
    c = make_container()
    running, most = 0, 0
    complete = c.router.providers["fake_local"].complete

    async def slow(model, req, on_tokens=None):
        nonlocal running, most
        running += 1
        most = max(most, running)
        await asyncio.sleep(0.002)
        running -= 1
        return await complete(model, req, on_tokens)

    with TestClient(create_app(c)) as client:
        run_id, _ = to_gate_b(client)
        start(client, run_id, 11)
        start(client, run_id, 12)
        approve(client, run_id, 12)
        c.router.providers["fake_local"].complete = slow
        st = start(client, run_id, 13)
        assert st["status"] == "completed" and st["output"]["failed"] == 0, st
        assert most == 2                                   # both features at the same time
        items = board(c, run_id, 13)
        assert all(i["group"]["label"] for i in items) and len({i["group"]["id"] for i in items}) == 2
        ends = [i["group"]["id"] for i in items if i["state"] in ("done", "warning")]
        changes = sum(a != b for a, b in zip(ends, ends[1:]))
        assert changes > 2, "the features must finish documents in turn, not one feature after the other"
        for n in (14,):
            st = start(client, run_id, n)
            if st["status"] == "awaiting_review":
                approve(client, run_id, n)
        for n in (9, 10, 11, 12, 14):
            assert board(c, run_id, n), f"step {n} shows no feature"
