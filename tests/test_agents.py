"""Tests for agent parsing with a fake provider (no Ollama needed)."""

from pathlib import Path

from devmind.agents.developer import Developer
from devmind.agents.planner import Planner, PlannerError
from devmind.agents.reviewer import Reviewer
from devmind.core.task_manager import Task
from devmind.providers.base import BaseProvider, ProviderError, ProviderMessage, ProviderResponse


class FakeProvider(BaseProvider):
    """Scripted provider for tests."""

    name = "fake"

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = 0

    def chat(self, messages, **kwargs):
        self.calls += 1
        if not self.responses:
            raise ProviderError("No more responses scripted")
        return ProviderResponse(content=self.responses.pop(0))

    def is_available(self):
        return True

    def list_models(self):
        return ["fake-model"]


class FakeExecutor:
    def __init__(self):
        self.calls = 0

    def execute(self, call):
        self.calls += 1
        return {"ok": True}


def test_planner_parses_valid_json():
    provider = FakeProvider([
        '{"tasks": [{"id": 1, "title": "Inspect auth", "description": "Look at auth code"}, {"id": 2, "title": "Fix token refresh", "description": "Fix the refresh"}]}'
    ])
    planner = Planner(provider)
    tasks = planner.plan("fix auth", "context")
    assert len(tasks) == 2
    assert tasks[0].title == "Inspect auth"
    assert tasks[1].id == 2


def test_planner_tolerates_code_fence():
    provider = FakeProvider([
        '```json\n{"tasks": [{"id": 1, "title": "Do it", "description": "Whatever"}]}\n```'
    ])
    planner = Planner(provider)
    tasks = planner.plan("do it", "context")
    assert tasks[0].title == "Do it"


def test_planner_retries_on_invalid_then_succeeds():
    provider = FakeProvider([
        "this is not JSON at all",
        '{"tasks": [{"id": 1, "title": "Retried", "description": "OK"}]}',
    ])
    planner = Planner(provider)
    tasks = planner.plan("x", "ctx")
    assert tasks[0].title == "Retried"
    assert provider.calls == 2


def test_planner_fails_after_max_retries():
    provider = FakeProvider([
        "not json",
        "not json either",
        "still not json",
    ])
    planner = Planner(provider, max_retries=3)
    try:
        planner.plan("x", "ctx")
        assert False, "Should have raised PlannerError"
    except PlannerError as exc:
        assert "3 attempts" in str(exc)


def test_reviewer_parses_approved():
    provider = FakeProvider([
        '{"approved": true, "issues": [], "summary": "Looks good"}'
    ])
    reviewer = Reviewer(provider)
    task = Task(id=1, title="T")
    result = reviewer.review(task, "summary", "diff")
    assert result.approved is True


def test_reviewer_parses_rejected_with_issues():
    provider = FakeProvider([
        '{"approved": false, "issues": ["Missing validation"], "summary": "Fix it"}'
    ])
    reviewer = Reviewer(provider)
    task = Task(id=1, title="T")
    result = reviewer.review(task, "summary", "diff")
    assert result.approved is False
    assert "Missing validation" in result.issues


def test_developer_retries_on_scalar_json_response():
    provider = FakeProvider(['"tool"', '"tool"'])
    executor = FakeExecutor()
    developer = Developer(provider, executor, max_tool_calls=2)
    task = Task(id=1, title="T", description="D")

    result = developer.work(task)

    assert result.ok is False
    assert "Exceeded" in result.error
    assert provider.calls == 2
    assert executor.calls == 0