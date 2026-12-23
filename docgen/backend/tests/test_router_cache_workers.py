import json

import pytest

from app.cache import MemoryTTLCache
from app.llm.providers import LLMRequest
from app.llm.router import RoutingError, WorkspaceLLMPolicy
from app.prompts.runner import GuardFailure
from app.workers import WorkerPool
from tests.conftest import GOOD_PROBE


def _square(x):
    return x * x


def test_online_blocked_unless_workspace_allows(make_container):
    r = make_container().router
    local_only = WorkspaceLLMPolicy(allow_online=False)
    assert [m.alias for m in r.resolve("default", local_only).candidates] == ["local-good"]
    with pytest.raises(RoutingError):
        r.resolve("default", local_only, override="online-x")
    allowed = WorkspaceLLMPolicy(allow_online=True, data_classification="internal")
    assert r.resolve("default", allowed, override="online-x").candidates[0].alias == "online-x"


def test_restricted_data_never_goes_online(make_container):
    r = make_container().router
    with pytest.raises(RoutingError):
        r.resolve("default", WorkspaceLLMPolicy(allow_online=True, data_classification="restricted"), "online-x")


def test_route_override_puts_model_first(make_container):
    r = make_container().router
    p = WorkspaceLLMPolicy(allow_online=True, route_overrides={"default": "online-x"})
    assert [m.alias for m in r.resolve("default", p).candidates] == ["online-x", "local-good"]


@pytest.mark.asyncio
async def test_fallback_to_next_model_on_outage(make_container):
    c = make_container(responder=lambda alias, req: "__ERROR__" if alias == "local-good" else GOOD_PROBE)
    resp, model = await c.router.complete(LLMRequest(system="s", messages=[{"role": "user", "content": "u"}]),
                                          "default", WorkspaceLLMPolicy(allow_online=True))
    assert model.alias == "online-x"


@pytest.mark.asyncio
async def test_prompt_runner_caches_validated_output(make_container):
    c = make_container()
    t = c.prompts.get("system.model_readiness_probe")
    args = ("system.model_readiness_probe", {"questions": t.fixtures["questions"]}, t.fixtures["sources"],
            WorkspaceLLMPolicy())
    first = await c.runner.run(*args, model_override="local-good")
    second = await c.runner.run(*args, model_override="local-good")
    assert not first.cache_hit and second.cache_hit and second.data == first.data


def test_memory_cache_ttl_and_lru():
    cache = MemoryTTLCache(maxsize=2, default_ttl=60)
    cache.set("a", 1); cache.set("b", 2); cache.set("c", 3)
    assert cache.get("a") is None and cache.get("c") == 3
    cache.set("d", 4, ttl=-1)
    assert cache.get("d") is None


@pytest.mark.asyncio
async def test_worker_pool_cpu_and_isolation():
    pool = WorkerPool(process_workers=1, io_concurrency=2)
    try:
        assert await pool.run_cpu(_square, 7) == 49

        async def work(i):
            if i == 2:
                raise ValueError("feature 2 broke")
            return i

        res = await pool.map_isolated([1, 2, 3], work)
        assert [r.ok for r in res] == [True, False, True] and "feature 2 broke" in res[1].error
    finally:
        pool.shutdown()


@pytest.mark.asyncio
async def test_a_section_with_one_try_is_not_asked_again(make_container):
    """The first answer counts: its proven sentences stay, and with none left the section stays open."""
    said = []
    good = {"kind": "paragraph", "statement": "Learners ask the tutor about a course.", "citations": ["S1"], "confidence": "high"}
    bad = {"kind": "paragraph", "statement": "It was released in 2023.", "citations": ["KB-1"], "confidence": "high"}
    c = make_container(responder=lambda alias, req: json.dumps({"paragraphs": said, "open_questions": []}))
    calls = []

    async def ask(tries, *answer):
        said[:] = answer
        calls.clear()
        inputs = {"feature": {"name": "AI Tutor"}, "document": {"code": "A", "title": "Overview"}, "audience": "everyone",
                  "section": {"key": "evolution", "title": "Evolution timeline", "guidance": "g"}}
        return await c.runner.run("documents.section", inputs, [{"id": "S1", "title": "BRD", "text": "Learners ask the tutor about a course."}],
                                  WorkspaceLLMPolicy(), model_override="local-good", on_call=calls.append, refresh=True, tries=tries)

    with pytest.raises(GuardFailure):
        await ask(None, bad)
    assert len(calls) == 3
    with pytest.raises(GuardFailure):
        await ask(1, bad)
    assert len(calls) == 1
    kept = await ask(1, good, bad, bad)
    assert len(calls) == 1 and [p["statement"] for p in kept.data["paragraphs"]] == [good["statement"]]


def test_only_the_timeline_gets_one_try():
    from app.domain import docspecs
    from app.pipeline.handlers.stage13_generate import ONE_TRY
    found = [s["title"] for secs in docspecs.SPECS.values() for s in secs if s["key"] in ONE_TRY]
    assert found == ["Evolution timeline"]
