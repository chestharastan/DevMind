"""Git helper tools - status, diff, repo detection."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from devmind.tools.shell import run_command


def is_git_repo(root: Path) -> bool:
    """Return True if ``root`` is inside a git work tree."""
    result = run_command(root, ["git", "rev-parse", "--is-inside-work-tree"])
    return result.get("ok", False)


def get_branch(root: Path) -> str:
    result = run_command(root, ["git", "branch", "--show-current"])
    if result.get("ok") and result.get("stdout"):
        return result["stdout"].strip()
    return ""


def git_status(root: Path) -> str:
    result = run_command(root, ["git", "status", "--short"])
    if not result.get("ok") or not result.get("stdout"):
        return "(clean or not a git repo)"
    return result["stdout"]


def git_diff(root: Path, pathspec: Optional[str] = None) -> str:
    cmd = ["git", "diff"]
    if pathspec:
        cmd.append("--")
        cmd.append(pathspec)
    result = run_command(root, cmd)
    if not result.get("ok"):
        return f"(git diff failed: {result.get('error', '')})"
    return result.get("stdout", "") or "(no diff)"