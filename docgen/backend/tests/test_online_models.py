"""What is sent to the online services, in the form that their current models accept."""
import json

import httpx
import pytest

from app.llm.config import ModelConfig, ProviderConfig
from app.llm.providers.anthropic import AnthropicProvider
from app.llm.providers.base import LLMRequest, ProviderError
from app.llm.providers.openai_compat import OpenAICompatibleProvider

CLIENT = httpx.AsyncClient
REQ = LLMRequest(system="rules", messages=[{"role": "user", "content": "write"}], max_tokens=3500)


@pytest.fixture
def service(monkeypatch):
    """Answers with `answer(body)` and keeps what was sent."""
    sent = []

    def start(answer):
        def handle(request):
            sent.append(json.loads(request.content))
            return answer(sent[-1])
        monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: CLIENT(transport=httpx.MockTransport(handle), **kw))
        monkeypatch.setenv("TEST_KEY", "k")
        return sent
    return start


def config(kind):
    return ProviderConfig(type=kind, base_url="https://service.test", api_key_env="TEST_KEY"), ModelConfig(alias="x", provider="x", model="m", locality="online")


async def test_claude_gets_no_temperature_and_room_to_think(service):
    sent = service(lambda b: httpx.Response(200, json={"content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": "{}"}], "usage": {"input_tokens": 5}}))
    cfg, m = config("anthropic")
    assert (await AnthropicProvider(cfg).complete(m, REQ)).text == "{}"
    assert "temperature" not in sent[0] and sent[0]["max_tokens"] > 3500


async def test_a_reasoning_model_is_asked_in_its_own_form_from_then_on(service):
    def answer(b):
        if "max_tokens" in b:
            return httpx.Response(400, json={"error": {"message": "Unsupported parameter: 'max_tokens'. Use 'max_completion_tokens' instead."}})
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})
    sent = service(answer)
    cfg, m = config("openai_compatible")
    p = OpenAICompatibleProvider(cfg)
    await p.complete(m, REQ)
    await p.complete(m, REQ)
    assert len(sent) == 3 and "temperature" not in sent[1] and sent[2]["max_completion_tokens"] > 3500


async def test_other_models_are_asked_as_before_and_a_refusal_says_why(service):
    cfg, m = config("openai_compatible")
    sent = service(lambda b: httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]}))
    await OpenAICompatibleProvider(cfg).complete(m, REQ)
    assert sent[0]["temperature"] == 0 and sent[0]["max_tokens"] == 3500
    service(lambda b: httpx.Response(401, json={"error": {"message": "Incorrect API key"}}))
    with pytest.raises(ProviderError, match="401 Incorrect API key"):
        await OpenAICompatibleProvider(cfg).complete(m, REQ)
