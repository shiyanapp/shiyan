"""Production Shiyan application: unified entry with tray, HUD, hotkey, and full pipeline."""

import logging
import sys
import threading
from pathlib import Path
from uuid import UUID

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import QApplication, QMenu, QStyle, QSystemTrayIcon

from shiyan.audio.session import AudioRecordingSession
from shiyan.audio.source import NativeAudioSource
from shiyan.audio.vad import SileroVadAnalyzer
from shiyan.context.window import WindowInspector
from shiyan.core.coordinator import RecordingCommand, RecordingStateMachine, RecordingTransition
from shiyan.core.models import (
    ContextSnapshot,
    DictationJob,
    JobState,
    ProfileSnapshot,
    RecordingSession,
    RecordingState,
    TargetSnapshot,
    utc_now,
)
from shiyan.pipeline.cleaner import clean
from shiyan.platform_win.hotkey import KeyEvent, LowLevelKeyboardHook
from shiyan.platform_win.production_injector import ProductionInjector
from shiyan.storage.history import HistoryStore
from shiyan.storage.logging_setup import configure_logging
from shiyan.storage.paths import AppPaths
from shiyan.stt.base import CancellationToken
from shiyan.stt.worker import SenseVoiceWorker
from shiyan.ui.hud import NonActivatingHud

_VK_ESCAPE = 0x1B
_VK_RCONTROL = 0xA3
_OWN_MARKER = 0x53484959414E

_logger = logging.getLogger(__name__)


