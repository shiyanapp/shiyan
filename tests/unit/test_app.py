"""Application entry-point tests."""

import subprocess
import sys
from pathlib import Path

import pytest

from shiyan import __version__
from shiyan.app import main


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
