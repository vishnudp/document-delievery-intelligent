"""Wires the shared services once per process. Tests build their own container with fakes."""
from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy.orm import sessionmaker

from app.agent.runner import AgentRunner
from app.cache import CacheBackend, build_cache
from app.config import Settings
from app.db import make_engine
from app.llm.config import LLMConfig, load_llm_config
from app.llm.providers import LLMProvider
from app.llm.router import LLMRouter
from app.migrate import upgrade_to_head
from app.pipeline.jobs import JobManager
from app.prompts.registry import PromptRegistry
from app.prompts.runner import PromptRunner
from app.tools.base import ToolRegistry
from app.tools.factory import build_tool_registry
from app.models import DEFAULT_TENANT
from app.workers import WorkerPool


@dataclass
class Container:
    settings: Settings
    session_factory: sessionmaker
    cache: CacheBackend
    workers: WorkerPool
    router: LLMRouter
    prompts: PromptRegistry
    runner: PromptRunner
    tools: ToolRegistry
    agent: AgentRunner
    jobs: JobManager
    # Whose connections, cache and models these are (app/tenancy.py). `root`: the shared services this was made from; None: these are they
    root: Container | None = None
    tenant_id: str = DEFAULT_TENANT
    tenant_revision: int = 0
    tenants: dict[str, Container] = field(default_factory=dict)


def build_container(settings: Settings, llm_config: LLMConfig | None = None,
                    providers: dict[str, LLMProvider] | None = None,
                    tools: ToolRegistry | None = None) -> Container:
    engine = make_engine(settings.database_url)
    upgrade_to_head(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    cache = build_cache(settings.redis_url, settings.cache_ttl_seconds, settings.cache_path)
    router = LLMRouter(llm_config or load_llm_config(settings.llm_config_path), providers)
    prompts = PromptRegistry(settings.prompts_dir)
    runner = PromptRunner(prompts, router, cache, settings.llm_cache_ttl_seconds)
    tool_registry = tools or build_tool_registry(settings, cache)
    return Container(
        settings=settings,
        session_factory=session_factory,
        cache=cache,
        workers=WorkerPool(settings.process_workers, settings.io_concurrency),
        router=router,
        prompts=prompts,
        runner=runner,
        tools=tool_registry,
        agent=AgentRunner(runner, tool_registry),
        jobs=JobManager(settings.jobs_at_once),
    )