class ShiyanApp(QObject):
    """Production voice dictation app: hotkey -> record -> STT -> inject -> history."""

    key_received = Signal(object)
    status_message = Signal(str)

    def __init__(
        self,
        *,
        paths: AppPaths | None = None,
        model_root: Path = Path("models"),
    ) -> None:
        super().__init__()
        self._paths = paths or AppPaths.from_default()
        self._paths.ensure_writable()
        configure_logging(self._paths.logs_dir)
        self._model_root = model_root

        # Storage
        self._history = HistoryStore(self._paths.history_file)
        self._history.open_and_migrate()
        _logger.info("History store opened, schema_version=%s", self._history.schema_version)

        # Audio / STT
        self._vad = SileroVadAnalyzer(model_root / "vad/silero_vad.onnx")
        self._worker = SenseVoiceWorker(
            model_root / "sensevoice-small/model.int8.onnx",
            model_root / "sensevoice-small/tokens.txt",
        )

        # Platform
        self._inspector = WindowInspector()
        self._injector = ProductionInjector(inspector=self._inspector)

        # State
        self._machine = RecordingStateMachine()
        self._active_recording: AudioRecordingSession | None = None
        self._active_target: TargetSnapshot | None = None
        self._pressed_keys: set[int] = set()
        self._shutdown = False
        self._busy = False
        self._sequence = 0

        # UI
        self.hud = NonActivatingHud()
        self.hud.set_status("拾言 · 按住右 Ctrl 开始录音")
        self.hud.show_without_activating()

        self._tray = QSystemTrayIcon(self)
        self._tray.setIcon(QApplication.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon))
        self._tray.setToolTip("拾言")
        self._tray_menu = QMenu()
        self._tray_menu.addAction("打开设置（暂不可用）", lambda: None)
        self._tray_menu.addSeparator()
        self._action_copy_latest = self._tray_menu.addAction(
            "复制最近结果", self._copy_latest_result
        )
        self._action_copy_waiting = self._tray_menu.addAction(
            "查看等待用户 (0)", self._copy_waiting_user_result
        )
        self._tray_menu.addSeparator()
        self._tray_menu.addAction("退出", QApplication.quit)
        self._tray.setContextMenu(self._tray_menu)
        self._tray.show()

        # Signals
        self.key_received.connect(self._on_key)
        self.status_message.connect(self._on_status)

        # Hook
        self._hook = LowLevelKeyboardHook(self.key_received.emit, own_marker=_OWN_MARKER)
        self._hook.start()

        # Timer
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._on_tick)
        self._timer.start(30)

        self._duration_timer = QTimer(self)
        self._duration_timer.timeout.connect(self._update_duration)
        self._duration_timer.start(100)

        print("拾言已启动")
        print("操作：按住右 Ctrl 录音，松开结束；Esc 取消")
        print(f"历史数据库：{self._paths.history_file}")

    # ---- Event handling ----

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
                auto_repeat=repeated, queue_has_capacity=not self._busy
            )
        else:
            transition = self._machine.on_key_up()
        self._handle_transition(transition)

    def _on_tick(self) -> None:
        self._handle_transition(self._machine.on_tick())

    def _update_duration(self) -> None:
        if self._active_recording is not None:
            elapsed = self._active_recording.frame_count / 16_000
            rms = self._active_recording.max_rms
            self.hud.set_status(f"拾言 · 录音中 {elapsed:.1f}s  RMS={rms:.4f}")

    def _handle_transition(self, transition: RecordingTransition) -> None:
        if transition.command is RecordingCommand.START:
            self._start_recording(transition.session_id)
        elif transition.command is RecordingCommand.ENTER_TOGGLE:
            self.hud.set_status("拾言 · 免提录音中，短按右 Ctrl 结束")
        elif transition.command is RecordingCommand.STOP:
            self._stop_recording()
        elif transition.command is RecordingCommand.CANCEL:
            self._cancel_recording()
        elif transition.command is RecordingCommand.QUEUE_FULL:
            self.hud.set_status("拾言 · 上一个任务仍在处理")

    # ---- Recording ----

    def _start_recording(self, session_id: UUID) -> None:
        try:
            self._sequence += 1
            target = self._inspector.capture()
            path = self._paths.recordings_dir / f"{session_id}.wav"
            session_model = RecordingSession(
                session_id=session_id,
                sequence=self._sequence,
                target=target,
                audio_path=path,
                started_at=utc_now(),
                state=RecordingState.RECORDING_PENDING,
            )
            source = NativeAudioSource()
            self._active_recording = AudioRecordingSession(session_model, source, path)
            self._active_recording.start()
            self._active_target = target
            self._busy = True
            self.hud.set_status(f"拾言 · 目标：{target.process_name or '未知'} ｜松开右 Ctrl 结束")
            _logger.info("Recording started session=%s target=%s", session_id, target.process_name)
        except Exception as exc:
            self._machine.on_escape()
            self.hud.set_status(f"拾言 · 无法开始：{exc}")
            _logger.exception("Start recording failed")

    def _stop_recording(self) -> None:
        if self._active_recording is None:
            return
        recording = self._active_recording
        target = self._active_target
        sequence = self._sequence
        self._active_recording = None
        self._active_target = None
        self.hud.set_status("拾言 · 本地识别中")

        def _run() -> None:
            try:
                artifact = recording.stop()
                self._process_artifact(artifact, target, sequence)
            except Exception as exc:
                _logger.exception("Recording processing failed")
                self.status_message.emit(f"处理失败：{exc}")
                self._busy = False

        threading.Thread(target=_run, name="shiyan-process-recording", daemon=True).start()

    def _cancel_recording(self) -> None:
        if self._active_recording is None:
            return
        recording = self._active_recording
        self._active_recording = None
        self._active_target = None
        try:
            artifact = recording.cancel()
            _logger.info(
                "Recording cancelled: %s frames=%s", artifact.artifact_id, artifact.frame_count
            )
        except Exception as exc:
            _logger.warning("Cancel recording failed: %s", exc)
        self._busy = False
        self.hud.set_status("拾言 · 已取消")

    # ---- Processing pipeline ----

    def _process_artifact(self, artifact, target: TargetSnapshot | None, sequence: int) -> None:
        if artifact.state.value == "cancelled":
            self.status_message.emit("已取消")
            self._busy = False
            return

        job: DictationJob | None = None
        try:
            # Build job
            job = DictationJob(
                job_id=artifact.artifact_id,
                sequence=sequence,
                target=target
                or TargetSnapshot(hwnd=1, pid=1, captured_at=utc_now(), process_name="unknown"),
                context=ContextSnapshot(
                    process_name=target.process_name if target else "",
                    window_title=target.window_title if target else "",
                ),
                profile=ProfileSnapshot(profile_id="default", name="Default"),
                audio_path=artifact.path,
                duration_ms=artifact.duration_ms,
                created_at=utc_now(),
                updated_at=utc_now(),
            )

            # Persist before STT
            self._history.insert_job(job)

            # VAD
            from shiyan.audio.recorder import read_wav_float32

            audio = read_wav_float32(artifact.path)
            analysis = self._vad.analyze(audio)
            if analysis.no_speech:
                job = job.transition(JobState.NO_SPEECH, error_reason="no_speech")
                self._history.update_job(job)
                self.status_message.emit("未检测到语音")
                self._busy = False
                return

            # STT
            job = job.transition(JobState.TRANSCRIBING)
            self._history.update_job(job)
            if not self._worker.is_available():
                self._worker.start()
            result = self._worker.transcribe(
                analysis.trimmed_audio,
                language="auto",
                hints=(),
                job_id=job.job_id,
                cancel_token=CancellationToken(),
                revision=0,
            )
            if not result.text.strip():
                raise RuntimeError("识别结果为空")

            cleaned = clean(result.text)
            job = job.transition(
                JobState.READY_TO_INJECT,
                raw_text=result.text,
                enhanced_text=cleaned,
                stt_engine=result.engine_id,
            )
            self._history.update_job(job)
            self._inject_text(job)
        except Exception as exc:
            if job is not None and job.state is not JobState.FAILED:
                try:
                    failed = job.transition(
                        JobState.FAILED,
                        error_reason=f"{type(exc).__name__}: {exc}",
                    )
                    self._history.update_job(failed)
                except Exception:
                    pass
            self.status_message.emit(f"识别失败：{exc}")
            self._busy = False

    def _inject_text(self, job: DictationJob) -> None:
        result = self._injector.inject(job)
        final_job = self._injector.finalize_job(job, result)
        self._history.update_job(final_job)
        if result.success:
            self.status_message.emit(f"已注入 ({result.method}) {len(result.text)} 字符")
            _logger.info("Injection succeeded for job=%s method=%s", job.job_id, result.method)
        else:
            self.status_message.emit(f"未自动注入：{result.error}")
            _logger.warning("Injection failed for job=%s: %s", job.job_id, result.error)
        self._refresh_tray_menu()
        self._busy = False

    def _on_status(self, message: str) -> None:
        self.hud.set_status(f"拾言 · {message}")

    # ---- Lifecycle ----

    def shutdown(self) -> None:
        if self._shutdown:
            return
        self._shutdown = True
        _logger.info("Shutting down ShiyanApp")
        self._timer.stop()
        self._duration_timer.stop()
        self._hook.stop()
        if self._active_recording is not None:
            try:
                self._active_recording.cancel()
            except Exception:
                pass
            self._active_recording = None
        self._worker.stop()
        self._history.close()
        self._tray.hide()
        self.hud.hide()

    def _copy_latest_result(self) -> None:
        """Copy the most recent enhanced_text (success or waiting) to clipboard."""
        jobs = self._history.list_jobs(limit=1)
        if not jobs:
            self.status_message.emit("历史中无记录")
            return
        text = jobs[0].get("enhanced_text") or jobs[0].get("raw_text") or ""
        if not text:
            self.status_message.emit("最近记录无文本")
            return
        QApplication.clipboard().setText(text)
        self.status_message.emit(f"已复制最近结果（{len(text)} 字符）")
        _logger.info("Copied latest result job=%s", jobs[0]["id"])

    def _copy_waiting_user_result(self) -> None:
        """Copy the most recent WAITING_FOR_USER result to clipboard."""
        jobs = self._history.list_jobs(limit=1, status=JobState.WAITING_FOR_USER)
        if not jobs:
            self.status_message.emit("没有等待用户处理的记录")
            return
        text = jobs[0].get("enhanced_text") or jobs[0].get("raw_text") or ""
        if not text:
            self.status_message.emit("记录无文本")
            return
        QApplication.clipboard().setText(text)
        self.status_message.emit(f"已复制等待用户结果（{len(text)} 字符）")
        _logger.info("Copied waiting-for-user result job=%s", jobs[0]["id"])

    def _refresh_tray_menu(self) -> None:
        """Update tray menu labels based on current history state."""
        try:
            count = self._history.count_jobs(status=JobState.WAITING_FOR_USER)
            self._action_copy_waiting.setText(f"查看等待用户 ({count})")
        except Exception:
            pass


def _resolve_model_root() -> Path:
    """Return the models directory, relative to the executable for frozen builds."""
    if getattr(sys, "frozen", False):
        # PyInstaller onedir: executable is at dist/Shiyan/Shiyan.exe
        return Path(sys.executable).resolve().parent / "models"
    return Path("models").resolve()


def run_shiyan_app() -> int:
    from shiyan.platform_win.dpi import set_per_monitor_dpi_aware

    set_per_monitor_dpi_aware()
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure is not None:
        reconfigure(encoding="utf-8")
    app = QApplication([])
    app.setApplicationName("Shiyan")
    app.setQuitOnLastWindowClosed(False)
    model_root = _resolve_model_root()
    shiyan = ShiyanApp(model_root=model_root)
    app.aboutToQuit.connect(shiyan.shutdown)
    try:
        return app.exec()
    finally:
        shiyan.shutdown()
