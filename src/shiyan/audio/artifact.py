"""AudioArtifact model and integrity verification."""

import hashlib
import wave
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from uuid import UUID


class AudioArtifactState(StrEnum):
    COMPLETED = "completed"
    PARTIAL = "partial"
    CANCELLED = "cancelled"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class AudioArtifact:
    artifact_id: UUID
    session_id: UUID
    path: Path
    state: AudioArtifactState
    created_at: datetime
    duration_ms: int
    sample_rate: int
    channels: int
    frame_count: int
    sha256: str
    error_reason: str | None = None

    def __post_init__(self) -> None:
        if self.frame_count < 0:
            raise ValueError("frame_count must not be negative")
        if self.duration_ms < 0:
            raise ValueError("duration_ms must not be negative")
        if not self.path.name:
            raise ValueError("path must not be empty")


class ArtifactVerificationError(ValueError):
    pass


def verify_artifact(artifact: AudioArtifact) -> None:
    """Verify container, format consistency, frame count and SHA256 without loading STT."""
    if not artifact.path.is_file():
        raise ArtifactVerificationError(f"file not found: {artifact.path}")
    size = artifact.path.stat().st_size
    if size == 0:
        raise ArtifactVerificationError("artifact file is empty")
    if artifact.state is AudioArtifactState.COMPLETED and artifact.frame_count == 0:
        raise ArtifactVerificationError("completed artifact has zero frames")
    try:
        with wave.open(str(artifact.path), "rb") as wav_file:
            channels = wav_file.getnchannels()
            rate = wav_file.getframerate()
            width = wav_file.getsampwidth()
            frames = wav_file.getnframes()
            if channels != artifact.channels:
                raise ArtifactVerificationError(
                    f"channel mismatch: expected {artifact.channels}, got {channels}"
                )
            if rate != artifact.sample_rate:
                raise ArtifactVerificationError(
                    f"sample rate mismatch: expected {artifact.sample_rate}, got {rate}"
                )
            if width != 2:
                raise ArtifactVerificationError(f"expected 16-bit PCM, got width {width}")
            if frames != artifact.frame_count:
                raise ArtifactVerificationError(
                    f"frame count mismatch: expected {artifact.frame_count}, got {frames}"
                )
            # Read all frames to ensure no truncation.
            data = wav_file.readframes(frames)
            if len(data) != frames * channels * width:
                raise ArtifactVerificationError("truncated frame data")
    except wave.Error as exc:
        raise ArtifactVerificationError(f"invalid WAV container: {exc}") from exc

    hasher = hashlib.sha256()
    with artifact.path.open("rb") as file:
        while True:
            chunk = file.read(65536)
            if not chunk:
                break
            hasher.update(chunk)
    digest = hasher.hexdigest()
    if digest != artifact.sha256:
        raise ArtifactVerificationError(
            f"SHA256 mismatch: expected {artifact.sha256}, got {digest}"
        )
