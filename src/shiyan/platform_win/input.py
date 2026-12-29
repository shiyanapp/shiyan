"""Small, marked SendInput adapter used by the injector."""

import ctypes
import sys
import time
from collections.abc import Callable
from ctypes import wintypes
from dataclasses import dataclass
from typing import Any

_INPUT_KEYBOARD = 1
_KEYEVENTF_EXTENDEDKEY = 0x0001
_KEYEVENTF_KEYUP = 0x0002
_KEYEVENTF_SCANCODE = 0x0008
_VK_SHIFT = 0x10
_VK_CONTROL = 0x11
_VK_MENU = 0x12
_VK_INSERT = 0x2D
_VK_LWIN = 0x5B
_VK_RWIN = 0x5C
_MODIFIER_KEYS = (_VK_SHIFT, _VK_CONTROL, _VK_MENU, _VK_LWIN, _VK_RWIN)


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT), ("hi", _HARDWAREINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("union", _INPUT_UNION)]


class ModifierGuard:
    """Wait for physical modifiers instead of synthesizing potentially harmful keyups."""

    def __init__(self, is_pressed: Callable[[int], bool] | None = None) -> None:
        if is_pressed is not None:
            self._is_pressed = is_pressed
        elif sys.platform == "win32":
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
            user32.GetAsyncKeyState.restype = ctypes.c_short
            self._is_pressed = lambda key: bool(user32.GetAsyncKeyState(key) & 0x8000)
        else:
            raise RuntimeError("ModifierGuard is only available on Windows")

    def modifiers_are_clear(self) -> bool:
        return not any(self._is_pressed(key) for key in _MODIFIER_KEYS)

    def wait_until_released(self, timeout_seconds: float = 0.5) -> bool:
        deadline = time.monotonic() + timeout_seconds
        while True:
            if self.modifiers_are_clear():
                return True
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.01)


@dataclass(frozen=True, slots=True)
class KeyStroke:
    vk_code: int
    ctrl: bool = False
    shift: bool = False
    extended: bool = False


class KeyboardInputSender:
    """Send a shortcut sequence with an application-owned extra-info marker."""

    def __init__(self, *, own_marker: int) -> None:
        if own_marker == 0:
            raise ValueError("own_marker must be non-zero")
        if sys.platform != "win32":
            raise RuntimeError("KeyboardInputSender is only available on Windows")
        self._own_marker = own_marker
        self._user32: Any = ctypes.WinDLL("user32", use_last_error=True)
        self._user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(_INPUT), ctypes.c_int]
        self._user32.SendInput.restype = wintypes.UINT
        self._user32.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
        self._user32.MapVirtualKeyW.restype = wintypes.UINT

    def send(self, stroke: KeyStroke) -> None:
        modifiers: list[int] = []
        if stroke.ctrl:
            modifiers.append(_VK_CONTROL)
        if stroke.shift:
            modifiers.append(_VK_SHIFT)

        events: list[_INPUT] = []
        events.extend(self._event(key, keyup=False) for key in modifiers)
        events.append(self._event(stroke.vk_code, keyup=False, extended=stroke.extended))
        events.append(self._event(stroke.vk_code, keyup=True, extended=stroke.extended))
        events.extend(self._event(key, keyup=True) for key in reversed(modifiers))
        for event in events:
            ctypes.set_last_error(0)
            sent = int(self._user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(_INPUT)))
            if sent != 1:
                raise ctypes.WinError(ctypes.get_last_error())

    def _event(self, vk_code: int, *, keyup: bool, extended: bool = False) -> _INPUT:
        flags = _KEYEVENTF_SCANCODE
        if keyup:
            flags |= _KEYEVENTF_KEYUP
        if extended:
            flags |= _KEYEVENTF_EXTENDEDKEY
        keyboard = _KEYBDINPUT(
            wVk=vk_code,
            wScan=self._user32.MapVirtualKeyW(vk_code, 0),
            dwFlags=flags,
            time=0,
            dwExtraInfo=self._own_marker,
        )
        return _INPUT(type=_INPUT_KEYBOARD, union=_INPUT_UNION(ki=keyboard))


def paste_stroke(shortcut: str) -> KeyStroke:
    normalized = shortcut.strip().lower().replace(" ", "")
    strokes = {
        "ctrl+v": KeyStroke(ord("V"), ctrl=True),
        "ctrl+shift+v": KeyStroke(ord("V"), ctrl=True, shift=True),
        "shift+insert": KeyStroke(_VK_INSERT, shift=True, extended=True),
    }
    try:
        return strokes[normalized]
    except KeyError as exc:
        raise ValueError(f"unsupported paste shortcut: {shortcut}") from exc
