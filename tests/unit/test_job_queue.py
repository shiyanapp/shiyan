"""Tests for DictationJobQueue."""

import pytest

from shiyan.core.job_queue import DictationJobQueue, JobQueueFullError, QueueStats
from shiyan.core.models import (
    ContextSnapshot,
    DictationJob,
    JobState,
    ProfileSnapshot,
    TargetSnapshot,
    utc_now,
)


def _make_job(seq: int, state: JobState = JobState.RECORDED) -> DictationJob:
    return DictationJob(
        job_id=__import__("uuid").uuid4(),
        sequence=seq,
        target=TargetSnapshot(hwnd=1, pid=1, captured_at=utc_now(), process_name="notepad.exe"),
        context=ContextSnapshot(),
        profile=ProfileSnapshot(profile_id="default", name="Default"),
        audio_path=__import__("pathlib").Path("/dev/null.wav"),
        state=state,
    )


class TestCapacity:
    def test_empty_has_capacity(self) -> None:
        q = DictationJobQueue(max_unfinished=2)
        assert q.has_capacity is True
        assert q.stats() == QueueStats(0, 0, 0, 0, True)

    def test_rejects_when_full(self) -> None:
        q = DictationJobQueue(max_unfinished=1)
        q.submit(_make_job(1))
        assert q.has_capacity is False
        with pytest.raises(JobQueueFullError):
            q.submit(_make_job(2))

    def test_capacity_frees_after_processing_done(self) -> None:
        q = DictationJobQueue(max_unfinished=1)
        job = _make_job(1)
        q.submit(job)
        taken = q.take_next()
        assert taken is not None
        assert q.has_capacity is False  # still in processing
        q.mark_processing_done(job.job_id)
        # job still in _jobs, but no longer pending/processing
        assert q.stats().pending == 0
        assert q.stats().processing == 0
        # capacity returns because the job is no longer pending/processing
        assert q.has_capacity is True


class TestLifecycle:
    def test_submit_then_take_next(self) -> None:
        q = DictationJobQueue()
        job = _make_job(1)
        q.submit(job)
        assert q.stats().pending == 1
        taken = q.take_next()
        assert taken is not None
        assert taken.job_id == job.job_id
        assert q.stats().pending == 0
        assert q.stats().processing == 1

    def test_take_next_empty(self) -> None:
        q = DictationJobQueue()
        assert q.take_next() is None

    def test_mark_updated(self) -> None:
        q = DictationJobQueue()
        job = _make_job(1)
        q.submit(job)
        updated = job.transition(JobState.TRANSCRIBING)
        q.mark_updated(updated)
        assert q.get_job(job.job_id).state == JobState.TRANSCRIBING

    def test_remove(self) -> None:
        q = DictationJobQueue()
        job = _make_job(1)
        q.submit(job)
        removed = q.remove(job.job_id)
        assert removed is not None
        assert removed.job_id == job.job_id
        assert q.get_job(job.job_id) is None
        assert q.stats().total == 0

    def test_remove_unknown(self) -> None:
        q = DictationJobQueue()
        assert q.remove(__import__("uuid").uuid4()) is None


class TestOrdering:
    def test_fifo_order(self) -> None:
        q = DictationJobQueue()
        j1 = _make_job(1)
        j2 = _make_job(2)
        q.submit(j1)
        q.submit(j2)
        assert q.take_next().sequence == 1
        assert q.take_next().sequence == 2


class TestListeners:
    def test_listener_receives_events(self) -> None:
        q = DictationJobQueue()
        events: list[tuple[int, str]] = []

        def listener(job: DictationJob, event: str) -> None:
            events.append((job.sequence, event))

        q.add_listener(listener)
        job = _make_job(1)
        q.submit(job)
        assert events == [(1, "submitted")]

        q.mark_updated(job)
        assert events[-1] == (1, "updated")

        q.remove(job.job_id)
        assert events[-1] == (1, "removed")

    def test_listener_exception_does_not_break(self) -> None:
        q = DictationJobQueue()

        def bad(_job: DictationJob, _event: str) -> None:
            raise RuntimeError("boom")

        q.add_listener(bad)
        job = _make_job(1)
        q.submit(job)  # should not raise


class TestPrune:
    def test_prune_terminal_keeps_waiting_user(self) -> None:
        q = DictationJobQueue()
        j1 = _make_job(1, JobState.SUCCEEDED)
        j2 = _make_job(2, JobState.WAITING_FOR_USER)
        q.submit(j1)
        q.submit(j2)
        count = q.prune_terminal()
        assert count == 1
        assert q.get_job(j1.job_id) is None
        assert q.get_job(j2.job_id) is not None

    def test_prune_terminal_can_drop_waiting_user(self) -> None:
        q = DictationJobQueue()
        j1 = _make_job(1, JobState.WAITING_FOR_USER)
        q.submit(j1)
        count = q.prune_terminal(keep_waiting_user=False)
        assert count == 1
        assert q.get_job(j1.job_id) is None
