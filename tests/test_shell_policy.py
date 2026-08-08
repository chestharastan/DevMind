"""Tests for the shell command safety policy."""

from pathlib import Path

import pytest

from devmind.core.config import Mode
from devmind.tools.shell import (
    CommandBlocked,
    CommandRequiresConfirmation,
    check_command_policy,
    run_command,
)


def test_safe_mode_allows_pytest():
    check_command_policy(["pytest", "tests/"], Mode.SAFE)


def test_safe_mode_allows_git_status():
    check_command_policy(["git", "status"], Mode.SAFE)


def test_safe_mode_blocks_unknown_command():
    with pytest.raises(CommandBlocked):
        check_command_policy(["some_random_tool"], Mode.SAFE)


def test_dangerous_command_requires_confirmation():
    with pytest.raises(CommandRequiresConfirmation):
        check_command_policy(["rm", "-rf", "src"], Mode.SAFE)


def test_git_reset_requires_confirmation():
    with pytest.raises(CommandRequiresConfirmation):
        check_command_policy(["git", "reset", "--hard"], Mode.SAFE)


def test_plan_mode_blocks_write_commands():
    with pytest.raises(CommandBlocked):
        check_command_policy(["git", "add", "."], Mode.PLAN)


def test_plan_mode_allows_read_commands():
    check_command_policy(["git", "diff"], Mode.PLAN)
    check_command_policy(["ls"], Mode.PLAN)


def test_shell_metacharacters_blocked():
    with pytest.raises(CommandBlocked):
        check_command_policy(["echo", "hello; rm -rf /"], Mode.SAFE)


def test_run_command_returns_exit_code(tmp_path: Path):
    result = run_command(tmp_path, ["python", "-c", "print('hi')"], mode=Mode.SAFE)
    assert result["ok"] is True
    assert result["exit_code"] == 0
    assert "hi" in result["stdout"]


def test_run_command_captures_failure(tmp_path: Path):
    result = run_command(tmp_path, ["python", "-c", "import sys; sys.exit(3)"], mode=Mode.SAFE)
    assert result["ok"] is False
    assert result["exit_code"] == 3