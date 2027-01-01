"""HUD state aggregation and automatic transitions.

Subscribes to recording state machine, job queue, and injection results,
computes a unified HUDViewModel, and drives the HUD widget.

All UI updates are marshalled to the Qt main thread via signals.
See docs/hud-design.md for the full specification.
"""

from dataclasses import dataclass, field, replace
from enum import StrEnum
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, QTimer, Signal

from shiyan.core.models import RecordingState

if TYPE_CHECKING:
    from shiyan.core.coordinator import RecordingTransition
    from shiyan.core.job_queue import DictationJobQueue
    from shiyan.core.models import DictationJob
    from shiyan.ui.hud import NonActivatingHud


class HUDState(StrEnum):
    """HUD interaction states (not job lifecycle states)."""

    IDLE = "idle"
    RECORDING = "recording"
    BLOCKED = "blocked"
    CUSTOMIZING = "customizing"  # M4/M5 reserved
    PROCESSING = "processing"  # presentation state when jobs are active


@dataclass(frozen=True, slots=True)
class HUDViewModel:
    """Single source of truth for what the HUD should display."""

    state: HUDState
    active_job_count: int = 0
    recording_duration_ms: int | None = None
    recording_mode: str = "ptt"  # "ptt" | "toggle"
    shortcut_hint: str = "右 Ctrl"
    message: str | None = None
    waveform_data: list[float] = field(default_factory=list)


