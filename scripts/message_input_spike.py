"""Validate WM_PASTE and EM_REPLACESEL against an independent WinForms TextBox."""

import ctypes
import subprocess
import tempfile
import time
from pathlib import Path

import uiautomation

from shiyan.platform_win.clipboard import ClipboardManager
from shiyan.platform_win.injector import NativeEditInjector


def _wait(path: Path, process: subprocess.Popen[bytes]) -> None:
    deadline = time.monotonic() + 5.0
    while not path.exists() and time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError("native text target exited early")
        time.sleep(0.02)
    if not path.exists():
        raise TimeoutError(path.name)


def _run_case(mode: str, inserted_text: str) -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        ready = Path(temp_dir) / "ready.txt"
        request = Path(temp_dir) / "request.txt"
        response = Path(temp_dir) / "response.txt"
        process = subprocess.Popen(
            [
                str(Path("runtime/spikes/NativeTextTarget.exe").resolve()),
                str(ready),
                str(request),
                str(response),
            ]
        )
        manager = ClipboardManager()
        original = manager.snapshot()
        owned_sequence: int | None = None
        try:
            _wait(ready, process)
            form_hwnd, edit_hwnd = [int(value) for value in ready.read_text().split()]
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            user32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
            user32.SetForegroundWindow(ctypes.c_void_p(form_hwnd))
            time.sleep(0.3)

            injector = NativeEditInjector()
            # Test setup only: ensure the native edit, rather than its parent form, has focus.
            uiautomation.ControlFromHandle(edit_hwnd).SetFocus()
            time.sleep(0.1)
            if mode == "paste":
                lease = manager.write_text(inserted_text)
                owned_sequence = lease.written_sequence
                injector.paste(edit_hwnd)
                time.sleep(0.18)
                assert manager.restore_if_current(original, lease.written_sequence)
                owned_sequence = None
            else:
                injector.replace_selection(edit_hwnd, inserted_text)

            request.write_text("read", encoding="utf-8")
            _wait(response, process)
            actual = response.read_text(encoding="utf-8-sig").replace("\r\n", "\n")
            expected = "start:" + inserted_text + "end"
            if actual != expected:
                raise AssertionError(f"{mode}: got {actual!r}, expected {expected!r}")
            print(f"{mode}: insertion at caret without full-text overwrite: OK")
        finally:
            if owned_sequence is not None and manager.sequence_number() == owned_sequence:
                manager.restore_if_current(original, owned_sequence)
            if process.poll() is None:
                process.kill()
            process.wait(timeout=5.0)


def main() -> int:
    _run_case("paste", "first\nsecond")
    _run_case("replace-selection", "中文😀")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
