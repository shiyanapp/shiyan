"""RecordingSession binds a RecordingSession model to an AudioSource and produces AudioArtifact."""

import hashlib
import threading
import wave
from collections import deque
from pathlib import Path
from uuid import UUID

import numpy as np

from shiyan.audio.artifact import AudioArtifact, AudioArtifactState
from shiyan.audio.source import AudioSource
from shiyan.core.models import RecordingSession, utc_now


class RecordingSessionError(RuntimeError):
    pass


def _sha256_file(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as file:
        while True:
            chunk = file.read(65536)
            if not chunk:
                break
            hasher.update(chunk)
    return hasher.hexdigest()


class AudioRecordingSession:
    """Controller that writes AudioSource output to a temporary WAV and produces AudioArtifact."""

    def __init__(
        self,
        session: RecordingSession,
        source: AudioSource,
        output_path: Path,
    ) -> None:
        self._session = session
        self._source = source
        self._output_path = output_path
        self._wav_file: wave.Wave_write | None = None
        self._frame_count = 0
        self._max_rms = 0.0
        self._rms_history: deque[float] = deque(maxlen=100)
        self._lock = threading.Lock()
        self._artifact: AudioArtifact | None = None
        self._error: Exception | None = None
        self._cancelled = False

    @property
    def session_id(self) -> UUID:
        return self._session.session_id

    @property
    def output_path(self) -> Path:
        return self._output_path

    @property
    def frame_count(self) -> int:
        with self._lock:
            return self._frame_count

    @property
    def max_rms(self) -> float:
        with self._lock:
            return self._max_rms

    @property
    def rms_history(self) -> list[float]:
        with self._lock:
            return list(self._rms_history)

    def start(self) -> None:
        if self._wav_file is not None:
            raise RecordingSessionError("session has already been started")
        self._output_path.parent.mkdir(parents=True, exist_ok=True)
        self._wav_file = wave.open(str(self._output_path), "wb")
        self._wav_file.setnchannels(1)
        self._wav_file.setsampwidth(2)
        self._wav_file.setframerate(16_000)
        self._source.start(self._on_chunk)

    def stop(self) -> AudioArtifact:
        if self._artifact is not None:
            return self._artifact
        if self._wav_file is None:
            raise RecordingSessionError("session has not been started")
        self._source.stop()
        with self._lock:
            self._wav_file.close()
            self._wav_file = None
        sha256 = _sha256_file(self._output_path)
        state = AudioArtifactState.CANCELLED if self._cancelled else AudioArtifactState.COMPLETED
        if self._error is not None:
            state = AudioArtifactState.FAILED
        artifact = AudioArtifact(
            artifact_id=self.session_id,
            session_id=self.session_id,
            path=self._output_path,
            state=state,
            created_at=utc_now(),
            duration_ms=self._duration_ms,
            sample_rate=16_000,
            channels=1,
            frame_count=self._frame_count,
            sha256=sha256,
            error_reason=f"{type(self._error).__name__}: {self._error}" if self._error else None,
        )
        self._artifact = artifact
        return artifact

    def cancel(self) -> AudioArtifact:
        self._cancelled = True
        return self.stop()

    @property
    def _duration_ms(self) -> int:
        with self._lock:
            return int(round(self._frame_count * 1000 / 16_000))

    def _on_chunk(self, chunk: np.ndarray) -> None:
        with self._lock:
            if self._wav_file is None:
                return
            try:
                owned = np.asarray(chunk, dtype=np.float32).copy()
                pcm = (np.clip(owned, -1.0, 1.0) * 32767.0).astype("<i2")
                self._wav_file.writeframes(pcm.tobytes())
                self._frame_count += owned.shape[0]
                if owned.size:
                    rms = float(np.sqrt(np.mean(np.square(owned))))
                    self._max_rms = max(self._max_rms, rms)
                    self._rms_history.append(rms)
            except Exception as exc:
                self._error = exc
