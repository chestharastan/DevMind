"""Planner agent - turns a user request into structured tasks."""

from __future__ import annotations

import json
import re
from typing import List

from pydantic import BaseModel, Field, ValidationError

from devmind.core.task_manager import Task
from devmind.providers.base import BaseProvider, ProviderError


class PlannerOutput(BaseModel):
    """Structured planner output."""

    tasks: List[Task] = Field(default_factory=list)


class PlannerError(Exception):
    """Raised when the planner cannot produce valid tasks."""


class Planner:
    """Creates small concrete tasks from a user request.

    The model output MUST be structured JSON. We validate with Pydantic
    and retry with a correction request on invalid output (bounded).
    """

    SYSTEM_PROMPT = """You are the DevMind project planner.

Break the user's request into small, concrete, independently verifiable tasks.

Rules:
- Each task must be concrete and actionable.
- Tasks should be ordered so earlier tasks enable later ones.
- Do NOT implement anything. Only plan.
- Return ONLY valid JSON, no markdown, no commentary.

Output format (JSON only):
{
  "tasks": [
    {
      "id": 1,
      "title": "Short task title",
      "description": "Detailed description of what to do and how to verify it"
    }
  ]
}
"""

    def __init__(self, provider: BaseProvider, max_retries: int = 3):
        self.provider = provider
        self.max_retries = max_retries

    def plan(self, request: str, context: str) -> List[Task]:
        """Plan tasks for the request. Returns a list of Task objects."""
        if self._should_use_fallback():
            fallback = self._fallback_plan(request)
            if fallback:
                return fallback

        user_prompt = self._build_prompt(request, context)
        last_error = ""
        for _ in range(self.max_retries):
            try:
                raw = self.provider.chat_text(self.SYSTEM_PROMPT, user_prompt)
                if not raw.strip():
                    raise ProviderError("Empty response from model")
                tasks = self._parse(raw)
                if tasks:
                    return tasks
                last_error = "Planner returned an empty task list"
            except (ProviderError, ValidationError, json.JSONDecodeError) as exc:
                last_error = str(exc)

            user_prompt = self._repair_prompt(request, last_error, context)

        if "Empty response" in last_error or self._should_use_fallback():
            fallback = self._fallback_plan(request)
            if fallback:
                return fallback

        raise PlannerError(f"Planner failed after {self.max_retries} attempts: {last_error}")

    def _parse(self, raw: str) -> List[Task]:
        """Parse model output into Task objects, tolerating code fences."""
        text = raw.strip()
        fence = re.search(r"```(?:json)?\s*(.*?)\s*```", text, re.DOTALL)
        if fence:
            text = fence.group(1).strip()

        data = json.loads(text)
        if not isinstance(data, dict) or "tasks" not in data:
            raise json.JSONDecodeError("Missing 'tasks' key", text, 0)

        tasks_data = data["tasks"]
        if not isinstance(tasks_data, list) or not tasks_data:
            raise json.JSONDecodeError("'tasks' must be a non-empty list", text, 0)

        tasks = []
        for i, t in enumerate(tasks_data, start=1):
            t["id"] = i
            t.setdefault("status", "pending")
            t.setdefault("verified", False)
            tasks.append(Task(**t))
        return tasks

    def _build_prompt(self, request: str, context: str) -> str:
        context = context[:5000]
        return f"""User request:
{request}

Relevant context:
{context}

Return a short JSON task plan."""

    def _repair_prompt(self, request: str, last_error: str, context: str) -> str:
        context = context[:3000]
        return f"""Invalid output.

Error: {last_error}

Return ONLY JSON:
{{"tasks":[{{"id":1,"title":"...","description":"..."}}]}}

Request:
{request}

Context:
{context}"""

    def _fallback_plan(self, request: str) -> List[Task]:
        """Produce a minimal deterministic plan when the model cannot."""
        title = request.strip().splitlines()[0][:80] or "Implement request"
        return [
            Task(
                id=1,
                title=title if len(title) >= 8 else "Plan implementation",
                description="Inspect the request, identify the required files, implement the change, and verify it with tests.",
            )
        ]

    def _should_use_fallback(self) -> bool:
        model = str(getattr(self.provider, "model", "")).lower()
        return any(token in model for token in ("0.8b", "1b", "small", "tiny"))
