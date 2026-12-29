"""Tests for INJECT-002: automatic terminal detection via process and control class."""

import pytest

from shiyan.platform_win.terminal import (
    _KNOWN_TERMINALS,
    _TERMINAL_CONTROLS,
    TerminalSafety,
    apply_terminal_safety,
    evaluate_terminal_safety,
    is_terminal_control,
    is_terminal_process,
)


class TestIsTerminalProcess:
    @pytest.mark.parametrize("proc", list(_KNOWN_TERMINALS))
    def test_known_terminals(self, proc: str) -> None:
        assert is_terminal_process(proc) is True

    def test_case_insensitive(self) -> None:
        assert is_terminal_process("CMD.EXE") is True
        assert is_terminal_process("WindowsTerminal.exe") is True

    def test_non_terminal(self) -> None:
        assert is_terminal_process("notepad.exe") is False
        assert is_terminal_process("chrome.exe") is False


class TestIsTerminalControl:
    @pytest.mark.parametrize("cls", list(_TERMINAL_CONTROLS))
    def test_known_controls(self, cls: str) -> None:
        assert is_terminal_control(cls) is True

    def test_case_insensitive(self) -> None:
        assert is_terminal_control("ConsoleControl") is True
        assert is_terminal_control("WINDOWS.UI.CORE.COREWINDOW") is True

    def test_non_terminal(self) -> None:
        assert is_terminal_control("Edit") is False
        assert is_terminal_control("Chrome_WidgetWin_1") is False


class TestEvaluateTerminalSafety:
    def test_known_terminal_process(self) -> None:
        safety = evaluate_terminal_safety("cmd.exe")
        assert safety.merge_single_line is True
        assert safety.allow_auto_enter is False
        assert safety.reason == "terminal"

    def test_known_terminal_control(self) -> None:
        safety = evaluate_terminal_safety("unknown.exe", focused_control_kind="consolecontrol")
        assert safety.merge_single_line is True
        assert safety.allow_auto_enter is False

    def test_ambiguous_ide(self) -> None:
        safety = evaluate_terminal_safety("code.exe")
        assert safety.merge_single_line is False
        assert safety.allow_auto_enter is False
        assert safety.reason == "ambiguous_ide"

    def test_ambiguous_ide_with_terminal_control(self) -> None:
        # If control class says terminal, trust control over process ambiguity
        safety = evaluate_terminal_safety("code.exe", focused_control_kind="xterm")
        assert safety.merge_single_line is True
        assert safety.reason == "terminal"

    def test_not_terminal(self) -> None:
        safety = evaluate_terminal_safety("notepad.exe")
        assert safety.merge_single_line is False
        assert safety.allow_auto_enter is True
        assert safety.reason == "not_terminal"

    def test_force_on_overrides(self) -> None:
        from shiyan.core.models import TerminalMode

        safety = evaluate_terminal_safety("notepad.exe", terminal_mode=TerminalMode.FORCE_ON)
        assert safety.merge_single_line is True
        assert safety.allow_auto_enter is False

    def test_force_off(self) -> None:
        from shiyan.core.models import TerminalMode

        safety = evaluate_terminal_safety("cmd.exe", terminal_mode=TerminalMode.FORCE_OFF)
        # FORCE_OFF means "don't force on", auto still detects terminal
        assert safety.merge_single_line is True


class TestApplyTerminalSafety:
    def test_terminal_joins_lines(self) -> None:
        safety = TerminalSafety(True, False, "terminal")
        assert apply_terminal_safety("line1\nline2", safety) == "line1 line2"
        assert apply_terminal_safety("line1\r\nline2", safety) == "line1 line2"

    def test_terminal_collapse_multiple_lines(self) -> None:
        safety = TerminalSafety(True, False, "terminal")
        # splitlines() strips trailing empty segments; "a\n\nb\n" -> ["a", "", "b"]
        assert apply_terminal_safety("a\n\nb\n", safety) == "a  b"

    def test_non_terminal_passes_through(self) -> None:
        safety = TerminalSafety(False, True, "not_terminal")
        text = "line1\nline2"
        assert apply_terminal_safety(text, safety) is text
