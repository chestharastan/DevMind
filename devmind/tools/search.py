"""Safe project search tool - regex across project files."""

from __future__ import annotations

import re
from pathlib import Path
from typing import List, Optional

from devmind.tools.path_guard import resolve_inside
from devmind.tools.filesystem import DEFAULT_IGNORES, _rel


def search_files(root: Path, pattern: str, path: str = ".", file_pattern: Optional[str] = None, max_results: int = 50, context_lines: int = 2) -> dict:
    """Regex search across files under ``root``/``path``.

    Returns context-rich matches. Limits output to stay small.
    """
    try:
        compiled = re.compile(pattern)
    except re.error as exc:
        return {"ok": False, "error": f"Invalid regex: {exc}"}

    try:
        target = resolve_inside(root, path)
    except Exception as exc:
        return {"ok": False, "error": str(exc)}

    if not target.exists():
        return {"ok": False, "error": f"Path does not exist: {path}"}

    file_re = None
    if file_pattern:
        try:
            file_re = re.compile(file_pattern)
        except re.error as exc:
            return {"ok": False, "error": f"Invalid file pattern: {exc}"}

    matches: List[dict] = []
    scanned = 0

    for p in target.rglob("*"):
        if p.name in DEFAULT_IGNORES or any(part in DEFAULT_IGNORES for part in p.parts):
            continue
        if not p.is_file():
            continue
        rel = _rel(root, p)
        if file_re and not file_re.search(rel):
            continue

        scanned += 1
        if len(matches) >= max_results:
            break

        try:
            if p.stat().st_size > 200_000:
                continue
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue

        lines = text.splitlines()
        for i, line in enumerate(lines):
            if compiled.search(line):
                start = max(0, i - context_lines)
                end = min(len(lines), i + context_lines + 1)
                block_lines = lines[start:end]
                if len("\n".join(block_lines)) > 2500:
                    block_lines = [lines[i]]
                matches.append({
                    "file": rel,
                    "line": i + 1,
                    "content": line.strip()[:500],
                    "context": "\n".join(block_lines)[:2500],
                })
                if len(matches) >= max_results:
                    break

    return {
        "ok": True,
        "pattern": pattern,
        "scanned_files": scanned,
        "matches": matches,
        "count": len(matches),
    }