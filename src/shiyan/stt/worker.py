"""Isolated SenseVoice subprocess with framed IPC and one crash retry."""

import os
import pickle
import queue
import struct
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import numpy as np

from shiyan.stt.base import (
    BaseTranscriber,
    CancellationToken,
    TranscriberCapabilities,
    TranscriptionResult,
)

_MAX_FRAME_BYTES = 64 * 1024 * 1024


class WorkerCrashedError(RuntimeError):
    pass


class TranscriptionTimeoutError(TimeoutError):
    pass


class InferenceProcessError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class WorkerRequest:
    request_id: UUID
    kind: str
    job_id: UUID | None = None
    revision: int | None = None
    audio: bytes | None = None
    language: str = "auto"
    hints: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class WorkerResponse:
    request_id: UUID
    kind: str
    job_id: UUID | None = None
    revision: int | None = None
    result: TranscriptionResult | None = None
    error: str | None = None
    worker_pid: int | None = None


def _read_exact(stream: Any, size: int) -> bytes | None:
    chunks: list[bytes] = []
    remaining = size
    while remaining:
        chunk = stream.read(remaining)
        if not chunk:
            return None
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def _read_frame(stream: Any) -> WorkerRequest | WorkerResponse | None:
    header = _read_exact(stream, 4)
    if header is None:
        return None
    size = struct.unpack("!I", header)[0]
    if size > _MAX_FRAME_BYTES:
        raise ValueError(f"IPC frame exceeds {_MAX_FRAME_BYTES} bytes")
    payload = _read_exact(stream, size)
    if payload is None:
        raise EOFError("truncated IPC frame")
    message = pickle.loads(payload)
    if not isinstance(message, (WorkerRequest, WorkerResponse)):
        raise TypeError("unexpected IPC message type")
    return message


def _write_frame(stream: Any, message: WorkerRequest | WorkerResponse) -> None:
    payload = pickle.dumps(message, protocol=pickle.HIGHEST_PROTOCOL)
    if len(payload) > _MAX_FRAME_BYTES:
        raise ValueError("IPC frame is too large")
    stream.write(struct.pack("!I", len(payload)))
    stream.write(payload)
    stream.flush()


def worker_main(
    model_path: str,
    tokens_path: str,
    num_threads: int | None,
    requests: Any,
    responses: Any,
) -> None:
    """Child entry point over binary streams; no user text is written to logs."""
    try:
        _write_frame(
            responses,
            WorkerResponse(uuid4(), "loading", worker_pid=os.getpid()),
        )
        from shiyan.stt.sensevoice import SenseVoiceTranscriber

        engine = SenseVoiceTranscriber(
            Path(model_path),
            Path(tokens_path),
            num_threads=num_threads,
        )
        _write_frame(
            responses,
            WorkerResponse(uuid4(), "ready", worker_pid=os.getpid()),
        )
        while True:
            request = _read_frame(requests)
            if request is None:
                return
            if not isinstance(request, WorkerRequest):
                raise TypeError("child received a non-request message")
            if request.kind == "stop":
                _write_frame(responses, WorkerResponse(request.request_id, "stopped"))
                return
            if request.kind == "health":
                _write_frame(responses, WorkerResponse(request.request_id, "health"))
                continue
            if request.kind != "transcribe":
                _write_frame(
                    responses,
                    WorkerResponse(request.request_id, "error", error="unknown request"),
                )
                continue
            try:
                if request.audio is None or request.job_id is None or request.revision is None:
                    raise ValueError("invalid transcription request")
                audio = np.frombuffer(request.audio, dtype=np.float32).copy()
                result = engine.transcribe(
                    audio,
                    language=request.language,
                    hints=request.hints,
                    job_id=request.job_id,
                    cancel_token=CancellationToken(),
                )
                _write_frame(
                    responses,
                    WorkerResponse(
                        request.request_id,
                        "result",
                        job_id=request.job_id,
                        revision=request.revision,
                        result=result,
                    ),
                )
            except Exception as exc:
                _write_frame(
                    responses,
                    WorkerResponse(
                        request.request_id,
                        "error",
                        job_id=request.job_id,
                        revision=request.revision,
                        error=f"{type(exc).__name__}: {exc}",
                    ),
                )
    except Exception as exc:
        _write_frame(
            responses,
            WorkerResponse(uuid4(), "fatal", error=f"{type(exc).__name__}: {exc}"),
        )


def _child_main() -> int:
    import argparse

    # ``python -m`` loads this file as __main__. Keep pickle identities canonical
    # in both directions instead of emitting __main__.WorkerResponse.
    sys.modules["shiyan.stt.worker"] = sys.modules[__name__]
    WorkerRequest.__module__ = "shiyan.stt.worker"
    WorkerResponse.__module__ = "shiyan.stt.worker"

    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True)
    parser.add_argument("--tokens", required=True)
    parser.add_argument("--threads", type=int)
    args = parser.parse_args()

    # Preserve a binary response channel, then send native stdout to stderr so
    # occasional C/C++ diagnostics cannot corrupt length-prefixed IPC frames.
    responses = os.fdopen(os.dup(1), "wb", buffering=0)
    os.dup2(2, 1)
    worker_main(args.model, args.tokens, args.threads, sys.stdin.buffer, responses)
    return 0


