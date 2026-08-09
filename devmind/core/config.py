"""Configuration management for DevMind.

Stores project configuration under ``.devmind/config.json``.
"""

from __future__ import annotations

import json
from enum import Enum
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field


class Mode(str, Enum):
    """Permission mode controlling what the agent may do."""

    PLAN = "plan"
    SAFE = "safe"
    AGENT = "agent"


class Config(BaseModel):
    provider: str = "ollama"
    model: str = "qwen3-coder:latest"
    mode: Mode = Mode.AGENT
    max_task_retries: int = 5
    llm_timeout_seconds: int = 180
    model_num_ctx: int = 16384
    model_num_predict: int = 2048
    debug: bool = False

    @property
    def devmind_dir(self) -> Path:
        """Path to the .devmind directory in the project root."""
        return self.project_root / ".devmind"

    @property
    def config_file(self) -> Path:
        return self.devmind_dir / "config.json"

    @property
    def tasks_file(self) -> Path:
        return self.devmind_dir / "tasks.json"

    @property
    def session_file(self) -> Path:
        return self.devmind_dir / "session.json"

    @property
    def memory_file(self) -> Path:
        return self.devmind_dir / "memory.md"

    @property
    def logs_dir(self) -> Path:
        return self.devmind_dir / "logs"

    @property
    def project_root(self) -> Path:
        return self._project_root

    @project_root.setter
    def project_root(self, value: Path) -> None:
        self._project_root = value.resolve()

    def __init__(self, **data):
        super().__init__(**data)
        self._project_root: Path = Path.cwd().resolve()

    @classmethod
    def load(cls, project_root: Optional[Path] = None) -> "Config":
        """Load configuration from disk, falling back to defaults."""
        root = (project_root or Path.cwd()).resolve()
        cfg = cls()
        cfg.project_root = root

        config_file = root / ".devmind" / "config.json"
        if config_file.exists():
            try:
                data = json.loads(config_file.read_text(encoding="utf-8"))
                # Only override known fields
                for key in (
                    "provider",
                    "model",
                    "mode",
                    "max_task_retries",
                    "llm_timeout_seconds",
                    "model_num_ctx",
                    "model_num_predict",
                    "debug",
                ):
                    if key in data:
                        val = data[key]
                        if key == "mode" and isinstance(val, str):
                            val = Mode(val.lower())
                        setattr(cfg, key, val)
            except (json.JSONDecodeError, OSError):
                pass

        cfg.project_root = root
        cfg.ensure_dirs()
        return cfg

    def save(self) -> None:
        """Persist configuration to .devmind/config.json."""
        self.ensure_dirs()
        payload = {
            "provider": self.provider,
            "model": self.model,
            "mode": self.mode.value,
            "max_task_retries": self.max_task_retries,
            "llm_timeout_seconds": self.llm_timeout_seconds,
            "model_num_ctx": self.model_num_ctx,
            "model_num_predict": self.model_num_predict,
            "debug": self.debug,
        }
        self.config_file.write_text(
            json.dumps(payload, indent=2) + "\n", encoding="utf-8"
        )

    def ensure_dirs(self) -> None:
        """Create all .devmind directories as needed."""
        self.devmind_dir.mkdir(parents=True, exist_ok=True)
        self.logs_dir.mkdir(parents=True, exist_ok=True)

    def set_mode(self, mode: str | Mode) -> bool:
        """Change mode. Returns True on success."""
        try:
            self.mode = Mode(mode.lower())
            self.save()
            return True
        except ValueError:
            return False

    def set_model(self, model: str) -> None:
        self.model = model.strip()
        self.save()

    def set_model_runtime(self, num_ctx: int | None = None, num_predict: int | None = None) -> None:
        if num_ctx is not None:
            self.model_num_ctx = int(num_ctx)
        if num_predict is not None:
            self.model_num_predict = int(num_predict)
        self.save()

    def model_options(self) -> dict:
        return {
            "num_ctx": self.model_num_ctx,
            "num_predict": self.model_num_predict,
        }
