"""Standalone injector demo: hotkey -> target validation -> fixed text injection, no STT."""

import logging
import sys
import threading
import time
from uuid import UUID

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import QApplication, QMenu, QStyle, QSystemTrayIcon

from shiyan.context.window import TargetValidation, WindowInspector
from shiyan.core.coordinator import RecordingCommand, RecordingStateMachine, RecordingTransition
from shiyan.core.models import TargetSnapshot
from shiyan.platform_win.clipboard import ClipboardManager
from shiyan.platform_win.focus import get_window_class_name
from shiyan.platform_win.hotkey import KeyEvent, LowLevelKeyboardHook
from shiyan.platform_win.injector import NativeEditInjector, is_native_edit_class
from shiyan.platform_win.input import KeyboardInputSender, ModifierGuard, paste_stroke
from shiyan.platform_win.terminal import apply_terminal_safety, evaluate_terminal_safety
from shiyan.ui.hud import NonActivatingHud

_VK_ESCAPE = 0x1B
_VK_RCONTROL = 0xA3
_OWN_MARKER = 0x53484959414E

_FIXED_TEST_TEXT = "Hello 世界 🎉\n第二行 text"
_FIXED_TEST_TEXT_SINGLE = "Hello 世界 🎉 第二行 text"


class InjectionResult:
    def __init__(
        self,
        *,
        success: bool,
        method: str,
        target: TargetSnapshot,
        text: str,
        error: str | None = None,
    ) -> None:
        self.success = success
        self.method = method
        self.target = target
        self.text = text
        self.error = error
        self.timestamp = time.strftime("%Y-%m-%d %H:%M:%S")


