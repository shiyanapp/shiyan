"""Conservative Windows clipboard snapshots with sequence-based restoration."""

import ctypes
import sys
import time
from collections.abc import Sequence
from ctypes import wintypes
from dataclasses import dataclass
from typing import Any

_CF_UNICODETEXT = 13
# These formats are GDI/owner handles or containers with nested handles, not owned HGLOBALs.
# Calling GlobalSize/GlobalLock on them can crash the process rather than returning an error.
_NON_GLOBAL_FORMATS = frozenset(
    {
        2,  # CF_BITMAP
        3,  # CF_METAFILEPICT (contains a nested HMETAFILE)
        9,  # CF_PALETTE
        14,  # CF_ENHMETAFILE
        0x0080,  # CF_OWNERDISPLAY
        0x0082,  # CF_DSPBITMAP
        0x0083,  # CF_DSPMETAFILEPICT
        0x008E,  # CF_DSPENHMETAFILE
    }
)
_GMEM_MOVEABLE = 0x0002
_GMEM_ZEROINIT = 0x0040
_MAX_FORMAT_BYTES = 64 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class ClipboardItem:
    format_id: int
    data: bytes


@dataclass(frozen=True, slots=True)
class ClipboardSnapshot:
    sequence: int
    items: tuple[ClipboardItem, ...]
    unsupported_formats: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class ClipboardLease:
    snapshot: ClipboardSnapshot
    written_sequence: int


class ClipboardProtectionError(RuntimeError):
    """Raised before modifying a clipboard that cannot be restored safely."""


class _UnsupportedFormatError(RuntimeError):
    pass


