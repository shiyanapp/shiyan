"""
BUG-STT-001 Step 8: Worker in daemon thread + Qt-like context.
NotepadDemo runs _process_recording in a daemon thread.
"""

import subprocess
import sys
import threading
import time
from pathlib import Path
from uuid import uuid4

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from shiyan.stt.worker import SenseVoiceWorker
from shiyan.stt.base import CancellationToken

MODEL = Path("models/sensevoice-small/model.int8.onnx")
TOKENS = Path("models/sensevoice-small/tokens.txt")
SAMPLES = (np.sin(np.linspace(0, np.pi * 2 * 440, 5 * 16000, dtype=np.float32)) * 0.1)


def kill_via_taskkill(pid: int) -> None:
    subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True)


def transcribe_and_kill(worker: SenseVoiceWorker, results: list, idx: int) -> None:
    """Mimic NotepadDemo._process_recording's worker usage."""
    try:
        if not worker.is_available():
            worker.start()
        result = worker.transcribe(
            SAMPLES,
            language="auto",
            hints=(),
            job_id=uuid4(),
            cancel_token=CancellationToken(),
            revision=0,
        )
        results[idx] = ("ok", result.text)
    except Exception as exc:
        results[idx] = ("error", str(exc))


def main() -> int:
    TRIALS = 20
    failures = 0

    for i in range(TRIALS):
        worker = SenseVoiceWorker(MODEL, TOKENS)
        try:
            worker.start()
            print(f"Trial {i+1}/{TRIALS}: started pid={worker.pid}")
        except Exception as exc:
            print(f"Trial {i+1}/{TRIALS}: FIRST START FAILED: {exc}")
            failures += 1
            continue

        # Send transcribe request but don't wait
        job_id = uuid4()
        audio_bytes = SAMPLES.tobytes()
        from shiyan.stt.worker import WorkerRequest

        req = WorkerRequest(
            request_id=uuid4(),
            kind="transcribe",
            job_id=job_id,
            revision=0,
            audio=audio_bytes,
        )
        worker._send(req)
        time.sleep(0.05)

        # Kill mid-inference
        print(f"  -> taskkill /F pid={worker.pid}")
        kill_via_taskkill(worker.pid)
        time.sleep(0.3)

        # Now restart from a daemon thread (like NotepadDemo)
        results: list = [None]
        t = threading.Thread(
            target=transcribe_and_kill,
            args=(worker, results, 0),
            name="shiyan-probe-thread",
            daemon=True,
        )
        t.start()
        t.join(timeout=30.0)

        status, detail = results[0] if results[0] else ("timeout", "thread did not complete")
        if status == "ok":
            print(f"  restart OK: text={detail!r}")
        else:
            print(f"  RESTART FAILED: {detail}")
            failures += 1

        worker.stop()
        time.sleep(0.5)

    print(f"\nResult: {failures}/{TRIALS} failures")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
