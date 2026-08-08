"""Tests for safe path validation."""

from pathlib import Path

import pytest

from devmind.tools.path_guard import PathEscapesProject, resolve_inside


@pytest.fixture
def project(tmp_path: Path) -> Path:
    return tmp_path / "project"


def test_resolve_inside_allows_normal_path(project: Path):
    project.mkdir()
    (project / "app").mkdir()
    result = resolve_inside(project, "app/main.py")
    assert result == (project / "app" / "main.py").resolve()


def test_path_traversal_rejected(project: Path):
    project.mkdir()
    with pytest.raises(PathEscapesProject):
        resolve_inside(project, "../../../etc/passwd")


def test_absolute_path_outside_rejected(project: Path):
    project.mkdir()
    with pytest.raises(PathEscapesProject):
        resolve_inside(project, "/etc/passwd")


def test_home_escape_rejected(project: Path):
    project.mkdir()
    with pytest.raises(PathEscapesProject):
        resolve_inside(project, "~/.ssh/id_rsa")


def test_same_dir_root_allowed(project: Path):
    project.mkdir()
    result = resolve_inside(project, ".")
    assert result == project.resolve()