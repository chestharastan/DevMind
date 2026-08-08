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
        user_prompt = f"""User request:
{request}

Project context:
{context}

Create a task plan for this request."""
        last_error = ""
        for _ in range(self.max_retries):
            try:
                raw = self.provider.chat_text(self.SYSTEM_PROMPT, user_prompt)
                tasks = self._parse(raw)
                if tasks:
                    return tasks
                last_error = "Planner returned an empty task list"
            except (ProviderError, ValidationError, json.JSONDecodeError) as exc:
                last_error = str(exc)

            user_prompt = f"""Your previous output was invalid.

Error: {last_error}

Remember: return ONLY valid JSON matching this exact schema:
{{
  "tasks": [
    {{
      "id": 1,
      "title": "Short task title",
      "description": "Detailed description"
    }}
  ]
}}

User request:
{request}

Project context:
{context}"""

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