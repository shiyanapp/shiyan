"""Validate native-edit insertion against a newly launched empty Notepad process."""

import ctypes
import subprocess
import time
from ctypes import wintypes

import psutil
import uiautomation

from shiyan.platform_win.injector import NativeEditInjector, is_native_edit_class

_TEST_TEXT = "拾言 Notepad 原生插入😀"


def _new_notepad_pid(exclude: set[int]) -> int:
    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline:
        for process in psutil.process_iter(["name", "create_time"]):
            if process.info["name"] and process.info["name"].lower() == "notepad.exe":
                if process.pid not in exclude:
                    return process.pid
        time.sleep(0.1)
    raise TimeoutError("new Notepad process did not start")


def _main_window(pid: int) -> int:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    found: list[int] = []

    def visit(hwnd: int, _lparam: int) -> bool:
        process_id = wintypes.DWORD()
        user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(process_id))
        if process_id.value == pid and user32.IsWindowVisible(wintypes.HWND(hwnd)):
            found.append(hwnd)
        return True

    user32.EnumWindows(callback_type(visit), 0)
    if not found:
        raise RuntimeError("Notepad top-level window not found")
    return found[0]


def _find_native_edit(root: int) -> uiautomation.Control:
    pending = [uiautomation.ControlFromHandle(root)]
    seen: list[str] = []
    while pending:
        control = pending.pop(0)
        seen.append(f"{control.ControlTypeName}:{control.ClassName}")
        if is_native_edit_class(control.ClassName):
            return control
        pending.extend(control.GetChildren())
    raise RuntimeError(f"Notepad native edit not found; UIA classes={seen}")


def _read_text(control: uiautomation.Control) -> str:
    try:
        return control.GetTextPattern().DocumentRange.GetText(-1)
    except Exception:
        return control.GetValuePattern().Value


def main() -> int:
    existing = {
        process.pid
        for process in psutil.process_iter(["name"])
        if (process.info["name"] or "").lower() == "notepad.exe"
    }
    launcher = subprocess.Popen(["notepad.exe"])
    new_pids: set[int] = set()
    try:
        pid = _new_notepad_pid(existing)
        new_pids.add(pid)
        hwnd = _main_window(pid)
        control = _find_native_edit(hwnd)
        print(f"Notepad PID={pid}, edit class={control.ClassName}, type={control.ControlTypeName}")
        control.SetFocus()
        NativeEditInjector().replace_selection(control.NativeWindowHandle, _TEST_TEXT)
        time.sleep(0.2)
        actual = _read_text(control)
        if _TEST_TEXT not in actual:
            raise AssertionError(f"unexpected new Notepad content: {actual!r}")
        print("Notepad EM_REPLACESEL native insertion: OK")
    finally:
        if not new_pids and launcher.poll() is None:
            new_pids.add(launcher.pid)
        for pid in new_pids:
            try:
                psutil.Process(pid).kill()
            except psutil.NoSuchProcess:
                pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
