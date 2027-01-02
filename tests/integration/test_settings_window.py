"""Offscreen checks for the paper-style settings dialog."""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QFrame, QMessageBox, QScrollArea  # noqa: E402

from shiyan.storage.config import Config, ConfigStore  # noqa: E402
from shiyan.ui.settings_window import SettingsWindow  # noqa: E402


@pytest.fixture(scope="module")
def app() -> Iterator[QApplication]:
    application = QApplication.instance() or QApplication([])
    yield application


def _dialog(tmp_path: Path, config: Config | None = None) -> SettingsWindow:
    store = ConfigStore(tmp_path / "config.json")
    store.save(config or Config())
    return SettingsWindow(store.load(), store)


def test_cards_and_offline_badge_follow_config(app: QApplication, tmp_path: Path) -> None:
    dialog = _dialog(tmp_path)
    try:
        dialog.show()
        app.processEvents()
        assert len(dialog.findChildren(QFrame, "SettingsCard")) == 3
        scroll = dialog.findChild(QScrollArea)
        assert scroll is not None
        assert not scroll.verticalScrollBar().isVisible()
        assert not dialog._offline_badge.isVisible()
        dialog._offline_switch.setChecked(True)
        app.processEvents()
        assert dialog._offline_badge.isVisible()
        assert dialog._offline_switch.size().width() == 44
        assert dialog._offline_switch.size().height() == 24
    finally:
        dialog.close()


def test_history_toggle_controls_retention(app: QApplication, tmp_path: Path) -> None:
    dialog = _dialog(tmp_path)
    try:
        assert dialog._retention_row.isEnabled()
        dialog._history_switch.setChecked(False)
        assert not dialog._retention_row.isEnabled()
        assert not dialog._history_retention.spin.isEnabled()
        dialog._history_switch.setChecked(True)
        assert dialog._retention_row.isEnabled()
        assert dialog._history_retention.spin.isEnabled()
    finally:
        dialog.close()


def test_stepper_buttons_change_value(app: QApplication, tmp_path: Path) -> None:
    dialog = _dialog(tmp_path)
    try:
        assert dialog._queue_spin.value() == 3
        dialog._queue_spin.plus_button.click()
        assert dialog._queue_spin.value() == 4
        dialog._queue_spin.minus_button.click()
        assert dialog._queue_spin.value() == 3
    finally:
        dialog.close()


def test_save_persists_all_visible_settings(app: QApplication, tmp_path: Path) -> None:
    dialog = _dialog(tmp_path)
    try:
        dialog._audio_duration.setValue(600)
        dialog._queue_spin.setValue(7)
        dialog._history_switch.setChecked(False)
        dialog._history_retention.setValue(30)
        dialog._offline_switch.setChecked(True)
        dialog._on_save()
        saved = dialog._store.load()
        assert saved.audio_max_duration_seconds == 600
        assert saved.queue_max_unfinished == 7
        assert saved.history_enabled is False
        assert saved.history_retention_days == 30
        assert saved.strict_offline is True
    finally:
        dialog.close()


def test_reset_only_changes_disk_after_save(
    app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dialog = _dialog(tmp_path, Config(hotkey="left_ctrl", queue_max_unfinished=5))
    monkeypatch.setattr(
        QMessageBox,
        "question",
        lambda *args, **kwargs: QMessageBox.StandardButton.Yes,
    )
    try:
        dialog._on_reset()
        assert dialog._hotkey_combo.currentData() == "right_ctrl"
        # Cancel/reset alone must not touch the existing config file.
        assert dialog._store.load().hotkey == "left_ctrl"
        assert dialog._store.load().queue_max_unfinished == 5

        dialog._on_save()
        assert dialog._store.load().hotkey == "right_ctrl"
        assert dialog._store.load().queue_max_unfinished == 3
    finally:
        dialog.close()
