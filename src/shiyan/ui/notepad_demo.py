"""Explicit, local-only Notepad demo assembled from validated M0 components."""

import logging
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from PySide6.QtCore import QObject, QPoint, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QMenu, QStyle, QSystemTrayIcon

from shiyan.audio.recorder import NativeAudioRecorder, read_wav_float32
from shiyan.audio.vad import SileroVadAnalyzer
from shiyan.context.notepad import NotepadTarget, NotepadTargetError, capture_notepad_target
from shiyan.context.window import TargetValidation, WindowInspector
from shiyan.core.coordinator import RecordingCommand, RecordingStateMachine, RecordingTransition
from shiyan.core.models import (
    AsyncStage,
    ContextSnapshot,
    DictationJob,
    InjectionStatus,
    JobState,
    ProfileSnapshot,
    TargetSnapshot,
    is_current_response,
    issue_job_token,
    utc_now,
)
from shiyan.platform_win.hotkey import KeyEvent, LowLevelKeyboardHook
from shiyan.platform_win.injector import NativeEditInjector
from shiyan.storage.paths import AppPaths
from shiyan.storage.recovery import DemoJournal
from shiyan.stt.base import CancellationToken
from shiyan.stt.worker import SenseVoiceWorker
from shiyan.ui.hud import NonActivatingHud

_VK_ESCAPE = 0x1B
_VK_RCONTROL = 0xA3
_OWN_MARKER = 0x53484959414E


@dataclass(frozen=True, slots=True)
class DemoRecording:
    session_id: UUID
    recorder: NativeAudioRecorder
    target: NotepadTarget


