"""Non-activating frameless HUD for recording feedback."""

import ctypes
import sys
from ctypes import wintypes
from typing import Any

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtGui import QGuiApplication, QMouseEvent, QScreen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from shiyan.ui.icons import app_icon, logo_pixmap
from shiyan.ui.waveform_widget import WaveformWidget

_GWL_EXSTYLE = -20
_WS_EX_NOACTIVATE = 0x08000000
_WM_MOUSEACTIVATE = 0x0021
_MA_NOACTIVATE = 3

# Recording deliberately shares the neutral HUD surface. State is communicated
# through content, not by recolouring the entire floating window.
_STATE_STYLES = {
    "idle": "background-color: rgba(35, 42, 51, 245);",
    "recording": "background-color: rgba(35, 42, 51, 245);",
    "processing": "background-color: rgba(52, 152, 219, 220);",
    "blocked": "background-color: rgba(243, 156, 18, 220);",
    "customizing": "background-color: rgba(155, 89, 182, 220);",
    "success": "background-color: rgba(39, 174, 96, 220);",
    "error": "background-color: rgba(231, 76, 60, 220);",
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
        self.setWindowIcon(app_icon())
        self._drag_offset: QPoint | None = None
        self._state_name = "idle"
        self._hovered = False

        container = QWidget(self)
        container.setObjectName("hudContainer")
        self._container = container
        container.setStyleSheet("""
            #hudContainer { background: rgba(35, 42, 51, 245); border: 1px solid rgba(255,255,255,18); border-radius: 18px; }
            QLabel { background: transparent; }
            QLabel#hudIcon { color: #ffffff; font-size: 18px; padding: 0; }
            QLabel#hudStatus { color: #ffffff; font-size: 17px; font-weight: 650; padding: 0; }
            QLabel#hudHint { color: rgba(255,255,255,190); font-size: 13px; padding: 0; }
            QLabel#hudBadge { color: #ffffff; font-size: 11px; padding: 0; background: rgba(255,255,255,50); border-radius: 16px; }
        """)

        self._content_row = QWidget(container)
        top_layout = QHBoxLayout(self._content_row)
        top_layout.setContentsMargins(16, 0, 16, 0)
        top_layout.setSpacing(8)

        self._logo_pixmap = logo_pixmap(24)
        self._icon_label = QLabel(self._content_row)
        self._icon_label.setObjectName("hudIcon")
        self._icon_label.setFixedWidth(24)
        self._icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if self._logo_pixmap.isNull():
            self._icon_label.setText("🪶")
        else:
            self._icon_label.setPixmap(self._logo_pixmap)
        top_layout.addWidget(self._icon_label)

        self._status_label = QLabel("拾言", self._content_row)
        self._status_label.setObjectName("hudStatus")
        top_layout.addWidget(self._status_label)

        self._hint_label = QLabel("", self._content_row)
        self._hint_label.setObjectName("hudHint")
        top_layout.addWidget(self._hint_label, stretch=1)

        self._badge_label = QLabel("", self._content_row)
        self._badge_label.setObjectName("hudBadge")
        self._badge_label.setFixedSize(32, 32)
        self._badge_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._badge_label.setVisible(False)
        top_layout.addWidget(self._badge_label)

        self._waveform = WaveformWidget(self._content_row)
        self._waveform.setVisible(False)
        self._waveform.setFixedWidth(60)
        top_layout.addWidget(self._waveform)

        # Hide waveform entirely per user request
        self._waveform.hide()

        root_layout = QVBoxLayout(container)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        root_layout.addWidget(self._content_row)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(container)
        self.setFixedSize(156, 58)
        self._content_row.setFixedHeight(58)
        self.setMouseTracking(True)

        self._apply_state_style("idle")
        self._pulse_timer = QTimer(self)
        self._pulse_timer.timeout.connect(self._on_pulse)
        self._pulse_alpha = 0
        self._pulse_direction = 1
        self._is_recording = False

    # ---- Public API ----

    def set_status(self, text: str) -> None:
        self._status_label.setText(text)

    def set_icon(self, emoji: str) -> None:
        """Set the leading status icon; use the brand logo for the idle glyph."""
        self._icon_label.clear()
        if emoji == "🪶" and not self._logo_pixmap.isNull():
            self._icon_label.setPixmap(self._logo_pixmap)
        else:
            self._icon_label.setText(emoji)

    def set_hint(self, text: str) -> None:
        self._hint_label.setText(text)
        self._update_presentation()

    def set_badge(self, text: str) -> None:
        self._badge_label.setText(text)
        self._update_presentation()

    def set_state_style(self, state: str) -> None:
        self._state_name = state
        self._apply_state_style(state)
        self._update_presentation()

    def set_waveform(self, data: list[float]) -> None:
        # Waveform is disabled; presentation is controlled by state and hover.
        return

    def set_recording(self, active: bool) -> None:
        self._is_recording = active
        if active:
            self._pulse_timer.start(80)
        else:
            self._pulse_timer.stop()
            self._status_label.setStyleSheet("")

    def show_without_activating(self, screen: QScreen | None = None) -> None:
        self._apply_windows_no_activate()
        self._move_to_screen(screen or QGuiApplication.primaryScreen())
        self.show()
        self.raise_()
        self._apply_windows_no_activate()

    def _on_pulse(self) -> None:
        if not self._is_recording:
            return
        self._pulse_alpha += self._pulse_direction * 12
        if self._pulse_alpha >= 48:
            self._pulse_alpha = 48
            self._pulse_direction = -1
        elif self._pulse_alpha <= 0:
            self._pulse_alpha = 0
            self._pulse_direction = 1

    def _update_presentation(self) -> None:
        """Collapse Idle/Recording unless hovered; keep alerts fully visible."""
        compact = self._state_name in {"idle", "recording"} and not self._hovered
        self._hint_label.setVisible(bool(self._hint_label.text()) and not compact)
        self._badge_label.setVisible(bool(self._badge_label.text()) and not compact)

        width = 156 if compact else 420
        if width != self.width():
            # Keep the left edge stable and expand to the right only.
            new_x = self.x()
            screen = self.screen()
            if screen is not None:
                bounds = screen.availableGeometry()
                new_x = max(bounds.left(), min(new_x, bounds.right() - width + 1))
            self.setFixedSize(width, 58)
            self.move(new_x, self.y())

    def _set_hovered(self, hovered: bool) -> None:
        if self._hovered == hovered:
            return
        self._hovered = hovered
        self._update_presentation()

    def enterEvent(self, event: Any) -> None:
        self._set_hovered(True)
        super().enterEvent(event)

    def leaveEvent(self, event: Any) -> None:
        self._set_hovered(False)
        super().leaveEvent(event)

    def _apply_state_style(self, state: str) -> None:
        style = _STATE_STYLES.get(state, _STATE_STYLES["idle"])
        self._container.setStyleSheet(f"""
            #hudContainer {{ {style} border: 1px solid rgba(255,255,255,18); border-radius: 18px; }}
            #hudContainer QLabel {{ background: transparent; }}
            #hudContainer QLabel#hudIcon {{ color: #ffffff; font-size: 18px; padding: 0; }}
            #hudContainer QLabel#hudStatus {{ color: #ffffff; font-size: 17px; font-weight: 650; padding: 0; }}
            #hudContainer QLabel#hudHint {{ color: rgba(255,255,255,190); font-size: 13px; padding: 0; }}
            #hudContainer QLabel#hudBadge {{ color: #ffffff; font-size: 11px; padding: 3px 9px; background: rgba(255,255,255,35); border-radius: 10px; }}
        """)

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
        self.hide()
        event.accept()
