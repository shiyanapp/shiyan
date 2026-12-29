"""Pure tests for modifier checks and shortcut mapping."""

import pytest

from shiyan.platform_win.input import ModifierGuard, paste_stroke


def test_modifier_guard_uses_physical_key_state() -> None:
    pressed = {0x11}
    guard = ModifierGuard(is_pressed=lambda key: key in pressed)

    assert not guard.modifiers_are_clear()
    pressed.clear()
    assert guard.modifiers_are_clear()


@pytest.mark.parametrize("shortcut", ["ctrl+v", "Ctrl+Shift+V", "shift+insert"])
def test_supported_paste_shortcuts(shortcut: str) -> None:
    stroke = paste_stroke(shortcut)
    assert stroke.vk_code > 0


def test_unknown_paste_shortcut_is_rejected() -> None:
    with pytest.raises(ValueError, match="unsupported"):
        paste_stroke("ctrl+enter")
