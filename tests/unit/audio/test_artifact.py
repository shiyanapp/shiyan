"""Tests for AudioArtifact integrity verification."""

import hashlib
import wave
from pathlib import Path
from typing import Any
from uuid import uuid4

import numpy as np
import pytest

from shiyan.audio.artifact import (
    ArtifactVerificationError,
    AudioArtifact,
    AudioArtifactState,
    verify_artifact,
)
from shiyan.core.models import utc_now


def _make_artifact(path: Path, **kwargs: Any) -> AudioArtifact:
    defaults: dict[str, Any] = {
        "artifact_id": uuid4(),
        "session_id": uuid4(),
        "path": path,
        "state": AudioArtifactState.COMPLETED,
        "created_at": utc_now(),
        "duration_ms": 1000,
        "sample_rate": 16000,
        "channels": 1,
        "frame_count": 16000,
        "sha256": "a" * 64,
        "error_reason": None,
    }
    defaults.update(kwargs)
    return AudioArtifact(**defaults)


def _write_mono_wav(path: Path, samples: np.ndarray, rate: int = 16000) -> None:
    pcm = (np.clip(samples, -1.0, 1.0) * 32767.0).astype("<i2")
    with wave.open(str(path), "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(rate)
        wav_file.writeframes(pcm.tobytes())


def test_artifact_rejects_negative_frames() -> None:
    with pytest.raises(ValueError, match="frame_count"):
        _make_artifact(Path("x.wav"), frame_count=-1)


def test_verify_passes_for_valid_wav(tmp_path: Path) -> None:
    path = tmp_path / "test.wav"
    samples = np.sin(np.linspace(0, np.pi * 2, 16000, dtype=np.float32)) * 0.5
    _write_mono_wav(path, samples)

    digest = hashlib.sha256(path.read_bytes()).hexdigest()

    artifact = _make_artifact(path, frame_count=16000, sha256=digest, duration_ms=1000)
    verify_artifact(artifact)


def test_verify_fails_on_missing_file(tmp_path: Path) -> None:
    artifact = _make_artifact(tmp_path / "missing.wav")
    with pytest.raises(ArtifactVerificationError, match="not found"):
        verify_artifact(artifact)


def test_verify_fails_on_empty_file(tmp_path: Path) -> None:
    path = tmp_path / "empty.wav"
    path.write_bytes(b"")
    artifact = _make_artifact(path, sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    with pytest.raises(ArtifactVerificationError, match="empty"):
        verify_artifact(artifact)


def test_verify_fails_on_channel_mismatch(tmp_path: Path) -> None:
    path = tmp_path / "stereo.wav"
    pcm = np.zeros(32000, dtype="<i2")
    with wave.open(str(path), "wb") as wav_file:
        wav_file.setnchannels(2)
        wav_file.setsampwidth(2)
        wav_file.setframerate(16000)
        wav_file.writeframes(pcm.tobytes())
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    artifact = _make_artifact(path, channels=1, frame_count=16000, sha256=digest)
    with pytest.raises(ArtifactVerificationError, match="channel"):
        verify_artifact(artifact)


def test_verify_fails_on_frame_count_mismatch(tmp_path: Path) -> None:
    path = tmp_path / "test.wav"
    pcm = np.zeros(16000, dtype="<i2")
    with wave.open(str(path), "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(16000)
        wav_file.writeframes(pcm.tobytes())
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    artifact = _make_artifact(path, frame_count=8000, sha256=digest)
    with pytest.raises(ArtifactVerificationError, match="frame count"):
        verify_artifact(artifact)


def test_verify_fails_on_sha256_mismatch(tmp_path: Path) -> None:
    path = tmp_path / "test.wav"
    pcm = np.zeros(16000, dtype="<i2")
    with wave.open(str(path), "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(16000)
        wav_file.writeframes(pcm.tobytes())
    artifact = _make_artifact(path, frame_count=16000, sha256="b" * 64)
    with pytest.raises(ArtifactVerificationError, match="SHA256"):
        verify_artifact(artifact)


def test_verify_fails_on_zero_frame_completed(tmp_path: Path) -> None:
    path = tmp_path / "empty.wav"
    with wave.open(str(path), "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(16000)
        wav_file.writeframes(b"")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    artifact = _make_artifact(path, frame_count=0, sha256=digest, duration_ms=0)
    with pytest.raises(ArtifactVerificationError, match="zero frames"):
        verify_artifact(artifact)


def test_verify_allows_zero_frames_for_cancelled(tmp_path: Path) -> None:
    path = tmp_path / "cancelled.wav"
    with wave.open(str(path), "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(16000)
        wav_file.writeframes(b"")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    artifact = _make_artifact(
        path, state=AudioArtifactState.CANCELLED, frame_count=0, sha256=digest, duration_ms=0
    )
    # Should not raise for cancelled state (only completed is forbidden zero frames).
    verify_artifact(artifact)