class NotepadDemo(QObject):
    """Single-job controller. No cloud, LLM, OCR, continuous queue, or auto-enter."""

    key_received = Signal(object)
    job_ready = Signal(object, int)
    job_failed = Signal(str, str)
    completed = Signal(bool, str)

    def __init__(
        self,
        *,
        paths: AppPaths | None = None,
        model_root: Path = Path("models"),
        audio_fixture: Path | None = None,
    ) -> None:
        super().__init__()
        self._paths = paths or AppPaths.from_default()
        self._paths.ensure_writable()
        self._journal = DemoJournal(self._paths.root)
        self._model_root = model_root
        self._audio_fixture = audio_fixture
        self._inspector = WindowInspector()
        self._injector = NativeEditInjector()
        self._vad = SileroVadAnalyzer(model_root / "vad/silero_vad.onnx")
        self._worker = SenseVoiceWorker(
            model_root / "sensevoice-small/model.int8.onnx",
            model_root / "sensevoice-small/tokens.txt",
        )
        self._machine = RecordingStateMachine()
        self._active: DemoRecording | None = None
        self._worker_thread: threading.Thread | None = None
        self._busy = False
        self._shutdown = False
        self._pressed_keys: set[int] = set()

        self.hud = NonActivatingHud()
        self.hud.set_status("拾言 Notepad 测试版 · 请在 Notepad 中按住右 Ctrl")
        self.hud.show_without_activating()

        self._tray = QSystemTrayIcon(self)
        self._tray.setIcon(QApplication.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon))
        self._tray.setToolTip("拾言 · 仅 Notepad 测试版")
        menu = QMenu()
        self._tray_menu = menu
        menu.addAction("退出拾言测试版", QApplication.quit)
        self._tray.setContextMenu(menu)
        self._tray.show()

        self.key_received.connect(self._on_key)
        self.job_ready.connect(self._inject)
        self.job_failed.connect(self._on_failed)
        self._hook = LowLevelKeyboardHook(self.key_received.emit, own_marker=_OWN_MARKER)
        self._hook.start()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._on_tick)
        self._timer.start(30)

        print("拾言 Notepad 受限测试版已启动")
        print("1. 打开空白 Notepad 并点击正文；2. 按住右 Ctrl 说话，或短按切换免提。")
        print(f"本地测试历史：{self._journal.history_file}")
        print("退出：右键系统托盘图标 -> 退出拾言测试版")

    def _on_key(self, event: KeyEvent) -> None:
        if self._shutdown or event.injected:
            return
        if event.is_keydown:
            repeated = event.vk_code in self._pressed_keys
            self._pressed_keys.add(event.vk_code)
        else:
            repeated = False
            self._pressed_keys.discard(event.vk_code)

        if event.vk_code == _VK_ESCAPE and event.is_keydown:
            self._handle_transition(self._machine.on_escape())
            return
        if event.vk_code != _VK_RCONTROL:
            if event.is_keydown and self._machine.active_session_id is not None:
                self._handle_transition(self._machine.on_combination())
            return

        if event.is_keydown:
            transition = self._machine.on_key_down(
                auto_repeat=repeated,
                queue_has_capacity=not self._busy,
            )
        else:
            transition = self._machine.on_key_up()
        self._handle_transition(transition)

    def _on_tick(self) -> None:
        self._handle_transition(self._machine.on_tick())

    def _handle_transition(self, transition: RecordingTransition) -> None:
        if transition.command is RecordingCommand.START:
            assert transition.session_id is not None
            self._start_recording(transition.session_id)
        elif transition.command is RecordingCommand.ENTER_TOGGLE:
            self.hud.set_status("拾言 · 免提录音中，短按右 Ctrl 结束")
        elif transition.command is RecordingCommand.STOP:
            self._stop_recording()
        elif transition.command is RecordingCommand.CANCEL:
            self._cancel_recording()
        elif transition.command is RecordingCommand.QUEUE_FULL:
            self.hud.set_status("拾言 · 上一个任务仍在处理，请稍候")

    def _start_recording(self, session_id: UUID) -> None:
        try:
            target = capture_notepad_target(self._inspector)
            path = self._paths.recordings_dir / f"{session_id}.wav"
            recorder = NativeAudioRecorder(path, max_duration_seconds=60.0)
            recorder.start()
            self._active = DemoRecording(session_id, recorder, target)
            self._show_hud_for_target(target.snapshot)
            self.hud.set_status("拾言 · 正在录音，松开右 Ctrl 识别")
        except Exception as exc:
            self._machine.on_escape()
            self.hud.set_status(f"拾言 · 无法开始：{exc}")

    def _stop_recording(self) -> None:
        if self._active is None:
            return
        recording = self._active
        self._active = None
        self._busy = True
        self.hud.set_status("拾言 · 本地识别中（首次需加载模型）")
        self._worker_thread = threading.Thread(
            target=self._process_recording,
            args=(recording,),
            name="shiyan-notepad-demo-job",
            daemon=True,
        )
        self._worker_thread.start()

    def _cancel_recording(self) -> None:
        if self._active is None:
            return
        recording = self._active
        self._active = None
        result = recording.recorder.stop()
        result.audio_path.unlink(missing_ok=True)
        self.hud.set_status("拾言 · 已取消本次录音")

    def _process_recording(self, recording: DemoRecording) -> None:
        job: DictationJob | None = None
        audio_path = recording.recorder.output_path
        try:
            recorded = recording.recorder.stop()
            if self._audio_fixture is not None:
                recorded.audio_path.unlink(missing_ok=True)
                audio_path = self._audio_fixture
                audio = read_wav_float32(audio_path)
            else:
                audio_path = recorded.audio_path
                audio = recorded.audio

            target = recording.target.snapshot
            job = DictationJob(
                job_id=recording.session_id,
                sequence=1,
                target=target,
                context=ContextSnapshot(
                    process_name=target.process_name,
                    window_title=target.window_title,
                ),
                profile=ProfileSnapshot(profile_id="notepad-demo", name="Notepad Demo"),
                audio_path=audio_path,
                duration_ms=recorded.duration_ms,
                created_at=utc_now(),
                updated_at=utc_now(),
            )
            analysis = self._vad.analyze(audio)
            if analysis.no_speech:
                job = job.transition(JobState.NO_SPEECH, error_reason="no_speech")
                self._journal.append(job)
                self.job_failed.emit("未检测到语音，录音已保留", str(audio_path))
                return

            job = job.transition(JobState.TRANSCRIBING)
            token = issue_job_token(job, AsyncStage.TRANSCRIBING)
            if not self._worker.is_available():
                self._worker.start()
            result = self._worker.transcribe(
                analysis.trimmed_audio,
                language="auto",
                hints=(),
                job_id=job.job_id,
                cancel_token=CancellationToken(),
                revision=token.revision,
            )
            if not is_current_response(job, token):
                return
            if not result.text.strip():
                raise RuntimeError("识别结果为空")
            job = job.transition(
                JobState.READY_TO_INJECT,
                expected_revision=token.revision,
                raw_text=result.text,
                enhanced_text=result.text,
                stt_engine=result.engine_id,
            )
            # Raw text is durable before any injection attempt.
            self._journal.append(job)
            self.job_ready.emit(job, recording.target.edit_hwnd)
        except Exception as exc:
            if job is not None and job.state is not JobState.FAILED:
                try:
                    job = job.transition(
                        JobState.FAILED,
                        error_reason=type(exc).__name__,
                    )
                    self._journal.append(job)
                except Exception:
                    logging.getLogger(__name__).exception("Could not persist demo failure state")
            self.job_failed.emit(f"{type(exc).__name__}: {exc}", str(audio_path))

    def _inject(self, job: DictationJob, edit_hwnd: int) -> None:
        try:
            validation = self._inspector.validate(job.target)
            if validation is not TargetValidation.SAFE:
                raise NotepadTargetError(f"目标或焦点已变化：{validation}")
            if job.enhanced_text is None:
                raise RuntimeError("没有可注入文本")
            self._injector.replace_selection(edit_hwnd, job.enhanced_text)
            job = job.transition(
                JobState.SUCCEEDED,
                expected_revision=job.revision,
                injection_status=InjectionStatus.ATTEMPTED,
            )
            self._journal.append(job)
            if self._audio_fixture is None or job.audio_path != self._audio_fixture:
                job.audio_path.unlink(missing_ok=True)
            self._busy = False
            self.hud.set_status("拾言 · 已输入 Notepad，可继续录音")
            self.completed.emit(True, job.enhanced_text)
        except Exception as exc:
            waiting = job.transition(
                JobState.WAITING_FOR_USER,
                injection_status=InjectionStatus.BLOCKED_TARGET,
                error_reason=type(exc).__name__,
            )
            self._journal.append(waiting)
            self._busy = False
            self.hud.set_status("拾言 · 未自动注入；原文和 WAV 已保留")
            self.completed.emit(False, str(exc))

    def _on_failed(self, message: str, audio_path: str) -> None:
        self._busy = False
        self.hud.set_status(f"拾言 · {message}")
        self.completed.emit(False, f"{message}; audio={audio_path}")

    def _show_hud_for_target(self, target: TargetSnapshot) -> None:
        # Qt works in logical pixels; selecting the screen by target center handles DPI.
        import ctypes
        from ctypes import wintypes

        rect = wintypes.RECT()
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        if user32.GetWindowRect(target.hwnd, ctypes.byref(rect)):
            center = QPoint((rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2)
            screen = QGuiApplication.screenAt(center)
            if screen is not None:
                self.hud.show_without_activating(screen)

    def shutdown(self) -> None:
        if self._shutdown:
            return
        self._shutdown = True
        self._timer.stop()
        self._hook.stop()
        if self._active is not None:
            result = self._active.recorder.stop()
            result.audio_path.unlink(missing_ok=True)
            self._active = None
        if self._worker_thread is not None and self._worker_thread.is_alive():
            self._worker_thread.join(timeout=5.0)
        self._worker.stop()
        self._tray.hide()
        self.hud.close()


def run_notepad_demo() -> int:
    from shiyan.platform_win.dpi import set_per_monitor_dpi_aware

    set_per_monitor_dpi_aware()
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure is not None:
        reconfigure(encoding="utf-8")
    app = QApplication([])
    app.setApplicationName("Shiyan Notepad Demo")
    app.setQuitOnLastWindowClosed(False)
    demo = NotepadDemo()
    app.aboutToQuit.connect(demo.shutdown)
    try:
        return app.exec()
    finally:
        demo.shutdown()
