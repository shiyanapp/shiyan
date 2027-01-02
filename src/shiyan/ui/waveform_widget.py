"""Four-bar listening pulse used by the paper-style HUD."""

import math

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget


class WaveformWidget(QWidget):
    """Draw four restrained cinnabar/ochre bars with staggered pulse phases."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(30, 16)
        self._active = False
        self._phase = 0.0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._advance)
        self._timer.setInterval(90)

    def set_active(self, active: bool) -> None:
        if self._active == active:
            return
        self._active = active
        if active:
            self._timer.start()
        else:
            self._timer.stop()
            self._phase = 0.0
        self.update()

    def _advance(self) -> None:
        self._phase = (self._phase + 0.22) % (2 * math.pi)
        self.update()

    def paintEvent(self, event: object) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)

        base_heights = (6, 13, 9, 14)
        colors = ("#b88d48", "#b83b2a", "#b88d48", "#b83b2a")
        center_y = self.height() / 2
        for index, (base, color) in enumerate(zip(base_heights, colors, strict=True)):
            if self._active:
                factor = 0.60 + 0.40 * (0.5 + 0.5 * math.sin(self._phase + index * 0.9))
                opacity = 0.78 + 0.22 * factor
            else:
                factor = 0.60
                opacity = 0.75
            height = max(3.0, base * factor)
            painter.setBrush(QColor(color))
            painter.setOpacity(opacity)
            x = index * 8 + 1
            painter.drawRoundedRect(x, center_y - height / 2, 2.5, height, 1.25, 1.25)
        painter.end()
