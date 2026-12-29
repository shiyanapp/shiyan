"""Real SendInput paste checks against an isolated QPlainTextEdit target."""

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QPlainTextEdit

from shiyan.platform_win.clipboard import ClipboardLease, ClipboardManager, ClipboardSnapshot
from shiyan.platform_win.input import KeyboardInputSender, ModifierGuard, paste_stroke
from shiyan.platform_win.terminal import apply_terminal_safety, evaluate_terminal_safety

_MARKER = 0x53484959414E


def main() -> int:
    app = QApplication([])
    editor = QPlainTextEdit()
    editor.resize(600, 300)
    editor.show()
    editor.activateWindow()
    editor.raise_()
    editor.setFocus()

    manager = ClipboardManager()
    original = manager.snapshot()
    if original.unsupported_formats:
        raise RuntimeError("test requires a restorable starting clipboard")
    sender = KeyboardInputSender(own_marker=_MARKER)
    guard = ModifierGuard()
    owned_sequences: set[int] = set()
    errors: list[BaseException] = []

    def fail_if_needed() -> bool:
        if not editor.isActiveWindow():
            errors.append(RuntimeError("test editor did not become active"))
            app.quit()
            return True
        return False

    def start_normal() -> None:
        try:
            if fail_if_needed() or not guard.wait_until_released():
                if not errors:
                    errors.append(RuntimeError("physical modifier is still pressed"))
                app.quit()
                return
            lease = manager.write_text("first line\nsecond line")
            owned_sequences.add(lease.written_sequence)
            sender.send(paste_stroke("ctrl+v"))
            QTimer.singleShot(180, lambda: finish_normal(lease, original))
        except BaseException as exc:
            errors.append(exc)
            app.quit()

    def finish_normal(lease: ClipboardLease, snapshot: ClipboardSnapshot) -> None:
        try:
            actual = editor.toPlainText()
            assert actual == "first line\nsecond line", (
                f"unexpected test content={actual!r}, active={editor.isActiveWindow()}, "
                f"focus={editor.hasFocus()}"
            )
            assert manager.restore_if_current(snapshot, lease.written_sequence)
            print("Ctrl+V multiline paste and 180ms restoration: OK")
            editor.clear()
            QTimer.singleShot(100, start_terminal)
        except BaseException as exc:
            errors.append(exc)
            app.quit()

    def start_terminal() -> None:
        try:
            editor.setFocus()
            safety = evaluate_terminal_safety("windowsterminal.exe")
            text = apply_terminal_safety("first line\nsecond line", safety)
            lease = manager.write_text(text)
            owned_sequences.add(lease.written_sequence)
            sender.send(paste_stroke("shift+insert"))
            QTimer.singleShot(180, lambda: finish_terminal(lease, original))
        except BaseException as exc:
            errors.append(exc)
            app.quit()

    def finish_terminal(lease: ClipboardLease, snapshot: ClipboardSnapshot) -> None:
        try:
            assert editor.toPlainText() == "first line second line"
            assert manager.restore_if_current(snapshot, lease.written_sequence)
            print("Shift+Insert terminal single-line paste and 180ms restoration: OK")
            editor.close()
            app.quit()
        except BaseException as exc:
            errors.append(exc)
            app.quit()

    QTimer.singleShot(300, start_normal)
    app.exec()

    current = manager.sequence_number()
    if current in owned_sequences:
        manager.restore_if_current(original, current)
    if errors:
        raise RuntimeError("injector spike failed") from errors[0]
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
