# DevMind

Local AI coding agent CLI — similar in experience to Claude Code or Codex CLI.

## Requirements

- Python 3.11+
- [Ollama](https://ollama.com) running locally

## Installation

```bash
git clone <repo> && cd devmind
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

## Quick Start

1. Start Ollama and pull the model:

```bash
ollama serve
ollama pull qwen3-coder:latest
```

2. Run DevMind in any project directory:

```bash
cd ~/Projects/my-project
devmind
```

You'll see a Rich terminal UI with project info and a prompt:

```
> inspect this project and tell me its architecture
```

Or use a one-shot request:

```bash
devmind "fix the failing tests"
```

## Commands

| Command | Description                     |
| ------- | ------------------------------- |
| `/help` | Show help                       |
| `/status` | Show project/model/mode/tasks |
| `/tasks` | Show task list                 |
| `/model` | Show or change the model       |
| `/mode`  | Toggle PLAN / SAFE / AGENT     |
| `/config` | Show configuration            |
| `/clear` | Clear session context          |
| `/exit` | Exit DevMind                    |

## Permissions

Three modes control what the agent may do:

- **PLAN** — read files, search, git status/diff only. No writes.
- **SAFE** (default) — read/write project files, run tests/builds. Dangerous commands blocked.
- **AGENT** — more commands allowed. Destructive operations still require confirmation.

## Project Rules

Place a `DEVMIND.md` file in the project root. Its contents are included in agent context so the model respects your architecture and conventions.

## How It Works

```
User request → Planner → Task Manager → Developer → Reviewer → Tester → verified
```

The **orchestrator** controls the loop in Python. The model never decides when the project is complete. Tasks are structured Pydantic models, not free-form markdown.

## Project Structure

```
devmind/
├── pyproject.toml
├── README.md
├── .gitignore
└── devmind/
    ├── cli.py              # Typer CLI entry point
    ├── app.py              # Interactive REPL
    ├── core/
    │   ├── config.py       # Configuration (.devmind/config.json)
    │   ├── session.py      # Session state
    │   ├── orchestrator.py # Agent loop (Python-owned)
    │   └── task_manager.py # Task models & persistence
    ├── agents/
    │   ├── planner.py      # Breaks requests into tasks
    │   ├── developer.py    # Tool-calling implementer
    │   ├── reviewer.py     # Code reviewer
    │   └── manager.py      # State summarizer
    ├── providers/
    │   ├── base.py         # Abstract provider interface
    │   └── ollama.py       # Ollama HTTP client
    ├── tools/
    │   ├── __init__.py     # Tool registry & validation
    │   ├── filesystem.py   # Safe read/write/edit/list
    │   ├── search.py       # Project regex search
    │   ├── shell.py        # Safe subprocess runner
    │   ├── git.py          # Git status/diff helpers
    │   ├── path_guard.py   # Path traversal prevention
    │   └── tester.py       # Deterministic test runner
    └── ui/
        ├── console.py      # Rich console helpers
        ├── header.py       # Startup panel
        └── tasks.py        # Task table rendering
```

## Tests

```bash
pip install pytest
pytest -v
```

All tests use fakes/mocks — no Ollama required.