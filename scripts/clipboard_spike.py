"""Real clipboard round-trip checks without logging the user's clipboard content."""

import ctypes
import struct
from ctypes import wintypes

from shiyan.platform_win.clipboard import (
    ClipboardItem,
    ClipboardManager,
    ClipboardProtectionError,
    ClipboardSnapshot,
)

_CF_BITMAP = 2
_CF_DIB = 8
_CF_HDROP = 15


def _register_format(name: str) -> int:
    return int(ctypes.WinDLL("user32", use_last_error=True).RegisterClipboardFormatW(name))


def _item(snapshot: ClipboardSnapshot, format_id: int) -> ClipboardItem:
    return next(item for item in snapshot.items if item.format_id == format_id)


def _restore_owned(
    manager: ClipboardManager,
    original: ClipboardSnapshot,
    owned_sequences: set[int],
) -> None:
    current = manager.sequence_number()
    if current in owned_sequences:
        restored = manager.restore_if_current(original, current)
        if not restored:
            raise RuntimeError("failed to restore an owned clipboard sequence")


def _write_test_bitmap(manager: ClipboardManager) -> int:
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    gdi32.CreateBitmap.argtypes = [
        ctypes.c_int,
        ctypes.c_int,
        wintypes.UINT,
        wintypes.UINT,
        ctypes.c_void_p,
    ]
    gdi32.CreateBitmap.restype = ctypes.c_void_p
    bitmap = gdi32.CreateBitmap(1, 1, 1, 32, None)
    if not bitmap:
        raise ctypes.WinError(ctypes.get_last_error())

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]
    user32.SetClipboardData.restype = ctypes.c_void_p
    if not user32.OpenClipboard(None):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        if not user32.EmptyClipboard():
            raise ctypes.WinError(ctypes.get_last_error())
        if not user32.SetClipboardData(_CF_BITMAP, bitmap):
            error = ctypes.get_last_error()
            gdi32.DeleteObject(bitmap)
            raise ctypes.WinError(error)
    finally:
        user32.CloseClipboard()
    return manager.sequence_number()


def main() -> int:
    manager = ClipboardManager()
    original = manager.snapshot()
    print(
        f"Original clipboard: {len(original.items)} formats; "
        f"unsupported={original.unsupported_formats}"
    )
    if original.unsupported_formats:
        raise ClipboardProtectionError(
            "close clipboard-intensive applications and retry; no content was modified"
        )

    owned_sequences: set[int] = set()
    try:
        # Unicode text plus Windows clipboard-history and cloud exclusion markers.
        text_lease = manager.write_text("拾言 Spike · 你好 · 😀")
        owned_sequences.add(text_lease.written_sequence)
        assert manager.read_unicode_text() == "拾言 Spike · 你好 · 😀"
        text_snapshot = manager.snapshot()
        assert (
            int.from_bytes(
                _item(text_snapshot, _register_format("CanIncludeInClipboardHistory")).data,
                "little",
            )
            == 0
        )
        assert (
            int.from_bytes(
                _item(text_snapshot, _register_format("CanUploadToCloudClipboard")).data, "little"
            )
            == 0
        )
        assert manager.restore_if_current(original, text_lease.written_sequence)
        print("Unicode text and exclusion markers: OK")

        # A valid 1x1 32-bit DIB, stored without a BITMAPFILEHEADER.
        dib = struct.pack("<IiiHHIIiiII", 40, 1, 1, 1, 32, 0, 4, 0, 0, 0, 0)
        dib += bytes((0x40, 0x80, 0xC0, 0xFF))
        dib_lease = manager.write_items([ClipboardItem(_CF_DIB, dib)])
        owned_sequences.add(dib_lease.written_sequence)
        assert _item(manager.snapshot(), _CF_DIB).data == dib
        assert manager.restore_if_current(original, dib_lease.written_sequence)
        print("DIB image snapshot/restore: OK")

        # DROPFILES with a Unicode, double-NUL-terminated file list.
        paths = "C:\\temp\\拾言-a.txt\0C:\\temp\\拾言-b.txt\0\0"
        drop_files = struct.pack("<IiiII", 20, 0, 0, 0, 1) + paths.encode("utf-16-le")
        file_lease = manager.write_items([ClipboardItem(_CF_HDROP, drop_files)])
        owned_sequences.add(file_lease.written_sequence)
        assert _item(manager.snapshot(), _CF_HDROP).data == drop_files
        assert manager.restore_if_current(original, file_lease.written_sequence)
        print("File-list snapshot/restore: OK")

        # Simulate a user copy after a result was written. Old restoration must not run.
        result_lease = manager.write_text("generated dictation result")
        owned_sequences.add(result_lease.written_sequence)
        user_lease = manager.write_text("simulated new user clipboard")
        owned_sequences.add(user_lease.written_sequence)
        assert not manager.restore_if_current(original, result_lease.written_sequence)
        assert manager.read_unicode_text() == "simulated new user clipboard"
        assert manager.restore_if_current(original, user_lease.written_sequence)
        print("Sequence check after newer user copy: OK")

        # CF_BITMAP is a GDI handle rather than an owned HGLOBAL. It must block writes.
        bitmap_sequence = _write_test_bitmap(manager)
        owned_sequences.add(bitmap_sequence)
        bitmap_snapshot = manager.snapshot()
        assert _CF_BITMAP in bitmap_snapshot.unsupported_formats
        try:
            manager.write_text("must not replace unsupported clipboard")
        except ClipboardProtectionError:
            pass
        else:
            raise AssertionError("unsupported CF_BITMAP did not block clipboard modification")
        print("Unsupported format protection: OK")
    finally:
        _restore_owned(manager, original, owned_sequences)

    print("Clipboard restored without reading original content into logs: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
