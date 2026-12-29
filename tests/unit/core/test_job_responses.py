"""Tests for Job transitions and stale asynchronous responses."""

from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest

from shiyan.core.models import (
    AsyncStage,
    ContextSnapshot,
    DictationJob,
    InjectionStatus,
    InvalidJobTransitionError,
    JobState,
    JobToken,
    ProfileSnapshot,
    StaleResponseError,
    TargetSnapshot,
    is_current_response,
    issue_job_token,
)

_NOW = datetime(2026, 1, 1, tzinfo=UTC)


def make_job() -> DictationJob:
    target = TargetSnapshot(hwnd=100, pid=200, captured_at=_NOW)
    return DictationJob(
        job_id=uuid4(),
        sequence=1,
        target=target,
        context=ContextSnapshot(),
        profile=ProfileSnapshot(profile_id="default", name="Default"),
        audio_path=Path("recordings/test.wav"),
        created_at=_NOW,
        updated_at=_NOW,
    )


def test_stt_response_is_accepted_only_at_its_issued_revision() -> None:
    transcribing = make_job().transition(JobState.TRANSCRIBING)
    token = issue_job_token(transcribing, AsyncStage.TRANSCRIBING)

    enhancing = transcribing.transition(
        JobState.ENHANCING,
        expected_revision=token.revision,
        raw_text="原始识别稿",
        stt_engine="sensevoice",
    )

    assert is_current_response(transcribing, token)
    assert not is_current_response(enhancing, token)
    assert enhancing.revision == transcribing.revision + 1
    assert enhancing.raw_text == "原始识别稿"
    assert enhancing.stt_engine == "sensevoice"


def test_llm_timeout_fallback_invalidates_late_response() -> None:
    enhancing = (
        make_job()
        .transition(JobState.TRANSCRIBING)
        .transition(
            JobState.ENHANCING,
            raw_text="原始识别稿",
        )
    )
    token = issue_job_token(enhancing, AsyncStage.ENHANCING)

    ready = enhancing.transition(
        JobState.READY_TO_INJECT,
        expected_revision=token.revision,
        enhanced_text=enhancing.raw_text,
        error_reason="llm_timeout",
    )

    assert ready.enhanced_text == "原始识别稿"
    assert ready.error_reason == "llm_timeout"
    assert not is_current_response(ready, token)
    with pytest.raises(StaleResponseError):
        ready.transition(JobState.SUCCEEDED, expected_revision=token.revision)


def test_worker_restart_and_duplicate_callbacks_cannot_reuse_old_token() -> None:
    transcribing = make_job().transition(JobState.TRANSCRIBING)
    token = issue_job_token(transcribing, AsyncStage.TRANSCRIBING)

    failed = transcribing.transition(JobState.FAILED, error_reason="worker_crash")
    retrying = failed.transition(JobState.TRANSCRIBING)

    assert not is_current_response(failed, token)
    assert not is_current_response(retrying, token)
    assert retrying.revision == token.revision + 2


def test_token_from_another_job_is_rejected() -> None:
    first = make_job().transition(JobState.TRANSCRIBING)
    second = make_job().transition(JobState.TRANSCRIBING)
    token = issue_job_token(first, AsyncStage.TRANSCRIBING)

    assert not is_current_response(second, token)


def test_wrong_stage_token_is_rejected() -> None:
    recorded = make_job()

    with pytest.raises(InvalidJobTransitionError, match="cannot issue"):
        issue_job_token(recorded, AsyncStage.ENHANCING)

    foreign = JobToken(job_id=recorded.job_id, revision=0, stage=AsyncStage.ENHANCING)
    assert not is_current_response(recorded, foreign)


def test_invalid_transition_is_rejected_without_mutating_job() -> None:
    recorded = make_job()

    with pytest.raises(InvalidJobTransitionError, match="cannot transition"):
        recorded.transition(JobState.SUCCEEDED)

    assert recorded.state is JobState.RECORDED
    assert recorded.revision == 0


def test_waiting_for_user_can_retry_or_complete_by_manual_copy() -> None:
    ready = (
        make_job()
        .transition(JobState.TRANSCRIBING)
        .transition(JobState.READY_TO_INJECT, raw_text="文本")
    )
    waiting = ready.transition(
        JobState.WAITING_FOR_USER,
        injection_status=InjectionStatus.BLOCKED_TARGET,
        error_reason="target_changed",
    )
    copied = waiting.transition(
        JobState.SUCCEEDED,
        expected_revision=waiting.revision,
        injection_status=InjectionStatus.COPIED_BY_USER,
    )

    assert waiting.injection_status is InjectionStatus.BLOCKED_TARGET
    assert copied.injection_status is InjectionStatus.COPIED_BY_USER
    assert copied.error_reason is None
    assert not is_current_response(
        copied,
        JobToken(job_id=copied.job_id, revision=copied.revision, stage=AsyncStage.ENHANCING),
    )
