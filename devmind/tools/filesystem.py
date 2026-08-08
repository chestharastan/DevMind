"""Safe filesystem tools restricted to PROJECT_ROOT."""

from __future__ import annotations

import difflib
from pathlib import Path
from typing import List, Optional

from devmind.tools.path_guard import PathEscapesProject, resolve_inside


DEFAULT_IGNORES = {
    ".git", ".devmind", "__pycache__", ".venv", "venv",
    "node_modules", ".next", "dist", "build",
}


def list_files(
    root: Path, path: str = ".", recursive: bool = True, max_depth: int = 8
) -> dict:
    """List files under ``root``/``path``. Returns a structured result."""
    try:
        target = resolve_inside(root, path)
    except PathEscapesProject as exc:
        return {"ok": False, "error": str(exc)}

    if not target.exists():
        return {"ok": False, "error": f"Path does not exist: {path}"}

    entries = []

    def walk(base: Path, depth: int) -> None:
        if depth > max_depth:
            return
        try:
            items = sorted(base.iterdir(), key=lambda p: (p.is_file(), p.name.lower()))
        except OSError as exc:
            entries.append({"path": _rel(root, base), "kind": "error", "detail": str(exc)})
            return

        for item in items:
            if item.name in DEFAULT_IGNORES:
                continue
            rel = _rel(root, item)
            if item.is_dir():
                entries.append({"path": rel, "kind": "dir"})
                if recursive:
                    walk(item, depth + 1)
            elif item.is_file():
                entries.append({"path": rel, "kind": "file"})

    walk(target, 0)
    tree = _build_tree([e["path"] for e in entries if e["kind"] != "error"])
    return {"ok": True, "root": str(root), "target": path, "entries": entries, "tree": tree}


def read_file(
    root: Path,
    path: str,
    start_line: Optional[int] = None,
    end_line: Optional[int] = None,
    max_chars: int = 60000,
) -> dict:
    """Read a file, optionally a line range. Large files are truncated."""
    try:
        target = resolve_inside(root, path)
    except PathEscapesProject as exc:
        return {"ok": False, "error": str(exc)}

    if not target.is_file():
        return {"ok": False, "error": f"Not a file: {path}"}

    try:
        content = target.read_text(encoding="utf-8", errors="replace")
    except PermissionError:
        return {"ok": False, "error": f"Permission denied: {path}"}
    except OSError as exc:
        return {"ok": False, "error": f"Cannot read file: {exc}"}

    lines = content.splitlines()
    total = len(lines)

    if start_line is not None or end_line is not None:
        s = start_line or 1
        e = end_line or total
        lines = lines[max(0, s - 1):e]
        truncated = False
    elif len(content) > max_chars:
        lines = lines[: max_chars // 40]
        truncated = True
    else:
        truncated = False

    return {
        "ok": True,
        "path": _rel(root, target),
        "total_lines": total,
        "start_line": start_line or 1,
        "truncated": truncated,
        "content": "\n".join(lines),
    }


def write_file(root: Path, path: str, content: str) -> dict:
    """Write a file inside the project root. Creates parent dirs."""
    try:
        target = resolve_inside(root, path)
    except PathEscapesProject as exc:
        return {"ok": False, "error": str(exc)}

    changed = False
    if target.exists():
        try:
            old = target.read_text(encoding="utf-8", errors="replace")
            changed = old != content
        except OSError:
            changed = True
    else:
        changed = True

    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    except PermissionError:
        return {"ok": False, "error": f"Permission denied: {path}"}
    except OSError as exc:
        return {"ok": False, "error": f"Could not write file: {exc}"}

    return {"ok": True, "changed": changed, "path": _rel(root, target)}


def edit_file(
    root: Path, path: str, search: str, replace: str, replace_all: bool = False
) -> dict:
    """Apply an exact SEARCH/REPLACE block. Returns a small diff preview."""
    try:
        target = resolve_inside(root, path)
    except PathEscapesProject as exc:
        return {"ok": False, "error": str(exc)}

    if not target.is_file():
        return {"ok": False, "error": f"Not a file: {path}"}

    try:
        content = target.read_text(encoding="utf-8", errors="replace")
    except (OSError, PermissionError) as exc:
        return {"ok": False, "error": f"Cannot read file: {exc}"}

    if search not in content:
        return {"ok": False, "error": "SEARCH block not found in file (must match exactly)"}

    if replace_all:
        new_content = content.replace(search, replace)
    else:
        new_content = content.replace(search, replace, 1)

    if new_content == content:
        return {"ok": False, "error": "No change produced (SEARCH == REPLACE)"}

    try:
        target.write_text(new_content, encoding="utf-8")
    except (OSError, PermissionError) as exc:
        return {"ok": False, "error": f"Cannot write file: {exc}"}

    old_lines = content.splitlines()
    new_lines = new_content.splitlines()
    diff = list(difflib.unified_diff(old_lines, new_lines, lineterm="", n=1))
    preview = "\n".join(diff[:40])

    return {
        "ok": True,
        "path": _rel(root, target),
        "changed": True,
        "diff_preview": preview,
    }


def _rel(root: Path, p: Path) -> str:
    try:
        return p.relative_to(root.resolve()).as_posix()
    except ValueError:
        return p.as_posix()


def _build_tree(paths: List[str]) -> str:
    """Build a compact ASCII tree for display."""
    if not paths:
        return "(empty)"

    root_nodes: dict = {}
    for p in paths:
        parts = p.split("/")
        node = root_nodes
        for part in parts:
            node = node.setdefault(part, {})

    lines: List[str] = []

    def render(children: dict, prefix: str) -> None:
        names = sorted(children.keys())
        for i, name in enumerate(names):
            last = i == len(names) - 1
            connector = "└── " if last else "├── "
            lines.append(prefix + connector + name)
            render(children[name], prefix + ("    " if last else "│   "))

    render(root_nodes, "")
    return "\n".join(lines)