"""Production text injector with automatic path selection and safe fallback."""

import logging
import time
from dataclasses import dataclass

from shiyan.context.window import TargetValidation, WindowInspector
from shiyan.core.models import DictationJob, InjectionStatus, JobState
from shiyan.platform_win.clipboard import ClipboardManager
from shiyan.platform_win.focus import get_window_class_name
from shiyan.platform_win.injector import NativeEditInjector, is_native_edit_class
from shiyan.platform_win.input import KeyboardInputSender, ModifierGuard, paste_stroke
from shiyan.platform_win.terminal import apply_terminal_safety, evaluate_terminal_safety

_logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class InjectionResult:
    success: bool
    method: str
    text: str
    error: str | None = None


class ProductionInjector:
    """Encapsulate target validation, path selection, terminal safety and clipboard restoration."""

    def __init__(
        self,
        *,
        inspector: WindowInspector | None = None,
        native: NativeEditInjector | None = None,
        clipboard: ClipboardManager | None = None,
        keyboard: KeyboardInputSender | None = None,
        guard: ModifierGuard | None = None,
        own_marker: int = 0x53484959414E,
    ) -> None:
        self._inspector = inspector or WindowInspector()
        self._native = native or NativeEditInjector()
        self._clipboard = clipboard or ClipboardManager()
        self._keyboard = keyboard or KeyboardInputSender(own_marker=own_marker)
        self._guard = guard or ModifierGuard()
        self._paste_delay_seconds = 0.18

    def inject(self, job: DictationJob) -> InjectionResult:
        """Attempt to inject text into the job's target window.

        Returns InjectionResult; never raises.  Caller should update Job state.
        """
        try:
            return self._try_inject(job)
        except Exception as exc:
            _logger.exception("Injection failed for job=%s", job.job_id)
            return InjectionResult(
                success=False,
                method="exception",
                text=job.enhanced_text or "",
                error=f"{type(exc).__name__}: {exc}",
            )

    def _try_inject(self, job: DictationJob) -> InjectionResult:
        if job.enhanced_text is None:
            return InjectionResult(
                success=False, method="validation", text="", error="没有可注入文本"
            )

        validation = self._inspector.validate(job.target)
        if validation is not TargetValidation.SAFE:
            return InjectionResult(
                success=False,
                method="validation",
                text=job.enhanced_text,
                error=f"目标校验失败：{validation.value}",
            )

        # Terminal safety
        focused_kind = None
        if job.target.focused_hwnd:
            focused_kind = get_window_class_name(job.target.focused_hwnd)
        safety = evaluate_terminal_safety(
            job.target.process_name,
            focused_control_kind=focused_kind,
        )
        text = apply_terminal_safety(job.enhanced_text, safety)

        # Try native edit path
        if job.target.focused_hwnd and is_native_edit_class(focused_kind or ""):
            try:
                self._native.replace_selection(job.target.focused_hwnd, text)
                return InjectionResult(success=True, method="EM_REPLACESEL", text=text)
            except Exception as exc:
                _logger.warning(
                    "Native injection failed for hwnd=%s: %s", job.target.focused_hwnd, exc
                )

        # Clipboard fallback
        if not self._guard.wait_until_released(timeout_seconds=0.5):
            return InjectionResult(
                success=False,
                method="clipboard",
                text=text,
                error="用户仍按住修饰键，注入超时回退",
            )

        lease = self._clipboard.write_text(text)
        self._keyboard.send(paste_stroke("ctrl+v"))
        time.sleep(self._paste_delay_seconds)
        restored = self._clipboard.restore_if_current(lease.snapshot, lease.written_sequence)
        return InjectionResult(
            success=True,
            method=f"clipboard({'restored' if restored else 'dirty'})",
            text=text,
        )

    def finalize_job(self, job: DictationJob, result: InjectionResult) -> DictationJob:
        """Return a new Job with the appropriate state transition."""
        if result.success:
            return job.transition(
                JobState.SUCCEEDED,
                injection_status=InjectionStatus.ATTEMPTED,
            )
        return job.transition(
            JobState.WAITING_FOR_USER,
            injection_status=InjectionStatus.BLOCKED_TARGET,
            error_reason=result.error,
        )
