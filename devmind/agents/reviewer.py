"""Reviewer agent - checks a completed task and returns structured verdict."""

from __future__ import annotations

import json
import re

from pydantic import ValidationError

from devmind.core.task_manager import ReviewResult, Task
from devmind.providers.base import BaseProvider, ProviderError


class Reviewer:
    """Reviews a task's implementation.

    Checks requirement completeness, bugs, architecture, security,
    missing edge cases, incorrect assumptions, unnecessary changes.
    Returns structured ReviewResult. On malformed output, retries
    with a correction request (bounded).
    """

    SYSTEM_PROMPT = """You are the DevMind senior code reviewer.

Review the task against the implementation summary and the diff.

Check:
- requirement completeness
- bugs
- architecture problems
- security problems
- missing edge cases
- incorrect assumptions
- unnecessary changes / unrelated refactoring

Return ONLY valid JSON, no markdown:

{
  "approved": true/false,
  "issues": ["issue 1", "issue 2"],
  "summary": "Short explanation of the verdict"
}

If approved, issues should be empty or minor notes only.
"""

    def __init__(self, provider: BaseProvider, max_retries: int = 3):
        self.provider = provider
        self.max_retries = max_retries

    def review(
        self,
        task: Task,
        implementation_summary: str,
        diff: str,
        project_rules: str = "",
    ) -> ReviewResult:
        user_prompt = self._build_prompt(task, implementation_summary, diff, project_rules)
        last_error = ""
        for _ in range(self.max_retries):
            try:
                raw = self.provider.chat_text(self.SYSTEM_PROMPT, user_prompt)
                return self._parse(raw)
            except (ProviderError, ValidationError, json.JSONDecodeError, ValueError) as exc:
                last_error = str(exc)
                user_prompt = (
                    self._build_prompt(task, implementation_summary, diff, project_rules)
                    + f"""

Your previous output was invalid: {last_error}
Respond with ONLY valid JSON matching the schema."""
                )
        return ReviewResult(
            approved=False,
            issues=[f"Reviewer failed to produce valid output: {last_error}"],
        )

    def _build_prompt(self, task: Task, summary: str, diff: str, project_rules: str) -> str:
        parts = [
            f"Task: {task.title}",
            f"Description: {task.description}",
            f"Developer summary: {summary}",
            f"Diff:\n{diff[:12000]}",
        ]
        if project_rules:
            parts.append(f"Project rules (DEVMIND.md):\n{project_rules}")
        return "\n\n".join(parts)

    def _parse(self, raw: str) -> ReviewResult:
        text = raw.strip()
        fence = re.search(r"```(?:json)?\s*(.*?)\s*```", text, re.DOTALL)
        if fence:
            text = fence.group(1).strip()
        data = json.loads(text)
        if not isinstance(data, dict) or "approved" not in data:
            raise ValueError("Missing 'approved' key")
        return ReviewResult(
            approved=bool(data["approved"]),
            issues=[str(i) for i in data.get("issues", [])],
            summary=str(data.get("summary", "")),
        )