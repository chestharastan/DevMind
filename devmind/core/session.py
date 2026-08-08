"""Session persistence - stores last session summary and useful state."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from pydantic import BaseModel, Field


class SessionState(BaseModel):
    last_session: str = ""
    last_request: str = ""
    last_summary: str = ""
    session_count: int = 0
    is_git_repo: bool = False
    git_branch: str = ""
    started_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class Session:
    """Thin wrapper around the session JSON file."""

    def __init__(self, session_file: Path):
        self.session_file = session_file
        self.state = SessionState()
        self.load()

    def load(self) -> None:
        if self.session_file.exists():
            try:
                data = json.loads(self.session_file.read_text(encoding="utf-8"))
                self.state = SessionState(**data)
            except (json.JSONDecodeError, OSError, TypeError, ValueError):
                pass

    def save(self) -> None:
        self.session_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.session_file.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self.state.model_dump(), indent=2) + "\n", encoding="utf-8")
        tmp.replace(self.session_file)

    def begin(self, request: str, is_git_repo: bool = False, git_branch: str = "") -> None:
        self.state.session_count += 1
        self.state.last_request = request
        self.state.is_git_repo = is_git_repo
        self.state.git_branch = git_branch
        self.state.started_at = datetime.now(timezone.utc).isoformat()
        self.save()

    def finish(self, summary: str) -> None:
        self.state.last_session = datetime.now(timezone.utc).isoformat()
        self.state.last_summary = summary
        self.save()


__all__ = ["Session", "SessionState"]