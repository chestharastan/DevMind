"""Startup header panel using Rich."""

from __future__ import annotations

from pathlib import Path

from rich.panel import Panel
from rich.table import Table

from devmind.ui.console import console


def show_header(
    project_root: Path,
    model: str,
    mode: str,
    provider: str = "ollama",
    pull_command: str | None = None,
) -> None:
    """Render the DevMind startup panel."""
    table = Table.grid(padding=(0, 1))
    table.add_column(style="bold cyan", justify="right")
    table.add_column(style="white")

    table.add_row("Model", model)
    table.add_row("Project", str(project_root))
    table.add_row("Mode", mode.upper())
    table.add_row("Provider", provider)
    if pull_command:
        table.add_row("Pull", pull_command)

    panel = Panel(
        table,
        title="[bold magenta]DevMind[/bold magenta]",
        subtitle="[dim]Local AI Coding Agent[/dim]",
        border_style="magenta",
        padding=(1, 2),
    )
    console.print(panel)
