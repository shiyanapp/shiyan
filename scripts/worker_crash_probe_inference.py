"""
BUG-STT-001 Step 6: Kill worker DURING inference, then restart.
This is the closest reproduction of the real failure.
"""

import os
import pickle
import queue
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np

MAX_FRAME = 64 * 1024 * 1024
MODEL = Path("models/sensevoice-small/model.int8.onnx")
TOKENS = Path("models/sensevoice-small/tokens.txt")


def _read_exact(stream, size):
    chunks = []
    remaining = size
    while remaining:
        chunk = stream.read(remaining)
        if not chunk:
            return None
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def _read_frame(stream):
    header = _read_exact(stream, 4)
    if header is None:
        return None
    size = struct.unpack("!I", header)[0]
    payload = _read_exact(stream, size)
    return pickle.loads(payload)


def _write_frame(stream, obj):
    payload = pickle.dumps(obj, protocol=pickle.HIGHEST_PROTOCOL)
    stream.write(struct.pack("!I", len(payload)))
    stream.write(payload)
    stream.flush()


def child_main():
    import sherpa_onnx

    pid = os.getpid()
    responses = os.fdopen(os.dup(1), "wb", buffering=0)
    os.dup2(2, 1)

    _write_frame(responses, {"kind": "loading", "pid": pid})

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
    _write_frame(responses, {"kind": "ready", "pid": pid})

    # Echo loop with real inference
    while True:
        msg = _read_frame(sys.stdin.buffer)
        if msg is None:
            break
        if msg.get("kind") == "stop":
            _write_frame(responses, {"kind": "stopped"})
            break
        if msg.get("kind") == "transcribe":
            samples = np.frombuffer(msg["audio"], dtype=np.float32).copy()
            stream = recognizer.create_stream()
            stream.accept_waveform(16000, samples)
            recognizer.decode_stream(stream)
            text = stream.result.text
            _write_frame(responses, {"kind": "result", "text": text})
    return 0


class ProbeWorker:
    def __init__(self):
        self._process = None
        self._reader = None
        self._stderr_drain = None
        self._responses = queue.Queue(maxsize=16)
        self._reader_error = None
        self._stderr_tail = bytearray()

    def _read_responses(self):
        try:
            while True:
                response = _read_frame(self._process.stdout)
                if response is None:
                    return
                self._responses.put(response)
        except Exception as exc:
            self._reader_error = exc

    def _drain_stderr(self):
        while chunk := self._process.stderr.read(4096):
            self._stderr_tail.extend(chunk)

    def _terminate(self):
        proc = self._process
        if proc is not None:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=2.0)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=2.0)
            for stream in (proc.stdin, proc.stdout, proc.stderr):
                if stream is not None:
                    try:
                        stream.close()
                    except Exception:
                        pass
        self._process = None
        if self._reader is not None:
            self._reader.join(timeout=1.0)
        if self._stderr_drain is not None:
            self._stderr_drain.join(timeout=1.0)
        self._reader = None
        self._stderr_drain = None

    def start(self):
        self._terminate()
        self._responses = queue.Queue(maxsize=16)
        self._reader_error = None
        self._stderr_tail.clear()

        source_dir = Path(__file__).resolve().parent.parent
        site_packages = Path(sys.executable).parent.parent / "Lib" / "site-packages"
        env = os.environ.copy()
        env["PYTHONPATH"] = os.pathsep.join([str(source_dir), str(site_packages)])

        self._process = subprocess.Popen(
            [sys.executable, __file__, "--child"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            bufsize=0,
            env=env,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        self._reader = threading.Thread(target=self._read_responses, daemon=True)
        self._reader.start()
        self._stderr_drain = threading.Thread(target=self._drain_stderr, daemon=True)
        self._stderr_drain.start()

        deadline = time.monotonic() + 30.0
        while time.monotonic() < deadline:
            try:
                msg = self._responses.get(timeout=0.05)
            except queue.Empty:
                if not self.is_alive():
                    code = self._process.returncode if self._process else "?"
                    tail = self._stderr_tail.decode("utf-8", errors="replace")[-500:]
                    raise RuntimeError(f"died startup exitcode={code} stderr={tail}")
                continue
            if msg.get("kind") == "ready":
                return msg
        raise TimeoutError("startup timeout")

    def is_alive(self):
        return self._process is not None and self._process.poll() is None

    def transcribe(self, audio_bytes: bytes):
        _write_frame(self._process.stdin, {"kind": "transcribe", "audio": audio_bytes})
        deadline = time.monotonic() + 30.0
        while time.monotonic() < deadline:
            try:
                msg = self._responses.get(timeout=0.05)
            except queue.Empty:
                if not self.is_alive():
                    raise RuntimeError("died during transcribe")
                continue
            if msg.get("kind") == "result":
                return msg
        raise TimeoutError("transcribe timeout")

    def kill(self):
        if self._process and self._process.poll() is None:
            self._process.kill()
            self._process.wait(timeout=5.0)
        self._terminate()


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--child":
        raise SystemExit(child_main())

    # Generate a 5-second synthetic audio
    samples = (np.sin(np.linspace(0, np.pi * 2 * 440, 5 * 16000, dtype=np.float32)) * 0.1)
    audio_bytes = samples.tobytes()

    TRIALS = 20
    failures = 0

    for i in range(TRIALS):
        w = ProbeWorker()
        try:
            msg = w.start()
            print(f"Trial {i+1}/{TRIALS}: ready pid={msg['pid']}")
        except Exception as exc:
            print(f"Trial {i+1}/{TRIALS}: FIRST START FAILED: {exc}")
            failures += 1
            continue

        # Start a transcription, then kill mid-inference
        # Send request but don't wait for result
        _write_frame(w._process.stdin, {"kind": "transcribe", "audio": audio_bytes})
        time.sleep(0.05)  # Give it a moment to enter inference
        print(f"  -> killing mid-inference")
        w.kill()
        print(f"  exitcode={w._process.returncode if w._process else '?'}")

        # Restart
        w2 = ProbeWorker()
        try:
            msg2 = w2.start()
            # Verify it can actually transcribe
            result = w2.transcribe(audio_bytes)
            print(f"  restart OK: pid={msg2['pid']} text={result.get('text', 'N/A')!r}")
        except Exception as exc:
            print(f"  RESTART FAILED: {exc}")
            failures += 1
        finally:
            w2.kill()
        time.sleep(0.5)

    print(f"\nResult: {failures}/{TRIALS} failures")
    raise SystemExit(1 if failures else 0)
