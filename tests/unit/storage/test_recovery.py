"""Tests for startup recovery scanner."""

from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from shiyan.core.models import (
    ContextSnapshot,
    DictationJob,
    JobState,
    ProfileSnapshot,
    TargetSnapshot,
)
from shiyan.storage.history import HistoryStore
from shiyan.storage.recovery import RecoveryScanner


def _make_job(job_id: str, sequence: int, state: JobState, audio_path: Path) -> DictationJob:
    return DictationJob(
        job_id=uuid4() if False else job_id,  # type: ignore[arg-type]
        sequence=sequence,
        target=TargetSnapshot(
            hwnd=1, pid=1, captured_at=datetime(2026, 1, 1, tzinfo=UTC), process_name="test"
        ),
        context=ContextSnapshot(),
        profile=ProfileSnapshot(profile_id="default", name="Default"),
        audio_path=audio_path,
        state=state,
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
        updated_at=datetime(2026, 1, 1, tzinfo=UTC),
    )


class TestRecoveryScanner:
    def test_scan_finds_incomplete_job(self, tmp_path: Path) -> None:
        db = tmp_path / "history.sqlite"
        history = HistoryStore(db)
        history.open_and_migrate()

        audio = tmp_path / "recordings" / "test.wav"
        audio.parent.mkdir(parents=True, exist_ok=True)
        audio.write_bytes(b"RIFF\x00\x00\x00\x00WAVE")  # minimal wav header

        job = _make_job("job-001", 1, JobState.TRANSCRIBING, audio)
        history.insert_job(job)

        scanner = RecoveryScanner(
            history=history,
            recordings_dir=tmp_path / "recordings",
        )
        items = scanner.scan()
        assert len(items) == 1
        assert items[0].reason == "incomplete_job"
        assert items[0].job_id == str(job.job_id)
        history.close()

    def test_scan_ignores_terminal_jobs(self, tmp_path: Path) -> None:
        db = tmp_path / "history.sqlite"
        history = HistoryStore(db)
        history.open_and_migrate()

        audio = tmp_path / "recordings" / "test.wav"
        audio.parent.mkdir(parents=True, exist_ok=True)
        audio.write_bytes(b"RIFF\x00\x00\x00\x00WAVE")

        job = _make_job("job-002", 1, JobState.SUCCEEDED, audio)
        history.insert_job(job)

        scanner = RecoveryScanner(history=history, recordings_dir=tmp_path / "recordings")
        items = scanner.scan()
        assert len(items) == 0
        history.close()

    def test_scan_finds_orphan_audio(self, tmp_path: Path) -> None:
        db = tmp_path / "history.sqlite"
        history = HistoryStore(db)
        history.open_and_migrate()

        recordings = tmp_path / "recordings"
        recordings.mkdir(parents=True, exist_ok=True)
        orphan = recordings / "orphan.wav"
        orphan.write_bytes(b"RIFF\x00\x00\x00\x00WAVE")

        # Make it old enough (not within 5 minutes)
        import os

        os.utime(orphan, (0, 0))

        scanner = RecoveryScanner(history=history, recordings_dir=recordings)
        items = scanner.scan()
        assert any(item.reason == "orphan_audio" for item in items)
        history.close()

    def test_delete_item_removes_file(self, tmp_path: Path) -> None:
        audio = tmp_path / "x.wav"
        audio.write_text("test")
        from shiyan.storage.recovery import RecoveryItem

        item = RecoveryItem(
            audio_path=audio,
            job_id="x",
            status="test",
            raw_text=None,
            created_at="",
            reason="test",
        )
        scanner = RecoveryScanner(
            history=HistoryStore(tmp_path / "db.sqlite"),
            recordings_dir=tmp_path,
        )
        scanner.delete_item(item)
        assert not audio.exists()
