"""Console UI helpers using Rich."""

from __future__ import annotations

from typing import Optional

from rich.console import Console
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
