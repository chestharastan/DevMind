"""Safe command execution using subprocess with shell=False."""

from __future__ import annotations

import shlex
import subprocess
import time
from pathlib import Path
from typing import Dict, List, Optional

from devmind.core.config import Mode


class CommandBlocked(Exception):
    """Raised when the command policy forbids execution."""


class CommandRequiresConfirmation(Exception):
    """Raised when a dangerous command needs human confirmation."""


SAFE_COMMANDS = {
    "git", "pytest", "python", "python3", "npm", "npx", "node", "make",
    "ruff", "black", "flake8", "mypy", "pip", "pip3", "uv", "cargo",
    "go", "rustc", "dotnet", "mvn", "gradle", "yarn", "pnpm", "bun",
    "ruby", "bundle", "rake", "php", "composer", "poetry", "mysql",
    "sqlite3", "psql", "curl", "jq", "grep", "find", "ls", "cat", "head",
    "tail", "wc", "echo", "pwd", "which", "diff", "sed", "awk", "file",
    "du", "df", "rev-parse", "branch", "checkout", "ls-files", "show", "log",
}

DANGEROUS_TOKENS = {
    "rm", "sudo", "chmod", "chown", "dd", "mkfs", "shutdown", "reboot",
    "pv", "kill", "pkill", "docker", "podman", "systemctl", "service",
}

DANGEROUS_GIT_SUBCOMMANDS = {"reset", "clean", "push", "drop", "branch", "rebase"}
DANGEROUS_NPM_SUBCOMMANDS = {"uninstall"}
DANGEROUS_PIP_SUBCOMMANDS = {"uninstall"}


def _first_word(cmd: List[str]) -> str:
    return cmd[0] if cmd else ""


def check_command_policy(cmd: List[str], mode: Mode) -> None:
    """Validate a command list against the safety policy.

    Raises CommandBlocked or CommandRequiresConfirmation.
    """
    if not cmd:
        raise CommandBlocked("Empty command")

    first = _first_word(cmd)
    joined = " ".join(cmd)

    # Reject shell metacharacter injection attempts
    for ch in (";", "|", "&", ">", "<", "$(", "`"):
        if ch in joined and first not in ("git", "npm", "python", "python3"):
            raise CommandBlocked(f"Shell metacharacters not allowed: {ch}")

    # PLAN mode: read-only commands only
    if mode == Mode.PLAN:
        if first == "git":
            allowed_readonly = {
                "status", "diff", "log", "branch", "rev-parse", "remote",
                "ls-files", "show", "stash", "checkout",
            }
            if cmd[1:2] and cmd[1] not in allowed_readonly:
                raise CommandBlocked("PLAN mode only allows read-only git commands")
            return
        if first not in (
            "git", "grep", "find", "ls", "cat", "head", "tail", "wc",
            "echo", "pwd", "which", "diff", "file", "du", "df", "jq",
        ):
            raise CommandBlocked("PLAN mode only allows read-only commands")
        return

    if first in DANGEROUS_TOKENS:
        raise CommandRequiresConfirmation(
            f"Command is dangerous and requires confirmation: {joined}"
        )

    if first == "git" and cmd[1:2] and cmd[1] in DANGEROUS_GIT_SUBCOMMANDS:
        raise CommandRequiresConfirmation(
            f"Git command is dangerous and requires confirmation: {joined}"
        )

    if first == "npm" and cmd[1:2] and cmd[1] in DANGEROUS_NPM_SUBCOMMANDS:
        raise CommandRequiresConfirmation(
            f"npm command is dangerous and requires confirmation: {joined}"
        )

    if first in ("pip", "pip3") and cmd[1:2] and cmd[1] in DANGEROUS_PIP_SUBCOMMANDS:
        raise CommandRequiresConfirmation(
            f"pip command is dangerous and requires confirmation: {joined}"
        )

    if mode == Mode.SAFE and first not in SAFE_COMMANDS:
        raise CommandBlocked(
            f"Command not in SAFE allowlist. Switch to AGENT mode to allow: {joined}"
        )

    if mode == Mode.AGENT and first not in SAFE_COMMANDS:
        raise CommandBlocked(
            f"Command not in allowlist. Add it to SAFE_COMMANDS or ask a human: {joined}"
        )

    # SAFE mode git must stay read-only
    if mode == Mode.SAFE and first == "git" and cmd[1:2]:
        allowed_readonly = {
            "status", "diff", "log", "branch", "rev-parse", "remote",
            "ls-files", "show", "stash", "checkout", "switch", "tag",
            "blame", "grep", "add", "commit", "fetch", "pull", "merge",
        }
        if cmd[1] not in allowed_readonly:
            raise CommandBlocked(f"Git subcommand not allowed in SAFE mode: {cmd[1]}")


def run_command(
    root: Path,
    command: List[str],
    mode: Mode = Mode.SAFE,
    timeout: float = 300.0,
    env: Optional[Dict[str, str]] = None,
) -> dict:
    """Run a command list safely inside ``root``. Returns structured result."""
    if not command:
        return {"ok": False, "error": "Empty command", "exit_code": None}

    try:
        check_command_policy(command, mode)
    except CommandBlocked as exc:
        return {"ok": False, "blocked": True, "requires_confirmation": False, "error": str(exc)}
    except CommandRequiresConfirmation as exc:
        return {"ok": False, "blocked": True, "requires_confirmation": True, "error": str(exc)}

    try:
        start = time.monotonic()
        proc = subprocess.run(
            command,
            cwd=str(root),
            shell=False,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
        )
        elapsed = time.monotonic() - start
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout or ""
        stderr = exc.stderr or ""
        if isinstance(stdout, bytes):
            stdout = stdout.decode("utf-8", "replace")
        if isinstance(stderr, bytes):
            stderr = stderr.decode("utf-8", "replace")
        return {
            "ok": False,
            "error": f"Command timed out after {timeout:.0f}s: {' '.join(command)}",
            "stdout": stdout[-8000:],
            "stderr": stderr[-8000:],
            "exit_code": None,
            "timed_out": True,
        }
    except FileNotFoundError:
        return {
            "ok": False,
            "error": f"Command not found: {command[0]}",
            "stdout": "",
            "stderr": f"{command[0]}: command not found",
            "exit_code": 127,
        }
    except PermissionError:
        return {
            "ok": False,
            "error": f"Permission denied running: {command[0]}",
            "stdout": "",
            "stderr": "",
            "exit_code": 126,
        }

    return {
        "ok": proc.returncode == 0,
        "passed": proc.returncode == 0,
        "exit_code": proc.returncode,
        "stdout": proc.stdout[-8000:],
        "stderr": proc.stderr[-8000:],
        "command": " ".join(command),
        "elapsed": round(elapsed, 2),
    }


def split_command(raw: str) -> List[str]:
    """Parse a command string into argv (no shell)."""
    try:
        return shlex.split(raw)
    except ValueError:
        return raw.split()
