"""Startup header panel using Rich."""

from __future__ import annotations

from pathlib import Path

from rich import box
from rich.panel import Panel
from rich.text import Text

from devmind.ui.console import console


def show_header(
    project_root: Path,
    model: str,
    mode: str,
    provider: str = "ollama",
    pull_command: str | None = None,
) -> None:
    """Render the DevMind startup panel."""
    body = Text()
    body.append("Model  ", style="bold cyan")
    body.append(f"{model}\n")
    body.append("Project  ", style="bold cyan")
    body.append(f"{project_root}\n")
    body.append("Mode  ", style="bold cyan")
    body.append(f"{mode.upper()}\n")
    body.append("Provider  ", style="bold cyan")
    body.append(f"{provider}")
    if pull_command:
        body.append("\n\n", style="dim")
        body.append("Pull  ", style="bold cyan")
        body.append(f"{pull_command}", style="white")

    panel = Panel(
        body,
        title="[bold magenta]DevMind[/bold magenta]",
        subtitle="[dim]Local AI coding agent[/dim]",
        border_style="magenta",
        padding=(0, 1),
        box=box.ROUNDED,
    )
    console.print(panel)
