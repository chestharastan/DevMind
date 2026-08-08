"""Structured task models and task persistence.

A task is only ``verified`` after required validation succeeds.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import List, Optional

from pydantic import BaseModel, Field


class TaskStatus:
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    BLOCKED = "blocked"
    DONE = "done"
    FAILED = "failed"


class ReviewResult(BaseModel):
    """Structured reviewer output."""

    approved: bool
    issues: List[str] = Field(default_factory=list)
    summary: str = ""


class TestResult(BaseModel):
    """Result of running a real validation command."""

    passed: bool
    command: str = ""
    stdout: str = ""
    stderr: str = ""
    exit_code: Optional[int] = None
    error: str = ""


class Task(BaseModel):
    id: int
    title: str
    description: str = ""
    status: str = TaskStatus.PENDING
    attempts: int = 0
    reviewer_status: str = "pending"
    test_status: str = "pending"
    verified: bool = False
    review_issues: List[str] = Field(default_factory=list)
    test_results: List[TestResult] = Field(default_factory=list)
    decisions: List[str] = Field(default_factory=list)
    error: str = ""

    def to_display_dict(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "status": self.status,
            "verified": self.verified,
            "reviewer_status": self.reviewer_status,
            "test_status": self.test_status,
            "attempts": self.attempts,
        }


class TaskManager:
    """Loads, saves, and mutates task state."""

    def __init__(self, tasks_file: Path):
        self.tasks_file = tasks_file
        self._lock = threading.RLock()
        self.tasks: List[Task] = []
        self.load()

    def load(self) -> None:
        if self.tasks_file.exists():
            try:
                data = json.loads(self.tasks_file.read_text(encoding="utf-8"))
                self.tasks = [Task(**t) for t in data.get("tasks", [])]
                return
            except (json.JSONDecodeError, OSError, TypeError, ValueError):
                try:
                    backup = self.tasks_file.with_suffix(".json.bak")
                    backup.write_text(self.tasks_file.read_text(encoding="utf-8"))
                except OSError:
                    pass
        self.tasks = []

    def save(self) -> None:
        self.tasks_file.parent.mkdir(parents=True, exist_ok=True)
        payload = {"tasks": [t.model_dump() for t in self.tasks]}
        tmp = self.tasks_file.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        tmp.replace(self.tasks_file)

    def next_unfinished(self) -> Optional[Task]:
        with self._lock:
            for t in self.tasks:
                if not t.verified and t.status != TaskStatus.BLOCKED:
                    return t
        return None

    def get(self, task_id: int) -> Optional[Task]:
        for t in self.tasks:
            if t.id == task_id:
                return t
        return None

    @property
    def unfinished(self) -> List[Task]:
        return [t for t in self.tasks if not t.verified and t.status != TaskStatus.BLOCKED]

    @property
    def verified_count(self) -> int:
        return sum(1 for t in self.tasks if t.verified)

    @property
    def total(self) -> int:
        return len(self.tasks)

    def replace_all(self, tasks: List[Task]) -> None:
        with self._lock:
            self.tasks = tasks
            self.save()

    def mark_in_progress(self, task_id: int) -> Task:
        with self._lock:
            t = self.get(task_id)
            if t is None:
                raise ValueError(f"Unknown task {task_id}")
            t.status = TaskStatus.IN_PROGRESS
            t.attempts += 1
            self.save()
            return t

    def mark_verified(self, task_id: int) -> Task:
        with self._lock:
            t = self.get(task_id)
            if t is None:
                raise ValueError(f"Unknown task {task_id}")
            t.verified = True
            t.status = TaskStatus.DONE
            t.reviewer_status = "approved"
            t.test_status = "passed"
            t.error = ""
            self.save()
            return t

    def mark_blocked(self, task_id: int, reason: str) -> Task:
        with self._lock:
            t = self.get(task_id)
            if t is None:
                raise ValueError(f"Unknown task {task_id}")
            t.status = TaskStatus.BLOCKED
            t.error = reason
            self.save()
            return t

    def mark_failed(self, task_id: int, reason: str) -> Task:
        with self._lock:
            t = self.get(task_id)
            if t is None:
                raise ValueError(f"Unknown task {task_id}")
            t.status = TaskStatus.FAILED
            t.error = reason
            self.save()
            return t

    def set_review(self, task_id: int, result: ReviewResult) -> Task:
        with self._lock:
            t = self.get(task_id)
            if t is None:
                raise ValueError(f"Unknown task {task_id}")
            t.reviewer_status = "approved" if result.approved else "rejected"
            t.review_issues = result.issues
            self.save()
            return t

    def add_test_result(self, task_id: int, result: TestResult) -> Task:
        with self._lock:
            t = self.get(task_id)
            if t is None:
                raise ValueError(f"Unknown task {task_id}")
            t.test_results.append(result)
            t.test_status = "passed" if result.passed else "failed"
            self.save()
            return t

    def add_decision(self, task_id: int, decision: str) -> Task:
        with self._lock:
            t = self.get(task_id)
            if t is None:
                raise ValueError(f"Unknown task {task_id}")
            t.decisions.append(decision)
            self.save()
            return t

    def can_retry(self, task: Task, max_retries: int) -> bool:
        return task.attempts < max_retries


__all__ = ["Task", "TaskStatus", "ReviewResult", "TestResult", "TaskManager"]