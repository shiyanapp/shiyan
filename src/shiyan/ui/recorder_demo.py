"""Standalone recorder demo: hotkey -> WAV -> integrity check, no STT."""

import logging
import sys
import threading
import time
from uuid import UUID

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import QApplication, QMenu, QStyle, QSystemTrayIcon

from shiyan.audio.artifact import AudioArtifact, AudioArtifactState, verify_artifact
from shiyan.audio.session import AudioRecordingSession
from shiyan.audio.source import NativeAudioSource
from shiyan.core.coordinator import RecordingCommand, RecordingStateMachine, RecordingTransition
from shiyan.core.models import RecordingSession, RecordingState, TargetSnapshot, utc_now
from shiyan.platform_win.hotkey import KeyEvent, LowLevelKeyboardHook
from shiyan.storage.paths import AppPaths
from shiyan.ui.hud import NonActivatingHud

_VK_ESCAPE = 0x1B
_VK_RCONTROL = 0xA3
_OWN_MARKER = 0x53484959414E


class RecorderDemo(QObject):
    """Independent recorder test: right-ctrl hotkey, HUD, artifact verification, no STT."""

    key_received = Signal(object)
    artifact_ready = Signal(object)
    status_message = Signal(str)

    def __init__(
        self,
        *,
        paths: AppPaths | None = None,
        max_duration_seconds: float = 60.0,
    ) -> None:
        super().__init__()
        self._paths = paths or AppPaths.from_default()
        self._paths.ensure_writable()
        self._max_duration_seconds = max_duration_seconds
        self._machine = RecordingStateMachine()
        self._active_session: AudioRecordingSession | None = None
        self._sequence = 0
        self._pressed_keys: set[int] = set()
        self._shutdown = False

        self.hud = NonActivatingHud()
        self.hud.set_status("拾言录音测试 · 按住右 Ctrl 开始录音")
        self.hud.show_without_activating()

        self._tray = QSystemTrayIcon(self)
        self._tray.setIcon(QApplication.style().standardIcon(QStyle.StandardPixmap.SP_MediaPlay))
        self._tray.setToolTip("拾言 · 录音测试")
        menu = QMenu()
        menu.addAction("退出", QApplication.quit)
        self._tray.setContextMenu(menu)
        self._tray.show()

        self.key_received.connect(self._on_key)
        self.artifact_ready.connect(self._on_artifact)
        self.status_message.connect(self._on_status)
        self._hook = LowLevelKeyboardHook(self.key_received.emit, own_marker=_OWN_MARKER)
        self._hook.start()

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._on_tick)
        self._timer.start(30)

        self._duration_timer = QTimer(self)
        self._duration_timer.timeout.connect(self._update_duration)
        self._duration_timer.start(100)

        self._artifacts: list[AudioArtifact] = []
        self._start_time = 0.0

        print("拾言录音测试 Demo 已启动")
        print("操作：按住右 Ctrl 录音，松开结束；Esc 取消")
        print(f"录音保存目录：{self._paths.recordings_dir}")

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
            transition = self._machine.on_key_down(auto_repeat=repeated, queue_has_capacity=True)
        else:
            transition = self._machine.on_key_up()
        self._handle_transition(transition)

    def _on_tick(self) -> None:
        self._handle_transition(self._machine.on_tick())

    def _update_duration(self) -> None:
        if self._active_session is not None:
            elapsed = self._active_session.frame_count / 16_000
            rms = self._active_session.max_rms
            self.hud.set_status(f"拾言 · 录音中 {elapsed:.1f}s  RMS={rms:.4f}")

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
            self.hud.set_status("拾言 · 上一个任务仍在处理")

    def _start_recording(self, session_id: UUID) -> None:
        try:
            self._sequence += 1
            path = self._paths.recordings_dir / f"{session_id}.wav"
            # Minimal target snapshot for the session (no real window needed for recorder test).
            target = TargetSnapshot(
                hwnd=1,
                pid=1,
                captured_at=utc_now(),
                process_name="recorder-demo",
                window_title="Recorder Demo",
            )
            session_model = RecordingSession(
                session_id=session_id,
                sequence=self._sequence,
                target=target,
                audio_path=path,
                started_at=utc_now(),
                state=RecordingState.RECORDING_PENDING,
            )
            source = NativeAudioSource()
            self._active_session = AudioRecordingSession(session_model, source, path)
            self._active_session.start()
            self.hud.set_status("拾言 · 正在录音，松开右 Ctrl 结束")
            self._start_time = time.time()
            print(f"[{session_id}] 录音开始 -> {path}")
        except Exception as exc:
            self._machine.on_escape()
            self.hud.set_status(f"拾言 · 无法开始：{exc}")
            logging.getLogger(__name__).exception("Start recording failed")

    def _stop_recording(self) -> None:
        if self._active_session is None:
            return
        session = self._active_session
        self._active_session = None

        def _run() -> None:
            try:
                artifact = session.stop()
                self.artifact_ready.emit(artifact)
            except Exception as exc:
                self.status_message.emit(f"录音停止失败：{exc}")

        threading.Thread(target=_run, name="shiyan-recorder-stop", daemon=True).start()
        self.hud.set_status("拾言 · 处理中...")

    def _cancel_recording(self) -> None:
        if self._active_session is None:
            return
        session = self._active_session
        self._active_session = None

        def _run() -> None:
            try:
                artifact = session.cancel()
                self.artifact_ready.emit(artifact)
            except Exception as exc:
                self.status_message.emit(f"取消失败：{exc}")

        threading.Thread(target=_run, name="shiyan-recorder-cancel", daemon=True).start()

    def _on_artifact(self, artifact: AudioArtifact) -> None:
        self._artifacts.append(artifact)
        if artifact.state is AudioArtifactState.CANCELLED:
            self.hud.set_status("拾言 · 已取消")
            print(f"[{artifact.artifact_id}] 已取消")
            return
        if artifact.state is AudioArtifactState.FAILED:
            self.hud.set_status(f"拾言 · 录音失败：{artifact.error_reason}")
            print(f"[{artifact.artifact_id}] 失败：{artifact.error_reason}")
            return

        try:
            verify_artifact(artifact)
            size = artifact.path.stat().st_size
            self.hud.set_status(
                f"拾言 · 已保存 {artifact.duration_ms / 1000:.1f}s  {size / 1024:.1f}KB"
            )
            print(f"[{artifact.artifact_id}] 录音完成")
            print(f"  路径：{artifact.path}")
            print(f"  时长：{artifact.duration_ms}ms")
            print(f"  帧数：{artifact.frame_count}")
            print(f"  大小：{size} bytes")
            print(f"  SHA256：{artifact.sha256}")
            print("  校验：通过")
        except Exception as exc:
            self.hud.set_status(f"拾言 · 文件校验失败：{exc}")
            print(f"[{artifact.artifact_id}] 校验失败：{exc}")

    def _on_status(self, message: str) -> None:
        self.hud.set_status(f"拾言 · {message}")

    def shutdown(self) -> None:
        if self._shutdown:
            return
        self._shutdown = True
        self._timer.stop()
        self._duration_timer.stop()
        self._hook.stop()
        if self._active_session is not None:
            try:
                artifact = self._active_session.cancel()
                self._artifacts.append(artifact)
            except Exception:
                pass
            self._active_session = None
        self._tray.hide()
        self.hud.hide()


def run_recorder_demo() -> int:
    from shiyan.platform_win.dpi import set_per_monitor_dpi_aware

    set_per_monitor_dpi_aware()
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure is not None:
        reconfigure(encoding="utf-8")
    app = QApplication([])
    app.setApplicationName("Shiyan Recorder Demo")
    app.setQuitOnLastWindowClosed(False)
    demo = RecorderDemo()
    app.aboutToQuit.connect(demo.shutdown)
    try:
        return app.exec()
    finally:
        demo.shutdown()
