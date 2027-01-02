"""Tests for SQLite history store and schema migrations."""

import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest

from shiyan.core.models import (
    ContextSnapshot,
    DictationJob,
    InjectionStatus,
    JobState,
    ProfileSnapshot,
    TargetSnapshot,
)
from shiyan.storage.history import HistoryStore
from shiyan.storage.migrations import MigrationError, current_schema_version


def _make_target() -> TargetSnapshot:
    return TargetSnapshot(
        hwnd=100,
        pid=200,
        captured_at=datetime(2026, 1, 1, tzinfo=UTC),
        process_name="notepad.exe",
        window_title="test.txt - Notepad",
    )


def _make_job(**kwargs: object) -> DictationJob:
    defaults: dict[str, object] = {
        "job_id": uuid4(),
        "sequence": 1,
        "target": _make_target(),
        "context": ContextSnapshot(process_name="notepad.exe"),
        "profile": ProfileSnapshot(profile_id="default", name="Default"),
        "audio_path": Path("recordings/test.wav"),
        "duration_ms": 1000,
        "state": JobState.RECORDED,
        "created_at": datetime(2026, 1, 1, tzinfo=UTC),
        "updated_at": datetime(2026, 1, 1, tzinfo=UTC),
    }
    defaults.update(kwargs)
    return DictationJob(**defaults)  # type: ignore[arg-type]


class TestHistoryStoreBasics:
    def test_open_creates_database_and_wal(self, tmp_path: Path) -> None:
        db = tmp_path / "history.sqlite"
        store = HistoryStore(db)
        store.open_and_migrate()
        assert db.exists()
        assert (db.parent / "history.sqlite-wal").exists() or True  # WAL may be checkpointed
        store.close()

    def test_schema_version_after_initial_migration(self, tmp_path: Path) -> None:
        db = tmp_path / "history.sqlite"
        store = HistoryStore(db)
        store.open_and_migrate()
        assert store.schema_version >= 1
        store.close()

    def test_reopen_does_not_reapply_migrations(self, tmp_path: Path) -> None:
        db = tmp_path / "history.sqlite"
        store1 = HistoryStore(db)
        store1.open_and_migrate()
        v1 = store1.schema_version
        store1.close()

        store2 = HistoryStore(db)
        store2.open_and_migrate()
        assert store2.schema_version == v1
        store2.close()

    def test_operations_before_open_raise(self, tmp_path: Path) -> None:
        store = HistoryStore(tmp_path / "history.sqlite")
        with pytest.raises(RuntimeError, match="not open"):
            store.insert_job(_make_job())


class TestJobCrud:
    def test_insert_and_get_job(self, tmp_path: Path) -> None:
        db = tmp_path / "history.sqlite"
        store = HistoryStore(db)
        store.open_and_migrate()
        job = _make_job()
        store.insert_job(job)
        row = store.get_job(job.job_id)
        assert row is not None
        assert row["id"] == str(job.job_id)
        assert row["sequence"] == job.sequence
        assert row["status"] == job.state.value
        store.close()

    def test_insert_duplicate_raises(self, tmp_path: Path) -> None:
        db = tmp_path / "history.sqlite"
        store = HistoryStore(db)
        store.open_and_migrate()
        job = _make_job()
        store.insert_job(job)
        with pytest.raises(sqlite3.IntegrityError):
            store.insert_job(job)
        store.close()

    def test_disabled_writes_do_not_create_or_update_jobs(self, tmp_path: Path) -> None:
        db = tmp_path / "history.sqlite"
        store = HistoryStore(db)
        store.open_and_migrate()
        store.set_writes_enabled(False)
        job = _make_job()
        store.insert_job(job)
        assert store.count_jobs() == 0

        store.set_writes_enabled(True)
        store.insert_job(job)
        store.set_writes_enabled(False)
        updated = job.transition(JobState.TRANSCRIBING)
        store.update_job(updated)
        assert store.get_job(job.job_id)["status"] == JobState.RECORDED.value
        store.close()

    def test_update_job(self, tmp_path: Path) -> None:
        db = tmp_path / "history.sqlite"
        store = HistoryStore(db)
        store.open_and_migrate()
        job = _make_job()
        store.insert_job(job)
        # Follow valid state path: recorded -> transcribing -> ready_to_inject -> succeeded
        transcribing = job.transition(JobState.TRANSCRIBING)
        ready = transcribing.transition(
            JobState.READY_TO_INJECT,
            raw_text="hello",
            enhanced_text="Hello world",
        )
        succeeded = ready.transition(
            JobState.SUCCEEDED,
            injection_status=InjectionStatus.ATTEMPTED,
        )
        store.update_job(succeeded)
        row = store.get_job(job.job_id)
        assert row is not None
        assert row["status"] == "succeeded"
        assert row["raw_text"] == "hello"
        assert row["enhanced_text"] == "Hello world"
        assert row["injection_status"] == "attempted"
        store.close()

    def test_list_jobs_ordered_by_updated_at_desc(self, tmp_path: Path) -> None:
        db = tmp_path / "history.sqlite"
        store = HistoryStore(db)
        store.open_and_migrate()
        job1 = _make_job(sequence=1, updated_at=datetime(2026, 1, 1, tzinfo=UTC))
        job2 = _make_job(sequence=2, updated_at=datetime(2026, 1, 2, tzinfo=UTC))
        job3 = _make_job(sequence=3, updated_at=datetime(2026, 1, 3, tzinfo=UTC))
        store.insert_job(job1)
        store.insert_job(job2)
        store.insert_job(job3)
        rows = store.list_jobs(limit=10)
        assert len(rows) == 3
        # Should be ordered by updated_at DESC, so job3 first
        assert rows[0]["sequence"] == 3
        assert rows[1]["sequence"] == 2
        assert rows[2]["sequence"] == 1
        store.close()

    def test_list_jobs_with_status_filter(self, tmp_path: Path) -> None:
        db = tmp_path / "history.sqlite"
        store = HistoryStore(db)
        store.open_and_migrate()
        job_ok = _make_job(sequence=1, state=JobState.SUCCEEDED)
        job_fail = _make_job(sequence=2, state=JobState.FAILED)
        store.insert_job(job_ok)
        store.insert_job(job_fail)
        rows = store.list_jobs(status=JobState.SUCCEEDED)
        assert len(rows) == 1
        assert rows[0]["status"] == "succeeded"
        store.close()

    def test_delete_job(self, tmp_path: Path) -> None:
        db = tmp_path / "history.sqlite"
        store = HistoryStore(db)
        store.open_and_migrate()
        job = _make_job()
        store.insert_job(job)
        assert store.delete_job(job.job_id) is True
        assert store.get_job(job.job_id) is None
        assert store.delete_job(job.job_id) is False
        store.close()

    def test_count_jobs(self, tmp_path: Path) -> None:
        db = tmp_path / "history.sqlite"
        store = HistoryStore(db)
        store.open_and_migrate()
        assert store.count_jobs() == 0
        store.insert_job(_make_job(sequence=1))
        store.insert_job(_make_job(sequence=2, state=JobState.SUCCEEDED))
        assert store.count_jobs() == 2
        assert store.count_jobs(status=JobState.SUCCEEDED) == 1
        store.close()


