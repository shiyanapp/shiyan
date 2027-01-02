"""Gesture and failure-path tests for the recording state machine."""

from dataclasses import dataclass

import pytest

from shiyan.core.coordinator import RecordingCommand, RecordingStateMachine
from shiyan.core.models import RecordingState


@dataclass
class FakeClock:
    value: float = 0.0

    def __call__(self) -> float:
        return self.value

    def advance(self, seconds: float) -> None:
        self.value += seconds


def _first_tap(machine: RecordingStateMachine, clock: FakeClock):
    started = machine.on_key_down()
    clock.advance(0.1)
    candidate = machine.on_key_up()
    return started, candidate


def _double_click(machine: RecordingStateMachine, clock: FakeClock):
    started, candidate = _first_tap(machine, clock)
    clock.advance(0.1)
    toggled = machine.on_key_down()
    return started, candidate, toggled


def test_single_tap_enters_candidate_without_toggle() -> None:
    clock = FakeClock()
    machine = RecordingStateMachine(clock=clock)
    started, candidate = _first_tap(machine, clock)

    assert started.command is RecordingCommand.START
    assert candidate.command is RecordingCommand.CANCEL
    assert candidate.reason == "tap_candidate"
    assert candidate.session_id == started.session_id
    assert machine.state is RecordingState.TAP_CANDIDATE
    assert machine.active_session_id is None


def test_double_click_starts_new_toggle_session() -> None:
    clock = FakeClock()
    machine = RecordingStateMachine(clock=clock)
    started, _candidate, toggled = _double_click(machine, clock)

    assert toggled.command is RecordingCommand.START
    assert toggled.reason == "toggle_double_click"
    assert toggled.session_id is not None
    assert toggled.session_id != started.session_id
    assert machine.active_session_id == toggled.session_id
    assert machine.state is RecordingState.RECORDING_TOGGLE

    # The keyup belonging to the second click must not stop Toggle.
    assert machine.on_key_up().command is RecordingCommand.NONE
    assert machine.state is RecordingState.RECORDING_TOGGLE


def test_tap_candidate_expires_without_job() -> None:
    clock = FakeClock()
    machine = RecordingStateMachine(clock=clock)
    _started, _candidate = _first_tap(machine, clock)
    clock.advance(0.3)

    expired = machine.on_tick()

    assert expired.command is RecordingCommand.NONE
    assert expired.reason == "tap_candidate_expired"
    assert expired.session_id is None
    assert machine.state is RecordingState.IDLE
    assert machine.active_session_id is None


def test_second_click_after_window_does_not_start_toggle() -> None:
    clock = FakeClock()
    machine = RecordingStateMachine(clock=clock)
    _first_tap(machine, clock)
    clock.advance(0.31)
    machine.on_tick()

    second = machine.on_key_down()

    # This is treated as a fresh provisional PTT, not as a double click.
    assert second.command is RecordingCommand.START
    assert second.reason is None
    assert machine.state is RecordingState.RECORDING_PENDING


def test_long_press_becomes_ptt_and_release_finishes() -> None:
    clock = FakeClock()
    machine = RecordingStateMachine(clock=clock)

    started = machine.on_key_down()
    clock.advance(0.3)
    promoted = machine.on_tick()
    finished = machine.on_key_up()

    assert promoted.previous is RecordingState.RECORDING_PENDING
    assert promoted.current is RecordingState.RECORDING_PTT
    assert finished.command is RecordingCommand.STOP
    assert finished.current is RecordingState.ENDED
    assert finished.session_id == started.session_id
    assert machine.state is RecordingState.IDLE
    assert machine.active_session_id is None


def test_third_short_press_finishes_same_toggle_session() -> None:
    clock = FakeClock()
    machine = RecordingStateMachine(clock=clock)
    _started, _candidate, toggled = _double_click(machine, clock)
    machine.on_key_up()  # second click keyup

    clock.advance(1.0)
    third_down = machine.on_key_down()
    clock.advance(0.1)
    finished = machine.on_key_up()

    assert third_down.command is RecordingCommand.NONE
    assert finished.command is RecordingCommand.STOP
    assert finished.session_id == toggled.session_id
    assert machine.state is RecordingState.IDLE


