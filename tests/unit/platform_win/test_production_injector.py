"""Tests for ProductionInjector path selection and error handling."""

from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from shiyan.core.models import (
    ContextSnapshot,
    DictationJob,
    InjectionStatus,
    JobState,
    ProfileSnapshot,
    TargetSnapshot,
)
from shiyan.platform_win.production_injector import ProductionInjector


def _make_target(
    *, process_name: str = "notepad.exe", focused_hwnd: int | None = None
) -> TargetSnapshot:
    return TargetSnapshot(
        hwnd=100,
        pid=200,
        focused_hwnd=focused_hwnd,
        captured_at=datetime(2026, 1, 1, tzinfo=UTC),
        process_name=process_name,
        window_title="test",
    )


def _make_job(*, text: str = "hello", focused_hwnd: int | None = None) -> DictationJob:
    return DictationJob(
        job_id=uuid4(),
        sequence=1,
        target=_make_target(focused_hwnd=focused_hwnd),
        context=ContextSnapshot(),
        profile=ProfileSnapshot(profile_id="default", name="Default"),
        audio_path=Path("x.wav"),
        enhanced_text=text,
        state=JobState.READY_TO_INJECT,
    )


def test_inject_returns_failure_when_no_text() -> None:
    job = _make_job(text="")
    # Create job with empty enhanced_text directly
    job = DictationJob(
        job_id=uuid4(),
        sequence=1,
        target=_make_target(),
        context=ContextSnapshot(),
        profile=ProfileSnapshot(profile_id="default", name="Default"),
        audio_path=Path("x.wav"),
        enhanced_text="",
        state=JobState.READY_TO_INJECT,
    )
    injector = ProductionInjector()
    result = injector.inject(job)
    assert not result.success
    assert result.method == "validation"


def test_finalize_success_transition() -> None:
    injector = ProductionInjector()
    job = _make_job()
    # With mocked out inspector, validation fails -> waiting_for_user
    assert job.state is JobState.READY_TO_INJECT
    # Test the public finalize_job with a synthetic result
    success_result = type(
        "R",
        (),
        {
            "success": True,
            "method": "test",
            "text": "hi",
            "error": None,
        },
    )()
    final = injector.finalize_job(job, success_result)
    assert final.state is JobState.SUCCEEDED
    assert final.injection_status is InjectionStatus.ATTEMPTED


def test_finalize_failure_transition() -> None:
    injector = ProductionInjector()
    job = _make_job()
    fail_result = type(
        "R",
        (),
        {
            "success": False,
            "method": "test",
            "text": "",
            "error": "boom",
        },
    )()
    final = injector.finalize_job(job, fail_result)
    assert final.state is JobState.WAITING_FOR_USER
    assert final.injection_status is InjectionStatus.BLOCKED_TARGET
    assert final.error_reason == "boom"
