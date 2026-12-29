"""Native edit class allow-list tests."""

import pytest

from shiyan.platform_win.injector import is_native_edit_class


@pytest.mark.parametrize(
    "class_name",
    ["Edit", "RichEdit20W", "RICHEDIT50W", "Scintilla", "WindowsForms10.EDIT.app.0.123"],
)
def test_supported_native_edit_classes(class_name: str) -> None:
    assert is_native_edit_class(class_name)


@pytest.mark.parametrize(
    "class_name",
    ["Chrome_WidgetWin_1", "QTextEdit", "WindowsForms10.Window.8.app.0.123", "TerminalControl"],
)
def test_unsupported_controls_are_rejected(class_name: str) -> None:
    assert not is_native_edit_class(class_name)
