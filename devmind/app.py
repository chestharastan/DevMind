"""DevMind interactive application."""

from __future__ import annotations

import signal
from typing import List, Optional

from prompt_toolkit import Application, PromptSession
from prompt_toolkit.application.current import get_app
from prompt_toolkit.completion import Completer, Completion
from prompt_toolkit.formatted_text import FormattedText
from prompt_toolkit.history import InMemoryHistory
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.layout import Layout
from prompt_toolkit.layout.containers import HSplit, Window
from prompt_toolkit.layout.controls import FormattedTextControl
from prompt_toolkit.layout.menus import CompletionsMenu
from prompt_toolkit.shortcuts import CompleteStyle
from prompt_toolkit.styles import Style
from prompt_toolkit.widgets import Frame, TextArea

from devmind.core.config import Config
from devmind.core.orchestrator import Orchestrator
from devmind.core.task_manager import Task
from devmind.providers.base import BaseProvider, ProviderError
from devmind.ui import console
from devmind.ui.header import show_header
from devmind.ui.tasks import show_tasks


class SlashCommandCompleter(Completer):
    """Complete slash commands in a horizontal menu."""

    def __init__(self, commands: List[str]):
        self.commands = commands

    def get_completions(self, document, complete_event):
        text = document.text_before_cursor
        if not text.startswith("/"):
            return

        prefix = text.strip()
        if not prefix:
            return

        for command in self.commands:
            if command.startswith(prefix):
                yield Completion(
                    command,
                    start_position=-len(prefix),
                    display=command,
                    display_meta="command",
                )


