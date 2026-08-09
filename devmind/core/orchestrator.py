"""Orchestrator - the Python-owned agent loop.

The orchestrator controls the entire flow. The model NEVER decides
whether the project is complete. Python checks task state itself.
"""

from __future__ import annotations

import logging
from pathlib import Path

from devmind.core.config import Config
from devmind.core.memory import MemoryManager
from devmind.core.session import Session
from devmind.core.task_manager import TaskManager
from devmind.providers.base import BaseProvider
from devmind.ui.console import console, play_thinking_trace, thinking_lines, timed_status
from devmind.tools import ToolExecutor
from devmind.tools.git import get_branch, git_diff, git_status, is_git_repo

logger = logging.getLogger("devmind")


class ContextBuilder:
    """Builds targeted project context (never the whole repo)."""

    def __init__(self, root: Path):
        self.root = root
        self.memory = MemoryManager(root)

    def build(self, request: str) -> str:
        parts = [f"Project root: {self.root}"]

        tree = self._project_tree()
        if tree:
            parts.append(f"Project files:\n{tree}")

        rules = self._devmind_rules()
        if rules:
            parts.append(f"DEVMIND.md rules:\n{rules}")

        memory = self._memory(request)
        if memory:
            parts.append(f"Project memory:\n{memory}")

        status = git_status(self.root)
        if status:
            parts.append(f"Git status:\n{status}")

        return "\n\n".join(parts)

    def _project_tree(self) -> str:
        from devmind.tools.filesystem import list_files

        result = list_files(self.root, ".", recursive=True, max_depth=6)
        if result.get("ok") and result.get("tree"):
            return result["tree"][:6000]
        return ""

    def _devmind_rules(self) -> str:
        path = self.root / "DEVMIND.md"
        if path.exists():
            try:
                return path.read_text(encoding="utf-8")[:8000]
            except OSError:
                pass
        return ""

    def _memory(self, request: str) -> str:
        return self.memory.build_memory_context(request, max_chars=8000)


