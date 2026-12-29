"""Run a real-desktop check that the HUD does not change foreground focus."""

import argparse
import ctypes
import sys
from collections.abc import Sequence

from PySide6.QtCore import QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication

from shiyan.ui.hud import NonActivatingHud


def _foreground_hwnd() -> int:
    if sys.platform != "win32":
        return 0
    return int(ctypes.windll.user32.GetForegroundWindow())


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--duration-ms", type=int, default=1500)
    args = parser.parse_args(argv)
    if args.duration_ms <= 0:
        parser.error("--duration-ms must be positive")

    before = _foreground_hwnd()
    app = QApplication([])
    hud = NonActivatingHud()
    hud.set_status("拾言 · 非激活 HUD 验证")
    screens = QGuiApplication.screens()
    for screen in screens:
        geometry = screen.availableGeometry()
        print(
            f"Screen {screen.name()}: {geometry.width()}x{geometry.height()}, "
            f"DPR={screen.devicePixelRatio()}"
        )
    hud.show_without_activating()

    result = {"before": before, "during": before}

    def finish() -> None:
        result["during"] = _foreground_hwnd()
        hud.close()
        app.quit()

    QTimer.singleShot(args.duration_ms, finish)
    app.exec()
    after = _foreground_hwnd()
    print(f"Foreground HWND before={before}, during={result['during']}, after={after}")
    unchanged = before == result["during"] == after
    print(f"Foreground unchanged: {unchanged}")
    return 0 if unchanged else 1


if __name__ == "__main__":
    raise SystemExit(main())
