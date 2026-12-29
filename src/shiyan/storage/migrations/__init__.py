"""Schema migration registry and discovery."""

import hashlib
import importlib
import importlib.util
import re
import sqlite3
from pathlib import Path
from types import ModuleType


class MigrationError(RuntimeError):
    pass


def _checksum(source: str) -> str:
    return hashlib.sha256(source.encode("utf-8")).hexdigest()


_MIGRATION_NAME_RE = re.compile(r"^migration_(\d+)")


def discover_migrations(package_dir: Path) -> list[tuple[int, ModuleType]]:
    """Discover and load migration modules ordered by version number."""
    modules: list[tuple[int, ModuleType]] = []
    for path in sorted(package_dir.glob("migration_*.py")):
        stem = path.stem
        match = _MIGRATION_NAME_RE.match(stem)
        if not match:
            continue
        version = int(match.group(1))
        # Use importlib.util to avoid polluting sys.modules with duplicate names.
        spec = importlib.util.spec_from_file_location(f"shiyan.storage.migrations.{stem}", path)
        if spec is None or spec.loader is None:
            raise MigrationError(f"cannot load migration from {path}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        if not hasattr(module, "apply"):
            raise MigrationError(f"migration {path} has no apply(conn) function")
        modules.append((version, module))
    modules.sort(key=lambda item: item[0])
    return modules


def ensure_migrations_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY,
            applied_at DATETIME DEFAULT (datetime('now')),
            checksum TEXT NOT NULL
        )
        """
    )


def current_schema_version(conn: sqlite3.Connection) -> int:
    ensure_migrations_table(conn)
    row = conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()
    return row[0] or 0
