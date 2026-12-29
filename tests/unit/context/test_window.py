"""Target validation tests, including HWND reuse and same-window focus changes."""

from datetime import UTC, datetime

import pytest

from shiyan.context.window import (
    TargetValidation,
    selection_is_unchanged,
    validate_target_snapshot,
)
from shiyan.core.models import TargetSnapshot

_NOW = datetime(2026, 1, 1, tzinfo=UTC)


def target(
    *,
    hwnd: int = 100,
    pid: int = 200,
    focused_hwnd: int | None = 101,
) -> TargetSnapshot:
    return TargetSnapshot(
        hwnd=hwnd,
        pid=pid,
        focused_hwnd=focused_hwnd,
        captured_at=_NOW,
    )


def test_same_target_and_focus_are_safe() -> None:
    assert validate_target_snapshot(target(), target()) is TargetValidation.SAFE


def test_closed_target_is_rejected() -> None:
    result = validate_target_snapshot(target(), target(), target_exists=False)
    assert result is TargetValidation.TARGET_CLOSED


def test_foreground_target_change_is_rejected() -> None:
    result = validate_target_snapshot(target(), target(hwnd=999, pid=999))
    assert result is TargetValidation.TARGET_CHANGED


def test_reused_hwnd_with_different_pid_is_rejected() -> None:
    result = validate_target_snapshot(target(), target(pid=999))
    assert result is TargetValidation.PID_MISMATCH


@pytest.mark.parametrize("new_focus", [102, None])
def test_same_window_with_changed_or_unknown_focus_is_rejected(
    new_focus: int | None,
) -> None:
    result = validate_target_snapshot(target(), target(focused_hwnd=new_focus))
    expected = (
        TargetValidation.FOCUS_CHANGED if new_focus is not None else TargetValidation.FOCUS_UNKNOWN
    )
    assert result is expected


def test_top_level_validation_still_works_when_focus_was_unavailable() -> None:
    expected = target(focused_hwnd=None)
    current = target(focused_hwnd=12345)
    assert validate_target_snapshot(expected, current) is TargetValidation.SAFE


def test_instruction_selection_requires_exact_nonempty_match() -> None:
    assert selection_is_unchanged("selected text", "selected text")
    assert not selection_is_unchanged("selected text", "changed")
    assert not selection_is_unchanged(None, None)
    assert not selection_is_unchanged("", "")
