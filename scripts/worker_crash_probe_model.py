"""
BUG-STT-001 Step 4: Model load + crash-restart probe.
"""

import subprocess
import sys
import time
from pathlib import Path

MODEL = Path("models/sensevoice-small/model.int8.onnx")
TOKENS = Path("models/sensevoice-small/tokens.txt")


def child_main() -> int:
    import os

    pid = os.getpid()
    import numpy as np
    import sherpa_onnx

    print(
        f"CHILD_LOADING pid={pid} onnx={sherpa_onnx.__version__}",
        flush=True,
    )
    recognizer = sherpa_onnx.OfflineRecognizer.from_sense_voice(
        model=str(MODEL),
        tokens=str(TOKENS),
        num_threads=4,
        sample_rate=16_000,
        decoding_method="greedy_search",
        debug=False,
        provider="cpu",
        language="auto",
        use_itn=True,
    )
    print(f"CHILD_READY pid={pid}", flush=True)
    time.sleep(300)
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--child":
        raise SystemExit(child_main())

    TRIALS = 20
    failures = 0

    for i in range(TRIALS):
        proc = subprocess.Popen(
            [sys.executable, __file__, "--child"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        line = proc.stdout.readline()
        print(f"Trial {i+1}/{TRIALS}: {line.strip()} -> kill")
        proc.kill()
        proc.wait(timeout=5.0)
        print(f"  exitcode={proc.returncode}")

        proc2 = subprocess.Popen(
            [sys.executable, __file__, "--child"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        try:
            line2 = proc2.stdout.readline()
            if "CHILD_LOADING" not in line2:
                print(f"  RESTART FAILED at loading: {line2!r}")
                failures += 1
            else:
                line3 = proc2.stdout.readline()
                if "CHILD_READY" not in line3:
                    print(f"  RESTART FAILED at ready: {line3!r}")
                    failures += 1
                else:
                    print(f"  restart OK: {line3.strip()}")
        except Exception as exc:
            print(f"  RESTART FAILED: {exc}")
            failures += 1
        finally:
            if proc2.poll() is None:
                proc2.kill()
                proc2.wait(timeout=2.0)
        time.sleep(0.5)

    print(f"\nResult: {failures}/{TRIALS} restart failures")
    raise SystemExit(1 if failures else 0)
