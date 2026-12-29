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