class InjectorDemo(QObject):
    """Single-shot injector test: right-ctrl -> validate -> inject fixed text -> HUD feedback."""

    key_received = Signal(object)
    inject_ready = Signal(object, object)
    status_message = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self._machine = RecordingStateMachine()
        self._inspector = WindowInspector()
        self._injector = NativeEditInjector()
        self._clipboard = ClipboardManager()
        self._keyboard = KeyboardInputSender(own_marker=_OWN_MARKER)
        self._guard = ModifierGuard()
        self._active_target: TargetSnapshot | None = None
        self._pressed_keys: set[int] = set()
        self._shutdown = False
        self._busy = False

        self.hud = NonActivatingHud()
        self.hud.set_status("拾言注入测试 · 按住右 Ctrl 对前台窗口注入")
        self.hud.show_without_activating()

        self._tray = QSystemTrayIcon(self)
        self._tray.setIcon(
            QApplication.style().standardIcon(QStyle.StandardPixmap.SP_DialogApplyButton)
        )
        self._tray.setToolTip("拾言 · 注入测试")
        menu = QMenu()
        menu.addAction("退出", QApplication.quit)
        self._tray.setContextMenu(menu)
        self._tray.show()

        self.key_received.connect(self._on_key)
        self.inject_ready.connect(self._do_inject)
        self.status_message.connect(self._on_status)
        self._hook = LowLevelKeyboardHook(self.key_received.emit, own_marker=_OWN_MARKER)
        self._hook.start()

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._on_tick)
        self._timer.start(30)

        self._results: list[InjectionResult] = []

        print("拾言注入测试 Demo 已启动")
        print("操作：打开任意应用并聚焦输入框，按住右 Ctrl 注入固定文本，Esc 取消")
        print("测试文本：")
        print(_FIXED_TEST_TEXT)
        print("退出：右键系统托盘图标 -> 退出")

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

    def _handle_transition(self, transition: RecordingTransition) -> None:
        if transition.command is RecordingCommand.START:
            assert transition.session_id is not None
            self._start_capture(transition.session_id)
        elif transition.command is RecordingCommand.ENTER_TOGGLE:
            self.hud.set_status("拾言 · 免提模式，短按右 Ctrl 注入")
        elif transition.command is RecordingCommand.STOP:
            self._stop_and_inject()
        elif transition.command is RecordingCommand.CANCEL:
            self._cancel()
        elif transition.command is RecordingCommand.QUEUE_FULL:
            self.hud.set_status("拾言 · 上一个注入仍在处理")

    def _start_capture(self, session_id: UUID) -> None:
        try:
            target = self._inspector.capture()
            self._active_target = target
            self._busy = True
            self.hud.set_status(f"拾言 · 目标：{target.process_name or '未知'} ｜松开右 Ctrl 注入")
            print(f"[{session_id}] 捕获目标：{target.process_name} / {target.window_title}")
        except Exception as exc:
            self._machine.on_escape()
            self.hud.set_status(f"拾言 · 无法捕获目标：{exc}")
            logging.getLogger(__name__).exception("Capture target failed")

    def _stop_and_inject(self) -> None:
        if self._active_target is None:
            return
        target = self._active_target
        self._active_target = None

        def _run() -> None:
            result = self._inject(target)
            self.inject_ready.emit(result, target)

        threading.Thread(target=_run, name="shiyan-injector", daemon=True).start()
        self.hud.set_status("拾言 · 注入中...")

    def _cancel(self) -> None:
        self._active_target = None
        self._busy = False
        self.hud.set_status("拾言 · 已取消")

    def _inject(self, target: TargetSnapshot) -> InjectionResult:
        try:
            validation = self._inspector.validate(target)
            if validation is not TargetValidation.SAFE:
                return InjectionResult(
                    success=False,
                    method="validation",
                    target=target,
                    text="",
                    error=f"目标校验失败：{validation.value}",
                )

            # Terminal safety: determine text and single-line constraint.
            focused_kind = None
            if target.focused_hwnd:
                focused_kind = get_window_class_name(target.focused_hwnd)
            safety = evaluate_terminal_safety(
                target.process_name,
                focused_control_kind=focused_kind,
            )
            raw_text = _FIXED_TEST_TEXT
            if safety.merge_single_line:
                raw_text = apply_terminal_safety(raw_text, safety)

            # Try native edit first if we have a focused control.
            if target.focused_hwnd and is_native_edit_class(focused_kind or ""):
                try:
                    self._injector.replace_selection(target.focused_hwnd, raw_text)
                    return InjectionResult(
                        success=True,
                        method="EM_REPLACESEL",
                        target=target,
                        text=raw_text,
                    )
                except Exception as exc:
                    # Fall through to clipboard path on native injection failure.
                    logging.getLogger(__name__).warning(
                        "Native injection failed, falling back to clipboard: %s", exc
                    )

            # Clipboard fallback path.
            if not self._guard.wait_until_released(timeout_seconds=0.5):
                return InjectionResult(
                    success=False,
                    method="clipboard",
                    target=target,
                    text=raw_text,
                    error="用户仍按住修饰键，注入超时回退",
                )

            lease = self._clipboard.write_text(raw_text)
            self._keyboard.send(paste_stroke("ctrl+v"))
            time.sleep(0.18)
            restored = self._clipboard.restore_if_current(lease.snapshot, lease.written_sequence)
            return InjectionResult(
                success=True,
                method=f"clipboard({'restored' if restored else 'dirty'})",
                target=target,
                text=raw_text,
            )

        except Exception as exc:
            return InjectionResult(
                success=False,
                method="exception",
                target=target,
                text="",
                error=f"{type(exc).__name__}: {exc}",
            )

    def _do_inject(self, result: InjectionResult, target: TargetSnapshot) -> None:
        self._results.append(result)
        self._busy = False
        if result.success:
            self.hud.set_status(f"拾言 · 已注入 ({result.method}) {len(result.text)} 字符")
            print(f"注入成功 [{result.method}] -> {target.process_name}")
            print(f"  文本：{result.text!r}")
        else:
            self.hud.set_status(f"拾言 · 注入失败：{result.error}")
            print(f"注入失败 -> {target.process_name}")
            print(f"  原因：{result.error}")

    def _on_status(self, message: str) -> None:
        self.hud.set_status(f"拾言 · {message}")

    def shutdown(self) -> None:
        if self._shutdown:
            return
        self._shutdown = True
        self._timer.stop()
        self._hook.stop()
        self._active_target = None
        self._tray.hide()
        self.hud.hide()


def run_injector_demo() -> int:
    from shiyan.platform_win.dpi import set_per_monitor_dpi_aware

    set_per_monitor_dpi_aware()
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure is not None:
        reconfigure(encoding="utf-8")
    app = QApplication([])
    app.setApplicationName("Shiyan Injector Demo")
    app.setQuitOnLastWindowClosed(False)
    demo = InjectorDemo()
    app.aboutToQuit.connect(demo.shutdown)
    try:
        return app.exec()
    finally:
        demo.shutdown()
