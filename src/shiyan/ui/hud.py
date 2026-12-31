"""Non-activating frameless HUD for recording feedback."""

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
        container.setStyleSheet(
            "#hudContainer { background-color: rgba(32, 36, 44, 235);"
            " border-radius: 14px; }"
            "QLabel { color: white; padding: 4px 10px; font-size: 13px; }"
            "QLabel#badge { color: #64c8ff; font-size: 11px; padding: 2px 8px; }"
        )

        # Top row: status + badge
        top_layout = QHBoxLayout()
        top_layout.setContentsMargins(4, 4, 4, 0)
        top_layout.setSpacing(4)
        self._status_label = QLabel("拾言 · 等待录音", container)
        top_layout.addWidget(self._status_label, stretch=1)
        self._badge_label = QLabel("", container)
        self._badge_label.setObjectName("badge")
        top_layout.addWidget(self._badge_label)

        # Waveform area
        self._waveform = WaveformWidget(container)
        self._waveform.setVisible(False)

        root_layout = QVBoxLayout(container)
        root_layout.setContentsMargins(6, 6, 6, 6)
        root_layout.setSpacing(2)
        root_layout.addLayout(top_layout)
        root_layout.addWidget(self._waveform)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(container)
        self.setFixedSize(340, 72)

        # Recording pulse animation
        self._pulse_timer = QTimer(self)
        self._pulse_timer.timeout.connect(self._on_pulse)
        self._pulse_alpha = 0
        self._pulse_direction = 1
        self._is_recording = False

    # ---- Public API ----

    def set_status(self, text: str) -> None:
        self._status_label.setText(text)

    def set_badge(self, text: str) -> None:
        self._badge_label.setText(text)
        self._badge_label.setVisible(bool(text))

    def set_waveform(self, data: list[float]) -> None:
        """Update waveform display. Pass empty list to hide."""
        if data:
            self._waveform.setVisible(True)
            self._waveform.set_data(data)
            self.setFixedSize(340, 88)
        else:
            self._waveform.setVisible(False)
            self.setFixedSize(340, 72)

    def set_recording(self, active: bool) -> None:
        """Start or stop the recording pulse animation."""
        self._is_recording = active
        if active:
            self._pulse_timer.start(60)
        else:
            self._pulse_timer.stop()
            self._status_label.setStyleSheet("")

    def show_without_activating(self, screen: QScreen | None = None) -> None:
        """Position on the target screen and show without activating the HUD."""
        self._apply_windows_no_activate()
        self._move_to_screen(screen or QGuiApplication.primaryScreen())
        self.show()
        self.raise_()
        # Qt can recreate/apply styles during show; apply the extended style once more.
        self._apply_windows_no_activate()

    # ---- Animation ----

    def _on_pulse(self) -> None:
        if not self._is_recording:
            return
        self._pulse_alpha += self._pulse_direction * 15
        if self._pulse_alpha >= 80:
            self._pulse_alpha = 80
            self._pulse_direction = -1
        elif self._pulse_alpha <= 0:
            self._pulse_alpha = 0
            self._pulse_direction = 1
        color = f"rgba(100, 200, 255, {self._pulse_alpha})"
        self._status_label.setStyleSheet(
            f"color: white; padding: 4px 10px; font-size: 13px; background-color: {color}; border-radius: 6px;"
        )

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
        # Since the HUD never accepts focus, closing should be safe,
        # but we explicitly hide first to avoid any platform quirk.
        self.hide()
        event.accept()
