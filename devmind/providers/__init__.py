"""Provider abstraction for LLM backends."""

from devmind.providers.base import BaseProvider, ProviderError
from devmind.providers.ollama import OllamaProvider


def create_provider(provider_name: str, **kwargs) -> BaseProvider:
    """Factory: create a provider instance by name."""
    name = (provider_name or "ollama").lower()
    if name == "ollama":
        return OllamaProvider(**kwargs)
    raise ValueError(f"Unknown provider: {provider_name}")