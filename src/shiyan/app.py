"""Application entry point and lifecycle assembly."""

import argparse
import sys
from collections.abc import Sequence

from shiyan import __version__
from shiyan.storage.paths import AppPaths


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="shiyan", description="Shiyan voice dictation tool")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--smoke",
        action="store_true",
        help="print startup information without initializing devices or network access",
    )
    mode.add_argument(
        "--notepad-demo",
        action="store_true",
        help="run the explicit local-only demo restricted to Notepad",
    )
    mode.add_argument(
        "--recorder-demo",
        action="store_true",
        help="run the standalone recorder test without STT",
    )
    mode.add_argument(
        "--injector-demo",
        action="store_true",
        help="run the standalone injector test without STT",
    )
    return parser


def _run_smoke() -> int:
    paths = AppPaths.from_default()
    print(f"Shiyan {__version__}")
    print(f"Platform: {sys.platform}")
    print(f"User data directory: {paths.root}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Run the application CLI."""
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.smoke:
        return _run_smoke()
    if args.notepad_demo:
        from shiyan.ui.notepad_demo import run_notepad_demo

        return run_notepad_demo()
    if args.recorder_demo:
        from shiyan.ui.recorder_demo import run_recorder_demo

        return run_recorder_demo()
    if args.injector_demo:
        from shiyan.ui.injector_demo import run_injector_demo

        return run_injector_demo()

    # Production entry
    from shiyan.ui.main_app import run_shiyan_app

    return run_shiyan_app()
