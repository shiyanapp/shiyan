"""Terminal policy tests."""

import pytest

from shiyan.core.models import TerminalMode
from shiyan.platform_win.terminal import apply_terminal_safety, evaluate_terminal_safety


@pytest.mark.parametrize("process_name", ["WindowsTerminal.exe", "pwsh.exe", "cmd.exe"])
def test_known_terminals_force_single_line_and_disable_enter(process_name: str) -> None:
    safety = evaluate_terminal_safety(process_name)

    assert safety.merge_single_line
    assert not safety.allow_auto_enter
    assert safety.reason == "terminal"


def test_ide_without_focus_information_disables_auto_enter() -> None:
    safety = evaluate_terminal_safety("Code.exe")

    assert not safety.merge_single_line
    assert not safety.allow_auto_enter
    assert safety.reason == "ambiguous_ide"


def test_focused_terminal_control_overrides_ide_process() -> None:
    safety = evaluate_terminal_safety("code.exe", focused_control_kind="Terminal")

    assert safety.merge_single_line
    assert not safety.allow_auto_enter


def test_force_off_cannot_bypass_known_terminal() -> None:
    safety = evaluate_terminal_safety(
        "pwsh.exe",
        terminal_mode=TerminalMode.FORCE_OFF,
    )

    assert safety.reason == "terminal"
    assert not safety.allow_auto_enter


def test_normal_editor_preserves_multiline_text() -> None:
    safety = evaluate_terminal_safety("notepad.exe")

    assert safety.allow_auto_enter
    assert apply_terminal_safety("first\nsecond", safety) == "first\nsecond"


def test_terminal_joins_all_unicode_line_boundaries_without_enter() -> None:
    safety = evaluate_terminal_safety("cmd.exe")
    text = "first\r\nsecond\nthird\rfourth\u2028fifth\n"

    result = apply_terminal_safety(text, safety)

    assert result == "first second third fourth fifth"
    assert not result.endswith(("\n", "\r"))
