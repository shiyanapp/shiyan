"""
BUG-STT-001 Step 7: Use the REAL SenseVoiceWorker class from stt/worker.py.
This tests if the issue is in SenseVoiceWorker itself or in NotepadDemo's context.
"""

import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

import numpy as np

# Ensure shiyan is importable
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from shiyan.stt.worker import SenseVoiceWorker
from shiyan.stt.base import CancellationToken

MODEL = Path("models/sensevoice-small/model.int8.onnx")
TOKENS = Path("models/sensevoice-small/tokens.txt")

# 5-second synthetic audio
SAMPLES = (np.sin(np.linspace(0, np.pi * 2 * 440, 5 * 16000, dtype=np.float32)) * 0.1)


def kill_via_taskkill(pid: int) -> None:
    """Simulate external forced termination."""
    subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True)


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

        # Start a transcription, then kill mid-inference
        job_id = uuid4()
        audio_bytes = SAMPLES.tobytes()
        request_id = uuid4()
        from shiyan.stt.worker import WorkerRequest

        req = WorkerRequest(
            request_id=request_id,
            kind="transcribe",
            job_id=job_id,
            revision=0,
            audio=audio_bytes,
        )
        worker._send(req)
        time.sleep(0.05)

        # Kill using taskkill (external force) to match real bug report
        print(f"  -> taskkill /F pid={worker.pid}")
        kill_via_taskkill(worker.pid)
        time.sleep(0.3)

        # Check exit code
        code = worker._process.returncode if worker._process else "?"
        print(f"  exitcode={code}")

        # Now attempt restart using the SAME worker object (like NotepadDemo does)
        try:
            worker.start()
            result = worker.transcribe(
                SAMPLES,
                language="auto",
                hints=(),
                job_id=uuid4(),
                cancel_token=CancellationToken(),
                revision=0,
            )
            print(f"  restart OK: pid={worker.pid} text={result.text!r}")
        except Exception as exc:
            print(f"  RESTART FAILED: {exc}")
            failures += 1
        finally:
            worker.stop()
        time.sleep(0.5)

    print(f"\nResult: {failures}/{TRIALS} failures")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
