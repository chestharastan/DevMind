"""Tests for config loading."""

from devmind.core.config import Config, Mode


def test_default_config_uses_cwd(tmp_path):
    cfg = Config.load(tmp_path)
    assert cfg.project_root == tmp_path.resolve()
    assert cfg.model == "qwen3-coder:latest"
    assert cfg.mode == Mode.AGENT
    assert cfg.max_task_retries == 5
    assert cfg.model_num_ctx == 16384
    assert cfg.model_num_predict == 2048


def test_config_loads_from_file(tmp_path):
    devmind_dir = tmp_path / ".devmind"
    devmind_dir.mkdir()
    (devmind_dir / "config.json").write_text(
        "{\"provider\": \"ollama\", \"model\": \"qwen2.5-coder:7b\", \"mode\": \"agent\", \"max_task_retries\": 3}",
        encoding="utf-8",
    )
    cfg = Config.load(tmp_path)
    assert cfg.model == "qwen2.5-coder:7b"
    assert cfg.mode == Mode.AGENT
    assert cfg.max_task_retries == 3


def test_config_save_creates_dirs(tmp_path):
    cfg = Config.load(tmp_path)
    cfg.model = "some-model"
    cfg.save()
    config_file = tmp_path / ".devmind" / "config.json"
    assert config_file.exists()
    assert "some-model" in config_file.read_text(encoding="utf-8")


def test_mode_change_saved(tmp_path):
    cfg = Config.load(tmp_path)
    assert cfg.set_mode("plan") is True
    cfg2 = Config.load(tmp_path)
    assert cfg2.mode == Mode.PLAN


def test_invalid_mode_rejected(tmp_path):
    cfg = Config.load(tmp_path)
    assert cfg.set_mode("destructive") is False
    assert cfg.mode == Mode.AGENT
