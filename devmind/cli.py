"""CLI entry point for DevMind."""

from __future__ import annotations

import sys
from pathlib import Path

import typer

from devmind.core.config import Config
from devmind.providers import create_provider
from devmind.providers.base import ProviderError
from devmind.ui import console

app = typer.Typer(
    name="devmind",
    help="DevMind - Local AI coding agent CLI.",
    add_completion=False,
)


def _load_config(debug: bool = False) -> Config:
    cfg = Config.load()
    if debug:
        cfg.debug = True
        cfg.save()
    return cfg


def _create_provider_from_config(cfg: Config):
    return create_provider(cfg.provider, model=cfg.model)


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