"""Tests for AudioRecordingSession with mock sources."""

import time
from pathlib import Path
from uuid import uuid4

import numpy as np
import pytest

from shiyan.audio.artifact import AudioArtifactState, verify_artifact
from shiyan.audio.session import AudioRecordingSession, RecordingSessionError
from shiyan.audio.source import MockAudioSource
from shiyan.core.models import RecordingSession, RecordingState, TargetSnapshot, utc_now


def _make_target() -> TargetSnapshot:
    return TargetSnapshot(
        hwnd=1,
        pid=1,
        captured_at=utc_now(),
        process_name="test",
        window_title="test",
    )


def test_session_produces_completed_artifact(tmp_path: Path) -> None:
    path = tmp_path / "out.wav"
    frames = [np.ones(160, dtype=np.float32) * 0.2 for _ in range(10)]
    source = MockAudioSource(script=frames, frame_interval_ms=10.0)
    session_model = RecordingSession(
        session_id=uuid4(),
        sequence=1,
        target=_make_target(),
        audio_path=path,
        started_at=utc_now(),
        state=RecordingState.RECORDING_PENDING,
    )
    session = AudioRecordingSession(session_model, source, path)
    session.start()
    time.sleep(0.2)
    artifact = session.stop()
    assert artifact.state is AudioArtifactState.COMPLETED
    assert artifact.frame_count == 160 * 10
    assert artifact.path.exists()
    verify_artifact(artifact)


def test_session_cancel_produces_cancelled_artifact(tmp_path: Path) -> None:
    path = tmp_path / "out.wav"
    frames = [np.ones(160, dtype=np.float32) for _ in range(100)]
    source = MockAudioSource(script=frames, frame_interval_ms=10.0)
    session_model = RecordingSession(
        session_id=uuid4(),
        sequence=1,
        target=_make_target(),
        audio_path=path,
        started_at=utc_now(),
    )
    session = AudioRecordingSession(session_model, source, path)
    session.start()
    time.sleep(0.05)
    artifact = session.cancel()
    assert artifact.state is AudioArtifactState.CANCELLED
    assert artifact.path.exists()


def test_session_isolation_between_runs(tmp_path: Path) -> None:
    path1 = tmp_path / "a.wav"
    path2 = tmp_path / "b.wav"
    source1 = MockAudioSource(script=[np.ones(160, dtype=np.float32) * 0.1], frame_interval_ms=10.0)
    source2 = MockAudioSource(script=[np.ones(160, dtype=np.float32) * 0.2], frame_interval_ms=10.0)

    session1 = AudioRecordingSession(
        RecordingSession(uuid4(), 1, _make_target(), path1, utc_now()),
        source1,
        path1,
    )
    session1.start()
    artifact1 = session1.stop()

    session2 = AudioRecordingSession(
        RecordingSession(uuid4(), 2, _make_target(), path2, utc_now()),
        source2,
        path2,
    )
    session2.start()
    artifact2 = session2.stop()

    assert artifact1.frame_count == 160
    assert artifact2.frame_count == 160
    verify_artifact(artifact1)
    verify_artifact(artifact2)


def test_session_max_rms_tracked(tmp_path: Path) -> None:
    path = tmp_path / "out.wav"
    frames = [
        np.zeros(160, dtype=np.float32),
        np.ones(160, dtype=np.float32) * 0.5,
        np.zeros(160, dtype=np.float32),
    ]
    source = MockAudioSource(script=frames, frame_interval_ms=10.0)
    session = AudioRecordingSession(
        RecordingSession(uuid4(), 1, _make_target(), path, utc_now()),
        source,
        path,
    )
    session.start()
    time.sleep(0.1)
    artifact = session.stop()
    assert artifact.state is AudioArtifactState.COMPLETED
    assert session.max_rms > 0.4


def test_session_rejects_double_start(tmp_path: Path) -> None:
    path = tmp_path / "out.wav"
    source = MockAudioSource(script=[np.zeros(160, dtype=np.float32)])
    session = AudioRecordingSession(
        RecordingSession(uuid4(), 1, _make_target(), path, utc_now()),
        source,
        path,
    )
    session.start()
    with pytest.raises(RecordingSessionError, match="already"):
        session.start()
    session.stop()


def test_session_rejects_stop_before_start(tmp_path: Path) -> None:
    path = tmp_path / "out.wav"
    source = MockAudioSource(script=[])
    session = AudioRecordingSession(
        RecordingSession(uuid4(), 1, _make_target(), path, utc_now()),
        source,
        path,
    )
    with pytest.raises(RecordingSessionError, match="not been started"):
        session.stop()


def test_session_returns_same_artifact_on_repeat_stop(tmp_path: Path) -> None:
    path = tmp_path / "out.wav"
    source = MockAudioSource(script=[np.ones(160, dtype=np.float32)], frame_interval_ms=10.0)
    session = AudioRecordingSession(
        RecordingSession(uuid4(), 1, _make_target(), path, utc_now()),
        source,
        path,
    )
    session.start()
    time.sleep(0.05)
    artifact1 = session.stop()
    artifact2 = session.stop()
    assert artifact1 is artifact2
