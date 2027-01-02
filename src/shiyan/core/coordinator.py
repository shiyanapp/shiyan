"""Pure hotkey/recording state machine with an injectable monotonic clock."""

import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID, uuid4

from shiyan.core.models import RecordingState


class RecordingCommand(StrEnum):
    NONE = "none"
    START = "start"
    ENTER_TOGGLE = "enter_toggle"  # retained for demo/API compatibility
    STOP = "stop"
    CANCEL = "cancel"
    QUEUE_FULL = "queue_full"


@dataclass(frozen=True, slots=True)
class RecordingTransition:
    previous: RecordingState
    current: RecordingState
    command: RecordingCommand
    session_id: UUID | None = None
    reason: str | None = None


class RecordingStateMachine:
    """Classify PTT and double-click Toggle gestures independently of Windows."""

    def __init__(
        self,
        *,
        clock: Callable[[], float] = time.monotonic,
        id_factory: Callable[[], UUID] = uuid4,
        threshold_seconds: float = 0.300,
        double_click_seconds: float = 0.300,
    ) -> None:
        if threshold_seconds <= 0:
            raise ValueError("threshold_seconds must be positive")
        if double_click_seconds <= 0:
            raise ValueError("double_click_seconds must be positive")
        self._clock = clock
        self._id_factory = id_factory
        self._threshold = threshold_seconds
        self._double_click = double_click_seconds
        self._state = RecordingState.IDLE
        self._session_id: UUID | None = None
        self._session_started_at: float | None = None
        self._toggle_press_started_at: float | None = None
        self._tap_candidate_until: float | None = None

    @property
    def state(self) -> RecordingState:
        return self._state

    @property
    def active_session_id(self) -> UUID | None:
        return self._session_id

    def on_key_down(
        self,
        *,
        auto_repeat: bool = False,
        queue_has_capacity: bool = True,
    ) -> RecordingTransition:
        """Start provisional PTT, or promote a tap candidate to Toggle."""
        if auto_repeat:
            return self._unchanged()

        if self._state is RecordingState.TAP_CANDIDATE:
            if not queue_has_capacity:
                previous = self._state
                self._reset_to_idle()
                return RecordingTransition(
                    previous=previous,
                    current=RecordingState.IDLE,
                    command=RecordingCommand.QUEUE_FULL,
                    reason="queue_full",
                )
            previous = self._state
            self._session_id = self._id_factory()
            self._state = RecordingState.RECORDING_TOGGLE
            self._tap_candidate_until = None
            # The keyup from this second click must not stop the new Toggle session.
            self._toggle_press_started_at = None
            return RecordingTransition(
                previous=previous,
                current=self._state,
                command=RecordingCommand.START,
                session_id=self._session_id,
                reason="toggle_double_click",
            )

        if self._state is RecordingState.IDLE:
            if not queue_has_capacity:
                return RecordingTransition(
                    previous=self._state,
                    current=self._state,
                    command=RecordingCommand.QUEUE_FULL,
                    reason="queue_full",
                )
            self._session_id = self._id_factory()
            self._session_started_at = self._clock()
            self._state = RecordingState.RECORDING_PENDING
            return RecordingTransition(
                previous=RecordingState.IDLE,
                current=self._state,
                command=RecordingCommand.START,
                session_id=self._session_id,
            )

        if self._state is RecordingState.RECORDING_TOGGLE:
            self._toggle_press_started_at = self._clock()

        return self._unchanged()

    def on_tick(self) -> RecordingTransition:
        """Promote PTT after the hold threshold, or expire a tap candidate."""
        now = self._clock()
        if (
            self._state is RecordingState.RECORDING_PENDING
            and self._session_started_at is not None
            and now - self._session_started_at >= self._threshold
        ):
            previous = self._state
            self._state = RecordingState.RECORDING_PTT
            return RecordingTransition(
                previous=previous,
                current=self._state,
                command=RecordingCommand.NONE,
                session_id=self._session_id,
            )

        if (
            self._state is RecordingState.TAP_CANDIDATE
            and self._tap_candidate_until is not None
            and now >= self._tap_candidate_until
        ):
            previous = self._state
            self._reset_to_idle()
            return RecordingTransition(
                previous=previous,
                current=RecordingState.IDLE,
                command=RecordingCommand.NONE,
                reason="tap_candidate_expired",
            )
        return self._unchanged()

    def on_key_up(self) -> RecordingTransition:
        """Create a tap candidate, finish PTT, or finish an active Toggle."""
        now = self._clock()
        if self._state is RecordingState.RECORDING_PENDING:
            if (
                self._session_started_at is not None
                and now - self._session_started_at < self._threshold
            ):
                previous = self._state
                session_id = self._session_id
                self._session_id = None
                self._session_started_at = None
                self._state = RecordingState.TAP_CANDIDATE
                self._tap_candidate_until = now + self._double_click
                return RecordingTransition(
                    previous=previous,
                    current=self._state,
                    command=RecordingCommand.CANCEL,
                    session_id=session_id,
                    reason="tap_candidate",
                )
            return self._finish(RecordingCommand.STOP)

        if self._state is RecordingState.RECORDING_PTT:
            return self._finish(RecordingCommand.STOP)

        if (
            self._state is RecordingState.RECORDING_TOGGLE
            and self._toggle_press_started_at is not None
        ):
            is_short = now - self._toggle_press_started_at < self._threshold
            self._toggle_press_started_at = None
            if is_short:
                return self._finish(RecordingCommand.STOP)

        return self._unchanged()

    def on_max_duration(self) -> RecordingTransition:
        """Finish the active session when the configured duration limit is reached."""
        if self._state not in {
            RecordingState.RECORDING_PENDING,
            RecordingState.RECORDING_PTT,
            RecordingState.RECORDING_TOGGLE,
        }:
            return self._unchanged()
        return self._finish(RecordingCommand.STOP, reason="max_duration")

    def on_escape(self) -> RecordingTransition:
        return self._cancel("escape")

    def on_combination(self) -> RecordingTransition:
        return self._cancel("combination")

    def on_hook_lost(self) -> RecordingTransition:
        """Fail safe when a keyup cannot be observed because the hook disconnected."""
        return self._cancel("hook_lost")

    def _cancel(self, reason: str) -> RecordingTransition:
        if self._state is RecordingState.IDLE:
            return self._unchanged()
        return self._finish(
            RecordingCommand.CANCEL, terminal=RecordingState.CANCELLED, reason=reason
        )

    def _finish(
        self,
        command: RecordingCommand,
        *,
        terminal: RecordingState = RecordingState.ENDED,
        reason: str | None = None,
    ) -> RecordingTransition:
        previous = self._state
        session_id = self._session_id
        self._session_id = None
        self._session_started_at = None
        self._toggle_press_started_at = None
        self._tap_candidate_until = None
        self._state = terminal
        transition = RecordingTransition(
            previous=previous,
            current=terminal,
            command=command,
            session_id=session_id,
            reason=reason,
        )
        # ENDED/CANCELLED are event states; the reusable machine is immediately idle.
        self._state = RecordingState.IDLE
        return transition

    def _reset_to_idle(self) -> None:
        self._state = RecordingState.IDLE
        self._session_id = None
        self._session_started_at = None
        self._toggle_press_started_at = None
        self._tap_candidate_until = None

    def _unchanged(self) -> RecordingTransition:
        return RecordingTransition(
            previous=self._state,
            current=self._state,
            command=RecordingCommand.NONE,
            session_id=self._session_id,
        )
