"""Lightweight Win32 focus control inspection."""

import ctypes
import sys
from ctypes import wintypes


def get_window_class_name(hwnd: int) -> str:
    """Return the class name of a window handle, or empty string on failure."""
    if sys.platform != "win32" or hwnd <= 0:
        return ""
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.restype = ctypes.c_int
    buffer = ctypes.create_unicode_buffer(256)
    if not user32.GetClassNameW(hwnd, buffer, len(buffer)):
        return ""
    return buffer.value
