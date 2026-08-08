"""Ollama provider - talks to the local Ollama HTTP API via httpx."""

from __future__ import annotations

import json
from typing import List, Optional

import httpx

from devmind.providers.base import (
    BaseProvider,
    ProviderError,
    ProviderMessage,
    ProviderResponse,
)


class OllamaProvider(BaseProvider):
    """Ollama backend implementation.

    Default endpoint: http://localhost:11434
    """

    name = "ollama"

    def __init__(
        self,
        base_url: str = "http://localhost:11434",
        model: str = "qwen3-coder:latest",
        timeout: float = 600.0,
    ):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self._client: Optional[httpx.Client] = None

    @property
    def client(self) -> httpx.Client:
        if self._client is None or self._client.is_closed:
            self._client = httpx.Client(base_url=self.base_url, timeout=self.timeout)
        return self._client

    def close(self) -> None:
        if self._client is not None and not self._client.is_closed:
            self._client.close()

    def is_available(self) -> bool:
        try:
            resp = self.client.get("/api/tags", timeout=5.0)
            return resp.status_code == 200
        except httpx.HTTPError:
            return False

    def list_models(self) -> List[str]:
        try:
            resp = self.client.get("/api/tags", timeout=10.0)
            resp.raise_for_status()
            data = resp.json()
            return [m["name"] for m in data.get("models", [])]
        except (httpx.HTTPError, json.JSONDecodeError, KeyError) as exc:
            raise ProviderError(f"Could not list Ollama models: {exc}") from exc

    def chat(self, messages: List[ProviderMessage], **kwargs) -> ProviderResponse:
        model_name = kwargs.get("model", self.model)
        payload = {
            "model": model_name,
            "stream": False,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
        }
        options = kwargs.get("options")
        if options:
            payload["options"] = options

        try:
            resp = self.client.post("/api/chat", json=payload)
            resp.raise_for_status()
            data = resp.json()
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if status == 404:
                raise ProviderError(
                    f"Model '{model_name}' not installed. Install it with:\n\n    ollama pull {model_name}"
                ) from exc
            if status == 400:
                raise ProviderError(
                    f"Ollama rejected the request (400): {exc.response.text[:500]}"
                ) from exc
            raise ProviderError(
                f"Ollama HTTP error {status}: {exc.response.text[:500]}"
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(
                f"Could not reach Ollama at {self.base_url}. Start it with:\n\n    ollama serve"
            ) from exc
        except (json.JSONDecodeError, KeyError) as exc:
            raise ProviderError(f"Malformed response from Ollama: {exc}") from exc

        content = data.get("message", {}).get("content", "")
        if not content:
            raise ProviderError("Empty response from Ollama")
        return ProviderResponse(content=content, raw=data)
