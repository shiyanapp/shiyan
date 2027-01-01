"""Windows per-user single-instance lock for the production application."""

import ctypes
import logging
import sys
from ctypes import wintypes
from types import TracebackType

_logger = logging.getLogger(__name__)

_MUTEX_NAME = r"Local\Shiyan.SingleInstance"
_ERROR_ALREADY_EXISTS = 183


class SingleInstanceLock:
    """Own a Windows Named Mutex for the lifetime of the main process.

    The operating system releases the mutex if the process crashes. STT worker
    subprocesses bypass this entry point and therefore never own the lock.
    """

    def __init__(self, handle: int, name: str) -> None:
        self._handle: int | None = handle
        self.name = name

    @classmethod
    def acquire(cls, name: str = _MUTEX_NAME) -> "SingleInstanceLock | None":
        """Acquire the named mutex, or return None when already running."""
        if sys.platform != "win32":
            raise RuntimeError("SingleInstanceLock is only available on Windows")

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        kernel32.CreateMutexW.restype = wintypes.HANDLE
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        handle = kernel32.CreateMutexW(None, False, name)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        if ctypes.get_last_error() == _ERROR_ALREADY_EXISTS:
            kernel32.CloseHandle(handle)
            _logger.info("Another Shiyan instance already owns %s", name)
            return None
        return cls(int(handle), name)

    def close(self) -> None:
        """Release the mutex handle; safe to call more than once."""
        if self._handle is None:
            return
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
        kernel32.CloseHandle(self._handle)
        self._handle = None

    def __enter__(self) -> "SingleInstanceLock":
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()
