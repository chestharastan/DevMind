"""Project memory storage and retrieval for DevMind."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Optional

from devmind.tools.filesystem import DEFAULT_IGNORES


MEMORY_FILES = [
    "PROJECT.md",
    "ARCHITECTURE.md",
    "DATABASE.md",
    "API.md",
    "CONVENTIONS.md",
    "DECISIONS.md",
]


@dataclass
class MemorySearchResult:
    path: str
    score: int
    preview: str


class MemoryManager:
    """Reads, writes, searches, and initializes project memory."""

    def __init__(self, root: Path):
        self.root = root.resolve()
        self.devmind_dir = self.root / ".devmind"
        self.memory_dir = self.devmind_dir / "memory"
        self.tasks_dir = self.devmind_dir / "tasks"
        self.knowledge_dir = self.devmind_dir / "knowledge"
        self.index_dir = self.devmind_dir / "index"

    # -- paths ---------------------------------------------------------

    def _memory_path(self, name: str) -> Path:
        name = name.strip().replace("\\", "/")
        if not name.lower().endswith(".md"):
            name = f"{name}.md"
        if "/" in name:
            return self.devmind_dir / name
        return self.memory_dir / name

    def _knowledge_path(self, slug: str) -> Path:
        slug = self._slugify(slug)
        return self.knowledge_dir / f"{slug}.md"

    # -- basic io ------------------------------------------------------

    def read_memory(self, name: str) -> str:
        path = self._memory_path(name)
        return path.read_text(encoding="utf-8")

    def write_memory(self, name: str, content: str) -> Path:
        path = self._memory_path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def append_memory(self, name: str, content: str) -> Path:
        path = self._memory_path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        existing = path.read_text(encoding="utf-8") if path.exists() else ""
        if existing and not existing.endswith("\n"):
            existing += "\n"
        path.write_text(existing + content, encoding="utf-8")
        return path

    def list_memory(self) -> List[str]:
        notes: List[str] = []
        for path in self._iter_memory_files():
            try:
                notes.append(path.relative_to(self.devmind_dir).as_posix())
            except ValueError:
                notes.append(path.as_posix())
        return sorted(dict.fromkeys(notes))

    # -- search --------------------------------------------------------

    def search_memory(self, query: str, max_results: int = 5) -> List[MemorySearchResult]:
        query_terms = self._terms(query)
        candidates = list(self._iter_memory_files())
        scored: List[MemorySearchResult] = []

        for path in candidates:
            try:
                content = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            score = self._score(path, content, query_terms)
            if score <= 0:
                continue
            scored.append(
                MemorySearchResult(
                    path=path.relative_to(self.root).as_posix(),
                    score=score,
                    preview=self._preview(content, query_terms),
                )
            )

        scored.sort(key=lambda r: (-r.score, r.path))
        return scored[:max_results]

    def build_memory_context(self, user_request: str, max_chars: int = 8000) -> str:
        results = self.search_memory(user_request, max_results=5)
        if not results:
            return ""

        parts: List[str] = []
        used = 0
        for result in results:
            path = self.root / result.path
            try:
                content = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            chunk = f"## {result.path}\n\n{content.strip()}\n"
            if used + len(chunk) > max_chars:
                remaining = max_chars - used
                if remaining <= 0:
                    break
                chunk = chunk[:remaining]
            parts.append(chunk)
            used += len(chunk)
        return "\n".join(parts).strip()

    def build_project_snapshot(self, max_chars: int = 4000) -> str:
        """Build a deterministic, lightweight snapshot of the project."""
        from devmind.tools.filesystem import list_files, read_file

        parts: List[str] = []
        tree = list_files(self.root, ".", recursive=True, max_depth=3)
        if tree.get("ok") and tree.get("tree"):
            parts.append(f"Project tree:\n{tree['tree'][:1200]}")

        interesting = [
            "README.md",
            "pyproject.toml",
            "DEVMIND.md",
            ".devmind/memory/PROJECT.md",
            ".devmind/memory/ARCHITECTURE.md",
            "devmind/cli.py",
            "devmind/app.py",
            "devmind/core/orchestrator.py",
            "devmind/core/memory.py",
        ]
        for rel in interesting:
            path = self.root / rel
            if not path.exists():
                continue
            result = read_file(self.root, rel, start_line=1, end_line=80, max_chars=8000)
            if result.get("ok"):
                parts.append(f"## {rel}\n{result['content'][:800]}")
            if sum(len(part) for part in parts) >= max_chars:
                break

        return "\n\n".join(parts)[:max_chars]

    def cache_project_snapshot(self, snapshot: str) -> Path:
        """Persist a compact snapshot into project memory for reuse."""
        summary = (
            "# Project\n\n"
            "## Overview\n\n"
            "Auto-generated project snapshot for fallback runs.\n\n"
            "## Technology Stack\n\n"
            "## Important Directories\n\n"
            "- devmind/\n"
            "- tests/\n"
            "- .devmind/\n\n"
            "## Main Features\n\n"
            "- CLI agent workflow\n"
            "- Memory-backed context retrieval\n"
            "- Task planning and execution\n\n"
            "## Related Notes\n\n"
            "- [[ARCHITECTURE]]\n"
            "- [[CONVENTIONS]]\n\n"
            "## Snapshot\n\n"
            f"{snapshot}\n"
        )
        return self.write_memory("PROJECT", summary)

    # -- init ----------------------------------------------------------

    def init(self) -> List[Path]:
        created: List[Path] = []
        for path in [
            self.memory_dir,
            self.tasks_dir,
            self.tasks_dir / "completed",
            self.knowledge_dir,
            self.knowledge_dir / "components",
            self.knowledge_dir / "features",
            self.knowledge_dir / "decisions",
            self.index_dir,
        ]:
            path.mkdir(parents=True, exist_ok=True)

        templates = {
            self.memory_dir / "PROJECT.md": """# Project

