"""Offscreen checks for HUD flags and screen-relative placement."""

import os
from collections.abc import Iterator

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from shiyan.ui.hud import NonActivatingHud  # noqa: E402


@pytest.fixture(scope="module")
def app() -> Iterator[QApplication]:
    application = QApplication.instance() or QApplication([])
    yield application


def test_hud_flags_and_placement(app: QApplication) -> None:
    hud = NonActivatingHud()
    try:
        hud.show_without_activating()
        app.processEvents()

        assert hud.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus
        assert hud.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        if QGuiApplication.platformName() not in {"offscreen", "minimal"}:
            assert not hud.isActiveWindow()
        screen = QGuiApplication.primaryScreen()
        assert screen is not None
        assert screen.availableGeometry().contains(hud.frameGeometry().center())
    finally:
        hud.close()


def test_idle_collapses_and_expands_on_hover(app: QApplication) -> None:
    hud = NonActivatingHud()
    try:
        hud.set_hint("按住或双击右 Ctrl 开始说话")
        hud.set_state_style("idle")
        hud.show_without_activating()
        app.processEvents()

        assert hud.width() < 200
        assert not hud._hint_label.isVisible()

        left_before_hover = hud.x()
        hud._set_hovered(True)
        app.processEvents()
        assert hud.x() == left_before_hover
        assert hud.width() >= 400
        assert hud._hint_label.isVisible()

        hud._set_hovered(False)
        app.processEvents()
        assert hud.width() < 200
        assert not hud._hint_label.isVisible()
    finally:
        hud.close()


def test_recording_hides_duration_until_hover(app: QApplication) -> None:
    hud = NonActivatingHud()
    try:
        hud.set_hint("松开右 Ctrl 结束 · Esc 取消")
        hud.set_badge("1.2")
        hud.set_state_style("recording")
        hud.show_without_activating()
        app.processEvents()

        assert hud.width() == 156
        assert not hud._hint_label.isVisible()
        assert not hud._badge_label.isVisible()

        left_before_hover = hud.x()
        hud._set_hovered(True)
        app.processEvents()
        assert hud.x() == left_before_hover
        assert hud._hint_label.isVisible()
        assert hud._badge_label.isVisible()
    finally:
        hud.close()


def test_processing_remains_expanded_without_hover(app: QApplication) -> None:
    hud = NonActivatingHud()
    try:
        hud.set_hint("语音识别中...")
        hud.set_badge("2")
        hud.set_state_style("processing")
        hud.show_without_activating()
        app.processEvents()

        assert hud.width() >= 400
        assert hud._hint_label.isVisible()
        assert hud._badge_label.isVisible()
    finally:
        hud.close()
