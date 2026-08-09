"""Ollama provider - talks to the local Ollama HTTP API via httpx."""

from __future__ import annotations

import json
import subprocess
from typing import Callable, Iterable, List, Optional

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
        num_ctx: Optional[int] = None,
        num_predict: Optional[int] = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.num_ctx = num_ctx
        self.num_predict = num_predict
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
        if options is None:
            options = {}
            if self.num_ctx is not None:
                options["num_ctx"] = self.num_ctx
            if self.num_predict is not None:
                options["num_predict"] = self.num_predict
        if options:
            payload["options"] = options

        try:
            data = self._chat_json(payload)
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if status == 404:
                self._pull_model(model_name)
                try:
                    data = self._chat_json(payload)
                except httpx.HTTPStatusError as retry_exc:
                    raise self._handle_http_status_error(model_name, retry_exc) from retry_exc
            elif status == 400:
                raise ProviderError(
                    f"Ollama rejected the request (400): {exc.response.text[:500]}"
                ) from exc
            else:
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

    def chat_stream(
        self,
        messages: List[ProviderMessage],
        *,
        model: Optional[str] = None,
        think: bool = False,
        on_thinking: Optional[Callable[[str], None]] = None,
        on_content: Optional[Callable[[str], None]] = None,
        on_tool_call: Optional[Callable[[dict], None]] = None,
        **kwargs,
    ) -> ProviderResponse:
        """Stream chat chunks from Ollama and accumulate the final response."""
        model_name = model or kwargs.get("model", self.model)
        payload = {
            "model": model_name,
            "stream": True,
            "think": think,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
        }
        options = kwargs.get("options")
        if options is None:
            options = {}
            if self.num_ctx is not None:
                options["num_ctx"] = self.num_ctx
            if self.num_predict is not None:
                options["num_predict"] = self.num_predict
        if options:
            payload["options"] = options

        thinking_parts: list[str] = []
        content_parts: list[str] = []
        raw_chunks: list[dict] = []

        try:
            with self.client.stream("POST", "/api/chat", json=payload) as resp:
                resp.raise_for_status()
                for line in resp.iter_lines():
                    if not line:
                        continue
                    chunk = json.loads(line)
                    raw_chunks.append(chunk)
                    message = chunk.get("message", {})
                    thinking = message.get("thinking", "")
                    content = message.get("content", "")
                    tool_calls = message.get("tool_calls", []) or []
                    if thinking:
                        thinking_parts.append(thinking)
                        if on_thinking:
                            on_thinking(thinking)
                    if content:
                        content_parts.append(content)
                        if on_content:
                            on_content(content)
                    for tool_call in tool_calls:
                        if on_tool_call:
                            on_tool_call(tool_call)
        except httpx.HTTPStatusError as exc:
            raise ProviderError(
                f"Ollama HTTP error {exc.response.status_code}: {exc.response.text[:500]}"
            ) from exc
        except (json.JSONDecodeError, httpx.HTTPError) as exc:
            raise ProviderError(f"Failed to stream response from Ollama: {exc}") from exc

        content = "".join(content_parts).strip()
        if not content:
            raise ProviderError("Empty response from Ollama")
        raw = {
            "chunks": raw_chunks,
            "thinking": "".join(thinking_parts),
            "content": content,
        }
        return ProviderResponse(content=content, raw=raw)

    def set_runtime_options(
        self, *, num_ctx: Optional[int] = None, num_predict: Optional[int] = None
    ) -> None:
        if num_ctx is not None:
            self.num_ctx = int(num_ctx)
        if num_predict is not None:
            self.num_predict = int(num_predict)

    def _chat_json(self, payload: dict) -> dict:
        resp = self.client.post("/api/chat", json=payload)
        resp.raise_for_status()
        return resp.json()

    def _handle_http_status_error(self, model_name: str, exc: httpx.HTTPStatusError) -> ProviderError:
        status = exc.response.status_code
        if status == 404:
            return ProviderError(
                f"Model '{model_name}' is still unavailable after pull."
            )
        if status == 400:
            return ProviderError(
                f"Ollama rejected the request (400): {exc.response.text[:500]}"
            )
        return ProviderError(f"Ollama HTTP error {status}: {exc.response.text[:500]}")

    def _pull_model(self, model_name: str) -> None:
        """Pull a missing model once before retrying the chat request."""
        try:
            subprocess.run(
                ["ollama", "pull", model_name],
                check=True,
                capture_output=True,
                text=True,
                timeout=1800,
            )
        except FileNotFoundError as exc:
            raise ProviderError(
                "Could not find the Ollama CLI. Install Ollama and try again."
            ) from exc
        except subprocess.CalledProcessError as exc:
            stderr = (exc.stderr or exc.stdout or "").strip()
            raise ProviderError(
                f"Failed to pull model '{model_name}'.\n\n{stderr[:1000]}"
            ) from exc
        except subprocess.TimeoutExpired as exc:
            raise ProviderError(
                f"Timed out while pulling model '{model_name}'. Try again after the pull finishes."
            ) from exc
