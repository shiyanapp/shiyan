"""Application entry-point tests."""

import subprocess
import sys
from pathlib import Path

import pytest

from shiyan import __version__
from shiyan.app import main
from shiyan.core.coordinator import RecordingStateMachine
from shiyan.storage.config import Config
from shiyan.ui.main_app import ShiyanApp


def test_smoke_has_no_side_effects(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    data_dir = tmp_path / "smoke-data"
    monkeypatch.setenv("SHIYAN_DATA_DIR", str(data_dir))

    assert main(["--smoke"]) == 0

    output = capsys.readouterr().out
    assert f"Shiyan {__version__}" in output
    assert str(data_dir) in output
    assert not data_dir.exists()


def test_default_entry_runs_production_app(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import shiyan.ui.main_app as main_app_module

    monkeypatch.setattr(main_app_module, "run_shiyan_app", lambda: 0)
    assert main([]) == 0


def test_notepad_demo_cli_dispatch(monkeypatch: pytest.MonkeyPatch) -> None:
    import shiyan.ui.notepad_demo as demo_module

    monkeypatch.setattr(demo_module, "run_notepad_demo", lambda: 0)
    assert main(["--notepad-demo"]) == 0


def test_recorder_demo_cli_dispatch(monkeypatch: pytest.MonkeyPatch) -> None:
    import shiyan.ui.recorder_demo as demo_module

    monkeypatch.setattr(demo_module, "run_recorder_demo", lambda: 0)
    assert main(["--recorder-demo"]) == 0


def test_injector_demo_cli_dispatch(monkeypatch: pytest.MonkeyPatch) -> None:
    import shiyan.ui.injector_demo as demo_module

    monkeypatch.setattr(demo_module, "run_injector_demo", lambda: 0)
    assert main(["--injector-demo"]) == 0


def test_module_entry_point(tmp_path: Path) -> None:
    data_dir = tmp_path / "subprocess-data"
    result = subprocess.run(
        [sys.executable, "-m", "shiyan", "--smoke"],
        check=False,
        capture_output=True,
        text=True,
        env={"SHIYAN_DATA_DIR": str(data_dir)},
    )

    assert result.returncode == 0, result.stderr
    assert f"Shiyan {__version__}" in result.stdout
    assert not data_dir.exists()


def test_duration_limit_transitions_to_stop() -> None:
    class Recording:
        frame_count = 16_000
        rms_history: list[float] = []

    class Dummy:
        _active_recording = Recording()
        _active_max_duration_ms = 1_000
        _machine = RecordingStateMachine()

        def __init__(self) -> None:
            self.transitions = []
            self._machine.on_key_down()

        def _handle_transition(self, transition: object) -> None:
            self.transitions.append(transition)

    dummy = Dummy()
    ShiyanApp._update_duration(dummy)  # type: ignore[arg-type]
    assert len(dummy.transitions) == 1
    assert dummy.transitions[0].reason == "max_duration"


def test_history_retention_uses_configured_days() -> None:
    class History:
        def __init__(self) -> None:
            self.days: int | None = None

        def prune_old_jobs(self, days: int) -> int:
            self.days = days
            return 0

    class Dummy:
        _config = Config(history_retention_days=30)
        _history = History()

    dummy = Dummy()
    ShiyanApp._apply_history_retention(dummy)  # type: ignore[arg-type]
    assert dummy._history.days == 30

    dummy._config = Config(history_retention_days=0)
    dummy._history.days = None
    ShiyanApp._apply_history_retention(dummy)  # type: ignore[arg-type]
    assert dummy._history.days is None
