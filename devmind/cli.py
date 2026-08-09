"""CLI entry point for DevMind."""

from __future__ import annotations

import sys
from pathlib import Path

import typer

from devmind.core.config import Config
from devmind.core.memory import MemoryManager
from devmind.providers import create_provider
from devmind.providers.base import ProviderError
from devmind.ui import console

app = typer.Typer(
    name="devmind",
    help="DevMind - Local AI coding agent CLI.",
    add_completion=False,
)
memory_app = typer.Typer(help="Project memory commands.")
app.add_typer(memory_app, name="memory")


def _load_config(debug: bool = False) -> Config:
    cfg = Config.load()
    if debug:
        cfg.debug = True
        cfg.save()
    return cfg


def _create_provider_from_config(cfg: Config):
    return create_provider(cfg.provider, model=cfg.model)


def _memory_manager() -> MemoryManager:
    return MemoryManager(Path.cwd().resolve())


@app.callback(invoke_without_command=True)
def main(
    ctx: typer.Context,
    request: str = typer.Argument(
        None,
        help="Optional one-shot request. Without it, starts interactive mode.",
    ),
    debug: bool = typer.Option(False, "--debug", help="Enable debug output."),
) -> None:
    """Run DevMind in the current directory."""
    if ctx.invoked_subcommand is not None:
        return

    cfg = _load_config(debug)

    from devmind.app import DevMindApp

    app_ui = DevMindApp(cfg, _create_provider_from_config(cfg))

    if request:
        try:
            app_ui._run_request(request)
        except Exception as exc:  # noqa: BLE001
            if cfg.debug:
                import traceback

                traceback.print_exc()
            else:
                console.error(str(exc))
        return

    app_ui.run()


@app.command()
def init() -> None:
    """Initialize .devmind/ and DEVMIND.md in the current project."""
    root = Path.cwd().resolve()
    devmind_dir = root / ".devmind"
    devmind_dir.mkdir(parents=True, exist_ok=True)
    (devmind_dir / "logs").mkdir(parents=True, exist_ok=True)

    cfg = Config()
    cfg.project_root = root
    if not cfg.config_file.exists():
        cfg.save()
        console.success(f"Created {cfg.config_file}")

    devmind_md = root / "DEVMIND.md"
    if not devmind_md.exists():
        devmind_md.write_text(
            "# DevMind Project Rules\n\n"
            "Add your project architecture and rules here.\n",
            encoding="utf-8",
        )
        console.success(f"Created {devmind_md}")
    else:
        console.info("DEVMIND.md already exists - not overwriting.")

    console.success(f"DevMind initialized in {root}")


@memory_app.callback(invoke_without_command=True)
def memory_root() -> None:
    mm = _memory_manager()
    notes = mm.list_memory()
    console.info(f"Memory root: {mm.devmind_dir / 'memory'}")
    console.info(f"Notes: {len(notes)}")
    if notes:
        console.info("\n".join(f"- {note}" for note in notes))


@memory_app.command("init")
def memory_init() -> None:
    mm = _memory_manager()
    created = mm.init()
    if created:
        for path in created:
            console.success(f"Created {path}")
    else:
        console.info("Memory already initialized.")


@memory_app.command("list")
def memory_list() -> None:
    mm = _memory_manager()
    notes = mm.list_memory()
    if not notes:
        console.info("No memory notes found.")
        return
    for note in notes:
        console.info(note)


@memory_app.command("search")
def memory_search(query: str = typer.Argument(..., help="Search query")) -> None:
    mm = _memory_manager()
    results = mm.search_memory(query)
    if not results:
        console.info("No matches found.")
        return
    for i, result in enumerate(results, start=1):
        console.info(f"{i}. {result.path}")
        console.info(f"   {result.preview}")


@memory_app.command("show")
def memory_show(name: str = typer.Argument(..., help="Note name")) -> None:
    mm = _memory_manager()
    try:
        console.print(mm.read_memory(name))
    except OSError as exc:
        console.error(str(exc))


@app.command()
def remember(fact: str = typer.Argument(..., help="Project fact to remember")) -> None:
    mm = _memory_manager()
    path = mm.remember(fact)
    console.success(f"Stored in {path}")


@app.command()
def model(
    num_ctx: int = typer.Option(
        None, "--num-ctx", help="Override Ollama context window size."
    ),
    num_predict: int = typer.Option(
        None, "--num-predict", help="Override Ollama generation length."
    ),
) -> None:
    """Show or update model runtime settings."""
    cfg = _load_config()
    if num_ctx is None and num_predict is None:
        console.info(f"Model: {cfg.model}")
        console.info(f"num_ctx: {cfg.model_num_ctx}")
        console.info(f"num_predict: {cfg.model_num_predict}")
        return

    cfg.set_model_runtime(num_ctx=num_ctx, num_predict=num_predict)
    console.success(
        f"Updated model runtime settings: num_ctx={cfg.model_num_ctx}, num_predict={cfg.model_num_predict}"
    )


@app.command()
def config() -> None:
    """Show the current DevMind configuration."""
    cfg = _load_config()
    console.info(f"Provider:          {cfg.provider}")
    console.info(f"Model:             {cfg.model}")
    console.info(f"Mode:              {cfg.mode.value.upper()}")
    console.info(f"Max task retries:  {cfg.max_task_retries}")
    console.info(f"Model num_ctx:     {cfg.model_num_ctx}")
    console.info(f"Model num_predict: {cfg.model_num_predict}")
    console.info(f"Debug:             {cfg.debug}")


def _check_ollama(cfg: Config) -> bool:
    """Show a friendly error if Ollama is unreachable."""
    try:
        provider = create_provider(cfg.provider, model=cfg.model)
        if provider.is_available():
            return True
    except ProviderError:
        pass

    console.error("Ollama is not available.")
    console.info("Start it with:\n\n    ollama serve")
    console.info(f"\nModel: {cfg.model}")
    console.info("Install it with:\n\n    ollama pull " + cfg.model)
    return False


if __name__ == "__main__":
    app()
