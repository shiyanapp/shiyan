"""Real-time audio waveform display for the HUD."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget


class WaveformWidget(QWidget):
    """Draw a vertical-bar waveform from RMS amplitude history."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._data: list[float] = []
        self.setMinimumSize(200, 36)
        self.setMaximumHeight(44)

    def set_data(self, data: list[float]) -> None:
        """Update waveform data and trigger repaint."""
        self._data = data
        self.update()

    def paintEvent(self, event: object) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.rect()
        w, h = rect.width(), rect.height()

        # Background (transparent; HUD container supplies the dark fill)
        painter.fillRect(rect, QColor(0, 0, 0, 0))

        if not self._data:
            painter.end()
            return

        # Waveform bars
        pen = QPen(QColor(100, 200, 255, 220))
        pen.setWidth(2)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)

        n = len(self._data)
        bar_width = max(2, w / max(n, 1))
        center_y = h / 2
        max_display_h = h * 0.45

        for i, rms in enumerate(self._data):
            x = int(i * bar_width + bar_width / 2)
            bar_h = min(rms * h * 4, max_display_h)
            painter.drawLine(x, int(center_y - bar_h), x, int(center_y + bar_h))

        # Center line
        painter.setPen(QPen(QColor(255, 255, 255, 40), 1))
        painter.drawLine(0, int(center_y), w, int(center_y))

        painter.end()
