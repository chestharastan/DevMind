"""Console UI helpers using Rich."""

from __future__ import annotations

import threading
import time
from collections import deque
from contextlib import contextmanager
from typing import Optional

from rich.console import Console
from rich.live import Live
from rich.panel import Panel
from rich.text import Text
from rich.tree import Tree

console = Console()


def say(text: str, style: Optional[str] = None) -> None:
    """Print one line of agent output."""
    console.print(text, style=style)


def info(text: str) -> None:
    console.print(text, style="cyan")


def success(text: str) -> None:
    console.print(text, style="bold green")


def warning(text: str) -> None:
    console.print(text, style="bold yellow")


def error(text: str) -> None:
    console.print(text, style="bold red")


def thinking_lines() -> list[str]:
    """Short animated phrases for long-running work."""
    return [
        "Thinking about the request...",
        "Inspecting project files...",
        "Building a compact snapshot...",
        "Updating memory notes...",
        "Wrapping up the fallback pass...",
    ]


def play_thinking_trace(lines: list[str], delay: float = 0.5) -> None:
    """Show a rolling 5-line thinking panel while work is in progress."""
    frames = ["◜", "◠", "◝", "◞", "◡", "◟"]
    buffer: deque[str] = deque(maxlen=5)

    def _render(frame_idx: int):
        lines_text = "\n".join(f"  • {line}" for line in buffer) or "  • Working..."
        body = f"[bold cyan]{frames[frame_idx % len(frames)]} Thinking[/bold cyan]\n\n{lines_text}"
        return Panel(body, border_style="cyan", title="Working", subtitle="live")

    with Live(_render(0), console=console, refresh_per_second=12, transient=True) as live:
        for idx, line in enumerate(lines):
            buffer.append(line)
            live.update(_render(idx))
            time.sleep(delay)


@contextmanager
def timed_status(
    message: str,
    spinner: str = "dots",
    details: Optional[list[str]] = None,
):
    """Show a transient boxed status panel with elapsed time while work is running."""
    start = time.monotonic()
    stop_event = threading.Event()
    frames = ["◜", "◠", "◝", "◞", "◡", "◟"]
    details = details or []

    def _render(elapsed: float, frame_idx: int) -> Panel:
        status = f"[bold cyan]{frames[frame_idx % len(frames)]} {message}[/bold cyan]"
        body_lines = [status]
        if details:
            body_lines.append("")
            body_lines.append(f"[white]{details[frame_idx % len(details)]}[/white]")
        body_lines.append("")
        body_lines.append(f"[dim]{elapsed:0.1f}s elapsed[/dim]")
        body = "\n".join(body_lines)
        return Panel(body, border_style="cyan", title="Working", subtitle=spinner)

    with Live(_render(0.0, 0), console=console, refresh_per_second=10, transient=True) as live:
        def _tick() -> None:
            frame_idx = 0
            while not stop_event.wait(1.0):
                elapsed = time.monotonic() - start
                frame_idx += 1
                live.update(_render(elapsed, frame_idx))

        thread = threading.Thread(target=_tick, daemon=True)
        thread.start()
        try:
            yield
        finally:
            stop_event.set()
            thread.join(timeout=1.0)


def show_tree_answer(answer: str, title: str = "Direct Answer") -> None:
    """Render a direct answer as a small tree-like graph."""
    tree = Tree(f"[bold cyan]{title}[/bold cyan]")
    lines = [line.rstrip() for line in answer.splitlines() if line.strip()]
    if not lines:
        tree.add("[dim]No answer returned.[/dim]")
        console.print(tree)
        return

    heading_stack: list[tuple[int, Tree]] = []
    for raw_line in lines:
        indent = len(raw_line) - len(raw_line.lstrip(" "))
        line = raw_line.strip()
        is_bullet = line[:2] in {"- ", "* "}
        if line[:2] in {"- ", "* "}:
            line = line[2:].strip()

        if line.endswith(":") and not is_bullet and len(line) < 80:
            while heading_stack and indent <= heading_stack[-1][0]:
                heading_stack.pop()
            parent = heading_stack[-1][1] if heading_stack else tree
            node = parent.add(Text(line[:-1], style="bold"))
            heading_stack.append((indent, node))
            continue

        parent = heading_stack[-1][1] if heading_stack else tree
        parent.add(line)

    console.print(tree)