class ClipboardManager:
    """Serialize clipboard access; callers must still use one process-wide instance."""

    def __init__(self) -> None:
        self._user32: Any = (
            ctypes.WinDLL("user32", use_last_error=True) if sys.platform == "win32" else None
        )
        self._kernel32: Any = (
            ctypes.WinDLL("kernel32", use_last_error=True) if sys.platform == "win32" else None
        )
        if sys.platform == "win32":
            self._configure_apis()

    def _configure_apis(self) -> None:
        self._user32.GetClipboardSequenceNumber.restype = wintypes.DWORD
        self._user32.OpenClipboard.argtypes = [wintypes.HWND]
        self._user32.OpenClipboard.restype = wintypes.BOOL
        self._user32.CloseClipboard.restype = wintypes.BOOL
        self._user32.EmptyClipboard.restype = wintypes.BOOL
        self._user32.EnumClipboardFormats.argtypes = [wintypes.UINT]
        self._user32.EnumClipboardFormats.restype = wintypes.UINT
        self._user32.GetClipboardData.argtypes = [wintypes.UINT]
        self._user32.GetClipboardData.restype = ctypes.c_void_p
        self._user32.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]
        self._user32.SetClipboardData.restype = ctypes.c_void_p
        self._user32.RegisterClipboardFormatW.argtypes = [wintypes.LPCWSTR]
        self._user32.RegisterClipboardFormatW.restype = wintypes.UINT

        self._kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
        self._kernel32.GlobalAlloc.restype = ctypes.c_void_p
        self._kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
        self._kernel32.GlobalLock.restype = ctypes.c_void_p
        self._kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
        self._kernel32.GlobalSize.argtypes = [ctypes.c_void_p]
        self._kernel32.GlobalSize.restype = ctypes.c_size_t
        self._kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
        self._kernel32.GlobalFree.restype = ctypes.c_void_p

    def sequence_number(self) -> int:
        self._require_windows()
        return int(self._user32.GetClipboardSequenceNumber())

    def snapshot(self) -> ClipboardSnapshot:
        self._require_windows()
        self._open()
        try:
            return self._snapshot_open()
        finally:
            self._close()

    def write_text(self, text: str) -> ClipboardLease:
        """Replace the clipboard with text and history/cloud exclusion markers."""
        items = (
            ClipboardItem(_CF_UNICODETEXT, text.encode("utf-16-le") + b"\0\0"),
            ClipboardItem(
                self._register_format("CanIncludeInClipboardHistory"), (0).to_bytes(4, "little")
            ),
            ClipboardItem(
                self._register_format("CanUploadToCloudClipboard"), (0).to_bytes(4, "little")
            ),
        )
        return self.write_items(items)

    def write_items(self, items: Sequence[ClipboardItem]) -> ClipboardLease:
        """Write owned global-memory items only after a complete restorable snapshot."""
        self._require_windows()
        format_ids = [item.format_id for item in items]
        if len(format_ids) != len(set(format_ids)):
            raise ValueError("clipboard items must not contain duplicate formats")

        self._open()
        try:
            snapshot = self._snapshot_open()
            if snapshot.unsupported_formats:
                raise ClipboardProtectionError(
                    f"unsupported clipboard formats: {snapshot.unsupported_formats}"
                )
            try:
                self._empty()
                for item in items:
                    self._set_global_data(item.format_id, item.data)
            except Exception:
                try:
                    self._empty()
                    for original in snapshot.items:
                        self._set_global_data(original.format_id, original.data)
                except Exception as restore_error:
                    raise ClipboardProtectionError(
                        "clipboard write and rollback both failed"
                    ) from restore_error
                raise
        finally:
            self._close()
        # Windows advances the sequence again while closing the clipboard after writes.
        return ClipboardLease(snapshot=snapshot, written_sequence=self.sequence_number())

    def restore_if_current(self, snapshot: ClipboardSnapshot, expected_sequence: int) -> bool:
        """Restore only if the clipboard still has the sequence written by this operation."""
        self._require_windows()
        if snapshot.unsupported_formats:
            raise ClipboardProtectionError(
                f"unsupported clipboard formats: {snapshot.unsupported_formats}"
            )
        if self.sequence_number() != expected_sequence:
            return False

        self._open()
        try:
            if int(self._user32.GetClipboardSequenceNumber()) != expected_sequence:
                return False
            self._empty()
            for item in snapshot.items:
                self._set_global_data(item.format_id, item.data)
            return True
        finally:
            self._close()

    def read_unicode_text(self) -> str | None:
        """Read Unicode text for integration checks; never logs the returned content."""
        self._require_windows()
        self._open()
        try:
            handle = self._user32.GetClipboardData(_CF_UNICODETEXT)
            if not handle:
                return None
            raw = self._copy_global_data(handle)
            return raw.data.decode("utf-16-le").split("\0", 1)[0]
        finally:
            self._close()

    def _snapshot_open(self) -> ClipboardSnapshot:
        sequence = int(self._user32.GetClipboardSequenceNumber())
        items: list[ClipboardItem] = []
        unsupported: list[int] = []
        format_id = int(self._user32.EnumClipboardFormats(0))
        while format_id:
            if format_id in _NON_GLOBAL_FORMATS:
                unsupported.append(format_id)
            else:
                handle = self._user32.GetClipboardData(format_id)
                try:
                    if not handle:
                        raise _UnsupportedFormatError
                    items.append(self._copy_global_data(handle, format_id=format_id))
                except _UnsupportedFormatError:
                    unsupported.append(format_id)
            format_id = int(self._user32.EnumClipboardFormats(format_id))
        return ClipboardSnapshot(sequence, tuple(items), tuple(unsupported))

    def _copy_global_data(
        self,
        handle: int,
        *,
        format_id: int = _CF_UNICODETEXT,
    ) -> ClipboardItem:
        size = int(self._kernel32.GlobalSize(handle))
        if size <= 0 or size > _MAX_FORMAT_BYTES:
            raise _UnsupportedFormatError
        pointer = self._kernel32.GlobalLock(handle)
        if not pointer:
            raise _UnsupportedFormatError
        try:
            data = ctypes.string_at(pointer, size)
        finally:
            self._kernel32.GlobalUnlock(handle)
        return ClipboardItem(format_id, data)

    def _set_global_data(self, format_id: int, data: bytes) -> None:
        handle = self._kernel32.GlobalAlloc(
            _GMEM_MOVEABLE | _GMEM_ZEROINIT,
            max(1, len(data)),
        )
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        pointer = self._kernel32.GlobalLock(handle)
        if not pointer:
            self._kernel32.GlobalFree(handle)
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            if data:
                ctypes.memmove(pointer, data, len(data))
        finally:
            self._kernel32.GlobalUnlock(handle)

        ctypes.set_last_error(0)
        if not self._user32.SetClipboardData(format_id, handle):
            error = ctypes.get_last_error()
            self._kernel32.GlobalFree(handle)
            raise ctypes.WinError(error)

    def _register_format(self, name: str) -> int:
        self._require_windows()
        format_id = int(self._user32.RegisterClipboardFormatW(name))
        if not format_id:
            raise ctypes.WinError(ctypes.get_last_error())
        return format_id

    def _open(self) -> None:
        for attempt in range(10):
            if self._user32.OpenClipboard(None):
                return
            if attempt < 9:
                time.sleep(0.005)
        raise ctypes.WinError(ctypes.get_last_error())

    def _close(self) -> None:
        if not self._user32.CloseClipboard():
            raise ctypes.WinError(ctypes.get_last_error())

    def _empty(self) -> None:
        if not self._user32.EmptyClipboard():
            raise ctypes.WinError(ctypes.get_last_error())

    def _require_windows(self) -> None:
        if sys.platform != "win32":
            raise RuntimeError("ClipboardManager is only available on Windows")
