"""Hotkey VK-code mapping and display names."""

from typing import NamedTuple


class HotkeyInfo(NamedTuple):
    vk_code: int
    display_name: str
    # Whether this key is commonly available on compact keyboards
    compact_friendly: bool = False


# Windows Virtual-Key codes
_VK_LCONTROL = 0xA2
_VK_RCONTROL = 0xA3
_VK_LMENU = 0xA4  # Left Alt
_VK_RMENU = 0xA5  # Right Alt (AltGr)
_VK_LSHIFT = 0xA0
_VK_RSHIFT = 0xA1
_VK_CAPITAL = 0x14  # Caps Lock
_VK_F13 = 0x7C
_VK_F14 = 0x7D
_VK_F15 = 0x7E
_VK_F16 = 0x7F
_VK_F17 = 0x80
_VK_F18 = 0x81
_VK_F19 = 0x82
_VK_F20 = 0x83


HOTKEYS: dict[str, HotkeyInfo] = {
    "right_ctrl": HotkeyInfo(_VK_RCONTROL, "右 Ctrl", compact_friendly=False),
    "left_ctrl": HotkeyInfo(_VK_LCONTROL, "左 Ctrl", compact_friendly=True),
    "caps_lock": HotkeyInfo(_VK_CAPITAL, "Caps Lock", compact_friendly=True),
    "right_alt": HotkeyInfo(_VK_RMENU, "右 Alt", compact_friendly=False),
    "left_alt": HotkeyInfo(_VK_LMENU, "左 Alt", compact_friendly=True),
    "right_shift": HotkeyInfo(_VK_RSHIFT, "右 Shift", compact_friendly=False),
    "left_shift": HotkeyInfo(_VK_LSHIFT, "左 Shift", compact_friendly=True),
    "f13": HotkeyInfo(_VK_F13, "F13", compact_friendly=True),
    "f14": HotkeyInfo(_VK_F14, "F14", compact_friendly=True),
    "f15": HotkeyInfo(_VK_F15, "F15", compact_friendly=True),
    "f16": HotkeyInfo(_VK_F16, "F16", compact_friendly=True),
    "f17": HotkeyInfo(_VK_F17, "F17", compact_friendly=True),
    "f18": HotkeyInfo(_VK_F18, "F18", compact_friendly=True),
    "f19": HotkeyInfo(_VK_F19, "F19", compact_friendly=True),
    "f20": HotkeyInfo(_VK_F20, "F20", compact_friendly=True),
}

DEFAULT_HOTKEY = "right_ctrl"


def get_vk_code(name: str) -> int:
    """Return VK code for a hotkey name, or default."""
    return HOTKEYS.get(name, HOTKEYS[DEFAULT_HOTKEY]).vk_code


def get_display_name(name: str) -> str:
    """Return human-readable name for HUD hints."""
    return HOTKEYS.get(name, HOTKEYS[DEFAULT_HOTKEY]).display_name


def list_hotkeys() -> list[tuple[str, HotkeyInfo]]:
    """Return all available hotkeys for settings UI."""
    return list(HOTKEYS.items())
