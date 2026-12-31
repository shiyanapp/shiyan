"""Static sound bar display for the HUD (simplified per design mockup)."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget


class WaveformWidget(QWidget):
    """Draw a static vertical-bar sound indicator.

    Per the design mockup, this is a fixed-height decorative bar,
    not a real-time amplitude visualizer.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._data: list[float] = []
        self.setMinimumSize(200, 20)
        self.setMaximumHeight(24)

    def set_data(self, data: list[float]) -> None:
        """Update bar heights and trigger repaint."""
        self._data = data
        self.update()

    def paintEvent(self, event: object) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.rect()
        w, h = rect.width(), rect.height()

        if not self._data:
            painter.end()
            return

        # Static sound bars (white on colored background)
        pen = QPen(QColor(255, 255, 255, 180))
        pen.setWidth(2)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)

        n = len(self._data)
        bar_width = max(3, w / max(n, 1))
        center_y = h / 2
        max_display_h = h * 0.35

        for i, height in enumerate(self._data):
            x = int(i * bar_width + bar_width / 2)
            bar_h = min(height * h, max_display_h)
            painter.drawLine(x, int(center_y - bar_h), x, int(center_y + bar_h))

        painter.end()
