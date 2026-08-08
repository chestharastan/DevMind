"""Manager agent - decides whether the project is complete.

The manager NEVER decides alone: the orchestrator checks task state
itself. The manager only provides a summary/verdict on the current
state for display and memory.
"""

from __future__ import annotations

from typing import List

from devmind.core.task_manager import Task


class Manager:
    """Summarizes project state. Completion is decided by the orchestrator."""

    def summarize(self, tasks: List[Task]) -> str:
        verified = sum(1 for t in tasks if t.verified)
        total = len(tasks)
        blocked = [t for t in tasks if t.status == "blocked"]
        lines = [f"Tasks: {verified}/{total} verified"]
        if blocked:
            lines.append(f"Blocked: {len(blocked)} task(s) require human input")
        return "\n".join(lines)

    def is_complete(self, tasks: List[Task]) -> bool:
        """Orchestrator uses this; never trusts model claims."""
        return all(t.verified for t in tasks)