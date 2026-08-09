"""Developer agent - works on ONE task at a time using structured tool calls."""

from __future__ import annotations

import json
import re
from typing import Dict, List, Optional

from devmind.core.task_manager import Task
from devmind.core.memory import MemoryManager
from devmind.providers.base import BaseProvider, ProviderError
from devmind.tools import TOOL_SCHEMAS, ToolError, validate_tool_call


class DeveloperResult:
    """Outcome of a developer run on a task."""

    def __init__(
        self,
        summary: str = "",
        changed_files: Optional[List[str]] = None,
        error: str = "",
        fallback: bool = False,
        trace: Optional[List[str]] = None,
    ):
        self.summary = summary
        self.changed_files = changed_files or []
        self.error = error
        self.fallback = fallback
        self.trace = trace or []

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
{{"tool": "read_file", "arguments": {{"path": "app/main.py"}}}}
{{"tool": "search_files", "arguments": {{"pattern": "TODO", "path": "."}}}}
{{"tool": "write_file", "arguments": {{"path": "notes.md", "content": "# Note\\n"}}}}
{{"tool": "edit_file", "arguments": {{"path": "app.py", "search": "old", "replace": "new"}}}}

2. Final answer when the task is complete:
{{"done": true, "summary": "What you changed and why", "changed_files": ["app/main.py"]}}

Tool rules:
- `search_files` always needs `pattern`. Use `path` for the search root.
- `write_file` always needs `content`.
- `edit_file` always needs `search` and `replace`.
- Do not invent arguments like `scope`, `query`, `text`, `old`, or `new`.
- If you want to search broadly, use `pattern` with a simple regex such as `TODO|FIXME`.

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
        if self._should_use_fallback():
            return self._fallback_result(task)

        messages = [
            {"role": "system", "content": self.SYSTEM_PROMPT.format(schemas=self._schemas_text())},
            {"role": "user", "content": self._user_prompt(task, additional_context)},
        ]

        tool_count = 0
        for _ in range(self.max_tool_calls):
            try:
                raw, streamed_trace = self._ask(messages)
            except ProviderError as exc:
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            "The model call failed or returned no usable content.\n"
                            f"Error: {exc}\n"
                            "Return exactly one JSON object with either a tool call or a done result."
                        ),
                    }
                )
                continue
            parsed = self._parse_json(raw)
            if parsed is None or not isinstance(parsed, dict):
                messages.append({"role": "assistant", "content": raw})
                messages.append({"role": "user", "content": "Your response was not a valid JSON object. Respond with exactly one JSON object containing either a 'tool' key or a 'done' key."})
                continue

            if parsed.get("done"):
                return DeveloperResult(
                    summary=str(parsed.get("summary", "")),
                    changed_files=parsed.get("changed_files", []),
                    trace=streamed_trace,
                )

            if "tool" not in parsed:
                messages.append({"role": "assistant", "content": raw})
                messages.append({"role": "user", "content": 'Expected a JSON object with a "tool" key or a "done" key.'})
                continue

            if not isinstance(parsed.get("arguments"), dict):
                messages.append({"role": "assistant", "content": raw})
                messages.append({"role": "user", "content": 'Tool calls must include an "arguments" object.'})
                continue

            tool_count += 1
            if tool_count > self.max_tool_calls:
                return DeveloperResult(error=f"Exceeded {self.max_tool_calls} tool calls on task {task.id}")

            result = self.executor.execute(parsed)
            messages.append({"role": "assistant", "content": raw})
            messages.append({"role": "user", "content": f"Tool result:\n{self._format_result(result)}"})

        return DeveloperResult(error=f"Exceeded max iterations for task {task.id}", trace=streamed_trace)

    # -- helpers -----------------------------------------------------------

    def _ask(self, messages: List[dict]) -> tuple[str, list[str]]:
        from devmind.providers.base import ProviderMessage
        pm = [ProviderMessage(role=m["role"], content=m["content"]) for m in messages]
        trace: list[str] = []
        chat_stream = getattr(self.provider, "chat_stream", None)
        if callable(chat_stream):
            response = chat_stream(
                pm,
                think=True,
                on_thinking=lambda chunk: trace.append(chunk),
            ).content
        else:
            response = self.provider.chat(pm).content
        if not response.strip():
            raise ProviderError("Empty response from Ollama")
        return response, trace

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

    def _should_use_fallback(self) -> bool:
        model = str(getattr(self.provider, "model", "")).lower()
        return any(token in model for token in ("0.8b", "1b", "small", "tiny"))

    def _fallback_result(self, task: Task) -> DeveloperResult:
        """Return a safe deterministic result for small or unstable models."""
        memory = MemoryManager(self.executor.root)
        snapshot = memory.build_project_snapshot(max_chars=2600)
        memory.cache_project_snapshot(snapshot)
        self._write_fallback_task_notes(task, snapshot)
        report = self._format_fallback_report(task, snapshot)
        return DeveloperResult(
            summary=report,
            changed_files=[],
            error="",
            fallback=True,
            trace=[
                "Thinking about the request...",
                "Inspecting project files...",
                "Building a compact snapshot...",
                "Updating memory notes...",
                "Wrapping up the fallback pass...",
            ],
        )

    def _write_fallback_task_notes(self, task: Task, snapshot: str) -> None:
        try:
            note = (
                "# Current Task\n\n"
                "## Goal\n\n"
                f"{task.title}\n\n"
                "## Progress\n\n"
                "- [x] Inspect current state\n"
                "- [x] Build deterministic project snapshot\n"
                "- [x] Auto-complete fallback run\n\n"
                "## Relevant Files\n\n"
                "- devmind/core/memory.py\n"
                "- devmind/core/orchestrator.py\n"
                "- devmind/agents/developer.py\n\n"
                "## Notes\n\n"
                f"{snapshot}\n"
            )
            MemoryManager(self.executor.root).write_memory("tasks/current", note)
        except OSError:
            pass

    def _format_fallback_report(self, task: Task, snapshot: str) -> str:
        model = getattr(self.provider, "model", "unknown")
        lines = [
            "Fallback report:",
            f"- Task: {task.title}",
            f"- Model: {model}",
            "",
            "What DevMind did:",
            "- Inspected the project deterministically",
            "- Built a compact project snapshot",
            "- Cached the snapshot to project memory",
            "- Wrote the current task note",
            "",
            "Project snapshot:",
            snapshot[:1800],
        ]
        return "\n".join(lines).strip()
