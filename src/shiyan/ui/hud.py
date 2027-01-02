"""Non-activating paper-style HUD for recording feedback."""

import ctypes
import sys
from ctypes import wintypes
from typing import Any

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QMouseEvent, QPainter, QScreen
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from shiyan.ui.icons import SvgLogoWidget, app_icon
from shiyan.ui.waveform_widget import WaveformWidget

_GWL_EXSTYLE = -20
_WS_EX_NOACTIVATE = 0x08000000
_WM_MOUSEACTIVATE = 0x0021
_MA_NOACTIVATE = 3

# Visual capsule is 44px; the transparent outer window reserves shadow margins.
_CAPSULE_HEIGHT = 44
_SHADOW_MARGIN = 12

_STATE_STYLES = {
    "idle": (
        "rgba(250, 246, 238, 235)",
        "rgba(138, 101, 75, 66)",
        "#6e6359",
        "#6e6359",
    ),
    "recording": (
        "rgba(250, 246, 238, 235)",
        "rgba(138, 101, 75, 66)",
        "#6e6359",
        "#6e6359",
    ),
    "processing": (
        "rgba(250, 246, 238, 235)",
        "rgba(138, 101, 75, 66)",
        "#526b7a",
        "#6e6359",
    ),
    "blocked": (
        "rgba(250, 241, 220, 240)",
        "rgba(184, 141, 72, 110)",
        "#8a5a12",
        "#806c50",
    ),
    "customizing": (
        "rgba(246, 240, 248, 240)",
        "rgba(155, 89, 182, 90)",
        "#765187",
        "#6e6359",
    ),
    "success": (
        "rgba(239, 247, 235, 240)",
        "rgba(46, 125, 69, 90)",
        "#2e7d45",
        "#5c705e",
    ),
    "error": (
        "rgba(250, 236, 231, 240)",
        "rgba(184, 59, 42, 90)",
        "#b83b2a",
        "#80655e",
    ),
}