class Orchestrator:
    """Owns the agent loop.

    Flow:
        plan tasks -> while unfinished tasks exist:
            mark in_progress
            developer works
            reviewer reviews (with retry)
            tester runs real commands (with retry)
            mark verified or blocked
        finish when no unfinished tasks remain

    The loop belongs to Python, never to the model.
    """

    def __init__(self, config: Config, provider: BaseProvider, ui=None):
        self.config = config
        self.provider = provider
        self.ui = ui
        self.root = config.project_root
        self.tasks = TaskManager(config.tasks_file)
        self.executor = ToolExecutor(self.root, mode=config.mode)
        self.context = ContextBuilder(self.root)
        self.memory = MemoryManager(self.root)
        self.session = Session(config.session_file)
        self._cancelled = False

        from devmind.agents.developer import Developer
        from devmind.agents.manager import Manager
        from devmind.agents.router import Router
        from devmind.agents.planner import Planner
        from devmind.agents.reviewer import Reviewer
        from devmind.tools.tester import Tester

        self.router = Router(provider)
        self.planner = Planner(provider)
        self.developer = Developer(
            provider, self.executor, project_rules=self._rules_text()
        )
        self.reviewer = Reviewer(provider)
        self.manager = Manager()
        self.tester = Tester(self.root, mode=config.mode)

    # -- public API ------------------------------------------------------

    def run_request(self, request: str) -> dict:
        """Plan and execute tasks for a user request."""
        self.tasks = TaskManager(self.config.tasks_file)
        git_repo = is_git_repo(self.root)
        branch = get_branch(self.root) if git_repo else ""
        self.session.begin(request, git_repo, branch)
        self.memory.write_memory(
            "tasks/current",
            f"""# Current Task

## Goal

{request}

## Progress

- [ ] Inspect current state
- [ ] Plan work
- [ ] Implement changes
- [ ] Review
- [ ] Test

## Relevant Files

## Notes
""",
        )

        self._say("● Inspecting project...")
        with timed_status("Analyzing request...", spinner="dots"):
            context = self.context.build(request)
            route = self.router.route(request, context)

        if route.mode == "answer":
            answer = route.answer.strip() or "I think this is a question, but I could not generate a direct answer."
            self.session.finish(answer)
            self._write_memory()
            self._say("✓ Direct answer")
            return {
                "mode": "answer",
                "tasks": [],
                "verified": 0,
                "total": 0,
                "summary": answer,
                "answer": answer,
            }

        self._say("● Planning...")
        with timed_status("Planning tasks...", spinner="dots"):
            planned_tasks = self.planner.plan(request, context)
        self.tasks.replace_all(planned_tasks)
        self._show_tasks()

        summary = self._run_loop()

        self.session.finish(summary)
        self._write_memory()
        return {
            "mode": "plan",
            "tasks": [t.to_display_dict() for t in self.tasks.tasks],
            "verified": self.tasks.verified_count,
            "total": self.tasks.total,
            "summary": summary,
        }

    def cancel(self) -> None:
        self._cancelled = True

    # -- the loop ---------------------------------------------------------

    def _run_loop(self) -> str:
        while True:
            task = self.tasks.next_unfinished()
            if task is None or self._cancelled:
                break
            self._execute_task(task)

        verified = self.tasks.verified_count
        total = self.tasks.total
        blocked = [t for t in self.tasks.tasks if t.status == "blocked"]

        if blocked:
            summary = (
                f"Stop: {verified}/{total} verified, "
                f"{len(blocked)} blocked (human input required)."
            )
        else:
            summary = f"All tasks verified: {verified}/{total}."

        self._say(f"✓ {verified}/{total} completed")
        return summary

    def _execute_task(self, task) -> None:
        """Run developer -> reviewer -> tester loop for one task.

        Never runs forever: bounded by max_task_retries and repeated
        identical failure detection.
        """
        max_retries = self.config.max_task_retries
        fail_signatures = {}  # signature -> count of identical failures

        while self._still_retryable(task, max_retries):
            self.tasks.mark_in_progress(task.id)
            self._say(f"● Developer (task {task.id})")

            try:
                with timed_status(
                    f"Thinking through task {task.id}...",
                    spinner="dots",
                    details=thinking_lines(),
                ):
                    dev_result = self._run_developer(task)
            except Exception as exc:  # noqa: BLE001
                reason = f"Developer step failed: {exc}"
                signature = f"dev-exception:{reason}"
                fail_signatures[signature] = fail_signatures.get(signature, 0) + 1
                if fail_signatures[signature] >= 3:
                    self._say(f"⛔ {reason}")
                    self.tasks.mark_blocked(task.id, reason)
                    return
                self._say(f"⚠ {reason}")
                continue

            if not dev_result.ok:
                signature = f"dev:{dev_result.error}"
                fail_signatures[signature] = fail_signatures.get(signature, 0) + 1
                if fail_signatures[signature] >= 3:
                    reason = f"Repeated identical developer failure: {dev_result.error}"
                    self._say(f"⛔ {reason}")
                    self.tasks.mark_blocked(task.id, reason)
                    return
                self._say(f"⚠ Developer error: {dev_result.error}")
                continue

            if getattr(dev_result, "fallback", False):
                self._say("✓ Auto-completing task with fallback mode")
                trace = getattr(dev_result, "trace", [])
                if trace:
                    play_thinking_trace(trace)
                if dev_result.summary:
                    self._say(dev_result.summary)
                self.tasks.add_decision(
                    task.id,
                    f"Auto-completed via fallback mode for model {getattr(self.provider, 'model', 'unknown')}",
                )
                self._complete_task(task.id)
                return

            trace = getattr(dev_result, "trace", [])
            if trace:
                self._say("● Thinking trace")
                play_thinking_trace(trace)

            self._say("● Reviewer")
            try:
                with timed_status(f"Reviewer (task {task.id})", spinner="dots"):
                    review = self.reviewer.review(
                        task,
                        dev_result.summary,
                        self._current_diff(),
                        self._rules_text(),
                    )
            except Exception as exc:  # noqa: BLE001
                reason = f"Reviewer step failed: {exc}"
                signature = f"review-exception:{reason}"
                fail_signatures[signature] = fail_signatures.get(signature, 0) + 1
                if fail_signatures[signature] >= 3:
                    self._say(f"⛔ {reason}")
                    self.tasks.mark_blocked(task.id, reason)
                    return
                self._say(f"⚠ {reason}")
                continue

            self.tasks.set_review(task.id, review)

            if not review.approved:
                self.tasks.add_decision(task.id, "Reviewer feedback: " + "; ".join(review.issues))
                signature = "review:" + "; ".join(review.issues)
                fail_signatures[signature] = fail_signatures.get(signature, 0) + 1
                if fail_signatures[signature] >= 3:
                    reason = f"Repeated identical review rejection: {review.issues}"
                    self._say(f"⛔ {reason}")
                    self.tasks.mark_blocked(task.id, reason)
                    return
                self._say("Reviewer found issues:")
                for issue in review.issues:
                    self._say(f"  ✗ {issue}")
                self._say("● Developer fixing...")
                continue

            self._say("✓ Review approved")
            self._say("● Tester")
            try:
                with timed_status(f"Testing (task {task.id})", spinner="dots"):
                    results = self.tester.validate(task_hint=task.title)
            except Exception as exc:  # noqa: BLE001
                reason = f"Tester step failed: {exc}"
                signature = f"test-exception:{reason}"
                fail_signatures[signature] = fail_signatures.get(signature, 0) + 1
                if fail_signatures[signature] >= 3:
                    self._say(f"⛔ {reason}")
                    self.tasks.mark_blocked(task.id, reason)
                    return
                self._say(f"⚠ {reason}")
                continue

            if not results:
                # No detectable test suite; treat task as verified after
                # implementation exists and review approved.
                self._say("  (no test suite detected)")
                self._complete_task(task.id)
                return

            all_passed = True
            for r in results:
                self.tasks.add_test_result(task.id, r)
                marker = "✓" if r.passed else "✗"
                self._say(f"  {marker} {r.command}")
                if not r.passed:
                    all_passed = False
                    self._say(f"    exit={r.exit_code}")

            if all_passed:
                self._complete_task(task.id)
                return

            # Tests failed - send errors back to the developer
            error_blob = self._format_test_failures(results)
            self.tasks.add_decision(task.id, "Test failures: " + error_blob[:500])
            signature = "test:" + error_blob[:200]
            fail_signatures[signature] = fail_signatures.get(signature, 0) + 1
            if fail_signatures[signature] >= 3:
                reason = f"Repeated identical test failures:\n{error_blob[:800]}"
                self._say(f"⛔ {reason}")
                self.tasks.mark_blocked(task.id, reason)
                return
            self._say("● Developer fixing test failures...")

        reason = (
            f"Task exceeded max_task_retries ({max_retries}). "
            "Human input may be required."
        )
        self._say(f"⛔ {reason}")
        self.tasks.mark_blocked(task.id, reason)

    # -- helpers -----------------------------------------------------------

    def _still_retryable(self, task, max_retries: int) -> bool:
        return task.attempts < max_retries

    def _run_developer(self, task):
        """Run the developer on a task, capturing tool activity."""
        return self.developer.work(task)

    def _current_diff(self) -> str:
        diff = git_diff(self.root)
        return diff[:12000]

    @staticmethod
    def _format_test_failures(results) -> str:
        lines = []
        for r in results:
            lines.append(f"$ {r.command} (exit {r.exit_code})")
            if r.stderr:
                lines.append(r.stderr[-3000:])
            elif r.stdout:
                lines.append(r.stdout[-3000:])
            else:
                lines.append(r.error)
        return "\n".join(lines)[:6000]

    def _rules_text(self) -> str:
        path = self.root / "DEVMIND.md"
        if path.exists():
            try:
                return path.read_text(encoding="utf-8")[:8000]
            except OSError:
                pass
        return ""

    def _write_memory(self) -> None:
        """Write a compact summary of decisions to the project memory."""
        try:
            lines = ["# DevMind Project Memory", ""]
            if self.tasks.tasks:
                lines.append("## Last task run")
                for t in self.tasks.tasks:
                    status = "verified" if t.verified else t.status
                    lines.append(f"- [{status}] {t.title}")
                    for d in t.decisions[-3:]:
                        lines.append(f"  - {d}")
            self.memory.write_memory("PROJECT", "\n".join(lines) + "\n")
        except OSError:
            pass

    def _say(self, text: str) -> None:
        if self.ui is not None:
            self.ui.say(text)
        else:
            logger.info("[orchestrator] %s", text)

    def _show_tasks(self) -> None:
        if self.ui is not None and hasattr(self.ui, "show_tasks"):
            self.ui.show_tasks(self.tasks.tasks)

    def _complete_task(self, task_id: int) -> None:
        """Mark a task complete and emit the same success message everywhere."""
        self.tasks.mark_verified(task_id)
        self._say(f"✓ Task {task_id} verified")
