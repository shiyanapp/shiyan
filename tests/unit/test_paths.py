"""Tests for per-user application paths."""

from pathlib import Path

import pytest

from shiyan.storage.paths import AppPaths


def test_data_dir_override(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SHIYAN_DATA_DIR", str(tmp_path / "custom"))

    paths = AppPaths.from_default()

    assert paths.root == tmp_path / "custom"
    assert paths.config_file == paths.root / "config.json"
    assert paths.history_file == paths.root / "history.sqlite"


def test_ensure_writable_creates_directories_and_cleans_probe(tmp_path: Path) -> None:
    paths = AppPaths.from_default()
    paths = AppPaths(
        root=tmp_path / "data",
        config_file=tmp_path / "data" / "config.json",
        history_file=tmp_path / "data" / "history.sqlite",
        recordings_dir=tmp_path / "data" / "recordings",
        models_dir=tmp_path / "data" / "models",
        logs_dir=tmp_path / "data" / "logs",
    )

    paths.ensure_writable()
    paths.ensure_writable()

    assert paths.recordings_dir.is_dir()
    assert paths.models_dir.is_dir()
    assert paths.logs_dir.is_dir()
    assert not list(paths.root.glob(".write-test-*"))
