"""Non-activating frameless HUD for recording feedback."""

import ctypes
import sys
from ctypes import wintypes
from typing import Any

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QGuiApplication, QMouseEvent, QScreen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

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
            "QLabel { color: white; padding: 8px 14px; font-size: 14px; }"
        )
        layout = QHBoxLayout(container)
        layout.setContentsMargins(4, 4, 4, 4)
        self._status_label = QLabel("拾言 · 等待录音", container)
        layout.addWidget(self._status_label)

        root_layout = QHBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.addWidget(container)
        self.setFixedSize(320, 58)

    def set_status(self, text: str) -> None:
        self._status_label.setText(text)

    def show_without_activating(self, screen: QScreen | None = None) -> None:
        """Position on the target screen and show without activating the HUD."""
        self._apply_windows_no_activate()
        self._move_to_screen(screen or QGuiApplication.primaryScreen())
        self.show()
        self.raise_()
        # Qt can recreate/apply styles during show; apply the extended style once more.
        self._apply_windows_no_activate()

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
