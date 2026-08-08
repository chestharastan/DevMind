"""Developer agent - works on ONE task at a time using structured tool calls."""

from __future__ import annotations

import json
import re
from typing import Dict, List, Optional

from devmind.core.task_manager import Task
from devmind.providers.base import BaseProvider, ProviderError
from devmind.tools import TOOL_SCHEMAS, ToolError, validate_tool_call


class DeveloperResult:
    """Outcome of a developer run on a task."""

    def __init__(self, summary: str = "", changed_files: Optional[List[str]] = None, error: str = ""):
        self.summary = summary
        self.changed_files = changed_files or []
        self.error = error

    @property
    def ok(self) -> bool:
        return not self.error


class Developer:
    """Executes one task by iterating: model proposes tool call -> we run it.

    The model NEVER executes anything itself. It only emits structured JSON
    tool calls which we validate and run. The loop is bounded.
    """

    MAX_TOOL_CALLS = 40

    SYSTEM_PROMPT = """You are the DevMind developer agent.

You work on EXACTLY ONE task. You have access to tools. You inspect the
project, make minimal changes, and report what you changed.

Rules:
- Inspect relevant files before editing.
- Follow the project rules in DEVMIND.md.
- Make minimal, targeted changes. Do NOT refactor unrelated code.
- Do NOT claim success without making the changes.
- Never edit files outside the project root.
- Respect the current permission mode.

You respond with ONE JSON object per turn. Two kinds of responses:

1. A tool call:
{"tool": "read_file", "arguments": {"path": "app/main.py"}}

2. Final answer when the task is complete:
{"done": true, "summary": "What you changed and why", "changed_files": ["app/main.py"]}

Available tools:
{schemas}

Return ONLY the JSON object. No markdown, no commentary.
"""

    def __init__(self, provider: BaseProvider, executor, project_rules: str = "", max_tool_calls: int = 40):
        self.provider = provider
        self.executor = executor
        self.project_rules = project_rules or ""
        self.max_tool_calls = max_tool_calls

    def work(self, task: Task, additional_context: str = "") -> DeveloperResult:
        """Run the developer loop for one task."""
        messages = [
            {"role": "system", "content": self.SYSTEM_PROMPT.format(schemas=self._schemas_text())},
            {"role": "user", "content": self._user_prompt(task, additional_context)},
        ]

        tool_count = 0
        for _ in range(self.max_tool_calls):
            raw = self._ask(messages)
            parsed = self._parse_json(raw)
            if parsed is None:
                messages.append({"role": "assistant", "content": raw})
                messages.append({"role": "user", "content": "Your response was not valid JSON. Respond with exactly one JSON object."})
                continue

            if "done" in parsed:
                return DeveloperResult(
                    summary=str(parsed.get("summary", "")),
                    changed_files=parsed.get("changed_files", []),
                )

            tool_call = parsed
            if "tool" not in tool_call:
                messages.append({"role": "assistant", "content": raw})
                messages.append({"role": "user", "content": 'Expected a JSON object with a "tool" key or a "done" key.'})
                continue

            tool_count += 1
            if tool_count > self.max_tool_calls:
                return DeveloperResult(error=f"Exceeded {self.max_tool_calls} tool calls on task {task.id}")

            result = self.executor.execute(tool_call)
            messages.append({"role": "assistant", "content": raw})
            messages.append({"role": "user", "content": f"Tool result:\n{self._format_result(result)}"})

        return DeveloperResult(error=f"Developer exceeded max iterations for task {task.id}")

    # -- helpers -----------------------------------------------------------

    def _ask(self, messages: List[dict]) -> str:
        from devmind.providers.base import ProviderMessage
        pm = [ProviderMessage(role=m["role"], content=m["content"]) for m in messages]
        return self.provider.chat(pm).content

    def _user_prompt(self, task: Task, additional_context: str) -> str:
        parts = [
            f"Task {task.id}: {task.title}",
            f"Description: {task.description}",
        ]
        if self.project_rules:
            parts.append(f"Project rules (DEVMIND.md):\n{self.project_rules}")
        if additional_context:
            parts.append(f"Additional context:\n{additional_context}")
        return "\n\n".join(parts)

    def _schemas_text(self) -> str:
        lines = []
        for name, schema in TOOL_SCHEMAS.items():
            args_desc = ", ".join(
                f"{k}" + (" (required)" if v.get("required") else "")
                for k, v in schema["arguments"].items()
            )
            lines.append(f"- {name}({args_desc}): {schema['description']}")
        return "\n".join(lines)

    @staticmethod
    def _parse_json(raw: str) -> Optional[dict]:
        text = raw.strip()
        fence = re.search(r"```(?:json)?\s*(.*?)\s*```", text, re.DOTALL)
        if fence:
            text = fence.group(1).strip()
        try:
            data = json.loads(text)
            return data if isinstance(data, dict) else None
        except json.JSONDecodeError:
            return None

    @staticmethod
    def _format_result(result: dict) -> str:
        return json.dumps(result, indent=2, default=str)[:6000]
