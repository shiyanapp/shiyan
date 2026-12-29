"""
BUG-STT-001 Step 9: Full Qt context like NotepadDemo.
QApplication event loop + Signal + daemon thread + worker.
"""

import subprocess
import sys
import threading
import time
from pathlib import Path
from uuid import uuid4

import numpy as np
from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import QApplication

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from shiyan.stt.worker import SenseVoiceWorker
from shiyan.stt.base import CancellationToken

MODEL = Path("models/sensevoice-small/model.int8.onnx")
TOKENS = Path("models/sensevoice-small/tokens.txt")
SAMPLES = (np.sin(np.linspace(0, np.pi * 2 * 440, 5 * 16000, dtype=np.float32)) * 0.1)


def kill_via_taskkill(pid: int) -> None:
    subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True)


class ProbeApp(QObject):
    job_ready = Signal(str, str)
    job_failed = Signal(str)

    def __init__(self):
        super().__init__()
        self._worker = SenseVoiceWorker(MODEL, TOKENS)
        self._results: list = []
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(30)
        self._phase = 0
        self._trial = 0
        self._failures = 0
        self._trials = 5  # fewer trials because Qt is slower

    def _tick(self):
        if self._phase == 0:
            # Start worker
            self._trial += 1
            if self._trial > self._trials:
                print(f"\nResult: {self._failures}/{self._trials} failures")
                QApplication.quit()
                return
            try:
                self._worker.start()
                print(f"Trial {self._trial}/{self._trials}: started pid={self._worker.pid}")
                self._phase = 1
            except Exception as exc:
                print(f"Trial {self._trial}/{self._trials}: START FAILED: {exc}")
                self._failures += 1
                self._phase = 0

        elif self._phase == 1:
            # Send transcribe request
            from shiyan.stt.worker import WorkerRequest

            req = WorkerRequest(
                request_id=uuid4(),
                kind="transcribe",
                job_id=uuid4(),
                revision=0,
                audio=SAMPLES.tobytes(),
            )
            self._worker._send(req)
            self._phase = 2
            self._kill_at = time.monotonic() + 0.1

        elif self._phase == 2:
            # Kill after brief delay
            if time.monotonic() >= self._kill_at:
                print(f"  -> taskkill /F pid={self._worker.pid}")
                kill_via_taskkill(self._worker.pid)
                self._phase = 3
                self._restart_at = time.monotonic() + 0.5

        elif self._phase == 3:
            # Restart from daemon thread after delay
            if time.monotonic() >= self._restart_at:
                self._results = [None]
                t = threading.Thread(
                    target=self._do_transcribe,
                    name="shiyan-qt-probe-thread",
                    daemon=True,
                )
                t.start()
                self._phase = 4
                self._wait_until = time.monotonic() + 30.0

        elif self._phase == 4:
            # Wait for thread
            if self._results[0] is not None:
                status, detail = self._results[0]
                if status == "ok":
                    print(f"  restart OK: text={detail!r}")
                else:
                    print(f"  RESTART FAILED: {detail}")
                    self._failures += 1
                self._worker.stop()
                self._phase = 0
                time.sleep(0.5)
            elif time.monotonic() >= self._wait_until:
                print(f"  RESTART FAILED: timeout")
                self._failures += 1
                self._worker.stop()
                self._phase = 0

    def _do_transcribe(self):
        try:
            if not self._worker.is_available():
                self._worker.start()
            result = self._worker.transcribe(
                SAMPLES,
                language="auto",
                hints=(),
                job_id=uuid4(),
                cancel_token=CancellationToken(),
                revision=0,
            )
            self._results.append(("ok", result.text))
        except Exception as exc:
            self._results.append(("error", f"{type(exc).__name__}: {exc}"))


def main():
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    probe = ProbeApp()
    app.exec()
    return 1 if probe._failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
