"""Automated Notepad demo chain with a deterministic offline STT fixture."""

import subprocess
import tempfile
from pathlib import Path

import psutil
from notepad_message_spike import _find_native_edit, _main_window, _new_notepad_pid, _read_text
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from shiyan.platform_win.hotkey import KeyEvent
from shiyan.storage.paths import AppPaths
from shiyan.ui.notepad_demo import NotepadDemo


def _key(down: bool) -> KeyEvent:
    return KeyEvent(
        vk_code=0xA3,
        scan_code=0,
        is_keydown=down,
        injected=False,
        own_injected=False,
        timestamp_ms=0,
        extra_info=0,
    )


def main() -> int:
    existing = {
        process.pid
        for process in psutil.process_iter(["name"])
        if (process.info["name"] or "").lower() == "notepad.exe"
    }
    launcher = subprocess.Popen(["notepad.exe"])
    new_pid: int | None = None
    app: QApplication | None = None
    demo: NotepadDemo | None = None
    outcome: list[str] = []
    with tempfile.TemporaryDirectory() as temp_dir:
        try:
            new_pid = _new_notepad_pid(existing)
            hwnd = _main_window(new_pid)
            control = _find_native_edit(hwnd)
            control.SetFocus()

            app = QApplication([])
            app.setQuitOnLastWindowClosed(False)
            paths = AppPaths(
                root=Path(temp_dir),
                config_file=Path(temp_dir) / "config.json",
                history_file=Path(temp_dir) / "history.sqlite",
                recordings_dir=Path(temp_dir) / "recordings",
                models_dir=Path(temp_dir) / "models",
                logs_dir=Path(temp_dir) / "logs",
            )
            demo = NotepadDemo(
                paths=paths,
                audio_fixture=Path("runtime/spikes/short-speech.wav"),
            )
            control.SetFocus()

            def finish(success: bool, message: str) -> None:
                actual = _read_text(control)
                history = demo._journal.history_file.read_text(encoding="utf-8")
                latest = demo._journal.latest_file.read_text(encoding="utf-8")
                if not success:
                    outcome.append(f"demo failed: {message}")
                elif "好。" not in actual:
                    outcome.append(f"unexpected Notepad content: {actual!r}")
                elif '"raw_text": "好。"' not in history or latest != "好。":
                    outcome.append("raw text was not durably recorded before injection")
                else:
                    outcome.append("ok")
                app.quit()

            demo.completed.connect(finish)
            demo.key_received.emit(_key(True))
            # Long hold exercises the actual RecordingStateMachine timer and recorder.
            QTimer.singleShot(1000, lambda: demo.key_received.emit(_key(False)))
            QTimer.singleShot(
                30_000,
                lambda: (outcome.append("timeout") if not outcome else None, app.quit()),
            )
            app.exec()

            if outcome != ["ok"]:
                raise RuntimeError(outcome)
            print(
                "Hotkey events -> recorder -> offline STT fixture -> raw journal -> "
                "Notepad EM_REPLACESEL: OK"
            )
            print("Manual spoken-microphone verification is still required.")
        finally:
            if demo is not None:
                demo.shutdown()
            if app is not None:
                app.quit()
            if new_pid is not None:
                try:
                    psutil.Process(new_pid).kill()
                except psutil.NoSuchProcess:
                    pass
            elif launcher.poll() is None:
                launcher.kill()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
