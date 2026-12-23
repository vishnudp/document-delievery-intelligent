"""Test fixtures. All LLM and integration calls are fakes or labelled mocks: nothing here touches the network."""
from __future__ import annotations

import json
import os
import uuid
from collections.abc import Callable

import pytest

# The tests do not follow the developer's backend/.env (for example AUTH_MODE=password on this computer):
# a value set here wins over .env. Tests that need sign-in pass auth_mode="password" themselves.
os.environ["AUTH_MODE"] = "local"

from app.config import Settings  # noqa: E402
from app.container import build_container
from app.llm.config import LLMConfig
from app.llm.providers.base import LLMProvider, LLMRequest, LLMResponse, ProviderError


class FakeProvider(LLMProvider):
    def __init__(self, cfg, responder: Callable[[str, LLMRequest], str], healthy: bool = True):
        super().__init__(cfg)
        self.responder = responder
        self.healthy = healthy
        self.calls: list[tuple[str, LLMRequest]] = []

    async def complete(self, model, req: LLMRequest, on_tokens=None) -> LLMResponse:
        self.calls.append((model.alias, req))
        text = self.responder(model.alias, req)
        if on_tokens and text != "__ERROR__":
            for i in range(1, 4):
                on_tokens(i)
        if text == "__ERROR__":
            raise ProviderError("simulated outage")
        return LLMResponse(text=text, model=model.model, provider="fake", latency_ms=1)

    async def health(self, model):
        return (self.healthy, "fake ok" if self.healthy else "fake down")


GOOD_PROBE = json.dumps({"answers": [
    {"question_id": "q_answerable", "statement": "Event Hub was first released in Q7.", "citations": ["S1"], "confidence": "high"},
    {"question_id": "q_unanswerable", "statement": "UNKNOWN", "citations": [], "confidence": "none"},
], "open_questions": ["Which database does Event Hub use?"]})

GUESSING_PROBE = json.dumps({"answers": [
    {"question_id": "q_answerable", "statement": "Q7", "citations": ["S1"], "confidence": "high"},
    {"question_id": "q_unanswerable", "statement": "It uses Cassandra.", "citations": ["S1"], "confidence": "medium"},
], "open_questions": []})


def llm_config() -> LLMConfig:
    return LLMConfig.model_validate({
        "providers": {"fake_local": {"type": "fake"}, "fake_online": {"type": "fake"}},
        "models": {
            "local-good": {"provider": "fake_local", "model": "good:1", "locality": "local", "structured_output": "schema"},
            "local-guesser": {"provider": "fake_local", "model": "guess:1", "locality": "local"},
            "online-x": {"provider": "fake_online", "model": "online:1", "locality": "online"},
        },
        "routes": {"default": ["local-good", "online-x"], "probe": ["local-good", "local-guesser", "online-x"],
                   "agent": ["local-good"], "requirements": ["local-good", "online-x"]},
        "policy": {"allow_online": True, "block_online_for_classifications": ["restricted"], "max_retries_per_model": 1},
    })


def default_responder(alias: str, req: LLMRequest) -> str:
    from tests.fake_llm import respond
    if alias == "local-guesser":
        return GUESSING_PROBE
    return respond(req.system, req.messages[-1]["content"] if len(req.messages) == 1 else req.messages[0]["content"])


@pytest.fixture
def database_url(tmp_path):
    """SQLite, or a new database for each test on the server TEST_POSTGRES, such as postgresql+psycopg://postgres:test@localhost:5432."""
    server = os.environ.get("TEST_POSTGRES")
    if not server:
        yield f"sqlite:///{tmp_path / 'test.db'}"
        return
    from sqlalchemy import create_engine, text
    name, admin = f"t_{uuid.uuid4().hex}", create_engine(f"{server}/postgres", isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f"CREATE DATABASE {name}"))
    yield f"{server}/{name}"
    with admin.connect() as conn:
        conn.execute(text(f"DROP DATABASE {name} WITH (FORCE)"))
    admin.dispose()


@pytest.fixture
def settings(tmp_path, database_url) -> Settings:
    return Settings(database_url=database_url, use_mock_integrations=True,
                    process_workers=1, requirement_mode="thorough", io_concurrency=4, redis_url=None,
                    assistant_embed_url="http://127.0.0.1:9", cache_path=str(tmp_path / "cache.db"), storage_dir=str(tmp_path / "storage"), public_site_dir=str(tmp_path / "public"))


@pytest.fixture
def make_container(settings):
    def _make(responder=default_responder, healthy=True):
        cfg = llm_config()
        local = FakeProvider(cfg.providers["fake_local"], responder, healthy)
        online = FakeProvider(cfg.providers["fake_online"], responder, healthy)
        return build_container(settings, llm_config=cfg, providers={"fake_local": local, "fake_online": online})
    return _make


@pytest.fixture(autouse=True)
def _files_in_tmp(tmp_path, monkeypatch):
    """Code that reads the app's own settings (app.domain.storage, the public site) writes into the test's folder, not backend/storage."""
    from app.config import settings as app_settings
    monkeypatch.setattr(app_settings, "storage_dir", str(tmp_path / "storage"))
    monkeypatch.setattr(app_settings, "public_site_dir", str(tmp_path / "public"))
    yield


@pytest.fixture(autouse=True)
def _reset_mock_world():
    from app.tools import mock_code
    mock_code.reset()
    yield
    mock_code.reset()