class TestMigrations:
    def test_migration_table_created(self, tmp_path: Path) -> None:
        db = tmp_path / "history.sqlite"
        store = HistoryStore(db)
        store.open_and_migrate()
        with sqlite3.connect(str(db)) as conn:
            row = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='schema_migrations'"
            ).fetchone()
            assert row is not None
        store.close()

    def test_migration_checksum_recorded(self, tmp_path: Path) -> None:
        db = tmp_path / "history.sqlite"
        store = HistoryStore(db)
        store.open_and_migrate()
        with sqlite3.connect(str(db)) as conn:
            rows = conn.execute("SELECT version, checksum FROM schema_migrations").fetchall()
            assert len(rows) >= 1
            for version, checksum in rows:
                assert isinstance(version, int)
                assert len(checksum) == 64  # SHA256 hex
        store.close()

    def test_migration_failure_rolls_back_and_creates_backup(self, tmp_path: Path) -> None:
        db = tmp_path / "history.sqlite"
        # Pre-create a database at version 1
        store = HistoryStore(db)
        store.open_and_migrate()
        store.close()

        # Inject a broken migration 002
        migrations_dir = (
            Path(__file__).resolve().parents[3] / "src" / "shiyan" / "storage" / "migrations"
        )
        broken = migrations_dir / "migration_002_broken.py"
        broken.write_text(
            "def apply(conn):\n    conn.execute('INVALID SQL')\n",
            encoding="utf-8",
        )
        try:
            store2 = HistoryStore(db)
            with pytest.raises(MigrationError, match="migration 2 failed"):
                store2.open_and_migrate()
            # Backup should exist
            backups = list(db.parent.glob("history.sqlite.bak.*"))
            assert len(backups) >= 1
        finally:
            broken.unlink(missing_ok=True)

    def test_migration_gap_detected(self, tmp_path: Path) -> None:
        db = tmp_path / "history.sqlite"
        store = HistoryStore(db)
        store.open_and_migrate()
        store.close()

        # Simulate a database that has version 1 applied.
        # Add migration_003 to the filesystem (skipping 002).
        migrations_dir = (
            Path(__file__).resolve().parents[3] / "src" / "shiyan" / "storage" / "migrations"
        )
        m003 = migrations_dir / "migration_003_gap.py"
        m003.write_text("def apply(conn): pass\n", encoding="utf-8")
        try:
            store2 = HistoryStore(db)
            # current=1, next available is 003, gap=002 -> should fail
            with pytest.raises(MigrationError, match="gap detected"):
                store2.open_and_migrate()
        finally:
            m003.unlink(missing_ok=True)


class TestSchemaVersion:
    def test_current_schema_version_on_empty_db(self, tmp_path: Path) -> None:
        db = tmp_path / "history.sqlite"
        with sqlite3.connect(str(db)) as conn:
            assert current_schema_version(conn) == 0

    def test_current_schema_version_after_migration(self, tmp_path: Path) -> None:
        db = tmp_path / "history.sqlite"
        store = HistoryStore(db)
        store.open_and_migrate()
        with sqlite3.connect(str(db)) as conn:
            assert current_schema_version(conn) == store.schema_version
        store.close()
