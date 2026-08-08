"""Base provider interface.

Additional providers (OpenAI, Anthropic, ...) can implement this
interface and be added later without changing the orchestrator.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Dict, List, Optional


class ProviderError(Exception):
    """Raised when the LLM provider cannot fulfil a request."""


@dataclass
class ProviderMessage:
    role: str  # "system" | "user" | "assistant"
    content: str


@dataclass
class ProviderResponse:
    content: str
    raw: Optional[Dict] = None
    usage: Optional[Dict] = field(default_factory=dict)


class BaseProvider(ABC):
    """Interface every LLM provider must implement."""

    name: str = "base"

    @abstractmethod
    def chat(self, messages: List[ProviderMessage], **kwargs) -> ProviderResponse:
        """Send a chat completion request."""

    @abstractmethod
    def is_available(self) -> bool:
        """Check whether the backend is reachable."""

    @abstractmethod
    def list_models(self) -> List[str]:
        """Return installed model names."""

    def chat_text(self, system: str, user: str, **kwargs) -> str:
        """Convenience wrapper returning only the text content."""
        resp = self.chat(
            [
                ProviderMessage(role="system", content=system),
                ProviderMessage(role="user", content=user),
            ],
            **kwargs,
        )
        return resp.content