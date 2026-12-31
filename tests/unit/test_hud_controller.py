"""Tests for HUDController state aggregation and transitions."""

import pytest

from shiyan.core.coordinator import RecordingCommand, RecordingStateMachine
from shiyan.core.job_queue import DictationJobQueue
from shiyan.core.models import (
    ContextSnapshot,
    DictationJob,
    JobState,
    ProfileSnapshot,
    RecordingState,
    TargetSnapshot,
    utc_now,
)
from shiyan.ui.hud_controller import HUDController, HUDState, HUDViewModel


def _make_job(seq: int, state: JobState = JobState.RECORDED) -> DictationJob:
    from pathlib import Path
    from uuid import uuid4

    return DictationJob(
        job_id=uuid4(),
        sequence=seq,
        target=TargetSnapshot(hwnd=1, pid=1, captured_at=utc_now(), process_name="notepad.exe"),
        context=ContextSnapshot(),
        profile=ProfileSnapshot(profile_id="default", name="Default"),
        audio_path=Path("/dev/null.wav"),
        state=state,
    )


class FakeHud:
    """Minimal HUD double for testing."""

    def __init__(self) -> None:
        self.status = ""
        self.hint = ""
        self.badge = ""
        self.recording = False
        self.waveform: list[float] = []
        self.state_style = ""

    def set_status(self, text: str) -> None:
        self.status = text

    def set_hint(self, text: str) -> None:
        self.hint = text

    def set_badge(self, text: str) -> None:
        self.badge = text

    def set_recording(self, active: bool) -> None:
        self.recording = active

    def set_waveform(self, data: list[float]) -> None:
        self.waveform = data

    def set_state_style(self, state: str) -> None:
        self.state_style = state

    def set_icon(self, emoji: str) -> None:
        self.icon = emoji


class TestStateComputation:
    def test_idle_when_no_recording_no_jobs(self) -> None:
        hud = FakeHud()
        queue = DictationJobQueue()
        ctrl = HUDController(hud=hud, queue=queue)  # type: ignore[arg-type]
        assert ctrl.current_state == HUDState.IDLE

    def test_recording_when_recording(self) -> None:
        hud = FakeHud()
        queue = DictationJobQueue()
        ctrl = HUDController(hud=hud, queue=queue)  # type: ignore[arg-type]
        ctrl._recording = True
        ctrl._refresh()
        assert ctrl.current_state == HUDState.RECORDING

    def test_blocked_when_queue_full(self) -> None:
        hud = FakeHud()
        queue = DictationJobQueue(max_unfinished=1)
        queue.submit(_make_job(1))
        ctrl = HUDController(hud=hud, queue=queue)  # type: ignore[arg-type]
        ctrl._refresh()
        assert ctrl.current_state == HUDState.BLOCKED

    def test_processing_when_jobs_exist(self) -> None:
        hud = FakeHud()
        queue = DictationJobQueue()
        queue.submit(_make_job(1))
        ctrl = HUDController(hud=hud, queue=queue)  # type: ignore[arg-type]
        ctrl._refresh()
        assert ctrl.current_state == HUDState.PROCESSING

    def test_recording_beats_processing(self) -> None:
        hud = FakeHud()
        queue = DictationJobQueue()
        queue.submit(_make_job(1))
        ctrl = HUDController(hud=hud, queue=queue)  # type: ignore[arg-type]
        ctrl._recording = True
        ctrl._refresh()
        assert ctrl.current_state == HUDState.RECORDING

    def test_blocked_beats_processing(self) -> None:
        hud = FakeHud()
        queue = DictationJobQueue(max_unfinished=1)
        queue.submit(_make_job(1))
        ctrl = HUDController(hud=hud, queue=queue)  # type: ignore[arg-type]
        ctrl._refresh()
        assert ctrl.current_state == HUDState.BLOCKED


class TestViewModel:
    def test_idle_view_model(self) -> None:
        hud = FakeHud()
        queue = DictationJobQueue()
        ctrl = HUDController(hud=hud, queue=queue, shortcut_hint="右 Ctrl")  # type: ignore[arg-type]
        ctrl.refresh()
        assert hud.status == "拾言"
        assert "右 Ctrl" in hud.hint
        assert hud.badge == ""
        assert hud.recording is False

    def test_recording_view_model(self) -> None:
        hud = FakeHud()
        queue = DictationJobQueue()
        ctrl = HUDController(hud=hud, queue=queue)  # type: ignore[arg-type]
        machine = RecordingStateMachine()
        transition = machine.on_key_down()
        ctrl.on_recording_transition(transition)
        ctrl.on_recording_tick(1500, [0.1, 0.2, 0.3])
        assert hud.recording is True
        assert hud.waveform == []  # waveform disabled
        assert hud.status == "正在录音"
        assert "右 Ctrl" in hud.hint

    def test_processing_view_model(self) -> None:
        hud = FakeHud()
        queue = DictationJobQueue()
        queue.submit(_make_job(1))
        queue.submit(_make_job(2))
        ctrl = HUDController(hud=hud, queue=queue)  # type: ignore[arg-type]
        ctrl.refresh()
        assert hud.badge == "2"
        assert hud.status == "正在处理"
        assert hud.hint == "语音识别中..."

    def test_blocked_view_model(self) -> None:
        hud = FakeHud()
        queue = DictationJobQueue(max_unfinished=1)
        queue.submit(_make_job(1))
        ctrl = HUDController(hud=hud, queue=queue)  # type: ignore[arg-type]
        ctrl.refresh()
        assert hud.status == "暂时无法开始录音"
        assert "1 个任务" in hud.hint
        assert hud.badge == "队列已满"


class TestQueueEvents:
    def test_submitted_triggers_refresh(self) -> None:
        hud = FakeHud()
        queue = DictationJobQueue()
        ctrl = HUDController(hud=hud, queue=queue)  # type: ignore[arg-type]
        queue.submit(_make_job(1))
        assert ctrl.current_state == HUDState.PROCESSING

    def test_removed_triggers_refresh(self) -> None:
        hud = FakeHud()
        queue = DictationJobQueue()
        job = _make_job(1)
        queue.submit(job)
        ctrl = HUDController(hud=hud, queue=queue)  # type: ignore[arg-type]
        ctrl._refresh()
        assert ctrl.current_state == HUDState.PROCESSING
        queue.remove(job.job_id)
        ctrl._refresh()
        assert ctrl.current_state == HUDState.IDLE

    def test_capacity_recovery(self) -> None:
        hud = FakeHud()
        queue = DictationJobQueue(max_unfinished=1)
        job = _make_job(1)
        queue.submit(job)
        ctrl = HUDController(hud=hud, queue=queue)  # type: ignore[arg-type]
        ctrl._refresh()
        assert ctrl.current_state == HUDState.BLOCKED
        queue.mark_processing_done(job.job_id)
        queue.remove(job.job_id)
        ctrl._refresh()
        assert ctrl.current_state == HUDState.IDLE


class TestSuccessAndError:
    def test_success_message(self) -> None:
        hud = FakeHud()
        queue = DictationJobQueue()
        ctrl = HUDController(hud=hud, queue=queue)  # type: ignore[arg-type]
        ctrl.on_success()
        assert "已上屏" in hud.status

    def test_error_message(self) -> None:
        hud = FakeHud()
        queue = DictationJobQueue()
        ctrl = HUDController(hud=hud, queue=queue)  # type: ignore[arg-type]
        ctrl.on_error("测试错误")
        assert "测试错误" in hud.status
