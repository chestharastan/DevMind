"""Tests for project memory storage and retrieval."""

from pathlib import Path

from devmind.core.memory import MemoryManager
from devmind.core.orchestrator import ContextBuilder


def test_memory_init_creates_templates(tmp_path: Path):
    mm = MemoryManager(tmp_path)

    created = mm.init()

    assert (tmp_path / ".devmind" / "memory" / "PROJECT.md").exists()
    assert (tmp_path / ".devmind" / "tasks" / "current.md").exists()
    assert any(path.name == "PROJECT.md" for path in created)


def test_memory_search_ranks_relevant_notes(tmp_path: Path):
    mm = MemoryManager(tmp_path)
    mm.init()
    mm.write_memory(
        "DATABASE",
        "# Database\n\n## Worker Assignment\n\nWorker assignment rules live here.\n",
    )
    mm.write_memory(
        "knowledge/features/worker-assignment",
        "# Worker Assignment\n\nThis note explains worker assignment.\n",
    )

    results = mm.search_memory("worker assignment")

    assert results
    assert results[0].path.endswith("worker-assignment.md")
    assert "worker assignment" in results[0].preview.lower()


def test_build_memory_context_uses_relevant_notes(tmp_path: Path):
    mm = MemoryManager(tmp_path)
    mm.init()
    mm.write_memory(
        "API",
        "# API\n\n## Worker Assignment\n\nPOST /assign assigns workers.\n",
    )
    mm.write_memory(
        "PROJECT",
        "# Project\n\n## Overview\n\nGeneral project note.\n",
    )
    ctx = mm.build_memory_context("worker assignment api")

    assert "API.md" in ctx
    assert "POST /assign" in ctx


def test_context_builder_includes_memory_for_request(tmp_path: Path):
    mm = MemoryManager(tmp_path)
    mm.init()
    mm.write_memory(
        "API",
        "# API\n\n## Worker Assignment\n\nPOST /assign assigns workers.\n",
    )
    builder = ContextBuilder(tmp_path)
    ctx = builder.build("fix worker assignment api")

    assert "Project memory:" in ctx
    assert "API.md" in ctx


def test_cache_project_snapshot_updates_project_note(tmp_path: Path):
    mm = MemoryManager(tmp_path)
    mm.init()
    path = mm.cache_project_snapshot("snapshot text")

    assert path.name == "PROJECT.md"
    assert "snapshot text" in path.read_text(encoding="utf-8")
