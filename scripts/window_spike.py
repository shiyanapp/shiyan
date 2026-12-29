"""Capture and revalidate the current foreground target around a HUD display."""

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from shiyan.context.window import TargetValidation, WindowInspector
from shiyan.ui.hud import NonActivatingHud


def main() -> int:
    inspector = WindowInspector()
    target = inspector.capture()
    print(
        f"Captured hwnd={target.hwnd}, pid={target.pid}, process={target.process_name!r}, "
        f"focus_available={target.focused_hwnd is not None}"
    )
    immediate = inspector.validate(target)
    if immediate is not TargetValidation.SAFE:
        raise RuntimeError(f"immediate target validation failed: {immediate}")

    app = QApplication([])
    hud = NonActivatingHud()
    hud.set_status("拾言 · 目标焦点验证")
    hud.show_without_activating()

    result = {"validation": TargetValidation.FOCUS_UNKNOWN}

    def finish() -> None:
        result["validation"] = inspector.validate(target)
        hud.close()
        app.quit()

    QTimer.singleShot(500, finish)
    app.exec()
    print(f"Validation after non-activating HUD: {result['validation']}")
    return 0 if result["validation"] is TargetValidation.SAFE else 1


if __name__ == "__main__":
    raise SystemExit(main())
