"""Production Shiyan application: unified entry with tray, HUD, hotkey, and full pipeline."""

import logging
import sys
import threading
from pathlib import Path
from uuid import UUID

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import QApplication, QMenu, QStyle, QSystemTrayIcon, QWidget

from shiyan.audio.session import AudioRecordingSession
from shiyan.audio.source import NativeAudioSource
from shiyan.audio.vad import SileroVadAnalyzer
from shiyan.context.window import WindowInspector
from shiyan.core.coordinator import RecordingCommand, RecordingStateMachine, RecordingTransition
from shiyan.core.job_queue import DictationJobQueue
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
from shiyan.platform_win.hotkey_map import get_display_name, get_vk_code
from shiyan.platform_win.production_injector import ProductionInjector
from shiyan.storage.config import ConfigStore
from shiyan.storage.history import HistoryStore
from shiyan.storage.logging_setup import configure_logging
from shiyan.storage.paths import AppPaths
from shiyan.stt.base import CancellationToken
from shiyan.stt.worker import SenseVoiceWorker
from shiyan.ui.hud import NonActivatingHud
from shiyan.ui.hud_controller import HUDController
from shiyan.ui.icons import app_icon

_VK_ESCAPE = 0x1B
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

        # Config
        self._config_store = ConfigStore(self._paths.config_file)
        self._config = self._config_store.load()
        self._history.set_writes_enabled(self._config.history_enabled)
        self._apply_history_retention()
        self._hotkey_name = self._config.hotkey
        self._hotkey_vk = get_vk_code(self._hotkey_name)
        self._hotkey_display = get_display_name(self._hotkey_name)

        # Platform
        self._inspector = WindowInspector()
        self._injector = ProductionInjector(inspector=self._inspector)

        # State
        self._machine = RecordingStateMachine()
        self._active_recording: AudioRecordingSession | None = None
        self._active_target: TargetSnapshot | None = None
        self._active_max_duration_ms: int | None = None
        self._pressed_keys: set[int] = set()
        self._shutdown = False
        self._sequence = 0

        # Queue
        self._queue = DictationJobQueue(max_unfinished=self._config.queue_max_unfinished)
        self._queue.add_listener(self._on_queue_event)
        self._processor_thread = threading.Thread(
            target=self._process_loop, name="shiyan-processor", daemon=True
        )
        self._processor_thread.start()

        # UI
        self.hud = NonActivatingHud()
        self.hud.show_without_activating()
        self._hud_controller = HUDController(
            hud=self.hud, queue=self._queue, shortcut_hint=self._hotkey_display
        )

        self._tray = QSystemTrayIcon(self)
        icon = app_icon()
        if not icon.isNull():
            self._tray.setIcon(icon)
        else:
            self._tray.setIcon(
                QApplication.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon)
            )
        self._tray.setToolTip("拾言")
        self._history_panel: QWidget | None = None

        self._tray_menu = QMenu()
        self._tray_menu.addAction("打开设置", self._open_settings)
        self._tray_menu.addSeparator()
        self._action_copy_latest = self._tray_menu.addAction(
            "复制最近结果", self._copy_latest_result
        )
        self._action_copy_waiting = self._tray_menu.addAction(
            "查看等待用户 (0)", self._copy_waiting_user_result
        )
        self._tray_menu.addAction("历史管理", self._open_history)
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

        self._hud_refresh_timer = QTimer(self)
        self._hud_refresh_timer.timeout.connect(self._hud_controller.refresh)
        self._hud_refresh_timer.start(200)

        self._history_retention_timer = QTimer(self)
        self._history_retention_timer.timeout.connect(self._apply_history_retention)
        self._history_retention_timer.start(24 * 60 * 60 * 1000)

        print("拾言已启动")
        print(f"操作：按住{self._hotkey_display}录音，或快速双击进入免提；Esc 取消")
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
        if event.vk_code != self._hotkey_vk:
            if event.is_keydown and self._machine.active_session_id is not None:
                self._handle_transition(self._machine.on_combination())
            return

        if event.is_keydown:
            transition = self._machine.on_key_down(
                auto_repeat=repeated, queue_has_capacity=self._queue.has_capacity
            )
        else:
            transition = self._machine.on_key_up()
        self._handle_transition(transition)

    def _on_tick(self) -> None:
        self._handle_transition(self._machine.on_tick())

    def _update_duration(self) -> None:
        if self._active_recording is not None:
            elapsed_ms = int(self._active_recording.frame_count / 16_000 * 1000)
            if (
                self._active_max_duration_ms is not None
                and elapsed_ms >= self._active_max_duration_ms
            ):
                self._handle_transition(self._machine.on_max_duration())
                return
            history = self._active_recording.rms_history
            self._hud_controller.on_recording_tick(elapsed_ms, history)

    def _handle_transition(self, transition: RecordingTransition) -> None:
        self._hud_controller.on_recording_transition(transition)
        if transition.command is RecordingCommand.START:
            self._start_recording(transition.session_id)
        elif transition.command is RecordingCommand.STOP:
            self._stop_recording()
        elif transition.command is RecordingCommand.CANCEL:
            if transition.reason == "tap_candidate":
                self._discard_tap_recording()
            else:
                self._cancel_recording()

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
            self._active_max_duration_ms = int(self._config.audio_max_duration_seconds * 1000)
            self._active_recording = AudioRecordingSession(session_model, source, path)
            self._active_recording.start()
            self._active_target = target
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
        self._active_max_duration_ms = None

        def _run() -> None:
            try:
                artifact = recording.stop()
                self._submit_artifact(artifact, target, sequence)
            except Exception as exc:
                _logger.exception("Recording stop/submit failed")
                self.status_message.emit(f"处理失败：{exc}")

        threading.Thread(target=_run, name="shiyan-stop-recording", daemon=True).start()

    def _cancel_recording(self) -> None:
        if self._active_recording is None:
            return
        recording = self._active_recording
        self._active_recording = None
        self._active_target = None
        self._active_max_duration_ms = None
        try:
            artifact = recording.cancel()
            _logger.info(
                "Recording cancelled: %s frames=%s", artifact.artifact_id, artifact.frame_count
            )
        except Exception as exc:
            _logger.warning("Cancel recording failed: %s", exc)

    def _discard_tap_recording(self) -> None:
        """Discard provisional audio from the first click of a double-click gesture."""
        if self._active_recording is None:
            return
        recording = self._active_recording
        self._active_recording = None
        self._active_target = None
        self._active_max_duration_ms = None
        try:
            artifact = recording.cancel()
            artifact.path.unlink(missing_ok=True)
            _logger.info("Tap candidate discarded: %s", artifact.artifact_id)
        except Exception as exc:
            _logger.warning("Discard tap candidate failed: %s", exc)

    # ---- Queue integration ----

    def _submit_artifact(self, artifact, target: TargetSnapshot | None, sequence: int) -> None:
        """Create a Job from the artifact and submit it to the processing queue."""
        if artifact.state.value == "cancelled":
            self.status_message.emit("已取消")
            return

        try:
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
            self._history.insert_job(job)
            self._queue.submit(job)
        except Exception as exc:
            _logger.exception("Artifact submission failed")
            self.status_message.emit(f"提交失败：{exc}")

    def _on_queue_event(self, job: DictationJob, event: str) -> None:
        """Update tray when queue state changes. HUD updates are handled by HUDController."""
        if event == "updated":
            if job.state == JobState.SUCCEEDED:
                self._hud_controller.on_success()
            elif job.state == JobState.WAITING_FOR_USER:
                self._hud_controller.on_error(f"#{job.sequence} 等待用户处理")
            self._refresh_tray_menu()

    # ---- Processing loop (runs on a dedicated thread) ----

    def _process_loop(self) -> None:
        """Continuously pick jobs from the queue and run VAD/STT/injection."""
        import time

        while not self._shutdown:
            job = self._queue.take_next()
            if job is None:
                time.sleep(0.05)
                continue
            try:
                self._process_job(job)
            except Exception:
                _logger.exception("Unhandled exception in process_loop")
            finally:
                self._queue.mark_processing_done(job.job_id)

    def _process_job(self, job: DictationJob) -> None:
        """Run VAD, STT, and injection for a single job."""
        try:
            # VAD
            from shiyan.audio.recorder import read_wav_float32

            audio = read_wav_float32(job.audio_path)
            analysis = self._vad.analyze(audio)
            if analysis.no_speech:
                updated = job.transition(JobState.NO_SPEECH, error_reason="no_speech")
                self._history.update_job(updated)
                self._queue.mark_updated(updated)
                self.status_message.emit(f"#{job.sequence} 未检测到语音")
                return

            # STT
            transcribing = job.transition(JobState.TRANSCRIBING)
            self._history.update_job(transcribing)
            self._queue.mark_updated(transcribing)

            import os
            import time

            _debug_delay = int(os.environ.get("SHIYAN_DEBUG_STT_DELAY_MS", "0")) / 1000.0
            if _debug_delay > 0:
                time.sleep(_debug_delay)

            stt_start = time.monotonic()
            if not self._worker.is_available():
                self._worker.start()
            result = self._worker.transcribe(
                analysis.trimmed_audio,
                language="auto",
                hints=(),
                job_id=job.job_id,
                cancel_token=CancellationToken(),
                revision=transcribing.revision,
            )
            stt_ms = int((time.monotonic() - stt_start) * 1000)
            if not result.text.strip():
                raise RuntimeError("识别结果为空")

            cleaned = clean(result.text)
            e2e_ms = int((time.monotonic() - job.created_at.timestamp()) * 1000)
            ready = transcribing.transition(
                JobState.READY_TO_INJECT,
                raw_text=result.text,
                enhanced_text=cleaned,
                stt_engine=result.engine_id,
                stt_latency_ms=stt_ms,
                end_to_end_latency_ms=e2e_ms,
            )
            self._history.update_job(ready)
            self._queue.mark_updated(ready)

            # Injection
            self._inject_job(ready)
        except Exception as exc:
            if job.state is not JobState.FAILED:
                try:
                    failed = job.transition(
                        JobState.FAILED,
                        error_reason=f"{type(exc).__name__}: {exc}",
                    )
                    self._history.update_job(failed)
                    self._queue.mark_updated(failed)
                except Exception:
                    pass
            self.status_message.emit(f"#{job.sequence} 识别失败：{exc}")

    def _inject_job(self, job: DictationJob) -> None:
        result = self._injector.inject(job)
        final_job = self._injector.finalize_job(job, result)
        self._history.update_job(final_job)
        self._queue.mark_updated(final_job)
        if result.success:
            _logger.info("Injection succeeded for job=%s method=%s", job.job_id, result.method)
        else:
            _logger.warning("Injection failed for job=%s: %s", job.job_id, result.error)
        self._refresh_tray_menu()

    def _on_status(self, message: str) -> None:
        self._hud_controller.on_error(message)

    # ---- Lifecycle ----

    def shutdown(self) -> None:
        if self._shutdown:
            return
        self._shutdown = True
        _logger.info("Shutting down ShiyanApp")
        self._timer.stop()
        self._duration_timer.stop()
        self._hud_refresh_timer.stop()
        self._history_retention_timer.stop()
        self._hook.stop()
        if self._active_recording is not None:
            try:
                self._active_recording.cancel()
            except Exception:
                pass
            self._active_recording = None
        self._worker.stop()
        # Give the processor loop a moment to finish the current job.
        if self._processor_thread is not None and self._processor_thread.is_alive():
            self._processor_thread.join(timeout=3.0)
        self._history.close()
        self._tray.hide()
        self.hud.hide()
        if self._history_panel is not None:
            self._history_panel.close()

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

    def _open_history(self) -> None:
        """Show or raise the history management panel."""
        if self._history_panel is None:
            from shiyan.ui.history_panel import HistoryPanel

            self._history_panel = HistoryPanel(self._history)
        self._history_panel.show()
        self._history_panel.raise_()
        self._history_panel.activateWindow()

    def _open_settings(self) -> None:
        """Open the settings dialog."""
        from shiyan.ui.settings_window import SettingsWindow

        dialog = SettingsWindow(self._config, self._config_store)
        if dialog.exec() == SettingsWindow.DialogCode.Accepted:
            # Reload config and apply changes
            self._config = self._config_store.load()
            self._apply_config()
            _logger.info("Settings applied")

    def _apply_config(self) -> None:
        """Apply configuration changes without restart."""
        # Hotkey change requires hook restart
        new_hotkey = self._config.hotkey
        if new_hotkey != self._hotkey_name:
            self._hotkey_name = new_hotkey
            self._hotkey_vk = get_vk_code(new_hotkey)
            self._hotkey_display = get_display_name(new_hotkey)
            self._hud_controller._shortcut_hint = self._hotkey_display
            _logger.info("Hotkey changed to %s", new_hotkey)

        # Queue capacity
        self._queue._max = self._config.queue_max_unfinished

        # History privacy and retention
        self._history.set_writes_enabled(self._config.history_enabled)
        self._apply_history_retention()

        # HUD refresh
        self._hud_controller.refresh()

    def _apply_history_retention(self) -> None:
        """Prune terminal history rows according to the current retention policy."""
        days = self._config.history_retention_days
        if days <= 0:
            return
        try:
            removed = self._history.prune_old_jobs(days)
            if removed:
                _logger.info("Pruned %s history rows older than %s days", removed, days)
        except Exception:
            _logger.exception("History retention cleanup failed")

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
    from shiyan.platform_win.single_instance import SingleInstanceLock

    # Acquire before Qt, database, worker and global hotkey initialization.
    instance_lock = SingleInstanceLock.acquire()
    if instance_lock is None:
        print("拾言已在运行，本次启动已忽略。")
        return 0

    try:
        set_per_monitor_dpi_aware()
        reconfigure = getattr(sys.stdout, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8")
        app = QApplication([])
        app.setApplicationName("Shiyan")
        app.setWindowIcon(app_icon())
        app.setQuitOnLastWindowClosed(False)
        model_root = _resolve_model_root()
        shiyan = ShiyanApp(model_root=model_root)
        app.aboutToQuit.connect(shiyan.shutdown)
        try:
            return app.exec()
        finally:
            shiyan.shutdown()
    finally:
        instance_lock.close()
