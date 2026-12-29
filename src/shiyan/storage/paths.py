"""Filesystem locations for user configuration and runtime data."""

import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

from platformdirs import PlatformDirs

_DATA_DIR_OVERRIDE = "SHIYAN_DATA_DIR"


@dataclass(frozen=True, slots=True)
class AppPaths:
    """Paths owned by the current Shiyan user profile."""

    root: Path
    config_file: Path
    history_file: Path
    recordings_dir: Path
    models_dir: Path
    logs_dir: Path

    @classmethod
    def from_default(cls) -> "AppPaths":
        """Resolve the user data directory, honoring the development override."""
        override = os.environ.get(_DATA_DIR_OVERRIDE)
        root = (
            Path(override).expanduser()
            if override
            else Path(PlatformDirs(appname="Shiyan", appauthor=False).user_data_dir)
        )
        return cls(
            root=root,
            config_file=root / "config.json",
            history_file=root / "history.sqlite",
            recordings_dir=root / "recordings",
            models_dir=root / "models",
            logs_dir=root / "logs",
        )

    def ensure_writable(self) -> None:
        """Create application directories and verify that the data root is writable."""
        for directory in (self.root, self.recordings_dir, self.models_dir, self.logs_dir):
            directory.mkdir(parents=True, exist_ok=True)

        with tempfile.NamedTemporaryFile(prefix=".write-test-", dir=self.root) as probe:
            probe.write(b"ok")
            probe.flush()
