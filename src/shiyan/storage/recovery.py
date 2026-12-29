"""Startup recovery: detect orphaned recordings and incomplete jobs from previous sessions."""

import json
import logging
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from shiyan.core.models import DictationJob
from shiyan.storage.history import HistoryStore

_logger = logging.getLogger(__name__)


# Minimal JSONL journal for the Notepad demo (legacy, not the M1 SQLite store).
class DemoJournal:
    def __init__(self, root: Path) -> None:
        root.mkdir(parents=True, exist_ok=True)
        self.history_file = root / "notepad-demo-history.jsonl"
        self.latest_file = root / "notepad-demo-latest.txt"
        self._lock = threading.Lock()

    def append(self, job: DictationJob) -> None:
        record = {
            "job_id": str(job.job_id),
            "sequence": job.sequence,
            "created_at": job.created_at.isoformat(),
            "updated_at": job.updated_at.isoformat(),
            "status": job.state.value,
            "injection_status": job.injection_status.value,
            "process": job.target.process_name,
            "audio_path": str(job.audio_path),
            "raw_text": job.raw_text,
            "enhanced_text": job.enhanced_text,
            "error_reason": job.error_reason,
        }
        with self._lock:
            with self.history_file.open("a", encoding="utf-8") as file:
                file.write(json.dumps(record, ensure_ascii=False) + "\n")
            if job.enhanced_text is not None:
                self.latest_file.write_text(job.enhanced_text, encoding="utf-8")


@dataclass(frozen=True, slots=True)
class RecoveryItem:
    """A single recoverable artifact from a previous session."""

    audio_path: Path
    job_id: str
    status: str
    raw_text: str | None
    created_at: str
    reason: str  # 'incomplete_job' | 'orphan_audio' | 'crash_residue'


class RecoveryScanner:
    """Scan for incomplete jobs and orphaned audio files at startup."""

    def __init__(
        self,
        *,
        history: HistoryStore,
        recordings_dir: Path,
        audio_retention_days: int = 7,
        audio_capacity_mb: int = 500,
    ) -> None:
        self._history = history
        self._recordings_dir = recordings_dir
        self._audio_retention_days = audio_retention_days
        self._audio_capacity_mb = audio_capacity_mb

    def scan(self) -> list[RecoveryItem]:
        """Return all items requiring user attention."""
        items: list[RecoveryItem] = []
        items.extend(self._scan_incomplete_jobs())
        items.extend(self._scan_orphan_audio())
        return items

    def _scan_incomplete_jobs(self) -> list[RecoveryItem]:
        """Find jobs that are not in a terminal state."""
        terminal = {"succeeded", "failed", "no_speech", "cancelled"}
        items: list[RecoveryItem] = []
        # Fetch a reasonable limit; recovery is startup-time only.
        rows = self._history.list_jobs(limit=1000)
        for row in rows:
            status = row.get("status", "")
            if status in terminal:
                continue
            audio_path = Path(row.get("audio_path", ""))
            if audio_path.exists():
                items.append(
                    RecoveryItem(
                        audio_path=audio_path,
                        job_id=row["id"],
                        status=status,
                        raw_text=row.get("raw_text"),
                        created_at=row.get("created_at", ""),
                        reason="incomplete_job",
                    )
                )
        return items

    def _scan_orphan_audio(self) -> list[RecoveryItem]:
        """Find WAV files with no corresponding job in history."""
        items: list[RecoveryItem] = []
        if not self._recordings_dir.exists():
            return items

        job_ids = set()
        for row in self._history.list_jobs(limit=10000):
            job_ids.add(row.get("id", ""))

        cutoff = time.time() - (self._audio_retention_days * 86400)
        total_mb = 0.0

        for path in sorted(self._recordings_dir.glob("*.wav")):
            stat = path.stat()
            size_mb = stat.st_size / (1024 * 1024)
            total_mb += size_mb

            # Skip very recent files (< 5 min) that might belong to an active session
            if stat.st_mtime > time.time() - 300:
                continue

            stem = path.stem
            if stem in job_ids:
                continue

            # Older than retention or over capacity
            if stat.st_mtime < cutoff or total_mb > self._audio_capacity_mb:
                items.append(
                    RecoveryItem(
                        audio_path=path,
                        job_id=stem,
                        status="unknown",
                        raw_text=None,
                        created_at=time.strftime(
                            "%Y-%m-%d %H:%M:%S", time.localtime(stat.st_mtime)
                        ),
                        reason="orphan_audio",
                    )
                )
        return items

    def delete_item(self, item: RecoveryItem) -> None:
        """Remove the audio file associated with a recovery item."""
        if item.audio_path.exists():
            item.audio_path.unlink()
            _logger.info("Deleted recovery audio: %s", item.audio_path)

    def total_orphan_size_mb(self) -> float:
        """Return the total size of orphaned audio files in MB."""
        total = 0.0
        for item in self.scan():
            if item.audio_path.exists():
                total += item.audio_path.stat().st_size / (1024 * 1024)
        return round(total, 2)
