"""SQLite history store with WAL, transactions, and ordered schema migrations."""

import hashlib
import logging
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from shiyan.core.models import DictationJob, JobState
from shiyan.storage.migrations import (
    MigrationError,
    current_schema_version,
    discover_migrations,
)

_logger = logging.getLogger(__name__)


class HistoryStoreError(RuntimeError):
    pass


class HistoryStore:
    """Thread-safe SQLite history with ordered migrations and WAL."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        self._lock = threading.Lock()
        self._connection: sqlite3.Connection | None = None
        self._schema_version = 0
        self._writes_enabled = True

    @property
    def schema_version(self) -> int:
        return self._schema_version

    def set_writes_enabled(self, enabled: bool) -> None:
        """Enable or disable new transcription writes without hiding old history."""
        with self._lock:
            self._writes_enabled = enabled

    def open_and_migrate(self) -> None:
        """Open the database, run pending migrations, enable WAL."""
        with self._lock:
            self._ensure_directory()
            self._connection = sqlite3.connect(str(self._db_path), check_same_thread=False)
            self._connection.row_factory = sqlite3.Row
            conn = self._connection
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA foreign_keys=ON")
            try:
                self._run_migrations(conn)
            except MigrationError:
                conn.close()
                self._connection = None
                raise
            _logger.info(
                "History store opened at %s, schema_version=%s", self._db_path, self._schema_version
            )

    def close(self) -> None:
        with self._lock:
            if self._connection is not None:
                self._connection.close()
                self._connection = None
                _logger.info("History store closed")

    def insert_job(self, job: DictationJob) -> None:
        """Insert a new DictationJob when history writes are enabled."""
        self._require_connection()
        with self._lock:
            if not self._writes_enabled:
                return
            self._connection.execute(
                """
                INSERT INTO transcriptions (
                    id, sequence, created_at, updated_at, audio_path, duration_ms,
                    app_process, profile_id, raw_text, enhanced_text, stt_engine,
                    stt_latency_ms, llm_latency_ms, end_to_end_latency_ms,
                    status, injection_status, error_reason
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                self._job_to_row(job),
            )
            self._connection.commit()

    def update_job(self, job: DictationJob) -> None:
        """Update an existing job by id when history writes are enabled."""
        self._require_connection()
        with self._lock:
            if not self._writes_enabled:
                return
            self._connection.execute(
                """
                UPDATE transcriptions SET
                    updated_at = ?,
                    duration_ms = ?,
                    app_process = ?,
                    profile_id = ?,
                    raw_text = ?,
                    enhanced_text = ?,
                    stt_engine = ?,
                    stt_latency_ms = ?,
                    llm_latency_ms = ?,
                    end_to_end_latency_ms = ?,
                    status = ?,
                    injection_status = ?,
                    error_reason = ?
                WHERE id = ?
                """,
                (
                    job.updated_at.isoformat(),
                    job.duration_ms,
                    job.target.process_name,
                    job.profile.profile_id,
                    job.raw_text,
                    job.enhanced_text,
                    job.stt_engine,
                    job.stt_latency_ms,
                    job.llm_latency_ms,
                    job.end_to_end_latency_ms,
                    job.state.value,
                    job.injection_status.value,
                    job.error_reason,
                    str(job.job_id),
                ),
            )
            self._connection.commit()

    def get_job(self, job_id: UUID) -> dict[str, object] | None:
        """Return a single job record as a plain dict, or None."""
        self._require_connection()
        with self._lock:
            row = self._connection.execute(
                "SELECT * FROM transcriptions WHERE id = ?", (str(job_id),)
            ).fetchone()
        if row is None:
            return None
        return dict(row)

    def list_jobs(
        self,
        *,
        limit: int = 100,
        offset: int = 0,
        status: JobState | None = None,
    ) -> list[dict[str, object]]:
        """Return job records ordered by updated_at descending."""
        self._require_connection()
        with self._lock:
            if status is not None:
                rows = self._connection.execute(
                    "SELECT * FROM transcriptions WHERE status = ? ORDER BY updated_at DESC LIMIT ? OFFSET ?",
                    (status.value, limit, offset),
                ).fetchall()
            else:
                rows = self._connection.execute(
                    "SELECT * FROM transcriptions ORDER BY updated_at DESC LIMIT ? OFFSET ?",
                    (limit, offset),
                ).fetchall()
        return [dict(row) for row in rows]

    def delete_job(self, job_id: UUID) -> bool:
        """Delete a job by id. Returns whether a row was removed."""
        self._require_connection()
        with self._lock:
            cursor = self._connection.execute(
                "DELETE FROM transcriptions WHERE id = ?", (str(job_id),)
            )
            self._connection.commit()
            return cursor.rowcount > 0

    def search_jobs(
        self,
        query: str,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, object]]:
        """Search raw_text, enhanced_text, app_process and error_reason."""
        self._require_connection()
        pattern = f"%{query}%"
        with self._lock:
            rows = self._connection.execute(
                """
                SELECT * FROM transcriptions
                WHERE raw_text LIKE ? OR enhanced_text LIKE ?
                   OR app_process LIKE ? OR error_reason LIKE ?
                ORDER BY updated_at DESC LIMIT ? OFFSET ?
                """,
                (pattern, pattern, pattern, pattern, limit, offset),
            ).fetchall()
        return [dict(row) for row in rows]

    def get_latency_stats(self, *, days: int = 7) -> dict[str, int | None]:
        """Return P50/P95 STT and end-to-end latency in milliseconds.

        Only considers jobs that have the corresponding latency recorded
        within the last ``days``.
        """
        self._require_connection()
        from datetime import timedelta

        since = (datetime.now(UTC) - timedelta(days=days)).isoformat()
        with self._lock:
            stt = self._connection.execute(
                """
                SELECT stt_latency_ms FROM transcriptions
                WHERE stt_latency_ms IS NOT NULL AND updated_at > ?
                ORDER BY stt_latency_ms
                """,
                (since,),
            ).fetchall()
            e2e = self._connection.execute(
                """
                SELECT end_to_end_latency_ms FROM transcriptions
                WHERE end_to_end_latency_ms IS NOT NULL AND updated_at > ?
                ORDER BY end_to_end_latency_ms
                """,
                (since,),
            ).fetchall()

        def _percentile(values: list[tuple[int | None]], p: float) -> int | None:
            nums = [v[0] for v in values if v[0] is not None]
            if not nums:
                return None
            idx = int(len(nums) * p)
            idx = min(idx, len(nums) - 1)
            return nums[idx]

        return {
            "stt_p50": _percentile(stt, 0.50),
            "stt_p95": _percentile(stt, 0.95),
            "e2e_p50": _percentile(e2e, 0.50),
            "e2e_p95": _percentile(e2e, 0.95),
            "sample_count": len(stt),
        }

    def prune_old_jobs(self, days: int, *, statuses: set[str] | None = None) -> int:
        """Remove jobs older than ``days`` whose status is in ``statuses``.

        Defaults to pruning terminal states (succeeded, no_speech, failed).
        Returns the number of rows deleted.
        """
        self._require_connection()
        from datetime import timedelta

        if statuses is None:
            statuses = {JobState.SUCCEEDED.value, JobState.NO_SPEECH.value, JobState.FAILED.value}
        since = (datetime.now(UTC) - timedelta(days=days)).isoformat()
        placeholders = ",".join("?" * len(statuses))
        with self._lock:
            cursor = self._connection.execute(
                f"""
                DELETE FROM transcriptions
                WHERE updated_at < ? AND status IN ({placeholders})
                """,
                (since, *statuses),
            )
            self._connection.commit()
            return cursor.rowcount

    def get_storage_stats(self) -> dict[str, int]:
        """Return counts by status and total row count."""
        self._require_connection()
        with self._lock:
            total = self._connection.execute("SELECT COUNT(*) FROM transcriptions").fetchone()[0]
            succeeded = self._connection.execute(
                "SELECT COUNT(*) FROM transcriptions WHERE status = ?",
                (JobState.SUCCEEDED.value,),
            ).fetchone()[0]
            failed = self._connection.execute(
                "SELECT COUNT(*) FROM transcriptions WHERE status = ?",
                (JobState.FAILED.value,),
            ).fetchone()[0]
            waiting = self._connection.execute(
                "SELECT COUNT(*) FROM transcriptions WHERE status = ?",
                (JobState.WAITING_FOR_USER.value,),
            ).fetchone()[0]
        return {
            "total": total,
            "succeeded": succeeded,
            "failed": failed,
            "waiting_user": waiting,
        }

    def count_jobs(self, status: JobState | None = None) -> int:
        self._require_connection()
        with self._lock:
            if status is not None:
                row = self._connection.execute(
                    "SELECT COUNT(*) FROM transcriptions WHERE status = ?",
                    (status.value,),
                ).fetchone()
            else:
                row = self._connection.execute("SELECT COUNT(*) FROM transcriptions").fetchone()
        return row[0] if row else 0

    @staticmethod
    def _job_to_row(job: DictationJob) -> tuple[object, ...]:
        return (
            str(job.job_id),
            job.sequence,
            job.created_at.isoformat(),
            job.updated_at.isoformat(),
            str(job.audio_path),
            job.duration_ms,
            job.target.process_name,
            job.profile.profile_id,
            job.raw_text,
            job.enhanced_text,
            job.stt_engine,
            job.stt_latency_ms,
            job.llm_latency_ms,
            job.end_to_end_latency_ms,
            job.state.value,
            job.injection_status.value,
            job.error_reason,
        )

    def _require_connection(self) -> None:
        if self._connection is None:
            raise HistoryStoreError("history store is not open")

    def _ensure_directory(self) -> None:
        self._db_path.parent.mkdir(parents=True, exist_ok=True)

    def _run_migrations(self, conn: sqlite3.Connection) -> None:
        """Execute pending migrations in order with transaction protection."""
        package_dir = Path(__file__).with_suffix("").parent / "migrations"
        migrations = discover_migrations(package_dir)
        if not migrations:
            raise MigrationError("no migration scripts found")

        current = current_schema_version(conn)
        self._schema_version = current

        for version, module in migrations:
            if version <= current:
                continue
            if version != current + 1:
                raise MigrationError(f"migration gap detected: current={current}, next={version}")
            self._apply_migration(conn, version, module)
            current = version
            self._schema_version = current

    def _apply_migration(self, conn: sqlite3.Connection, version: int, module: object) -> None:
        import inspect

        source = inspect.getsource(module)
        checksum = hashlib.sha256(source.encode("utf-8")).hexdigest()

        try:
            conn.execute("BEGIN IMMEDIATE")
            module.apply(conn)
            conn.execute(
                "INSERT INTO schema_migrations (version, checksum) VALUES (?, ?)",
                (version, checksum),
            )
            conn.commit()
            _logger.info("Applied migration %s, checksum=%s...", version, checksum[:16])
        except Exception:
            conn.rollback()
            self._handle_migration_failure(version)
            raise MigrationError(
                f"migration {version} failed; original database preserved at backup"
            ) from None

    def _handle_migration_failure(self, version: int) -> None:
        if self._db_path.exists() and self._db_path.stat().st_size > 0:
            backup = self._db_path.with_suffix(
                f".sqlite.bak.{datetime.now(UTC).strftime('%Y%m%d%H%M%S')}"
            )
            import shutil

            shutil.copy2(self._db_path, backup)
            _logger.error("Migration %s failed; database backed up to %s", version, backup)
