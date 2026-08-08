"""Tool registry - validates structured tool calls and dispatches to implementations."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from devmind.core.config import Mode


class ToolError(Exception):
    """Raised for invalid or unknown tool calls."""


TOOL_SCHEMAS = {
    "list_files": {
        "description": "List files in the project (recursive by default).",
        "arguments": {
            "path": {"type": "string", "default": "."},
        },
    },
    "read_file": {
        "description": "Read a file, optionally a line range.",
        "arguments": {
            "path": {"type": "string", "required": True},
            "start_line": {"type": "integer", "optional": True},
            "end_line": {"type": "integer", "optional": True},
        },
    },
    "write_file": {
        "description": "Create or overwrite a file inside the project.",
        "arguments": {
            "path": {"type": "string", "required": True},
            "content": {"type": "string", "required": True},
        },
    },
    "edit_file": {
        "description": "Apply an exact SEARCH/REPLACE block to a file.",
        "arguments": {
            "path": {"type": "string", "required": True},
            "search": {"type": "string", "required": True},
            "replace": {"type": "string", "required": True},
            "replace_all": {"type": "boolean", "default": False},
        },
    },
    "search_files": {
        "description": "Regex search across project files with context.",
        "arguments": {
            "pattern": {"type": "string", "required": True},
            "path": {"type": "string", "default": "."},
            "file_pattern": {"type": "string", "optional": True},
        },
    },
    "run_command": {
        "description": "Run a project command (tests, builds, git).",
        "arguments": {
            "command": {"type": "list[string]", "required": True},
            "timeout": {"type": "number", "default": 300},
        },
    },
    "git_status": {
        "description": "Show current git status.",
        "arguments": {},
    },
    "git_diff": {
        "description": "Show the current git diff.",
        "arguments": {"pathspec": {"type": "string", "optional": True}},
    },
}

TOOL_NAMES = set(TOOL_SCHEMAS.keys())


def validate_tool_call(call: Dict[str, Any]) -> None:
    """Validate a structured tool call dict."""
    if not isinstance(call, dict):
        raise ToolError("Tool call must be a JSON object with 'tool' and 'arguments'")
    tool = call.get("tool")
    if tool not in TOOL_NAMES:
        raise ToolError(
            f"Unknown tool: {tool!r}. Available tools: {', '.join(sorted(TOOL_NAMES))}"
        )
    args = call.get("arguments", {})
    if not isinstance(args, dict):
        raise ToolError("Tool 'arguments' must be a JSON object")

    schema = TOOL_SCHEMAS[tool]
    for name, spec in schema["arguments"].items():
        if spec.get("required") and name not in args:
            raise ToolError(f"Tool {tool} missing required argument: {name}")
    for name in args:
        if name not in schema["arguments"]:
            raise ToolError(
                f"Tool {tool} got unknown argument: {name}; allowed: {', '.join(schema['arguments'])}"
            )


class ToolExecutor:
    """Executes validated tool calls against the project root."""

    def __init__(self, root: Path, mode: Mode = Mode.SAFE):
        self.root = root.resolve()
        self.mode = mode

    def execute(self, call: Dict[str, Any]) -> Dict[str, Any]:
        """Validate and run a tool call; returns a structured result dict."""
        validate_tool_call(call)
        tool = call["tool"]
        args = call.get("arguments", {})

        try:
            return self._dispatch(tool, args)
        except ToolError as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:  # noqa: BLE001 - tools must never crash the loop
            return {"ok": False, "error": f"Tool {tool} failed: {exc}"}

    def _dispatch(self, tool: str, args: Dict[str, Any]) -> Dict[str, Any]:
        from devmind.tools import filesystem, git, search, shell
        from devmind.tools.shell import split_command

        if tool == "list_files":
            return filesystem.list_files(self.root, path=args.get("path", "."))
        if tool == "read_file":
            return filesystem.read_file(
                self.root,
                path=args["path"],
                start_line=args.get("start_line"),
                end_line=args.get("end_line"),
            )
        if tool == "write_file":
            if self.mode == Mode.PLAN:
                return {"ok": False, "blocked": True, "error": "PLAN mode does not allow writing files"}
            return filesystem.write_file(self.root, path=args["path"], content=args["content"])
        if tool == "edit_file":
            if self.mode == Mode.PLAN:
                return {"ok": False, "blocked": True, "error": "PLAN mode does not allow editing files"}
            return filesystem.edit_file(
                self.root,
                path=args["path"],
                search=args["search"],
                replace=args["replace"],
                replace_all=args.get("replace_all", False),
            )
        if tool == "search_files":
            return search.search_files(
                self.root,
                pattern=args["pattern"],
                path=args.get("path", "."),
                file_pattern=args.get("file_pattern"),
            )
        if tool == "run_command":
            cmd = args.get("command", [])
            if isinstance(cmd, str):
                cmd = split_command(cmd)
            if not isinstance(cmd, list) or not cmd:
                return {"ok": False, "error": "run_command requires a non-empty 'command' list"}
            return shell.run_command(
                self.root,
                command=cmd,
                mode=self.mode,
                timeout=float(args.get("timeout", 300)),
            )
        if tool == "git_status":
            return {"ok": True, "status": git.git_status(self.root)}
        if tool == "git_diff":
            return {"ok": True, "diff": git.git_diff(self.root, pathspec=args.get("pathspec"))}
        return {"ok": False, "error": f"Unhandled tool: {tool}"}