def test_auto_repeat_does_not_count_as_double_click() -> None:
    clock = FakeClock()
    machine = RecordingStateMachine(clock=clock)
    started = machine.on_key_down()

    repeated = machine.on_key_down(auto_repeat=True)
    clock.advance(0.1)
    candidate = machine.on_key_up()
    repeated_candidate = machine.on_key_down(auto_repeat=True)

    assert repeated.command is RecordingCommand.NONE
    assert repeated.session_id == started.session_id
    assert candidate.reason == "tap_candidate"
    assert repeated_candidate.command is RecordingCommand.NONE
    assert machine.state is RecordingState.TAP_CANDIDATE


@pytest.mark.parametrize("method_name", ["on_escape", "on_combination", "on_hook_lost"])
def test_active_recording_can_be_cancelled_safely(method_name: str) -> None:
    machine = RecordingStateMachine()
    started = machine.on_key_down()

    cancelled = getattr(machine, method_name)()

    assert cancelled.command is RecordingCommand.CANCEL
    assert cancelled.current is RecordingState.CANCELLED
    assert cancelled.session_id == started.session_id
    assert machine.state is RecordingState.IDLE


@pytest.mark.parametrize("method_name", ["on_escape", "on_combination", "on_hook_lost"])
def test_tap_candidate_can_be_cancelled_safely(method_name: str) -> None:
    clock = FakeClock()
    machine = RecordingStateMachine(clock=clock)
    _first_tap(machine, clock)

    cancelled = getattr(machine, method_name)()

    assert cancelled.command is RecordingCommand.CANCEL
    assert cancelled.session_id is None
    assert machine.state is RecordingState.IDLE


def test_full_queue_rejects_recording_before_starting() -> None:
    machine = RecordingStateMachine()

    rejected = machine.on_key_down(queue_has_capacity=False)

    assert rejected.command is RecordingCommand.QUEUE_FULL
    assert rejected.reason == "queue_full"
    assert rejected.session_id is None
    assert machine.state is RecordingState.IDLE


def test_full_queue_rejects_second_click() -> None:
    clock = FakeClock()
    machine = RecordingStateMachine(clock=clock)
    _first_tap(machine, clock)

    rejected = machine.on_key_down(queue_has_capacity=False)

    assert rejected.command is RecordingCommand.QUEUE_FULL
    assert machine.state is RecordingState.IDLE
    assert machine.active_session_id is None


def test_keyup_and_cancel_are_safe_when_idle() -> None:
    machine = RecordingStateMachine()

    assert machine.on_key_up().command is RecordingCommand.NONE
    assert machine.on_escape().command is RecordingCommand.NONE
    assert machine.on_hook_lost().command is RecordingCommand.NONE


def test_long_press_during_toggle_does_not_stop() -> None:
    clock = FakeClock()
    machine = RecordingStateMachine(clock=clock)
    _double_click(machine, clock)
    machine.on_key_up()

    machine.on_key_down()
    clock.advance(0.4)
    result = machine.on_key_up()

    assert result.command is RecordingCommand.NONE
    assert machine.state is RecordingState.RECORDING_TOGGLE


def test_max_duration_finishes_ptt() -> None:
    clock = FakeClock()
    machine = RecordingStateMachine(clock=clock)
    started = machine.on_key_down()
    clock.advance(0.4)
    machine.on_tick()

    finished = machine.on_max_duration()

    assert finished.command is RecordingCommand.STOP
    assert finished.reason == "max_duration"
    assert finished.session_id == started.session_id
    assert machine.state is RecordingState.IDLE


def test_max_duration_finishes_toggle_without_another_click() -> None:
    clock = FakeClock()
    machine = RecordingStateMachine(clock=clock)
    _started, _candidate, toggled = _double_click(machine, clock)
    machine.on_key_up()

    finished = machine.on_max_duration()

    assert finished.command is RecordingCommand.STOP
    assert finished.reason == "max_duration"
    assert finished.session_id == toggled.session_id
    assert machine.state is RecordingState.IDLE


def test_max_duration_is_noop_for_candidate_and_idle() -> None:
    clock = FakeClock()
    machine = RecordingStateMachine(clock=clock)
    assert machine.on_max_duration().command is RecordingCommand.NONE
    _first_tap(machine, clock)
    assert machine.on_max_duration().command is RecordingCommand.NONE


def test_thresholds_must_be_positive() -> None:
    with pytest.raises(ValueError, match="positive"):
        RecordingStateMachine(threshold_seconds=0)
    with pytest.raises(ValueError, match="positive"):
        RecordingStateMachine(double_click_seconds=0)
