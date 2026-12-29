"""Validate SendInput against an independent external Tk process."""

import argparse
import ctypes
import json
import queue
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Sequence
from ctypes import wintypes
from pathlib import Path

from shiyan.platform_win.clipboard import ClipboardManager, ClipboardSnapshot
from shiyan.platform_win.input import KeyboardInputSender, ModifierGuard, paste_stroke
from shiyan.platform_win.terminal import apply_terminal_safety, evaluate_terminal_safety

_MARKER = 0x53484959414E


def _wait_for_file(path: Path, process: subprocess.Popen[str]) -> dict[str, str]:
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
        if process.poll() is not None:
            raise RuntimeError("external target exited before reporting text")
        time.sleep(0.02)
    raise TimeoutError("external target did not report text")


def _find_visible_window(process_id: int) -> int:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetWindowThreadProcessId.argtypes = [
        wintypes.HWND,
        ctypes.POINTER(wintypes.DWORD),
    ]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.EnumWindows.restype = wintypes.BOOL
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    handles: list[int] = []
    all_windows: list[tuple[int, int, bool]] = []

    def visit(hwnd: int, _lparam: int) -> bool:
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        visible = bool(user32.IsWindowVisible(hwnd))
        all_windows.append((int(hwnd), int(pid.value), visible))
        if pid.value == process_id:
            handles.append(int(hwnd))
        return True

    callback = callback_type(visit)
    if not user32.EnumWindows(callback, 0):
        raise ctypes.WinError(ctypes.get_last_error())
    if not handles:
        matching = [item for item in all_windows if item[1] == process_id]
        raise RuntimeError(f"no top-level window for target PID {process_id}; matching={matching}")
    return handles[0]


def _run_case(
    name: str,
    shortcut: str,
    text: str,
    manager: ClipboardManager,
    original: ClipboardSnapshot,
    owned_sequences: set[int],
    backend: str,
) -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        request = Path(temp_dir) / "request.json"
        response = Path(temp_dir) / "response.json"
        process = subprocess.Popen(
            [sys.executable, "scripts/tk_input_target.py", str(request), str(response)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )
        lines: queue.Queue[str] = queue.Queue()
        assert process.stdout is not None
        threading.Thread(
            target=lambda: lines.put(process.stdout.readline()),
            daemon=True,
        ).start()
        try:
            ready = lines.get(timeout=5.0).strip()
            if not ready.startswith("READY "):
                raise RuntimeError(f"external target is not ready: {ready}")
            _, child_hwnd_text, actual_pid_text = ready.split()
            child_hwnd = int(child_hwnd_text)
            actual_pid = int(actual_pid_text)
            hwnd = _find_visible_window(actual_pid)

            user32 = ctypes.WinDLL("user32", use_last_error=True)
            user32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
            user32.GetForegroundWindow.restype = ctypes.c_void_p
            user32.SetForegroundWindow(ctypes.c_void_p(hwnd))
            user32.SwitchToThisWindow(ctypes.c_void_p(hwnd), True)
            time.sleep(0.5)
            foreground = int(user32.GetForegroundWindow())
            if foreground != hwnd:
                raise RuntimeError(
                    "could not foreground the external target: "
                    f"child={child_hwnd:#x}, root={hwnd:#x}, foreground={foreground:#x}, "
                    f"launcher_pid={process.pid}, actual_pid={actual_pid}"
                )
            if not ModifierGuard().wait_until_released():
                raise RuntimeError("a physical modifier is still pressed")

            lease = manager.write_text(text)
            owned_sequences.add(lease.written_sequence)
            if backend == "python":
                KeyboardInputSender(own_marker=_MARKER).send(paste_stroke(shortcut))
            else:
                probe = Path("runtime/spikes/NativeInputProbe.exe").resolve()
                action = "shift-insert" if shortcut == "shift+insert" else "paste"
                subprocess.run([str(probe), action, str(hwnd)], check=True)
            time.sleep(0.3)
            if not manager.restore_if_current(original, lease.written_sequence):
                raise RuntimeError("clipboard restoration sequence changed")

            request.write_text("{}", encoding="utf-8")
            result = _wait_for_file(path=response, process=process)
            expected = text
            if result["text"] != expected:
                raise AssertionError(
                    f"{name}: unexpected external test content {result['text']!r}; "
                    f"expected {expected!r}"
                )
            print(f"{name}: external paste OK")
        finally:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=5.0)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--backend", choices=["python", "sendkeys"], default="python")
    args = parser.parse_args(argv)
    manager = ClipboardManager()
    original = manager.snapshot()
    if original.unsupported_formats:
        raise RuntimeError("test requires a restorable starting clipboard")
    owned_sequences: set[int] = set()
    try:
        _run_case(
            "Ctrl+V multiline",
            "ctrl+v",
            "external first line\nexternal second line",
            manager,
            original,
            owned_sequences,
            args.backend,
        )
        safety = evaluate_terminal_safety("windowsterminal.exe")
        terminal_text = apply_terminal_safety("external first line\nexternal second line", safety)
        _run_case(
            "Shift+Insert terminal",
            "shift+insert",
            terminal_text,
            manager,
            original,
            owned_sequences,
            args.backend,
        )
    finally:
        current = manager.sequence_number()
        if current in owned_sequences:
            manager.restore_if_current(original, current)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
