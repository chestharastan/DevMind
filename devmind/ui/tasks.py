"""Task rendering helpers."""

from __future__ import annotations

from typing import List

from rich import box
from rich.columns import Columns
from rich.panel import Panel
from rich.text import Text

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

    compact = len(tasks) > 5
    panels = []

    for task in tasks:
        icon = status_icon(task)
        title = Text()
        title.append(f"{icon} {task.id}. ", style="bold")
        title.append(task.title)
        if task.status == "blocked":
            title.append(" (blocked)", style="red")
        elif task.verified:
            title.stylize("green")

        details = Text()
        details.append(f"status: {task.status}\n", style="dim")
        details.append(f"attempts: {task.attempts}", style="dim")
        if task.error:
            details.append(f"\n{task.error}", style="red")

        border = "green" if task.verified else "cyan"
        if task.status == "in_progress":
            border = "bright_cyan"
        elif task.status == "blocked":
            border = "red"

        panel = Panel(
            details,
            title=title,
            border_style=border,
            box=box.ROUNDED,
            padding=(0, 1),
        )
        if task.status == "in_progress":
            panel.subtitle = "[bold cyan]working[/bold cyan]"
        panels.append(panel)

    if compact:
        console.print(Columns(panels, equal=True, expand=True))
    else:
        for panel in panels:
            console.print(panel)


def show_status_line(tasks: List[Task]) -> str:
    verified = sum(1 for t in tasks if t.verified)
    total = len(tasks)
    active = next((t for t in tasks if t.status == "in_progress"), None)
    if active:
        return f"Tasks: {verified}/{total} verified - working on {active.id}"
    return f"Tasks: {verified}/{total} verified"
