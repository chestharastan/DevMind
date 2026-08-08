"""Tester - runs real validation commands and reports actual exit codes.

The model is NEVER allowed to claim tests passed. DevMind determines
success using the actual process exit code (0 = passed).
"""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from devmind.core.config import Mode
from devmind.core.task_manager import TestResult
from devmind.tools.shell import run_command


class Tester:
    """Detects project type and runs appropriate validation commands."""

    def __init__(self, root: Path, mode: Mode = Mode.SAFE):
        self.root = root.resolve()
        self.mode = mode

    def validate(self, task_hint: str = "") -> List[TestResult]:
        """Run suitable validation commands for the project.

        Returns a list of TestResult, one per command run.
        """
        cmds = self._detect_commands()
        if not cmds:
            # Fall back to pytest if a tests directory exists
            if (self.root / "tests").exists() or (self.root / "test").exists():
                cmds = [["python", "-m", "pytest"]]
            else:
                return []

        results: List[TestResult] = []
        for cmd in cmds:
            res = run_command(self.root, cmd, mode=self.mode, timeout=600)
            results.append(
                TestResult(
                    passed=res.get("passed", False),
                    command=" ".join(cmd),
                    stdout=res.get("stdout", ""),
                    stderr=res.get("stderr", ""),
                    exit_code=res.get("exit_code"),
                )
            )
        return results

    def _detect_commands(self) -> List[List[str]]:
        """Detect common project types and return validation commands."""
        cmds: List[List[str]] = []

        has_pyproject = (self.root / "pyproject.toml").exists()
        has_setup = (self.root / "setup.py").exists() or (self.root / "setup.cfg").exists() or (self.root / "requirements.txt").exists()
        has_tests = (self.root / "tests").exists() or (self.root / "test").exists()
        has_package_json = (self.root / "package.json").exists()

        if (has_pyproject or has_setup or has_tests) and not has_package_json:
            pytest_config = False
            if has_pyproject:
                content = (self.root / "pyproject.toml").read_text(encoding="utf-8", errors="replace")
                pytest_config = "pytest" in content
            if has_tests or pytest_config:
                cmds.append(["python", "-m", "pytest", "-x", "-q"])

        if has_package_json:
            try:
                import json as _json
                pkg = _json.loads((self.root / "package.json").read_text(encoding="utf-8"))
                scripts = pkg.get("scripts", {})
                if "test" in scripts:
                    cmds.append(["npm", "test", "--", "--runInBand"])
                if "build" in scripts:
                    cmds.append(["npm", "run", "build"])
                if "lint" in scripts:
                    cmds.append(["npm", "run", "lint"])
            except Exception:
                pass

        return cmds