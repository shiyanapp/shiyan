"""Targeted native-edit message injection without synthesizing global keyboard input."""

import ctypes
import sys
from ctypes import wintypes
from typing import Any

_WM_PASTE = 0x0302
_EM_REPLACESEL = 0x00C2
_SMTO_ABORTIFHUNG = 0x0002
_NATIVE_EDIT_CLASSES = frozenset(
    {"edit", "richedit20w", "richedit50w", "richeditd2dpt", "scintilla"}
)


def is_native_edit_class(class_name: str) -> bool:
    normalized = class_name.lower()
    return normalized in _NATIVE_EDIT_CLASSES or ".edit." in normalized


class NativeMessageInjectionError(RuntimeError):
    pass


class NativeEditInjector:
    """Limited adapter for native EDIT-like controls; never a universal fallback."""

    def __init__(self) -> None:
        if sys.platform != "win32":
            raise RuntimeError("NativeEditInjector is only available on Windows")
        self._user32: Any = ctypes.WinDLL("user32", use_last_error=True)
        self._user32.SendMessageTimeoutW.argtypes = [
            wintypes.HWND,
            wintypes.UINT,
            wintypes.WPARAM,
            wintypes.LPARAM,
            wintypes.UINT,
            wintypes.UINT,
            ctypes.POINTER(ctypes.c_size_t),
        ]
        self._user32.SendMessageTimeoutW.restype = ctypes.c_ssize_t
        self._user32.IsWindow.argtypes = [wintypes.HWND]
        self._user32.IsWindow.restype = wintypes.BOOL
        self._user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        self._user32.GetClassNameW.restype = ctypes.c_int

    def paste(self, control_hwnd: int) -> None:
        """Ask a supported native edit to paste; WM_PASTE compatibility remains experimental."""
        self._require_supported(control_hwnd)
        self._send(control_hwnd, _WM_PASTE, 0, 0)

    def replace_selection(self, control_hwnd: int, text: str) -> None:
        """Insert at the caret or replace only the current selection in a native edit."""
        buffer = ctypes.c_wchar_p(text)
        address = ctypes.cast(buffer, ctypes.c_void_p).value
        if address is None:
            raise NativeMessageInjectionError("could not allocate native text buffer")
        self._require_supported(control_hwnd)
        self._send(control_hwnd, _EM_REPLACESEL, 0, address)

    def _require_supported(self, hwnd: int) -> None:
        buffer = ctypes.create_unicode_buffer(256)
        if not self._user32.GetClassNameW(hwnd, buffer, len(buffer)):
            raise NativeMessageInjectionError("could not read target control class")
        if not is_native_edit_class(buffer.value):
            raise NativeMessageInjectionError(f"unsupported native control class: {buffer.value}")

    def _send(self, hwnd: int, message: int, wparam: int, lparam: int) -> None:
        if not self._user32.IsWindow(hwnd):
            raise NativeMessageInjectionError("target control is not a valid window")
        result = ctypes.c_size_t()
        ctypes.set_last_error(0)
        sent = self._user32.SendMessageTimeoutW(
            hwnd,
            message,
            wparam,
            lparam,
            _SMTO_ABORTIFHUNG,
            1000,
            ctypes.byref(result),
        )
        if not sent:
            error = ctypes.get_last_error()
            if error == 0:
                raise TimeoutError("native control did not answer within 1000ms")
            raise NativeMessageInjectionError(ctypes.WinError(error))