class DevMindApp:
    """Interactive REPL for DevMind."""

    def __init__(self, config: Config, provider: BaseProvider):
        self.config = config
        self.provider = provider
        self.orchestrator: Optional[Orchestrator] = None
        self.history = InMemoryHistory()
        self.session = self._create_session()
        self._generating = False

    # -- UI callbacks used by the orchestrator ----------------------------

    def say(self, text: str) -> None:
        console.say(text)

    def show_tasks(self, tasks: List[Task]) -> None:
        console.info("Tasks")
        show_tasks(tasks)

    def _sync_provider_model(self) -> None:
        """Keep the live provider aligned with the current config."""
        if hasattr(self.provider, "model"):
            self.provider.model = self.config.model
        if hasattr(self.provider, "set_runtime_options"):
            self.provider.set_runtime_options(
                num_ctx=self.config.model_num_ctx,
                num_predict=self.config.model_num_predict,
            )

    def _pull_command(self) -> str:
        return f"ollama pull {self.config.model}"

    def _slash_commands(self) -> List[str]:
        return [
            "/help",
            "/status",
            "/tasks",
            "/model",
            "/mode",
            "/config",
            "/clear",
            "/exit",
        ]

    def _slash_help_line(self) -> str:
        return "  ".join(self._slash_commands())

    def _bottom_toolbar(self):
        try:
            text = get_app().current_buffer.text
        except Exception:  # noqa: BLE001
            text = ""
        if text.startswith("/"):
            return FormattedText(
                [("class:bottom-toolbar", f"Commands: {self._slash_help_line()}")]
            )
        return ""

    def _create_session(self) -> PromptSession:
        return PromptSession(
            history=self.history,
            completer=SlashCommandCompleter(self._slash_commands()),
            complete_while_typing=True,
            complete_style=CompleteStyle.MULTI_COLUMN,
            bottom_toolbar=self._bottom_toolbar,
            key_bindings=self._prompt_key_bindings(),
        )

    def _prompt_key_bindings(self) -> KeyBindings:
        kb = KeyBindings()

        @kb.add("escape", eager=True)
        def _escape(event):
            event.app.exit(exception=KeyboardInterrupt())

        return kb

    def _boxed_prompt(self) -> str:
        """Prompt inside a framed input box for a more polished CLI feel."""
        completer = SlashCommandCompleter(self._slash_commands())
        app_ref: dict[str, Optional[Application]] = {"app": None}

        input_area = TextArea(
            height=3,
            multiline=False,
            wrap_lines=False,
            completer=completer,
            complete_while_typing=True,
            history=self.history,
        )

        kb = KeyBindings()

        def _submit(buffer) -> bool:
            if app_ref["app"] is not None:
                app_ref["app"].exit(result=buffer.text)
            return True

        input_area.accept_handler = _submit

        def _toolbar_text():
            try:
                text = get_app().current_buffer.text
            except Exception:  # noqa: BLE001
                text = ""
            if text.startswith("/"):
                return FormattedText(
                    [("class:toolbar", f"Commands  {self._slash_help_line()}")]
                )
            return FormattedText([("class:toolbar", "Type / to open commands")])

        @kb.add("escape", eager=True)
        def _escape(event):
            event.app.exit(exception=KeyboardInterrupt())

        @kb.add("c-c")
        def _cancel(event):
            event.app.exit(exception=KeyboardInterrupt())

        @kb.add("c-d")
        def _eof(event):
            event.app.exit(exception=EOFError())

        style = Style.from_dict(
            {
                "frame.border": "fg:ansicyan",
                "frame.label": "bold fg:ansicyan",
                "toolbar": "fg:ansibrightblack",
                "textarea": "bg:#111111 #f3f4f6",
            }
        )

        app = Application(
            layout=Layout(
                HSplit(
                    [
                        Frame(
                            input_area,
                            title="Ask DevMind",
                            style="class:frame",
                        ),
                        Window(
                            height=1,
                            content=FormattedTextControl(_toolbar_text),
                        ),
                        CompletionsMenu(),
                    ]
                )
            ),
            key_bindings=kb,
            style=style,
            full_screen=False,
        )
        app_ref["app"] = app

        result = app.run()
        if result is None:
            raise EOFError()
        return result

    # -- main loop ----------------------------------------------------------

    def run(self) -> None:
        self._sync_provider_model()
        show_header(
            self.config.project_root,
            self.config.model,
            self.config.mode.value,
            self.config.provider,
            self._pull_command(),
        )

        if not self.provider.is_available():
            console.error("Ollama is not available.")
            console.info(
                "Start it with:\n\n    ollama serve\n\n"
                "You can still explore the project with /status, /tasks, /help.\n"
                "Requests that need the model will wait for Ollama."
            )

        self._install_signal_handlers()

        while True:
            try:
                if isinstance(self.session, PromptSession):
                    text = self._boxed_prompt()
                else:
                    text = self.session.prompt("> ")
            except EOFError:
                console.info("Bye!")
                break
            except KeyboardInterrupt:
                if self._generating and self.orchestrator:
                    self.orchestrator.cancel()
                console.warning("Cancelled.")
                continue

            text = text.strip()
            if not text:
                continue

            if text == "/":
                self._show_help()
                continue

            if text.startswith("/"):
                if self._handle_slash(text):
                    break
                continue

            self._run_request(text)

    def _handle_sigint(self, signum, frame):
        if self._generating and self.orchestrator:
            self.orchestrator.cancel()
        raise KeyboardInterrupt

    # -- request handling ----------------------------------------------------

    def _run_request(self, request: str) -> None:
        self._generating = True
        try:
            self._sync_provider_model()
            self.orchestrator = Orchestrator(self.config, self.provider, ui=self)
            result = self.orchestrator.run_request(request)
            if result.get("mode") == "answer":
                console.show_tree_answer(result["answer"])
            else:
                console.success(f"✓ {result['verified']}/{result['total']} completed")
                summary = result.get("summary", "").strip()
                if summary:
                    console.info(summary)
        except ProviderError as exc:
            console.error(str(exc))
        except KeyboardInterrupt:
            if self.orchestrator:
                self.orchestrator.cancel()
            console.warning("Cancelled.")
        except Exception as exc:  # noqa: BLE001
            if self.config.debug:
                import traceback

                traceback.print_exc()
            else:
                console.error(f"Error: {exc}")
        finally:
            self._generating = False

    # -- slash commands --------------------------------------------------------

    def _handle_slash(self, text: str) -> bool:
        """Handle a slash command. Returns True if the app should exit."""
        cmd = text.split()[0].lower()
        arg = text[len(cmd):].strip()

        if cmd == "/help":
            self._show_help()
        elif cmd == "/status":
            self._show_status()
        elif cmd == "/tasks":
            self._show_tasks_cmd()
        elif cmd == "/model":
            self._show_model_cmd(arg)
        elif cmd == "/mode":
            self._show_mode_cmd(arg)
        elif cmd == "/config":
            self._show_config()
        elif cmd == "/clear":
            self.history = InMemoryHistory()
            self.session = self._create_session()
            console.info("Session context cleared.")
        elif cmd == "/exit":
            console.info("Bye!")
            return True
        else:
            console.warning(f"Unknown command: {cmd}. Type /help for commands.")
        return False

    def _show_help(self) -> None:
        console.info(
            """Commands:
  /help     Show this help
  /status   Show project, provider, model, mode, task progress
  /tasks    Show the task list
  /model    Show/change the model
  /mode     Change PLAN / SAFE / AGENT
  /config   Show configuration
  /clear    Clear session context (keeps tasks/memory)
  /exit     Exit DevMind"""
        )

    def _show_status(self) -> None:
        console.info(f"Project:  {self.config.project_root}")
        console.info(f"Provider: {self.config.provider}")
        console.info(f"Model:    {self.config.model}")
        console.info(f"Pull:     {self._pull_command()}")
        console.info(f"Mode:     {self.config.mode.value.upper()}")
        if self.orchestrator:
            console.info(
                f"Tasks:    {self.orchestrator.tasks.verified_count}/{self.orchestrator.tasks.total} verified"
            )

    def _show_tasks_cmd(self) -> None:
        if self.orchestrator:
            show_tasks(self.orchestrator.tasks.tasks)
        else:
            console.info("No tasks yet.")

    def _show_model_cmd(self, arg: str) -> None:
        if arg:
            if self._apply_model_setting(arg):
                console.success(f"Model set to {self.config.model}")
            else:
                console.warning("Model change cancelled.")
            self._sync_provider_model()
            return

        try:
            models = self.provider.list_models()
        except ProviderError as exc:
            console.error(str(exc))
            return

        if not models:
            console.info("No installed models found.")
            return

        selected_idx = models.index(self.config.model) if self.config.model in models else 0

        kb = KeyBindings()
        runtime_mode = {"active": False}

        def get_model_text():
            lines = [("class:title", "Installed models:\n\n")]

            for i, model in enumerate(models):
                if i == selected_idx:
                    lines.append(("class:selected", f"{i + 1}. {model} *\n"))
                else:
                    lines.append(("class:normal", f"{i + 1}. {model}\n"))
            lines.append(
                (
                    "class:help",
                    "\n↑/↓ change model    Enter select    r runtime settings    Esc cancel",
                )
            )
            return FormattedText(lines)

        control = FormattedTextControl(get_model_text)

        window = Window(
            content=control,
            always_hide_cursor=True,
        )

        @kb.add("up")
        def _up(event):
            nonlocal selected_idx
            selected_idx = (selected_idx - 1) % len(models)
            event.app.invalidate()

        @kb.add("down")
        def _down(event):
            nonlocal selected_idx
            selected_idx = (selected_idx + 1) % len(models)
            event.app.invalidate()

        @kb.add("enter")
        def _enter(event):
            event.app.exit(result=("model", models[selected_idx]))

        @kb.add("r")
        def _runtime(event):
            runtime_mode["active"] = True
            event.app.exit(result=("runtime", None))

        @kb.add("escape")
        @kb.add("c-c")
        def _cancel(event):
            event.app.exit(result=(None, None))

        style = Style.from_dict(
            {
                "title": "bold",
                "selected": "bold fg:ansicyan",
                "normal": "",
                "help": "fg:ansibrightblack",
            }
        )

        app = Application(
            layout=Layout(HSplit([window])),
            key_bindings=kb,
            full_screen=False,
            style=style,
        )

        action, selected = app.run()

        if action is None:
            return

        if action == "runtime":
            self._edit_runtime_settings()
            return

        self.config.set_model(selected)
        self._sync_provider_model()
        console.success(f"Model set to {self.config.model}")

    def _show_mode_cmd(self, arg: str) -> None:
        if arg:
            if self.config.set_mode(arg):
                console.success(f"Mode set to {self.config.mode.value.upper()}")
            else:
                console.warning("Invalid mode. Use plan, safe, or agent.")
            return

        console.info(f"Current mode: {self.config.mode.value.upper()}")
        console.info("Modes: plan (read-only), agent (default full access), safe (restricted)")

    def _show_config(self) -> None:
        console.info(f"Provider:          {self.config.provider}")
        console.info(f"Model:             {self.config.model}")
        console.info(f"Mode:              {self.config.mode.value.upper()}")
        console.info(f"Max task retries:  {self.config.max_task_retries}")
        console.info(f"Model num_ctx:     {self.config.model_num_ctx}")
        console.info(f"Model num_predict: {self.config.model_num_predict}")
        console.info(f"Debug:             {self.config.debug}")

    def _apply_model_setting(self, model: str) -> bool:
        if not model.strip():
            return False
        self.config.set_model(model)
        self._sync_provider_model()
        return True

    def _edit_runtime_settings(self) -> None:
        current_ctx = str(self.config.model_num_ctx)
        current_predict = str(self.config.model_num_predict)

        ctx_value = self._prompt_for_value(
            "Model context window (num_ctx)", current_ctx
        )
        predict_value = self._prompt_for_value(
            "Model max output tokens (num_predict)", current_predict
        )

        if ctx_value is None and predict_value is None:
            console.info("Runtime settings unchanged.")
            return

        try:
            self.config.set_model_runtime(
                num_ctx=int(ctx_value) if ctx_value is not None else None,
                num_predict=int(predict_value) if predict_value is not None else None,
            )
            self._sync_provider_model()
            console.success(
                f"Updated runtime settings: num_ctx={self.config.model_num_ctx}, num_predict={self.config.model_num_predict}"
            )
        except ValueError:
            console.error("Runtime settings must be numbers.")

    def _prompt_for_value(self, label: str, current: str) -> Optional[str]:
        session = PromptSession(history=self.history)
        try:
            value = session.prompt(f"{label} [{current}]: ").strip()
        except (EOFError, KeyboardInterrupt):
            return None
        return value or current

    # -- signal handling --------------------------------------------------------

    def _install_signal_handlers(self) -> None:
        signal.signal(signal.SIGINT, self._handle_sigint)
