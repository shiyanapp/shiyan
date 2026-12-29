"""Win32 foreground-window capture and conservative target validation."""

import ctypes
import sys
from ctypes import wintypes
from enum import StrEnum
from typing import Any

import psutil

from shiyan.core.models import TargetSnapshot, utc_now


class _GUITHREADINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("hwndActive", wintypes.HWND),
        ("hwndFocus", wintypes.HWND),
        ("hwndCapture", wintypes.HWND),
        ("hwndMenuOwner", wintypes.HWND),
        ("hwndMoveSize", wintypes.HWND),
        ("hwndCaret", wintypes.HWND),
        ("rcCaret", wintypes.RECT),
    ]


class TargetValidation(StrEnum):
    SAFE = "safe"
    TARGET_CLOSED = "target_closed"
    TARGET_CHANGED = "target_changed"
    PID_MISMATCH = "pid_mismatch"
    FOCUS_CHANGED = "focus_changed"
    FOCUS_UNKNOWN = "focus_unknown"


def validate_target_snapshot(
    expected: TargetSnapshot,
    current: TargetSnapshot,
    *,
    target_exists: bool = True,
) -> TargetValidation:
    """Compare snapshots without logging titles or accessing clipboard contents."""
    if not target_exists:
        return TargetValidation.TARGET_CLOSED
    if expected.hwnd != current.hwnd:
        return TargetValidation.TARGET_CHANGED
    if expected.pid != current.pid:
        return TargetValidation.PID_MISMATCH
    if expected.focused_hwnd is not None:
        if current.focused_hwnd is None:
            return TargetValidation.FOCUS_UNKNOWN
        if expected.focused_hwnd != current.focused_hwnd:
            return TargetValidation.FOCUS_CHANGED
    return TargetValidation.SAFE


def selection_is_unchanged(expected: str | None, current: str | None) -> bool:
    """Require an exact selection match for instruction mode."""
    return bool(expected) and current == expected


class WindowInspector:
    """Capture only lightweight Win32 metadata; expensive UIA belongs to other adapters."""

    def __init__(self) -> None:
        self._user32: Any = (
            ctypes.WinDLL("user32", use_last_error=True) if sys.platform == "win32" else None
        )
        if sys.platform == "win32":
            self._configure_apis()

    def _configure_apis(self) -> None:
        self._user32.GetForegroundWindow.restype = wintypes.HWND
        self._user32.IsWindow.argtypes = [wintypes.HWND]
        self._user32.IsWindow.restype = wintypes.BOOL
        self._user32.GetWindowThreadProcessId.argtypes = [
            wintypes.HWND,
            ctypes.POINTER(wintypes.DWORD),
        ]
        self._user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        self._user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        self._user32.GetWindowTextLengthW.restype = ctypes.c_int
        self._user32.GetWindowTextW.argtypes = [
            wintypes.HWND,
            wintypes.LPWSTR,
            ctypes.c_int,
        ]
        self._user32.GetWindowTextW.restype = ctypes.c_int
        self._user32.GetGUIThreadInfo.argtypes = [
            wintypes.DWORD,
            ctypes.POINTER(_GUITHREADINFO),
        ]
        self._user32.GetGUIThreadInfo.restype = wintypes.BOOL

    def capture(self) -> TargetSnapshot:
        if sys.platform != "win32":
            raise RuntimeError("WindowInspector is only available on Windows")
        hwnd = int(self._user32.GetForegroundWindow())
        if not hwnd:
            raise RuntimeError("no foreground window is available")
        return self._capture_hwnd(hwnd)

    def validate(self, expected: TargetSnapshot) -> TargetValidation:
        if not self._user32.IsWindow(expected.hwnd):
            return TargetValidation.TARGET_CLOSED
        current = self.capture()
        return validate_target_snapshot(expected, current)

    def _capture_hwnd(self, hwnd: int) -> TargetSnapshot:
        pid = wintypes.DWORD()
        thread_id = int(self._user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid)))
        if not thread_id or not pid.value:
            raise ctypes.WinError(ctypes.get_last_error())

        title_length = int(self._user32.GetWindowTextLengthW(hwnd))
        title_buffer = ctypes.create_unicode_buffer(title_length + 1)
        self._user32.GetWindowTextW(hwnd, title_buffer, len(title_buffer))

        try:
            process_name = psutil.Process(int(pid.value)).name()
        except psutil.Error:
            process_name = ""

        focus = self._focused_hwnd(thread_id)
        return TargetSnapshot(
            hwnd=hwnd,
            pid=int(pid.value),
            focused_hwnd=focus,
            captured_at=utc_now(),
            process_name=process_name,
            window_title=title_buffer.value,
        )

    def _focused_hwnd(self, thread_id: int) -> int | None:
        info = _GUITHREADINFO()
        info.cbSize = ctypes.sizeof(info)
        if not self._user32.GetGUIThreadInfo(thread_id, ctypes.byref(info)):
            return None
        return int(info.hwndFocus) if info.hwndFocus else None
