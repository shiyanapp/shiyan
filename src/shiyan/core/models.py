"""Immutable domain models shared by recording, processing, and injection."""

from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4


def utc_now() -> datetime:
    """Return an aware UTC timestamp."""
    return datetime.now(UTC)


def _require_aware(value: datetime, field_name: str) -> None:
    if value.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware")


class RecordingState(StrEnum):
    IDLE = "idle"
    RECORDING_PENDING = "recording_pending"
    RECORDING_PTT = "recording_ptt"
    TAP_CANDIDATE = "tap_candidate"
    RECORDING_TOGGLE = "recording_toggle"
    ENDED = "ended"
    CANCELLED = "cancelled"


class JobState(StrEnum):
    RECORDED = "recorded"
    TRANSCRIBING = "transcribing"
    ENHANCING = "enhancing"
    READY_TO_INJECT = "ready_to_inject"
    WAITING_FOR_USER = "waiting_for_user"
    SUCCEEDED = "succeeded"
    NO_SPEECH = "no_speech"
    FAILED = "failed"


class InjectionStatus(StrEnum):
    NOT_ATTEMPTED = "not_attempted"
    ATTEMPTED = "attempted"
    BLOCKED_TARGET = "blocked_target"
    BLOCKED_FOCUS = "blocked_focus"
    BLOCKED_CLIPBOARD = "blocked_clipboard"
    COPIED_BY_USER = "copied_by_user"


class TerminalMode(StrEnum):
    AUTO = "auto"
    FORCE_ON = "force_on"
    FORCE_OFF = "force_off"


class AsyncStage(StrEnum):
    TRANSCRIBING = "transcribing"
    ENHANCING = "enhancing"


@dataclass(frozen=True, slots=True)
class TargetSnapshot:
    hwnd: int
    pid: int
    captured_at: datetime
    process_name: str = ""
    window_title: str = ""
    focused_hwnd: int | None = None

    def __post_init__(self) -> None:
        if self.hwnd <= 0 or self.pid <= 0:
            raise ValueError("target hwnd and pid must be positive")
        if self.focused_hwnd is not None and self.focused_hwnd <= 0:
            raise ValueError("focused_hwnd must be positive when present")
        _require_aware(self.captured_at, "captured_at")


@dataclass(frozen=True, slots=True)
class ContextSnapshot:
    process_name: str = ""
    window_title: str = ""
    url: str | None = None
    selected_text: str | None = None
    screen_context: str | None = None
    dictionary: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ProfileSnapshot:
    profile_id: str
    name: str
    enable_enhancement: bool = False
    stt_override: str | None = None
    llm_model: str | None = None
    system_prompt: str = ""
    paste_shortcut: str = "ctrl+v"
    terminal_mode: TerminalMode = TerminalMode.AUTO
    strip_trailing_period: bool = False
    auto_press_enter: bool = False

    def __post_init__(self) -> None:
        if not self.profile_id.strip():
            raise ValueError("profile_id must not be empty")


@dataclass(frozen=True, slots=True)
class RecordingSession:
    session_id: UUID
    sequence: int
    target: TargetSnapshot
    audio_path: Path
    started_at: datetime
    state: RecordingState = RecordingState.RECORDING_PENDING
    ended_at: datetime | None = None

    def __post_init__(self) -> None:
        if self.sequence <= 0:
            raise ValueError("sequence must be positive")
        _require_aware(self.started_at, "started_at")
        if self.ended_at is not None:
            _require_aware(self.ended_at, "ended_at")


_ALLOWED_TRANSITIONS: dict[JobState, frozenset[JobState]] = {
    JobState.RECORDED: frozenset({JobState.TRANSCRIBING, JobState.NO_SPEECH, JobState.FAILED}),
    JobState.TRANSCRIBING: frozenset(
        {JobState.ENHANCING, JobState.READY_TO_INJECT, JobState.FAILED}
    ),
    JobState.ENHANCING: frozenset({JobState.READY_TO_INJECT, JobState.FAILED}),
    JobState.READY_TO_INJECT: frozenset(
        {JobState.WAITING_FOR_USER, JobState.SUCCEEDED, JobState.FAILED}
    ),
    JobState.WAITING_FOR_USER: frozenset(
        {JobState.READY_TO_INJECT, JobState.SUCCEEDED, JobState.FAILED}
    ),
    JobState.NO_SPEECH: frozenset({JobState.TRANSCRIBING}),
    JobState.FAILED: frozenset({JobState.TRANSCRIBING}),
    JobState.SUCCEEDED: frozenset(),
}


