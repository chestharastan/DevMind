"""Request router - decides whether to answer directly or plan work."""

from __future__ import annotations

import json
import re
from typing import Literal

from pydantic import BaseModel, Field

from devmind.providers.base import BaseProvider, ProviderError


class RouteDecision(BaseModel):
    """Structured routing result."""

    mode: Literal["answer", "plan"] = "plan"
    answer: str = ""
    reason: str = Field(default="")


class Router:
    """Uses the model to decide whether a request needs planning."""

    SYSTEM_PROMPT = """You are the DevMind request router.

Classify the user's message before any planning happens.

Use mode "answer" when the user is mainly asking a question,
wants explanation, clarification, summary, or direct information.
Use mode "plan" when the user wants code changes, file edits,
debugging, implementation, refactoring, or other project work.

If mode is "answer", provide a concise helpful answer in the answer field.
If mode is "plan", leave answer empty.

Return ONLY valid JSON:
{
  "mode": "answer" or "plan",
  "answer": "direct answer only when mode is answer",
  "reason": "short explanation"
}
"""

    def __init__(self, provider: BaseProvider):
        self.provider = provider

    def route(self, request: str, context: str) -> RouteDecision:
        """Return a routing decision for a user request."""
        prompt = f"""User request:
{request}

Project context:
{context}

Decide whether this should be answered directly or planned as work."""
        try:
            raw = self.provider.chat_text(self.SYSTEM_PROMPT, prompt)
            return self._parse(raw)
        except (ProviderError, json.JSONDecodeError, ValueError):
            return RouteDecision(mode="plan")

    def _parse(self, raw: str) -> RouteDecision:
        text = raw.strip()
        fence = re.search(r"```(?:json)?\s*(.*?)\s*```", text, re.DOTALL)
        if fence:
            text = fence.group(1).strip()

        data = json.loads(text)
        if not isinstance(data, dict):
            raise ValueError("Router output must be a JSON object")

        mode = str(data.get("mode", "plan")).strip().lower()
        if mode not in {"answer", "plan"}:
            mode = "plan"

        answer = str(data.get("answer", "")).strip()
        reason = str(data.get("reason", "")).strip()
        if mode == "plan":
            answer = ""
        return RouteDecision(mode=mode, answer=answer, reason=reason)
