"""Tests for immutable core domain models."""

from dataclasses import FrozenInstanceError, asdict
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest

from shiyan.core.models import (
    ContextSnapshot,
    DictationJob,
    InjectionStatus,
    JobState,
    ProfileSnapshot,
    RecordingSession,
    RecordingState,
    TargetSnapshot,
    new_job_id,
)

_NOW = datetime(2026, 1, 1, tzinfo=UTC)


def make_target() -> TargetSnapshot:
    return TargetSnapshot(
        hwnd=100,
        pid=200,
        focused_hwnd=101,
        captured_at=_NOW,
        process_name="code.exe",
        window_title="design.md - VS Code",
    )


def make_job() -> DictationJob:
    return DictationJob(
        job_id=new_job_id(),
        sequence=1,
        target=make_target(),
        context=ContextSnapshot(process_name="code.exe", dictionary=("Kubernetes",)),
        profile=ProfileSnapshot(profile_id="coding", name="Coding"),
        audio_path=Path("recordings/test.wav"),
        created_at=_NOW,
        updated_at=_NOW,
    )


def test_models_are_immutable_and_expose_stable_defaults() -> None:
    job = make_job()

    assert job.state is JobState.RECORDED
    assert job.revision == 0
    assert job.injection_status is InjectionStatus.NOT_ATTEMPTED
    assert job.context.dictionary == ("Kubernetes",)
    assert asdict(job)["target"]["hwnd"] == 100

    with pytest.raises(FrozenInstanceError):
        job.sequence = 2  # type: ignore[misc]


def test_recording_session_has_independent_identity_and_target() -> None:
    session = RecordingSession(
        session_id=uuid4(),
        sequence=1,
        target=make_target(),
        audio_path=Path("recordings/test.wav"),
        started_at=_NOW,
        state=RecordingState.RECORDING_PENDING,
    )

    assert session.state is RecordingState.RECORDING_PENDING
    assert session.target.hwnd == 100


def test_target_rejects_invalid_handles_and_naive_time() -> None:
    with pytest.raises(ValueError, match="positive"):
        TargetSnapshot(hwnd=0, pid=200, captured_at=_NOW)

    with pytest.raises(ValueError, match="timezone-aware"):
        TargetSnapshot(hwnd=100, pid=200, captured_at=datetime(2026, 1, 1))


def test_job_rejects_invalid_sequence_and_profile() -> None:
    job = make_job()
    with pytest.raises(ValueError, match="sequence"):
        DictationJob(
            job_id=job.job_id,
            sequence=0,
            target=job.target,
            context=job.context,
            profile=job.profile,
            audio_path=job.audio_path,
        )

    with pytest.raises(ValueError, match="profile_id"):
        ProfileSnapshot(profile_id=" ", name="Invalid")
