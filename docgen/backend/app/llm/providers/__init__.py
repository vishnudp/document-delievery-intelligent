from app.llm.providers.anthropic import AnthropicProvider
from app.llm.providers.base import LLMProvider, LLMRequest, LLMResponse, ProviderError
from app.llm.providers.ollama import OllamaProvider
from app.llm.providers.openai_compat import OpenAICompatibleProvider
from app.llm.providers.rovo import RovoProvider

PROVIDER_TYPES: dict[str, type[LLMProvider]] = {
    "ollama": OllamaProvider,
    "openai_compatible": OpenAICompatibleProvider,
    "anthropic": AnthropicProvider,
    "rovo_cli": RovoProvider,
}

__all__ = ["LLMProvider", "LLMRequest", "LLMResponse", "ProviderError", "PROVIDER_TYPES"]
