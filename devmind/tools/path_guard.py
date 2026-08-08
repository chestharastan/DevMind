"""Safe path validation.

All filesystem tools MUST be restricted to PROJECT_ROOT.
Protects against path traversal and symlink escape where practical.
"""

from __future__ import annotations

from pathlib import Path


class PathEscapesProject(Exception):
    """Raised when a path is outside the allowed project root."""


def resolve_inside(root: Path, path: str | Path) -> Path:
    """Resolve ``path`` against ``root`` and guarantee it stays inside root.

    Prevents:
        ../../something
        /etc/passwd
        ~/.ssh/
        symlink escapes
    """
    root = root.resolve()
    p = Path(path).expanduser()

    if not p.is_absolute():
        p = root / p

    resolved = p.resolve(strict=False)

    if resolved != root and root not in resolved.parents:
        raise PathEscapesProject(f"Path is outside the project root: {path}")
    return resolved


def is_within(root: Path, path: Path) -> bool:
    """Return True if ``path`` resolves inside ``root``."""
    try:
        resolve_inside(root, path)
        return True
    except PathEscapesProject:
        return False


def relative_to_root(root: Path, path: Path) -> str:
    """Return a project-relative, slash-separated string for display."""
    resolved = resolve_inside(root, path)
    try:
        rel = resolved.relative_to(root.resolve())
    except ValueError:
        rel = resolved
    return rel.as_posix()