"""Low-level Windows keyboard hook isolated on a dedicated message-loop thread."""

import ctypes
import queue
import sys
import threading
from collections.abc import Callable
from ctypes import wintypes
from dataclasses import dataclass
from types import TracebackType
from typing import Any

_WH_KEYBOARD_LL = 13
_WM_KEYDOWN = 0x0100
_WM_KEYUP = 0x0101
_WM_SYSKEYDOWN = 0x0104
_WM_SYSKEYUP = 0x0105
_WM_QUIT = 0x0012
_PM_NOREMOVE = 0x0000
_LLKHF_INJECTED = 0x00000010
_KEY_MESSAGES = {_WM_KEYDOWN, _WM_SYSKEYDOWN, _WM_KEYUP, _WM_SYSKEYUP}


class _KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


_HOOK_PROC = ctypes.WINFUNCTYPE(
    ctypes.c_ssize_t,
    ctypes.c_int,
    wintypes.WPARAM,
    wintypes.LPARAM,
)


@dataclass(frozen=True, slots=True)
class KeyEvent:
    vk_code: int
    scan_code: int
    is_keydown: bool
    injected: bool
    own_injected: bool
    timestamp_ms: int
    extra_info: int


class LowLevelKeyboardHook:
    """Install WH_KEYBOARD_LL and emit immutable events without blocking Windows."""

    def __init__(self, event_sink: Callable[[KeyEvent], None], *, own_marker: int) -> None:
        if own_marker == 0:
            raise ValueError("own_marker must be non-zero")
        self._event_sink = event_sink
        self._own_marker = own_marker
        self._user32: Any = (
            ctypes.WinDLL("user32", use_last_error=True) if sys.platform == "win32" else None
        )
        self._thread: threading.Thread | None = None
        self._thread_id: int | None = None
        self._hook_handle: int | None = None
        self._ready: queue.Queue[Exception | None] = queue.Queue(maxsize=1)
        self._hook_proc: Any = None
        self._callback_error: Exception | None = None
        self._loop_error: Exception | None = None

    @property
    def callback_error(self) -> Exception | None:
        return self._callback_error

    @property
    def loop_error(self) -> Exception | None:
        return self._loop_error

    def start(self, timeout_seconds: float = 2.0) -> None:
        if self._thread is not None:
            raise RuntimeError("keyboard hook is already started")
        if sys.platform != "win32":
            raise RuntimeError("WH_KEYBOARD_LL is only available on Windows")
        self._ready = queue.Queue(maxsize=1)
        self._callback_error = None
        self._loop_error = None
        self._thread = threading.Thread(
            target=self._run,
            name="shiyan-keyboard-hook",
            daemon=True,
        )
        self._thread.start()
        try:
            error = self._ready.get(timeout=timeout_seconds)
        except queue.Empty as exc:
            self.stop()
            raise TimeoutError("keyboard hook did not initialize") from exc
        if error is not None:
            self._thread.join(timeout=timeout_seconds)
            raise error

    def stop(self, timeout_seconds: float = 2.0) -> None:
        thread = self._thread
        if thread is None:
            return
        if self._thread_id is not None and thread.is_alive():
            if not self._user32.PostThreadMessageW(self._thread_id, _WM_QUIT, 0, 0):
                error = ctypes.get_last_error()
                if error:
                    raise ctypes.WinError(error)
        thread.join(timeout=timeout_seconds)
        if thread.is_alive():
            raise TimeoutError("keyboard hook thread did not stop")
        self._thread = None
        self._thread_id = None
        self._hook_handle = None

    def _run(self) -> None:
        user32 = self._user32
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        announced_ready = False
        kernel32.GetCurrentThreadId.restype = wintypes.DWORD
        kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
        kernel32.GetModuleHandleW.restype = wintypes.HMODULE
        self._thread_id = kernel32.GetCurrentThreadId()
        self._hook_proc = _HOOK_PROC(self._on_key_event)

        user32.SetWindowsHookExW.argtypes = [
            ctypes.c_int,
            _HOOK_PROC,
            wintypes.HMODULE,
            wintypes.DWORD,
        ]
        user32.SetWindowsHookExW.restype = ctypes.c_void_p
        user32.CallNextHookEx.argtypes = [
            ctypes.c_void_p,
            ctypes.c_int,
            wintypes.WPARAM,
            wintypes.LPARAM,
        ]
        user32.CallNextHookEx.restype = ctypes.c_ssize_t
        user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
        user32.GetMessageW.argtypes = [
            ctypes.POINTER(wintypes.MSG),
            wintypes.HWND,
            wintypes.UINT,
            wintypes.UINT,
        ]
        user32.GetMessageW.restype = ctypes.c_int

        try:
            # Create the thread message queue before announcing readiness.
            message = wintypes.MSG()
            user32.PeekMessageW(ctypes.byref(message), None, 0, 0, _PM_NOREMOVE)
            module = kernel32.GetModuleHandleW(None)
            self._hook_handle = user32.SetWindowsHookExW(
                _WH_KEYBOARD_LL,
                self._hook_proc,
                module,
                0,
            )
            if not self._hook_handle:
                raise ctypes.WinError(ctypes.get_last_error())
            self._ready.put_nowait(None)
            announced_ready = True

            while True:
                result = user32.GetMessageW(ctypes.byref(message), None, 0, 0)
                if result == 0:
                    break
                if result == -1:
                    self._loop_error = ctypes.WinError(ctypes.get_last_error())
                    break
                user32.TranslateMessage(ctypes.byref(message))
                user32.DispatchMessageW(ctypes.byref(message))
        except Exception as exc:
            if announced_ready:
                self._loop_error = exc
            else:
                self._ready.put_nowait(exc)
        finally:
            if self._hook_handle:
                user32.UnhookWindowsHookEx(self._hook_handle)
            self._hook_handle = None

    def _on_key_event(self, code: int, wparam: int, lparam: int) -> int:
        if code == 0 and wparam in _KEY_MESSAGES:
            try:
                raw = ctypes.cast(lparam, ctypes.POINTER(_KBDLLHOOKSTRUCT)).contents
                injected = bool(raw.flags & _LLKHF_INJECTED)
                event = KeyEvent(
                    vk_code=raw.vkCode,
                    scan_code=raw.scanCode,
                    is_keydown=wparam in {_WM_KEYDOWN, _WM_SYSKEYDOWN},
                    injected=injected,
                    own_injected=injected and raw.dwExtraInfo == self._own_marker,
                    timestamp_ms=raw.time,
                    extra_info=raw.dwExtraInfo,
                )
                self._event_sink(event)
            except Exception as exc:
                # Never allow a Python exception to escape into the OS hook dispatcher.
                self._callback_error = exc
        return int(self._user32.CallNextHookEx(self._hook_handle, code, wparam, lparam))

    def __enter__(self) -> "LowLevelKeyboardHook":
        self.start()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.stop()
