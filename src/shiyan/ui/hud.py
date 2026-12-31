"""Non-activating frameless HUD for recording feedback.

Visual design follows docs/HUD Design Mockup.png and docs/hud-design.md.
"""

import ctypes
import sys
from ctypes import wintypes
from typing import Any

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtGui import QGuiApplication, QMouseEvent, QScreen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from shiyan.ui.waveform_widget import WaveformWidget

_GWL_EXSTYLE = -20
_WS_EX_NOACTIVATE = 0x08000000
_WM_MOUSEACTIVATE = 0x0021
_MA_NOACTIVATE = 3

# Design tokens from mockup
_COLORS = {
    "idle": "#5c6b7a",      # neutral gray-blue
    "recording": "#e74c3c",  # soft red
    "processing": "#3498db", # blue
    "blocked": "#f39c12",    # amber
    "customizing": "#9b59b6",# purple
    "success": "#27ae60",    # green
    "error": "#e74c3c",      # red
}

_STATE_STYLES = {
    "idle": """
        background-color: rgba(44, 52, 64, 240);
        border-radius: 14px;
    """,
    "recording": """
        background-color: rgba(231, 76, 60, 220);
        border-radius: 14px;
    """,
    "processing": """
        background-color: rgba(52, 152, 219, 220);
        border-radius: 14px;
    """,
    "blocked": """
        background-color: rgba(243, 156, 18, 220);
        border-radius: 14px;
    """,
    "customizing": """
        background-color: rgba(155, 89, 182, 220);
        border-radius: 14px;
    """,
    "success": """
        background-color: rgba(39, 174, 96, 220);
        border-radius: 14px;
    """,
    "error": """
        background-color: rgba(231, 76, 60, 220);
        border-radius: 14px;
    """,
}


