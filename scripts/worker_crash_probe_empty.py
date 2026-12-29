"""
BUG-STT-001 Step 1: Empty child process crash-restart probe.
Verify that bare subprocess spawn/kill/spawn works reliably on Windows.
"""

import subprocess
import sys
import time


def child_main() -> int:
    import os

    pid = os.getpid()
    print(f"CHILD_ALIVE pid={pid}", flush=True)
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
        # Wait for child to signal alive
        line = proc.stdout.readline()
        print(f"Trial {i+1}/{TRIALS}: {line.strip()} -> kill")
        proc.kill()
        proc.wait(timeout=5.0)
        print(f"  exitcode={proc.returncode}")

        # Immediate restart
        proc2 = subprocess.Popen(
            [sys.executable, __file__, "--child"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        try:
            line2 = proc2.stdout.readline()
            if "CHILD_ALIVE" not in line2:
                print(f"  RESTART FAILED: no alive signal (got {line2!r})")
                failures += 1
            else:
                print(f"  restart OK: {line2.strip()}")
        except Exception as exc:
            print(f"  RESTART FAILED: {exc}")
            failures += 1
        finally:
            if proc2.poll() is None:
                proc2.kill()
                proc2.wait(timeout=2.0)
        time.sleep(0.2)

    print(f"\nResult: {failures}/{TRIALS} restart failures")
    raise SystemExit(1 if failures else 0)
