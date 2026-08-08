"""Task rendering helpers."""

from __future__ import annotations

from typing import List

from rich.table import Table

from devmind.core.task_manager import Task
from devmind.ui.console import console

STATUS_ICONS = {
    "pending": "○",
    "in_progress": "●",
    "blocked": "⛔",
    "done": "✓",
    "failed": "✗",
}


def status_icon(task: Task) -> str:
    if task.verified:
        return "✓"
    return STATUS_ICONS.get(task.status, "○")


def show_tasks(tasks: List[Task]) -> None:
    """Render the task list."""
    if not tasks:
        console.print("[dim]No tasks yet.[/dim]")
        return

    table = Table(box=None, show_header=False, padding=(0, 1))
    table.add_column(style="bold")
    table.add_column()

    for task in tasks:
        icon = status_icon(task)
        label = task.title
        if task.status == "blocked":
            label = f"[red]{label} (blocked)[/red]"
        elif task.verified:
            label = f"[green]{label}[/green]"
        table.add_row(f"{icon} {task.id}.", label)

    console.print(table)


def show_status_line(tasks: List[Task]) -> str:
    verified = sum(1 for t in tasks if t.verified)
    total = len(tasks)
    return f"Tasks: {verified}/{total} verified"