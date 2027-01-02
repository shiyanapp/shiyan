"""Load Shiyan brand icons in development and frozen distributions."""

import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QWidget


def branding_dir() -> Path:
    """Resolve the branding directory next to the app or project sources."""
    if getattr(sys, "frozen", False):
        executable_dir = Path(sys.executable).resolve().parent
        for candidate in (
            executable_dir / "assets" / "branding",
            executable_dir / "_internal" / "assets" / "branding",
        ):
            if candidate.is_dir():
                return candidate
        return executable_dir / "_internal" / "assets" / "branding"
    return Path(__file__).resolve().parents[3] / "assets" / "branding"


def app_icon() -> QIcon:
    """Return the main application icon, or a null icon if assets are missing."""
    return QIcon(str(branding_dir() / "shiyan-logo-256.png"))


def logo_pixmap(size: int = 32) -> QPixmap:
    """Return the light-on-dark brand logo scaled for inline HUD use."""
    directory = branding_dir()
    pixmap = QPixmap(str(directory / "shiyan-logo-light-64.png"))
    if pixmap.isNull():
        pixmap = QPixmap(str(directory / "shiyan-logo-64.png"))
    if pixmap.isNull():
        return pixmap
    return pixmap.scaled(
        size,
        size,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )


class SvgLogoWidget(QWidget):
    """Render the small brand mark directly from SVG at any DPI."""

    def __init__(self, size: int = 24, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._renderer = QSvgRenderer(str(branding_dir() / "shiyan-logo-small.svg"))
        self.setFixedSize(size, size)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

    def isValid(self) -> bool:
        return self._renderer.isValid()

    def paintEvent(self, event: object) -> None:
        if not self._renderer.isValid():
            return
        painter = QPainter(self)
        try:
            self._renderer.render(painter, self.rect())
        finally:
            painter.end()
