"""Backup and clean old history database for fresh testing."""

import shutil
import sys
from datetime import UTC, datetime

from shiyan.storage.paths import AppPaths


def main() -> int:
    paths = AppPaths.from_default()
    db = paths.history_file
    if not db.exists():
        print(f"Database does not exist: {db}")
        return 0

    timestamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
    backup = db.with_suffix(f".sqlite.bak.{timestamp}")
    shutil.copy2(db, backup)
    print(f"Backup created: {backup}")

    db.unlink()
    print(f"Old database removed: {db}")
    print("Next startup will create a fresh database with current schema.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
