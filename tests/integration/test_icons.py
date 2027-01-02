"""Offscreen checks for brand icon loading."""

import os
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from shiyan.ui.icons import app_icon, branding_dir, logo_pixmap  # noqa: E402


@pytest.fixture(scope="module")
def app() -> Iterator[QApplication]:
    application = QApplication.instance() or QApplication([])
    yield application


def test_brand_assets_load(app: QApplication) -> None:
    assert branding_dir().is_dir()
    assert not app_icon().isNull()
    logo = logo_pixmap(24)
    assert not logo.isNull()
    assert logo.width() == 24
    assert logo.height() == 24


def test_hud_uses_brand_logo_for_idle_glyph(app: QApplication) -> None:
    from shiyan.ui.hud import NonActivatingHud

    hud = NonActivatingHud()
    try:
        hud.set_icon("🪶")
        assert hud._svg_logo.isValid()
        assert not hud._svg_logo.isHidden()
        hud.set_icon("🎙️")
        assert hud._icon_label.text() == "🎙️"
        assert hud._svg_logo.isHidden()
    finally:
        hud.close()


def test_frozen_branding_path_uses_internal_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    expected = tmp_path / "_internal" / "assets" / "branding"
    expected.mkdir(parents=True)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "Shiyan.exe"))
    assert branding_dir() == expected