class NonActivatingHud(QWidget):
    """A small always-on-top HUD that must not take keyboard focus."""

    def __init__(self) -> None:
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._drag_offset: QPoint | None = None

        container = QWidget(self)
        container.setObjectName("hudContainer")
        self._container = container

        # Top row: icon + status + badge
        top_layout = QHBoxLayout()
        top_layout.setContentsMargins(10, 8, 10, 4)
        top_layout.setSpacing(6)

        self._icon_label = QLabel("🪶", container)
        self._icon_label.setStyleSheet("font-size: 16px; padding: 0;")
        top_layout.addWidget(self._icon_label)

        self._status_label = QLabel("拾言", container)
        self._status_label.setStyleSheet("color: white; font-size: 13px; font-weight: bold; padding: 0;")
        top_layout.addWidget(self._status_label, stretch=1)

        self._badge_label = QLabel("", container)
        self._badge_label.setStyleSheet(
            "color: white; font-size: 11px; padding: 2px 8px;"
            "background-color: rgba(255,255,255,60); border-radius: 8px;"
        )
        self._badge_label.setVisible(False)
        top_layout.addWidget(self._badge_label)

        # Subtitle row: hints
        self._hint_label = QLabel("", container)
        self._hint_label.setStyleSheet("color: rgba(255,255,255,180); font-size: 11px; padding: 0 10px;")
        self._hint_label.setVisible(False)

        # Waveform area
        self._waveform = WaveformWidget(container)
        self._waveform.setVisible(False)

        root_layout = QVBoxLayout(container)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(2)
        root_layout.addLayout(top_layout)
        root_layout.addWidget(self._hint_label)
        root_layout.addWidget(self._waveform)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(container)
        self.setFixedSize(360, 64)

        # Apply initial style
        self._apply_state_style("idle")

        # Recording pulse animation
        self._pulse_timer = QTimer(self)
        self._pulse_timer.timeout.connect(self._on_pulse)
        self._pulse_alpha = 0
        self._pulse_direction = 1
        self._is_recording = False

    # ---- Public API ----

    def set_status(self, text: str) -> None:
        self._status_label.setText(text)

    def set_hint(self, text: str) -> None:
        """Set secondary hint text below the main status."""
        self._hint_label.setText(text)
        self._hint_label.setVisible(bool(text))

    def set_badge(self, text: str) -> None:
        self._badge_label.setText(text)
        self._badge_label.setVisible(bool(text))

    def set_state_style(self, state: str) -> None:
        """Apply color scheme for the given state."""
        self._apply_state_style(state)

    def set_waveform(self, data: list[float]) -> None:
        """Update waveform display. Pass empty list to hide."""
        if data:
            self._waveform.setVisible(True)
            self._waveform.set_data(data)
            self.setFixedSize(360, 80)
        else:
            self._waveform.setVisible(False)
            self.setFixedSize(360, 64)

    def set_recording(self, active: bool) -> None:
        """Start or stop the recording pulse animation."""
        self._is_recording = active
        if active:
            self._pulse_timer.start(60)
        else:
            self._pulse_timer.stop()
            self._status_label.setStyleSheet("color: white; font-size: 13px; font-weight: bold; padding: 0;")

    def show_without_activating(self, screen: QScreen | None = None) -> None:
        """Position on the target screen and show without activating the HUD."""
        self._apply_windows_no_activate()
        self._move_to_screen(screen or QGuiApplication.primaryScreen())
        self.show()
        self.raise_()
        self._apply_windows_no_activate()

    # ---- Animation ----

    def _on_pulse(self) -> None:
        if not self._is_recording:
            return
        self._pulse_alpha += self._pulse_direction * 15
        if self._pulse_alpha >= 60:
            self._pulse_alpha = 60
            self._pulse_direction = -1
        elif self._pulse_alpha <= 0:
            self._pulse_alpha = 0
            self._pulse_direction = 1
        self._status_label.setStyleSheet(
            f"color: rgba(255,255,255,{200 + self._pulse_alpha // 3}); font-size: 13px; font-weight: bold; padding: 0;"
        )

    # ---- Styling ----

    def _apply_state_style(self, state: str) -> None:
        style = _STATE_STYLES.get(state, _STATE_STYLES["idle"])
        self._container.setStyleSheet(f"#hudContainer {{ {style} }}")

    # ---- Geometry & Window behavior ----

    def _move_to_screen(self, screen: QScreen | None) -> None:
        if screen is None:
            return
        geometry = screen.availableGeometry()
        x = geometry.x() + (geometry.width() - self.width()) // 2
        y = geometry.y() + geometry.height() - self.height() - 80
        self.move(x, y)

    def _apply_windows_no_activate(self) -> None:
        if sys.platform != "win32" or QGuiApplication.platformName() in {"offscreen", "minimal"}:
            return
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        get_style = user32.GetWindowLongW
        get_style.argtypes = [wintypes.HWND, ctypes.c_int]
        get_style.restype = ctypes.c_long
        set_style = user32.SetWindowLongW
        set_style.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
        set_style.restype = ctypes.c_long

        hwnd = wintypes.HWND(int(self.winId()))
        style = get_style(hwnd, _GWL_EXSTYLE)
        if style & _WS_EX_NOACTIVATE:
            return
        ctypes.set_last_error(0)
        set_style(hwnd, _GWL_EXSTYLE, style | _WS_EX_NOACTIVATE)
        error = ctypes.get_last_error()
        if error:
            raise OSError(error, "SetWindowLongW(WS_EX_NOACTIVATE) failed")

    def nativeEvent(self, event_type: Any, message: Any) -> Any:
        """Return MA_NOACTIVATE when Windows asks how a HUD click should activate it."""
        if sys.platform == "win32" and bytes(event_type) == b"windows_generic_MSG":
            win_message = wintypes.MSG.from_address(int(message))
            if win_message.message == _WM_MOUSEACTIVATE:
                return True, _MA_NOACTIVATE
        return super().nativeEvent(event_type, message)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() is Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() is Qt.MouseButton.LeftButton:
            self._drag_offset = None
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def closeEvent(self, event: Any) -> None:
        """Accept close without allowing focus activation."""
        self.hide()
        event.accept()
