"""Real isolated-process STT checks for IPC, cancellation, timeout, and crash retry."""

import pickle
import queue
import sys
import threading
import time
from pathlib import Path
from uuid import uuid4

import numpy as np
import psutil

from shiyan.audio.recorder import read_wav_float32
from shiyan.stt.base import CancellationToken, TranscriptionCancelledError
from shiyan.stt.worker import (
    SenseVoiceWorker,
    TranscriptionTimeoutError,
    WorkerRequest,
)


def _background_transcribe(
    worker: SenseVoiceWorker,
    audio: np.ndarray,
    cancel_token: CancellationToken,
) -> tuple[threading.Thread, queue.Queue[BaseException | str]]:
    outcome: queue.Queue[BaseException | str] = queue.Queue(maxsize=1)

    def run() -> None:
        try:
            worker.transcribe(
                audio,
                language="auto",
                hints=(),
                job_id=uuid4(),
                cancel_token=cancel_token,
                revision=7,
            )
            outcome.put("ok")
        except BaseException as exc:
            outcome.put(exc)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return thread, outcome


def _short(worker: SenseVoiceWorker) -> str:
    result = worker.transcribe(
        Path("runtime/spikes/short-speech.wav"),
        language="auto",
        hints=(),
        job_id=uuid4(),
        cancel_token=CancellationToken(),
        revision=3,
    )
    return result.text


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    worker = SenseVoiceWorker(
        Path("models/sensevoice-small/model.int8.onnx"),
        Path("models/sensevoice-small/tokens.txt"),
    )
    long_audio = read_wav_float32(Path("runtime/spikes/over-30-seconds.wav"))[: 30 * 16_000]
    try:
        worker.start()
        assert worker.health_check()
        print(f"Worker ready and healthy: pid={worker.pid}")
        print(f"Short result: {_short(worker)!r}")

        pcm = np.ascontiguousarray(long_audio[: 15 * 16_000]).tobytes()
        request = WorkerRequest(
            uuid4(),
            "transcribe",
            job_id=uuid4(),
            revision=1,
            audio=pcm,
        )
        started = time.perf_counter()
        serialized = pickle.dumps(request)
        restored = pickle.loads(serialized)
        elapsed_ms = (time.perf_counter() - started) * 1000
        assert restored.audio == pcm
        assert len(pcm) == 960_000
        print(f"15s PCM pickle round-trip: {len(pcm)} bytes, {elapsed_ms:.3f}ms")

        # Cancellation returns promptly; the subsequent request must discard the old response.
        cancel = CancellationToken()
        thread, outcome = _background_transcribe(worker, long_audio, cancel)
        time.sleep(0.1)
        cancel.cancel()
        thread.join(timeout=5.0)
        assert isinstance(outcome.get_nowait(), TranscriptionCancelledError)
        print(f"After cancelled long request, short result: {_short(worker)!r}")
        print("Late response drain and Job/request separation: OK")

        # Timeout terminates a potentially hung native worker; no blind retry.
        worker._transcribe_timeout = 0.05
        timeout = CancellationToken()
        thread, outcome = _background_transcribe(worker, long_audio, timeout)
        thread.join(timeout=10.0)
        assert isinstance(outcome.get_nowait(), TranscriptionTimeoutError)
        worker._transcribe_timeout = 60.0
        print("Timeout termination: OK")

        # Kill the real worker during native inference. Parent must restart and retry once.
        running = CancellationToken()
        thread, outcome = _background_transcribe(worker, long_audio, running)
        time.sleep(0.1)
        pid = worker.pid
        assert pid is not None
        psutil.Process(pid).terminate()
        thread.join(timeout=30.0)
        result = outcome.get_nowait()
        if isinstance(result, BaseException):
            raise result
        assert result == "ok"
        print(f"Crash after pid={pid}: restart and one retry succeeded; new pid={worker.pid}")
        print(f"Post-crash health={worker.health_check()}")
    finally:
        worker.stop()
    print("Worker stopped cleanly: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