class NonActivatingHud(QWidget):
    """A compact, non-activating HUD with a frosted-paper visual style."""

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
        self._content_width = 0

        container = QWidget(self)
        container.setObjectName("hudContainer")
        self._container = container

        top_layout = QHBoxLayout(container)
        top_layout.setContentsMargins(12, 0, 16, 0)
        top_layout.setSpacing(10)
        self._top_layout = top_layout

        self._svg_logo = SvgLogoWidget(24, container)
        top_layout.addWidget(self._svg_logo)

        self._icon_label = QLabel(container)
        self._icon_label.setObjectName("hudIcon")
        self._icon_label.setFixedWidth(24)
        self._icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._icon_label.setVisible(False)
        top_layout.addWidget(self._icon_label)

        self._brand_label = QLabel("拾言", container)
        self._brand_label.setObjectName("hudBrand")
        brand_font = QFont()
        brand_font.setFamilies(
            ["Noto Serif CJK SC", "Source Han Serif SC", "Songti SC", "SimSun", "serif"]
        )
        brand_font.setPointSize(14)
        brand_font.setBold(True)
        brand_font.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 114)
        self._brand_label.setFont(brand_font)
        # QLabel's sizeHint may not include letter spacing; prevent CJK clipping.
        self._brand_label.setMinimumWidth(
            self._brand_label.fontMetrics().horizontalAdvance("拾言") + 8
        )
        top_layout.addWidget(self._brand_label)

        self._divider = QFrame(container)
        self._divider.setObjectName("hudDivider")
        self._divider.setFixedSize(1, 14)
        self._divider.setVisible(False)
        top_layout.addWidget(self._divider)

        self._waveform = WaveformWidget(container)
        self._waveform.setVisible(False)
        top_layout.addWidget(self._waveform)

        self._status_label = QLabel("", container)
        self._status_label.setObjectName("hudStatus")
        status_font = QFont()
        status_font.setPointSize(11)
        status_font.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 104)
        self._status_label.setFont(status_font)
        top_layout.addWidget(self._status_label)

        self._hint_label = QLabel("", container)
        self._hint_label.setObjectName("hudHint")
        hint_font = QFont()
        hint_font.setPointSize(11)
        self._hint_label.setFont(hint_font)
        top_layout.addWidget(self._hint_label, stretch=1)

        self._badge_label = QLabel("", container)
        self._badge_label.setObjectName("hudBadge")
        self._badge_label.setFixedSize(28, 28)
        self._badge_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._badge_label.setVisible(False)
        top_layout.addWidget(self._badge_label)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(_SHADOW_MARGIN, _SHADOW_MARGIN, _SHADOW_MARGIN, _SHADOW_MARGIN)
        outer.setSpacing(0)
        outer.addWidget(container)

        self.setMouseTracking(True)
        self._apply_state_style("idle")
        self._update_presentation()

    # ---- Public API ----

    def set_status(self, text: str) -> None:
        self._status_label.setText(text)
        self._status_label.setMinimumWidth(
            self._status_label.fontMetrics().horizontalAdvance(text) + 6 if text else 0
        )
        self._update_presentation()

    def set_icon(self, emoji: str) -> None:
        """Show the SVG brand mark for the idle glyph, or a status emoji."""
        use_logo = emoji == "🪶"
        self._svg_logo.setVisible(use_logo)
        self._icon_label.setVisible(not use_logo)
        if not use_logo:
            self._icon_label.setText(emoji)
        self._update_presentation()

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
        # Listening animation is state-driven; no external PCM data is required.
        return

    def set_recording(self, active: bool) -> None:
        self._waveform.set_active(active)
        self._update_presentation()

    def show_without_activating(self, screen: QScreen | None = None) -> None:
        self._apply_windows_no_activate()
        self._move_to_screen(screen or QGuiApplication.primaryScreen())
        self.show()
        self.raise_()
        self._apply_windows_no_activate()

    # ---- Presentation ----

    def _update_presentation(self) -> None:
        recording = self._state_name == "recording"
        compact = self._state_name in {"idle", "recording"} and not self._hovered
        self._hint_label.setVisible(bool(self._hint_label.text()) and not compact)
        self._badge_label.setVisible(bool(self._badge_label.text()) and not compact)
        self._divider.setVisible(recording)
        self._waveform.setVisible(recording)
        self._status_label.setVisible(bool(self._status_label.text()))

        width = self._natural_width()
        if width == self._content_width:
            return
        self._content_width = width
        self.setFixedSize(width + 2 * _SHADOW_MARGIN, _CAPSULE_HEIGHT + 2 * _SHADOW_MARGIN)

        # Keep the left edge stable and expand to the right only.
        new_x = self.x()
        screen = self.screen()
        if screen is not None:
            bounds = screen.availableGeometry()
            new_x = max(bounds.left(), min(new_x, bounds.right() - self.width() + 1))
        self.move(new_x, self.y())

    def _natural_width(self) -> int:
        widgets = (
            self._svg_logo,
            self._icon_label,
            self._brand_label,
            self._divider,
            self._waveform,
            self._status_label,
            self._hint_label,
            self._badge_label,
        )
        visible = [widget for widget in widgets if not widget.isHidden()]
        margins = self._top_layout.contentsMargins()
        width = margins.left() + margins.right()
        width += sum(max(0, widget.sizeHint().width(), widget.minimumWidth()) for widget in visible)
        width += self._top_layout.spacing() * max(0, len(visible) - 1)
        return max(88, width)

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
        background, border, status_color, hint_color = _STATE_STYLES.get(
            state, _STATE_STYLES["idle"]
        )
        self._container.setStyleSheet(f"""
            #hudContainer {{
                background: {background};
                border: 1px solid {border};
                border-radius: 22px;
            }}
            #hudContainer QLabel {{ background: transparent; }}
            #hudContainer QLabel#hudIcon {{
                color: #292522; font-size: 18px; padding: 0;
            }}
            #hudContainer QLabel#hudBrand {{
                color: #292522; padding: 0;
            }}
            #hudContainer QLabel#hudStatus {{
                color: {status_color}; padding: 0;
            }}
            #hudContainer QLabel#hudHint {{
                color: {hint_color}; padding: 0;
            }}
            #hudContainer QLabel#hudBadge {{
                color: #292522; font-size: 11px; padding: 0;
                background: rgba(242, 236, 224, 220);
                border: 1px solid rgba(138, 101, 75, 50);
                border-radius: 14px;
            }}
            #hudContainer QFrame#hudDivider {{
                background: rgba(110, 79, 58, 56); border: 0;
            }}
        """)

    def paintEvent(self, event: Any) -> None:
        """Paint a bounded shadow without QGraphicsEffect layered-window issues."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        capsule = self._container.geometry()
        # Concentric translucent capsules approximate a soft shadow. All pixels
        # stay inside the outer widget, so Windows never receives a negative
        # dirty rectangle while updating the layered window.
        for step in range(10, 0, -1):
            expansion = (11 - step) * 0.65
            shadow_rect = capsule.adjusted(-expansion, -expansion + 4, expansion, expansion + 4)
            painter.setBrush(QColor(41, 37, 34, 2 + step))
            painter.drawRoundedRect(shadow_rect, 22 + expansion, 22 + expansion)
        painter.end()
        super().paintEvent(event)

    # ---- Geometry and native Windows behavior ----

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
        self._waveform.set_active(False)
        self.hide()
        event.accept()