class HUDController(QObject):
    """Aggregate application state into a HUDViewModel and drive the HUD.

    All methods that mutate state or drive the HUD are invoked on the Qt
    main thread via signals.  External callers (recording thread, queue
    processor thread) must use the signal-based API.
    """

    # ---- Signals (all handled on the Qt main thread) ----
    _sig_transition = Signal(object)  # RecordingTransition
    _sig_tick = Signal(int, list)  # duration_ms, rms_history
    _sig_success = Signal()
    _sig_error = Signal(str)
    _sig_refresh = Signal()

    def __init__(
        self,
        *,
        hud: "NonActivatingHud",
        queue: "DictationJobQueue",
        shortcut_hint: str = "右 Ctrl",
        success_duration_ms: int = 1200,
    ) -> None:
        super().__init__()
        self._hud = hud
        self._queue = queue
        self._shortcut_hint = shortcut_hint
        self._success_duration_ms = success_duration_ms

        self._recording = False
        self._customizing = False  # M4/M5 reserved
        self._last_transition: RecordingTransition | None = None
        self._success_timer: QTimer | None = None
        self._current_vm: HUDViewModel = HUDViewModel(state=HUDState.IDLE)

        # Connect signals (all slots run on the Qt main thread)
        self._sig_transition.connect(self._on_transition)
        self._sig_tick.connect(self._on_tick)
        self._sig_success.connect(self._on_success)
        self._sig_error.connect(self._on_error)
        self._sig_refresh.connect(self._refresh)

        # Subscribe to queue events (may fire on processor thread)
        self._queue.add_listener(self._on_queue_event)

    # ---- Public signal-based API (safe from any thread) ----

    @property
    def current_state(self) -> HUDState:
        return self._current_vm.state

    def on_recording_transition(self, transition: "RecordingTransition") -> None:
        """Emit signal; actual work happens on Qt main thread."""
        self._sig_transition.emit(transition)

    def on_recording_tick(self, duration_ms: int, rms_history: list[float]) -> None:
        """Emit signal; actual work happens on Qt main thread."""
        self._sig_tick.emit(duration_ms, rms_history)

    def on_success(self) -> None:
        """Emit signal; actual work happens on Qt main thread."""
        self._sig_success.emit()

    def on_error(self, message: str) -> None:
        """Emit signal; actual work happens on Qt main thread."""
        self._sig_error.emit(message)

    def refresh(self) -> None:
        """Emit signal; actual work happens on Qt main thread."""
        self._sig_refresh.emit()

    # ---- Slots (run on Qt main thread) ----

    def _on_transition(self, transition: "RecordingTransition") -> None:
        self._last_transition = transition
        if transition.command.value in ("start", "enter_toggle"):
            self._recording = True
        elif transition.command.value in ("stop", "cancel", "queue_full"):
            self._recording = False
        # Build view model with current duration if recording
        vm = self._build_view_model()
        if self._recording:
            vm = replace(vm, recording_duration_ms=self._current_vm.recording_duration_ms or 0)
        self._apply_view_model(vm)

    def _on_tick(self, duration_ms: int, rms_history: list[float]) -> None:
        self._recording = True
        vm = self._build_view_model()
        vm = replace(vm, recording_duration_ms=duration_ms, waveform_data=rms_history)
        self._apply_view_model(vm)

    def _on_success(self) -> None:
        self._show_transient_message("已上屏")

    def _on_error(self, message: str) -> None:
        self._show_transient_message(message)

    def _show_transient_message(self, message: str) -> None:
        """Display a message for ~1.2s, then auto-restore to current state."""
        if self._success_timer is not None:
            self._success_timer.stop()
        vm = replace(self._current_vm, message=message)
        self._apply_view_model(vm)
        self._success_timer = QTimer(self)
        self._success_timer.setSingleShot(True)
        self._success_timer.timeout.connect(self._refresh)
        self._success_timer.start(self._success_duration_ms)

    def _refresh(self) -> None:
        """Recompute state and update HUD."""
        if self._success_timer is not None:
            self._success_timer.stop()
            self._success_timer = None
        vm = self._build_view_model()
        # Preserve current recording duration during periodic refresh
        if self._recording and self._current_vm.recording_duration_ms is not None:
            vm = replace(vm, recording_duration_ms=self._current_vm.recording_duration_ms)
        self._apply_view_model(vm)

    # ---- Internal ----

    def _compute_state(self) -> HUDState:
        if self._customizing:  # M4/M5
            return HUDState.CUSTOMIZING
        if self._recording:
            return HUDState.RECORDING
        stats = self._queue.stats()
        if not stats.has_capacity:
            return HUDState.BLOCKED
        if stats.total > 0:
            return HUDState.PROCESSING
        return HUDState.IDLE

    def _build_view_model(self) -> HUDViewModel:
        state = self._compute_state()
        stats = self._queue.stats()
        recording_mode = "ptt"
        if self._recording and self._last_transition is not None:
            recording_mode = (
                "toggle"
                if self._last_transition.current == RecordingState.RECORDING_TOGGLE
                else "ptt"
            )
        # Preserve recording duration across refreshes
        duration_ms = (
            self._current_vm.recording_duration_ms
            if self._recording and hasattr(self, "_current_vm")
            else None
        )
        vm = HUDViewModel(
            state=state,
            active_job_count=stats.total,
            recording_duration_ms=duration_ms,
            recording_mode=recording_mode,
            shortcut_hint=self._shortcut_hint,
            message=None,
        )
        return vm

    def _apply_view_model(self, vm: HUDViewModel) -> None:
        """Drive the HUD widget from the view model."""
        self._current_vm = vm
        if vm.state == HUDState.IDLE and vm.message:
            # Transient success / error feedback
            style = "success" if "已上屏" in vm.message else "error"
            self._hud.set_state_style(style)
            self._hud.set_recording(False)
            self._hud.set_icon("✓" if "已上屏" in vm.message else "✗")
            self._hud.set_waveform([])
            self._hud.set_badge("")
            self._hud.set_status(vm.message)
            self._hud.set_hint("")
        elif vm.state == HUDState.IDLE:
            self._hud.set_state_style("idle")
            self._hud.set_recording(False)
            self._hud.set_icon("🪶")
            self._hud.set_waveform([])
            self._hud.set_badge("")
            self._hud.set_status("拾言")
            self._hud.set_hint(f"按住或双击{vm.shortcut_hint}开始说话")
        elif vm.state == HUDState.RECORDING:
            self._hud.set_state_style("recording")
            self._hud.set_recording(True)
            self._hud.set_icon("🎙️")
            # Waveform disabled per user request
            self._hud.set_waveform([])
            mode_text = "点击" if vm.recording_mode == "toggle" else "松开"
            self._hud.set_status("正在录音")
            self._hud.set_hint(f"{mode_text}{vm.shortcut_hint}结束 · Esc 取消")
            # Duration takes priority over queue count in badge
            if vm.recording_duration_ms is not None:
                elapsed = vm.recording_duration_ms / 1000.0
                self._hud.set_badge(f"{elapsed:.1f}")
            elif vm.active_job_count > 0:
                self._hud.set_badge(str(vm.active_job_count))
            else:
                self._hud.set_badge("")
        elif vm.state == HUDState.BLOCKED:
            self._hud.set_state_style("blocked")
            self._hud.set_recording(False)
            self._hud.set_icon("⚠️")
            self._hud.set_waveform([])
            self._hud.set_status("暂时无法开始录音")
            self._hud.set_hint(f"当前有 {vm.active_job_count} 个任务正在处理中，请稍后再试")
            self._hud.set_badge("队列已满")
        elif vm.state == HUDState.PROCESSING:
            self._hud.set_state_style("processing")
            self._hud.set_recording(False)
            self._hud.set_icon("⏳")
            self._hud.set_waveform([])
            if vm.message:
                self._hud.set_status(vm.message)
            else:
                self._hud.set_status("正在处理")
            self._hud.set_hint("语音识别中...")
            self._hud.set_badge(str(vm.active_job_count))
        elif vm.state == HUDState.CUSTOMIZING:
            # M4/M5 reserved
            pass

    def _on_queue_event(self, job: "DictationJob", event: str) -> None:
        """React to queue changes (may be called from processor thread)."""
        if event in ("submitted", "removed", "updated"):
            self._sig_refresh.emit()
