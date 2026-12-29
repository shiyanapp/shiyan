"""Conservative terminal classification and output safety rules."""

from dataclasses import dataclass

from shiyan.core.models import TerminalMode

_KNOWN_TERMINALS = frozenset(
    {
        "windowsterminal.exe",
        "wt.exe",
        "cmd.exe",
        "powershell.exe",
        "powershell_ise.exe",
        "pwsh.exe",
        "openconsole.exe",
        "conhost.exe",
        "wezterm-gui.exe",
        "alacritty.exe",
        "mintty.exe",
        "hyper.exe",
        "tabby.exe",
        "putty.exe",
    }
)
_AMBIGUOUS_IDES = frozenset(
    {
        "code.exe",
        "cursor.exe",
        "pycharm64.exe",
        "idea64.exe",
        "rider64.exe",
        "devenv.exe",
    }
)
_TERMINAL_CONTROLS = frozenset(
    {
        "terminal",
        "console",
        "consolecontrol",
        "windows.ui.core.corewindow",  # Windows Terminal (UWP)
        "cascadia_hosting_window_class",  # Windows Terminal (legacy)
        "pseudoconsole",  # Windows pseudo-console
        "vttextpane",  # Visual Studio terminal
        "mintty",  # MSYS2/Cygwin/Git Bash
        "xterm",  # WSLg / X11 forwarding
        "wezterm",  # WezTerm
        "alacritty",  # Alacritty
        "hyper",  # Hyper terminal
        "tabby",  # Tabby
        "putty",  # PuTTY
        "pterm",  # PuTTY
    }
)


@dataclass(frozen=True, slots=True)
class TerminalSafety:
    merge_single_line: bool
    allow_auto_enter: bool
    reason: str


def evaluate_terminal_safety(
    process_name: str,
    *,
    focused_control_kind: str | None = None,
    terminal_mode: TerminalMode = TerminalMode.AUTO,
) -> TerminalSafety:
    process = process_name.lower()
    control = focused_control_kind.lower() if focused_control_kind else None
    known_terminal = process in _KNOWN_TERMINALS or control in _TERMINAL_CONTROLS

    if terminal_mode is TerminalMode.FORCE_ON or known_terminal:
        return TerminalSafety(True, False, "terminal")
    if process in _AMBIGUOUS_IDES:
        return TerminalSafety(False, False, "ambiguous_ide")
    return TerminalSafety(False, True, "not_terminal")


def is_terminal_process(process_name: str) -> bool:
    """Return True if the process is a known terminal emulator."""
    return process_name.lower() in _KNOWN_TERMINALS


def is_terminal_control(control_class_name: str) -> bool:
    """Return True if the control class name indicates a terminal surface."""
    return control_class_name.lower() in _TERMINAL_CONTROLS


def apply_terminal_safety(text: str, safety: TerminalSafety) -> str:
    """Join every Unicode line boundary before terminal paste; never append Enter."""
    if not safety.merge_single_line:
        return text
    return " ".join(text.splitlines())