## Overview

## Technology Stack

## Important Directories

## Main Features

## Related Notes
""",
            self.memory_dir / "ARCHITECTURE.md": """# Architecture

## System Overview

## Core Modules

## Data Flow

## Important Decisions

## Related Notes
""",
            self.memory_dir / "DATABASE.md": """# Database

## Overview

## Schema

## Queries

## Migrations

## Related Notes
""",
            self.memory_dir / "API.md": """# API

## Overview

## Endpoints

## Inputs and Outputs

## Error Handling

## Related Notes
""",
            self.memory_dir / "CONVENTIONS.md": """# Conventions

## Code Style

## Naming

## Project Rules

## Testing Conventions

## Related Notes
""",
            self.memory_dir / "DECISIONS.md": """# Decisions

## Recent Decisions

## Pending Questions

## Related Notes
""",
            self.tasks_dir / "current.md": """# Current Task

## Goal

## Progress

- [ ] Inspect current state
- [ ] Update implementation
- [ ] Review and test

## Relevant Files

## Notes
""",
        }

        for path, content in templates.items():
            if not path.exists():
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
                created.append(path)

        return created

    def remember(self, fact: str) -> Path:
        slug = self._slugify(fact)
        path = self._knowledge_path(slug)
        if not path.exists():
            content = (
                f"# {self._title_from_slug(slug)}\n\n"
                f"- Fact: {fact}\n"
            )
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        else:
            self.append_memory(path.relative_to(self.devmind_dir).as_posix(), f"\n- Fact: {fact}\n")
        return path

    # -- helpers -------------------------------------------------------

    def _iter_memory_files(self) -> Iterable[Path]:
        if self.memory_dir.exists():
            yield from self.memory_dir.rglob("*.md")
        if self.tasks_dir.exists():
            yield from self.tasks_dir.rglob("*.md")
        if self.knowledge_dir.exists():
            yield from self.knowledge_dir.rglob("*.md")
        if self.index_dir.exists():
            yield from self.index_dir.rglob("*.md")

    def _score(self, path: Path, content: str, terms: List[str]) -> int:
        text = content.lower()
        name = path.name.lower()
        headings = " ".join(re.findall(r"^#+\s+(.+)$", content, re.MULTILINE)).lower()
        score = 0
        for term in terms:
            if term in name:
                score += 8
            if term in headings:
                score += 6
            score += text.count(term) * 2
        return score

    def _preview(self, content: str, terms: List[str]) -> str:
        lines = content.splitlines()
        for line in lines:
            low = line.lower()
            if any(term in low for term in terms):
                return line.strip()[:200]
        return " ".join(lines[:2]).strip()[:200]

    @staticmethod
    def _terms(query: str) -> List[str]:
        return [t for t in re.findall(r"[a-z0-9]+", query.lower()) if t]

    @staticmethod
    def _slugify(text: str) -> str:
        slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
        return slug or "note"

    @staticmethod
    def _title_from_slug(slug: str) -> str:
        return " ".join(part.capitalize() for part in slug.split("-") if part)
