"""Real WH_KEYBOARD_LL test using marked and unmarked SendInput events."""

import ctypes
import queue
import time
from ctypes import wintypes

from shiyan.platform_win.hotkey import KeyEvent, LowLevelKeyboardHook

_INPUT_KEYBOARD = 1
_KEYEVENTF_EXTENDEDKEY = 0x0001
_KEYEVENTF_KEYUP = 0x0002
_VK_RCONTROL = 0xA3
_OWN_MARKER = 0x53484959414E
_OTHER_MARKER = 0x12345678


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


def _send_right_ctrl(marker: int, keyup: bool) -> None:
    flags = _KEYEVENTF_EXTENDEDKEY | (_KEYEVENTF_KEYUP if keyup else 0)
    keyboard = _KEYBDINPUT(
        wVk=_VK_RCONTROL,
        wScan=0,
        dwFlags=flags,
        time=0,
        dwExtraInfo=marker,
    )
    event = _INPUT(type=_INPUT_KEYBOARD, union=_INPUT_UNION(ki=keyboard))
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(_INPUT), ctypes.c_int]
    user32.SendInput.restype = wintypes.UINT
    ctypes.set_last_error(0)
    sent = user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(_INPUT))
    if sent != 1:
        raise ctypes.WinError(ctypes.get_last_error())


def main() -> int:
    received: queue.Queue[tuple[KeyEvent, float]] = queue.Queue()

    def on_event(event: KeyEvent) -> None:
        if event.vk_code == _VK_RCONTROL:
            received.put_nowait((event, time.perf_counter()))

    hook = LowLevelKeyboardHook(on_event, own_marker=_OWN_MARKER)

    with hook:
        started = time.perf_counter()
        _send_right_ctrl(_OWN_MARKER, keyup=False)
        _send_right_ctrl(_OWN_MARKER, keyup=True)
        _send_right_ctrl(_OTHER_MARKER, keyup=False)
        _send_right_ctrl(_OTHER_MARKER, keyup=True)

        events: list[tuple[KeyEvent, float]] = []
        deadline = time.perf_counter() + 3.0
        while len(events) < 4 and time.perf_counter() < deadline:
            try:
                events.append(received.get(timeout=0.1))
            except queue.Empty:
                pass

    if len(events) != 4:
        raise RuntimeError(f"expected 4 key events, received {len(events)}")
    if hook.callback_error is not None:
        raise hook.callback_error
    if hook.loop_error is not None:
        raise hook.loop_error

    own_flags = [event.own_injected for event, _ in events]
    injected_flags = [event.injected for event, _ in events]
    keydown_flags = [event.is_keydown for event, _ in events]
    if own_flags != [True, True, False, False]:
        raise RuntimeError(f"unexpected own_injected flags: {own_flags}")
    if injected_flags != [True, True, True, True]:
        raise RuntimeError(f"unexpected injected flags: {injected_flags}")
    if keydown_flags != [True, False, True, False]:
        raise RuntimeError(f"unexpected keydown flags: {keydown_flags}")
    if any(event.vk_code != _VK_RCONTROL for event, _ in events):
        raise RuntimeError("received an unexpected virtual-key code")

    for index, (event, observed_at) in enumerate(events, start=1):
        latency_ms = (observed_at - started) * 1000
        print(
            f"Event {index}: vk={event.vk_code}, down={event.is_keydown}, "
            f"own={event.own_injected}, observed_after={latency_ms:.3f}ms"
        )
    # Reuse the same object after a controlled disconnect to exercise recovery.
    with hook:
        _send_right_ctrl(_OWN_MARKER, keyup=False)
        _send_right_ctrl(_OWN_MARKER, keyup=True)
        restarted_events: list[KeyEvent] = []
        deadline = time.perf_counter() + 3.0
        while len(restarted_events) < 2 and time.perf_counter() < deadline:
            try:
                event, _ = received.get(timeout=0.1)
                restarted_events.append(event)
            except queue.Empty:
                pass

    if [event.own_injected for event in restarted_events] != [True, True]:
        raise RuntimeError("keyboard hook restart did not deliver marked events")
    print("Keyboard hook start/stop/restart and own SendInput identification: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
