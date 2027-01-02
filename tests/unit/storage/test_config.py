"""Tests for Config model and ConfigStore atomic persistence."""

from pathlib import Path

import pytest

from shiyan.storage.config import Config, ConfigStore, ConfigStoreError


class TestConfigDefaults:
    def test_defaults_are_safe(self) -> None:
        cfg = Config()
        assert cfg.hotkey == "right_ctrl"
        assert cfg.audio_max_duration_seconds == 300.0
        assert cfg.history_enabled is True
        assert cfg.enhancement_enabled is False
        assert cfg.strict_offline is False
        assert cfg.validate() == []

    def test_validation_catches_invalid_values(self) -> None:
        cfg = Config(audio_max_duration_seconds=0)
        assert any("between 10 and 3600" in e for e in cfg.validate())

        cfg = Config(history_retention_days=-1)
        assert any("negative" in e for e in cfg.validate())

        cfg = Config(log_level="INVALID")
        assert any("log_level" in e for e in cfg.validate())

    def test_from_dict_ignores_unknown_keys(self) -> None:
        cfg = Config.from_dict({"hotkey": "left_ctrl", "future_field": 123})
        assert cfg.hotkey == "left_ctrl"

    def test_round_trip_dict(self) -> None:
        cfg = Config(hotkey="capslock", log_level="DEBUG")
        data = cfg.to_dict()
        restored = Config.from_dict(data)
        assert restored.hotkey == "capslock"
        assert restored.log_level == "DEBUG"


class TestConfigStore:
    def test_load_missing_returns_defaults(self, tmp_path: Path) -> None:
        store = ConfigStore(tmp_path / "missing.json")
        cfg = store.load()
        assert isinstance(cfg, Config)
        assert cfg.hotkey == "right_ctrl"

    def test_save_and_load(self, tmp_path: Path) -> None:
        path = tmp_path / "config.json"
        store = ConfigStore(path)
        cfg = Config(hotkey="capslock", log_level="DEBUG")
        store.save(cfg)
        loaded = store.load()
        assert loaded.hotkey == "capslock"
        assert loaded.log_level == "DEBUG"

    def test_load_corrupt_falls_back_to_defaults(self, tmp_path: Path) -> None:
        path = tmp_path / "config.json"
        path.write_text("not json", encoding="utf-8")
        store = ConfigStore(path)
        cfg = store.load()
        assert cfg.hotkey == "right_ctrl"
        assert any(".json.bak." in p.name for p in tmp_path.iterdir())

    def test_save_invalid_config_raises(self, tmp_path: Path) -> None:
        path = tmp_path / "config.json"
        store = ConfigStore(path)
        cfg = Config(audio_max_duration_seconds=-1)
        with pytest.raises(ConfigStoreError, match="invalid"):
            store.save(cfg)

    def test_reset_removes_file(self, tmp_path: Path) -> None:
        path = tmp_path / "config.json"
        store = ConfigStore(path)
        store.save(Config(hotkey="x"))
        cfg = store.reset_to_defaults()
        assert not path.exists()
        assert cfg.hotkey == "right_ctrl"

    def test_save_is_atomic(self, tmp_path: Path) -> None:
        path = tmp_path / "config.json"
        store = ConfigStore(path)
        store.save(Config(hotkey="x"))
        # Temp file should not be left behind
        assert not any(p.suffix.startswith(".tmp") for p in tmp_path.iterdir())
