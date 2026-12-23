"""Who may ask the model next, when several features are worked on at once.

Every feature starts straight away, so everything that needs no model finishes early. At the model, as many features are
worked on at once as LOCAL_LLM_PARALLEL or ONLINE_LLM_PARALLEL allows. Further requests take turns, and the turns go round
the features. On a CPU two requests at once take about twice as long each, so the features finish together, not much sooner.
"""
from __future__ import annotations

import asyncio
from collections import OrderedDict, deque
from collections.abc import Awaitable, Iterable
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, TypeVar

if TYPE_CHECKING:
    from app.llm.config import ModelConfig
    from app.pipeline.context import StageContext

T = TypeVar("T")


class Turns:
    def __init__(self, n: int) -> None:
        self.single = n <= 1
        self.one_by_one = False      # the settings allow more, the model server does not
        self.users = 0               # GAP checks that share these turns
        self._n = self._free = max(1, n)
        self._waiting: OrderedDict[str, deque[asyncio.Future]] = OrderedDict()   # feature -> its requests

    @property
    def full(self) -> bool:
        return self._free == 0

    @property
    def idle(self) -> bool:
        return self._free == self._n

    def others_wait(self, feature: str) -> bool:
        """The next turn goes to another feature."""
        return self.single and any(f != feature for f in self._waiting)

    @asynccontextmanager
    async def take(self, feature: str):
        if self._free:
            self._free -= 1
        else:
            fut = asyncio.get_running_loop().create_future()
            self._waiting.setdefault(feature, deque()).append(fut)
            try:
                await fut
            except asyncio.CancelledError:
                if fut.done() and not fut.cancelled():
                    self._pass_on()      # the turn came in the same moment
                raise
        try:
            yield
        finally:
            self._pass_on()

    def _pass_on(self) -> None:
        while self._waiting:
            feature, queue = self._waiting.popitem(last=False)
            fut = queue.popleft()
            if queue:
                self._waiting[feature] = queue     # back of the line
            if not fut.done():
                fut.set_result(None)
                return
        self._free += 1


async def together(work: Iterable[Awaitable[T]]) -> list[T]:
    """All results in order. The first error stops the rest, so nothing keeps asking a model that does not answer."""
    tasks = [asyncio.ensure_future(w) for w in work]
    try:
        return await asyncio.gather(*tasks)
    except BaseException:
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        raise


def runs_locally(ctx: "StageContext", route: str) -> bool:
    return ctx.container.router.resolve(route, ctx.policy, ctx.model_override).candidates[0].locality == "local"


ONE_AT_A_TIME = ("The local model answers one request at a time, so the features take turns. To work on them at the same time, set "
                 "OLLAMA_NUM_PARALLEL=2 for Ollama and restart it. The command is in README.md, \"Features at the same time\".")


async def turns_for(ctx: "StageContext", route: str, features: int = 2, model: "ModelConfig | None" = None) -> Turns:
    """As many requests at once as the settings allow and the model server really works on. A server that puts the second
    request in a queue would only make it look as if two features were being worked on."""
    s = ctx.container.settings
    model = model or ctx.container.router.resolve(route, ctx.policy, ctx.model_override).candidates[0]
    if model.locality != "local":
        return Turns(min(3, s.online_llm_parallel) if model.whole_document else s.online_llm_parallel)     # Rovo is a program for each request
    n = s.local_llm_parallel
    if n <= 1 or features <= 1:
        return Turns(n)
    if await ctx.container.router.providers[model.provider].parallel(model):
        return Turns(n)
    ctx.progress(ONE_AT_A_TIME, level="warning")
    turns = Turns(1)
    turns.one_by_one = True
    return turns
