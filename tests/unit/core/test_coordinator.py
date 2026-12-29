"""Gesture and failure-path tests for the recording state machine."""

from dataclasses import dataclass

import pytest

from shiyan.core.coordinator import (
    RecordingCommand,
    RecordingStateMachine,
)
from shiyan.core.models import RecordingState


@dataclass
class FakeClock:
    value: float = 0.0

    def __call__(self) -> float:
        return self.value

    def advance(self, seconds: float) -> None:
        self.value += seconds


def test_short_press_enters_toggle_without_restarting_audio() -> None:
    clock = FakeClock()
    machine = RecordingStateMachine(clock=clock)

    started = machine.on_key_down()
    session_id = started.session_id
    clock.advance(0.1)
    toggled = machine.on_key_up()

    assert started.command is RecordingCommand.START
    assert toggled.command is RecordingCommand.ENTER_TOGGLE
    assert toggled.session_id == session_id
    assert machine.active_session_id == session_id
    assert machine.state is RecordingState.RECORDING_TOGGLE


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


def test_second_short_press_finishes_same_toggle_session() -> None:
    clock = FakeClock()
    machine = RecordingStateMachine(clock=clock)
    started = machine.on_key_down()
    clock.advance(0.05)
    machine.on_key_up()

    clock.advance(1.0)
    second_down = machine.on_key_down()
    clock.advance(0.1)
    finished = machine.on_key_up()

    assert second_down.command is RecordingCommand.NONE
    assert finished.command is RecordingCommand.STOP
    assert finished.session_id == started.session_id


def test_auto_repeat_is_ignored() -> None:
    clock = FakeClock()
    machine = RecordingStateMachine(clock=clock)
    started = machine.on_key_down()

    repeated = machine.on_key_down(auto_repeat=True)
    clock.advance(0.1)
    toggled = machine.on_key_up()
    repeated_toggle = machine.on_key_down(auto_repeat=True)

    assert repeated.command is RecordingCommand.NONE
    assert repeated.session_id == started.session_id
    assert toggled.command is RecordingCommand.ENTER_TOGGLE
    assert repeated_toggle.command is RecordingCommand.NONE
    assert machine.state is RecordingState.RECORDING_TOGGLE


@pytest.mark.parametrize("method_name", ["on_escape", "on_combination", "on_hook_lost"])
def test_active_recording_can_be_cancelled_safely(method_name: str) -> None:
    machine = RecordingStateMachine()
    started = machine.on_key_down()

    cancelled = getattr(machine, method_name)()

    assert cancelled.command is RecordingCommand.CANCEL
    assert cancelled.current is RecordingState.CANCELLED
    assert cancelled.session_id == started.session_id
    assert machine.state is RecordingState.IDLE


def test_full_queue_rejects_recording_before_starting() -> None:
    machine = RecordingStateMachine()

    rejected = machine.on_key_down(queue_has_capacity=False)

    assert rejected.command is RecordingCommand.QUEUE_FULL
    assert rejected.reason == "queue_full"
    assert rejected.session_id is None
    assert machine.state is RecordingState.IDLE


def test_keyup_and_cancel_are_safe_when_idle() -> None:
    machine = RecordingStateMachine()

    assert machine.on_key_up().command is RecordingCommand.NONE
    assert machine.on_escape().command is RecordingCommand.NONE
    assert machine.on_hook_lost().command is RecordingCommand.NONE


def test_second_long_press_does_not_accidentally_stop_toggle() -> None:
    clock = FakeClock()
    machine = RecordingStateMachine(clock=clock)
    machine.on_key_down()
    clock.advance(0.05)
    machine.on_key_up()

    machine.on_key_down()
    clock.advance(0.4)
    result = machine.on_key_up()

    assert result.command is RecordingCommand.NONE
    assert machine.state is RecordingState.RECORDING_TOGGLE


def test_threshold_must_be_positive() -> None:
    with pytest.raises(ValueError, match="positive"):
        RecordingStateMachine(threshold_seconds=0)
