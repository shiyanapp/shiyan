"""Windows DPI awareness setup to suppress Qt warnings."""

import ctypes
import sys


def set_per_monitor_dpi_aware() -> None:
    """Set DPI awareness before QApplication to avoid Qt fallback warnings."""
    if sys.platform != "win32":
        return
    try:
        # Windows 10 1607+ : PerMonitorV2
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
        ctx = ctypes.c_void_p(-4)
        user32.SetProcessDpiAwarenessContext(ctx)
    except (AttributeError, OSError):
        # Fallback for older Windows: try SetProcessDPIAware
        try:
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            user32.SetProcessDPIAware()
        except (AttributeError, OSError):
            pass