def _python_command() -> tuple[str, dict[str, str]]:
    env = os.environ.copy()
    # PyInstaller frozen environment
    if getattr(sys, "frozen", False):
        executable = str(sys.executable)
        env["SHIYAN_WORKER"] = "1"
        return executable, env

    executable = str(getattr(sys, "_base_executable", sys.executable))
    source_dir = Path(__file__).resolve().parents[2]
    site_packages = Path(sys.executable).parent.parent / "Lib" / "site-packages"
    entries = [str(source_dir), str(site_packages)]
    if existing := env.get("PYTHONPATH"):
        entries.append(existing)
    env["PYTHONPATH"] = os.pathsep.join(entries)
    return executable, env


class SenseVoiceWorker(BaseTranscriber):
    def __init__(
        self,
        model_path: Path,
        tokens_path: Path,
        *,
        num_threads: int | None = None,
        startup_timeout_seconds: float = 20.0,
        transcribe_timeout_seconds: float = 60.0,
    ) -> None:
        self._model_path = model_path
        self._tokens_path = tokens_path
        self._num_threads = num_threads
        self._startup_timeout = startup_timeout_seconds
        self._transcribe_timeout = transcribe_timeout_seconds
        self._process: subprocess.Popen[bytes] | None = None
        self._responses: queue.Queue[WorkerResponse] = queue.Queue(maxsize=8)
        self._reader: threading.Thread | None = None
        self._stderr_drain: threading.Thread | None = None
        self._reader_error: Exception | None = None
        self._stderr_tail = bytearray()
        self._startup_stage = "not_started"

    @property
    def capabilities(self) -> TranscriberCapabilities:
        return TranscriberCapabilities(
            streaming=False,
            hotwords=False,
            languages=("auto", "zh", "en", "ja", "ko", "yue"),
            requires_network=False,
        )

    @property
    def pid(self) -> int | None:
        return self._process.pid if self._process is not None else None

    def is_available(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def start(self) -> None:
        if self.is_available():
            return
        self._spawn_process()
        self._await_startup()

    def _spawn_process(self) -> None:
        """Create the process and reader threads without waiting for model loading."""
        self._terminate()
        self._responses = queue.Queue(maxsize=8)
        self._reader_error = None
        self._stderr_tail.clear()
        self._startup_stage = "spawn"
        executable, env = _python_command()
        # PyInstaller frozen build: main exe detects SHIYAN_WORKER env var
        # and routes to worker child main instead of launching the GUI.
        is_frozen = getattr(sys, "frozen", False)
        if is_frozen:
            command = [
                executable,
                "--model",
                str(self._model_path),
                "--tokens",
                str(self._tokens_path),
            ]
        else:
            command = [
                executable,
                "-m",
                "shiyan.stt.worker",
                "--model",
                str(self._model_path),
                "--tokens",
                str(self._tokens_path),
            ]
        if self._num_threads is not None:
            command.extend(["--threads", str(self._num_threads)])
        creationflags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        self._process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            bufsize=0,
            env=env,
            creationflags=creationflags,
        )
        self._reader = threading.Thread(
            target=self._read_responses,
            name="shiyan-worker-reader",
            daemon=True,
        )
        self._reader.start()
        self._stderr_drain = threading.Thread(
            target=self._drain_stderr,
            name="shiyan-worker-stderr",
            daemon=True,
        )
        self._stderr_drain.start()

    def _await_startup(self) -> None:
        deadline = time.monotonic() + self._startup_timeout
        while time.monotonic() < deadline:
            try:
                response = self._responses.get(timeout=0.05)
            except queue.Empty:
                if self._reader_error is not None:
                    raise InferenceProcessError(
                        f"worker response reader failed: {self._reader_error}"
                    ) from self._reader_error
                if not self.is_available():
                    assert self._process is not None
                    raise WorkerCrashedError(
                        f"inference worker exited during startup: "
                        f"exitcode={self._process.returncode}, stage={self._startup_stage}, "
                        f"stderr={self._stderr_diagnostic()}"
                    ) from None
                continue
            if response.kind == "loading":
                self._startup_stage = "model_loading"
                continue
            if response.kind == "ready":
                self._startup_stage = "ready"
                return
            if response.kind in {"fatal", "error"}:
                raise InferenceProcessError(response.error or "worker startup failed")
        self._terminate()
        raise TimeoutError(
            f"inference worker startup timed out at {self._startup_stage}; "
            f"stderr={self._stderr_diagnostic()}"
        )

    def health_check(self, timeout_seconds: float = 2.0) -> bool:
        if not self.is_available():
            return False
        request = WorkerRequest(uuid4(), "health")
        self._send(request)
        deadline = time.monotonic() + timeout_seconds
        while time.monotonic() < deadline:
            try:
                response = self._responses.get(timeout=0.05)
            except queue.Empty:
                if not self.is_available():
                    return False
                continue
            if response.request_id == request.request_id:
                return response.kind == "health"
        return False

    def transcribe(
        self,
        audio: np.ndarray | Path,
        *,
        language: str,
        hints: tuple[str, ...],
        job_id: UUID,
        cancel_token: CancellationToken,
        revision: int = 0,
    ) -> TranscriptionResult:
        if isinstance(audio, Path):
            from shiyan.audio.recorder import read_wav_float32

            samples = read_wav_float32(audio)
        else:
            samples = np.ascontiguousarray(audio, dtype=np.float32)
        if samples.ndim != 1:
            raise ValueError("worker input must be mono")
        payload = samples.tobytes()

        for attempt in range(2):
            cancel_token.raise_if_cancelled()
            if not self.is_available():
                self.start()
            try:
                return self._transcribe_once(
                    payload,
                    language=language,
                    hints=hints,
                    job_id=job_id,
                    revision=revision,
                    cancel_token=cancel_token,
                )
            except WorkerCrashedError:
                self._terminate()
                if attempt == 1:
                    raise
                time.sleep(0.5)
            except TranscriptionTimeoutError:
                self._terminate()
                raise
        raise AssertionError("unreachable crash retry state")

    def _transcribe_once(
        self,
        payload: bytes,
        *,
        language: str,
        hints: tuple[str, ...],
        job_id: UUID,
        revision: int,
        cancel_token: CancellationToken,
    ) -> TranscriptionResult:
        request = WorkerRequest(
            request_id=uuid4(),
            kind="transcribe",
            job_id=job_id,
            revision=revision,
            audio=payload,
            language=language,
            hints=hints,
        )
        self._send(request)
        deadline = time.monotonic() + self._transcribe_timeout
        while time.monotonic() < deadline:
            cancel_token.raise_if_cancelled()
            if not self.is_available():
                raise WorkerCrashedError("inference worker crashed during transcription")
            try:
                response = self._responses.get(timeout=0.02)
            except queue.Empty:
                continue
            if response.request_id != request.request_id:
                continue
            if response.job_id != job_id or response.revision != revision:
                continue
            if response.kind == "error":
                raise InferenceProcessError(response.error or "transcription failed")
            result = response.result
            if not isinstance(result, TranscriptionResult):
                raise InferenceProcessError("worker returned no valid result")
            cancel_token.raise_if_cancelled()
            return result
        raise TranscriptionTimeoutError("inference worker transcription timed out")

    def _send(self, request: WorkerRequest) -> None:
        if self._process is None or self._process.stdin is None or not self.is_available():
            raise WorkerCrashedError("inference worker input is unavailable")
        try:
            _write_frame(self._process.stdin, request)
        except (BrokenPipeError, OSError) as exc:
            raise WorkerCrashedError("inference worker input closed") from exc

    def _read_responses(self) -> None:
        assert self._process is not None and self._process.stdout is not None
        try:
            while True:
                response = _read_frame(self._process.stdout)
                if response is None:
                    return
                if not isinstance(response, WorkerResponse):
                    raise TypeError("parent received a non-response message")
                self._responses.put(response)
        except Exception as exc:
            self._reader_error = exc

    def _drain_stderr(self) -> None:
        assert self._process is not None and self._process.stderr is not None
        while chunk := self._process.stderr.read(4096):
            self._stderr_tail.extend(chunk)
            if len(self._stderr_tail) > 16_384:
                del self._stderr_tail[:-16_384]

    def _stderr_diagnostic(self) -> str:
        return self._stderr_tail.decode("utf-8", errors="replace").strip()[-2000:]

    def stop(self) -> None:
        if self.is_available():
            self._send(WorkerRequest(uuid4(), "stop"))
            assert self._process is not None
            try:
                self._process.wait(timeout=2.0)
            except subprocess.TimeoutExpired:
                pass
        self._terminate()

    def _terminate(self) -> None:
        process = self._process
        if process is not None:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=2.0)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=2.0)
            for stream in (process.stdin, process.stdout, process.stderr):
                if stream is not None:
                    stream.close()
        self._process = None
        if self._reader is not None:
            self._reader.join(timeout=1.0)
        if self._stderr_drain is not None:
            self._stderr_drain.join(timeout=1.0)
        self._reader = None
        self._stderr_drain = None

    def __enter__(self) -> "SenseVoiceWorker":
        self.start()
        return self

    def __exit__(self, *exc_info: Any) -> None:
        self.stop()


if __name__ == "__main__":
    raise SystemExit(_child_main())