class InvalidJobTransitionError(ValueError):
    """Raised when a Job attempts an undefined state transition."""


class StaleResponseError(ValueError):
    """Raised when a transition is conditional on an obsolete Job revision."""


@dataclass(frozen=True, slots=True)
class DictationJob:
    job_id: UUID
    sequence: int
    target: TargetSnapshot
    context: ContextSnapshot
    profile: ProfileSnapshot
    audio_path: Path
    duration_ms: int = 0
    state: JobState = JobState.RECORDED
    revision: int = 0
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)
    raw_text: str | None = None
    enhanced_text: str | None = None
    stt_engine: str | None = None
    stt_latency_ms: int | None = None
    llm_latency_ms: int | None = None
    end_to_end_latency_ms: int | None = None
    injection_status: InjectionStatus = InjectionStatus.NOT_ATTEMPTED
    error_reason: str | None = None

    def __post_init__(self) -> None:
        if self.sequence <= 0:
            raise ValueError("sequence must be positive")
        if self.duration_ms < 0 or self.revision < 0:
            raise ValueError("duration_ms and revision must not be negative")
        _require_aware(self.created_at, "created_at")
        _require_aware(self.updated_at, "updated_at")

    def transition(
        self,
        new_state: JobState,
        *,
        expected_revision: int | None = None,
        at: datetime | None = None,
        raw_text: str | None = None,
        enhanced_text: str | None = None,
        stt_engine: str | None = None,
        stt_latency_ms: int | None = None,
        llm_latency_ms: int | None = None,
        end_to_end_latency_ms: int | None = None,
        injection_status: InjectionStatus | None = None,
        error_reason: str | None = None,
    ) -> "DictationJob":
        """Return a new Job if the transition and optional revision are current."""
        if expected_revision is not None and expected_revision != self.revision:
            raise StaleResponseError(
                f"expected revision {expected_revision}, current revision is {self.revision}"
            )
        if new_state not in _ALLOWED_TRANSITIONS[self.state]:
            raise InvalidJobTransitionError(f"cannot transition from {self.state} to {new_state}")
        changed_at = at or utc_now()
        _require_aware(changed_at, "at")
        updates: dict[str, Any] = {
            "state": new_state,
            "revision": self.revision + 1,
            "updated_at": changed_at,
            "error_reason": error_reason,
        }
        if raw_text is not None:
            updates["raw_text"] = raw_text
        if enhanced_text is not None:
            updates["enhanced_text"] = enhanced_text
        if stt_engine is not None:
            updates["stt_engine"] = stt_engine
        if stt_latency_ms is not None:
            updates["stt_latency_ms"] = stt_latency_ms
        if llm_latency_ms is not None:
            updates["llm_latency_ms"] = llm_latency_ms
        if end_to_end_latency_ms is not None:
            updates["end_to_end_latency_ms"] = end_to_end_latency_ms
        if injection_status is not None:
            updates["injection_status"] = injection_status
        return replace(self, **updates)


@dataclass(frozen=True, slots=True)
class JobToken:
    """Identity and revision issued for one asynchronous stage invocation."""

    job_id: UUID
    revision: int
    stage: AsyncStage


def issue_job_token(job: DictationJob, stage: AsyncStage) -> JobToken:
    """Issue a callback token only while the Job is in the matching stage."""
    if job.state.value != stage.value:
        raise InvalidJobTransitionError(f"cannot issue {stage} token while Job is {job.state}")
    return JobToken(job_id=job.job_id, revision=job.revision, stage=stage)


def is_current_response(job: DictationJob, token: JobToken) -> bool:
    """Return whether an asynchronous callback is still allowed to mutate the Job."""
    return (
        token.job_id == job.job_id
        and token.revision == job.revision
        and token.stage.value == job.state.value
    )


def new_job_id() -> UUID:
    """Centralize Job ID creation for adapters and tests."""
    return uuid4()
