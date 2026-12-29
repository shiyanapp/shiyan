"""Restricted Notepad target discovery for the explicit demo mode."""

from dataclasses import dataclass

import uiautomation

from shiyan.context.window import WindowInspector
from shiyan.core.models import TargetSnapshot
from shiyan.platform_win.injector import is_native_edit_class


class NotepadTargetError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class NotepadTarget:
    snapshot: TargetSnapshot
    edit_hwnd: int


def capture_notepad_target(inspector: WindowInspector) -> NotepadTarget:
    target = inspector.capture()
    if target.process_name.lower() != "notepad.exe":
        raise NotepadTargetError("受限测试版仅支持前台 Notepad")

    root = uiautomation.ControlFromHandle(target.hwnd)
    if root is None:
        raise NotepadTargetError("无法读取 Notepad 的 UIAutomation 树")
    pending = [root]
    while pending:
        control = pending.pop(0)
        if is_native_edit_class(control.ClassName) and control.NativeWindowHandle:
            return NotepadTarget(target, int(control.NativeWindowHandle))
        pending.extend(control.GetChildren())
    raise NotepadTargetError("Notepad 原生编辑控件尚未就绪，请稍后重试")
