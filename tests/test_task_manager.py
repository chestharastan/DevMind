"""Tests for the task manager: serialization, transitions, retries."""

from pathlib import Path

import pytest

from devmind.core.task_manager import ReviewResult, Task, TaskManager, TaskStatus


@pytest.fixture
def manager(tmp_path: Path) -> TaskManager:
    return TaskManager(tmp_path / ".devmind" / "tasks.json")


def test_task_serialization_roundtrip(tmp_path: Path):
    """Tasks persist to JSON and reload with the same state."""
    tasks_file = tmp_path / ".devmind" / "tasks.json"
    tm = TaskManager(tasks_file)
    task = Task(id=1, title="Fix auth", description="Add token refresh")
    tm.replace_all([task])

    tm2 = TaskManager(tasks_file)
    assert len(tm2.tasks) == 1
    assert tm2.tasks[0].title == "Fix auth"
    assert tm2.tasks[0].status == TaskStatus.PENDING


def test_task_state_transitions(manager: TaskManager):
    task = Task(id=1, title="Write tests")
    manager.replace_all([task])

    t = manager.mark_in_progress(1)
    assert t.status == TaskStatus.IN_PROGRESS
    assert t.attempts == 1

    t = manager.mark_verified(1)
    assert t.verified is True
    assert t.status == TaskStatus.DONE


def test_next_unfinished_skips_blocked(manager: TaskManager):
    manager.replace_all([
        Task(id=1, title="A", status=TaskStatus.BLOCKED),
        Task(id=2, title="B"),
        Task(id=3, title="C", verified=True),
    ])
    nxt = manager.next_unfinished()
    assert nxt is not None
    assert nxt.id == 2


def test_retry_limit_blocks_task(manager: TaskManager):
    """Tasks beyond max retries become blocked."""
    task = Task(id=1, title="Tricky")
    manager.replace_all([task])

    # Simulate max retries exhausted
    for _ in range(5):
        manager.mark_in_progress(1)
    t = manager.mark_blocked(1, "Exceeded max retries")
    assert t.status == TaskStatus.BLOCKED

    assert manager.next_unfinished() is None


def test_review_result_applied(manager: TaskManager):
    task = Task(id=1, title="X")
    manager.replace_all([task])

    manager.set_review(1, ReviewResult(approved=False, issues=["Missing validation"]))
    assert manager.get(1).reviewer_status == "rejected"
    assert manager.get(1).review_issues == ["Missing validation"]


def test_corrupt_tasks_file_recovers(tmp_path: Path):
    tasks_file = tmp_path / ".devmind" / "tasks.json"
    tasks_file.parent.mkdir(parents=True)
    tasks_file.write_text("{not valid json")
    tm = TaskManager(tasks_file)
    assert tm.tasks == []