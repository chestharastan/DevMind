"""Tests for request routing behavior."""

from devmind.core.config import Config
from devmind.core.orchestrator import Orchestrator
from devmind.providers.base import BaseProvider, ProviderError, ProviderResponse


class FakeProvider(BaseProvider):
    name = "fake"

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = 0
        self.model = "qwen-pro:latest"

    def chat(self, messages, **kwargs):
        self.calls += 1
        if not self.responses:
            raise ProviderError("No more scripted responses")
        return ProviderResponse(content=self.responses.pop(0))

    def is_available(self):
        return True

    def list_models(self):
        return ["qwen-pro:latest"]


class SilentUI:
    def say(self, text):
        pass

    def show_tasks(self, tasks):
        pass


def test_direct_question_skips_planning(tmp_path):
    cfg = Config.load(tmp_path)
    provider = FakeProvider(
        ['{"mode": "answer", "answer": "Use /status to inspect the project.", "reason": "Question"}']
    )
    orchestrator = Orchestrator(cfg, provider, ui=SilentUI())

    result = orchestrator.run_request("how do I check the status?")

    assert result["mode"] == "answer"
    assert result["answer"] == "Use /status to inspect the project."
    assert result["tasks"] == []
    assert provider.calls == 1

