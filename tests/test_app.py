"""Tests for interactive app behavior."""

from prompt_toolkit.document import Document

from devmind.app import DevMindApp
from devmind.core.config import Config
from devmind.providers.base import BaseProvider, ProviderError, ProviderResponse


class FakeProvider(BaseProvider):
    name = "fake"

    def __init__(self, model: str = "old-model"):
        self.model = model

    def chat(self, messages, **kwargs):
        return ProviderResponse(content="{}")

    def is_available(self):
        return True

    def list_models(self):
        return ["qwen-pro:latest", "qwen2.5-coder:14b"]


class PromptScript:
    def __init__(self, events):
        self.events = list(events)
        self.calls = 0

    def prompt(self, prompt_text):
        self.calls += 1
        event = self.events.pop(0)
        if isinstance(event, BaseException):
            raise event
        return event


def test_model_command_updates_live_provider(tmp_path):
    cfg = Config.load(tmp_path)
    provider = FakeProvider(model="qwen3-coder:latest")
    app = DevMindApp(cfg, provider)

    app._show_model_cmd("qwen-pro:latest")

    assert cfg.model == "qwen-pro:latest"
    assert provider.model == "qwen-pro:latest"
    assert "qwen-pro:latest" in cfg.config_file.read_text(encoding="utf-8")


def test_slash_completer_returns_commands():
    app = DevMindApp(Config(), FakeProvider())
    completer = app._create_session().completer
    completions = list(completer.get_completions(Document(text="/"), None))

    assert any(c.text == "/help" for c in completions)
    assert any(c.text == "/status" for c in completions)
    assert all(c.text.startswith("/") for c in completions)


def test_prompt_interrupt_returns_to_prompt(tmp_path):
    cfg = Config.load(tmp_path)
    provider = FakeProvider()
    app = DevMindApp(cfg, provider)
    app.session = PromptScript([KeyboardInterrupt(), EOFError()])
    app._install_signal_handlers = lambda: None

    requests = []
    app._run_request = lambda request: requests.append(request)

    app.run()

    assert app.session.calls == 2
    assert requests == []
