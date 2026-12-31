"""Bounded DictationJob queue: separates recording sessions from processing."""

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID

from shiyan.core.models import DictationJob, JobState

_logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class QueueStats:
    """Snapshot of queue state for HUD and diagnostics."""

    pending: int  # awaiting STT
    processing: int  # STT in progress
    waiting_user: int  # injection blocked, waiting for user
    total: int  # total tracked jobs
    has_capacity: bool


class JobQueueFullError(RuntimeError):
    """Raised when submitting would exceed the maximum unfinished job count."""

    pass


class DictationJobQueue:
    """Track unfinished DictationJobs with a capacity limit.

    Design invariants:
    - Recording session creation checks ``has_capacity`` *before* starting.
    - Jobs move from *pending* (awaiting STT) to *processing* (STT running).
    - A job that reaches a terminal state is retained until explicit removal,
      but no longer counts against capacity.
    - All mutations are thread-safe; listeners are called synchronously.
    """

    MAX_UNFINISHED = 3

    def __init__(self, max_unfinished: int = MAX_UNFINISHED) -> None:
        if max_unfinished < 1:
            raise ValueError("max_unfinished must be at least 1")
        self._max = max_unfinished
        self._lock = threading.Lock()
        # All jobs that have not reached a terminal success/fail state.
        self._jobs: dict[UUID, DictationJob] = {}
        # Ordered list of job IDs waiting for STT.
        self._pending: list[UUID] = []
        # Set of job IDs currently being processed (STT).
        self._processing: set[UUID] = set()
        self._listeners: list[Callable[[DictationJob, str], None]] = []

    # ------------------------------------------------------------------
    # Listeners
    # ------------------------------------------------------------------
    def add_listener(self, listener: Callable[[DictationJob, str], None]) -> None:
        """Register (job, event_type) callback.  event_type: submitted|started|updated|failed|removed."""
        self._listeners.append(listener)

    def remove_listener(self, listener: Callable[[DictationJob, str], None]) -> None:
        try:
            self._listeners.remove(listener)
        except ValueError:
            pass

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------
    @property
    def has_capacity(self) -> bool:
        with self._lock:
            return len(self._pending) + len(self._processing) < self._max

    def stats(self) -> QueueStats:
        with self._lock:
            waiting_user = sum(
                1 for jid in self._jobs if self._jobs[jid].state == JobState.WAITING_FOR_USER
            )
            return QueueStats(
                pending=len(self._pending),
                processing=len(self._processing),
                waiting_user=waiting_user,
                total=len(self._jobs),
                has_capacity=len(self._pending) + len(self._processing) < self._max,
            )

    def get_job(self, job_id: UUID) -> DictationJob | None:
        with self._lock:
            return self._jobs.get(job_id)

    def list_jobs(
        self,
        *,
        states: set[JobState] | None = None,
    ) -> list[DictationJob]:
        with self._lock:
            jobs = list(self._jobs.values())
        if states is not None:
            jobs = [j for j in jobs if j.state in states]
        # Preserve submission order by sequence.
        jobs.sort(key=lambda j: j.sequence)
        return jobs

    # ------------------------------------------------------------------
    # Mutations
    # ------------------------------------------------------------------
    def submit(self, job: DictationJob) -> None:
        """Add a newly-recorded job to the pending queue.

        Raises:
            JobQueueFullError: if capacity is exhausted.
        """
        with self._lock:
            if len(self._pending) + len(self._processing) >= self._max:
                raise JobQueueFullError(
                    f"Queue full ({self._max}): pending={len(self._pending)}, "
                    f"processing={len(self._processing)}"
                )
            self._jobs[job.job_id] = job
            self._pending.append(job.job_id)
        _logger.info("Job submitted id=%s seq=%s", job.job_id, job.sequence)
        self._notify(job, "submitted")

    def take_next(self) -> DictationJob | None:
        """Atomically move the oldest pending job into processing.

        Returns ``None`` when no pending jobs remain.
        """
        with self._lock:
            while self._pending:
                job_id = self._pending.pop(0)
                job = self._jobs.get(job_id)
                if job is None:
                    continue
                self._processing.add(job_id)
                return job
            return None

    def mark_updated(self, job: DictationJob) -> None:
        """Persist an updated job; auto-prune terminal states (except WAITING_FOR_USER)."""
        with self._lock:
            if job.job_id in self._jobs:
                self._jobs[job.job_id] = job
            # Auto-prune terminal states that no longer occupy queue capacity
            terminal = {JobState.SUCCEEDED, JobState.NO_SPEECH, JobState.FAILED}
            if job.state in terminal and job.job_id in self._jobs:
                del self._jobs[job.job_id]
                self._pending = [j for j in self._pending if j != job.job_id]
                self._processing.discard(job.job_id)
                _logger.info("Job auto-pruned id=%s state=%s", job.job_id, job.state)
        self._notify(job, "updated")

    def mark_processing_done(self, job_id: UUID) -> None:
        """Remove a job from the processing set (caller still owns the job object)."""
        with self._lock:
            self._processing.discard(job_id)

    def remove(self, job_id: UUID) -> DictationJob | None:
        """Remove a job from tracking. Returns the removed job, or None."""
        with self._lock:
            job = self._jobs.pop(job_id, None)
            if job is None:
                return None
            self._pending = [j for j in self._pending if j != job_id]
            self._processing.discard(job_id)
        _logger.info("Job removed id=%s", job_id)
        self._notify(job, "removed")
        return job

    def prune_terminal(self, *, keep_waiting_user: bool = True) -> int:
        """Remove jobs that reached a terminal state (SUCCEEDED, NO_SPEECH, FAILED).

        By default keeps WAITING_FOR_USER so the user can copy/retry.
        Returns the number of jobs removed.
        """
        terminal_states = {JobState.SUCCEEDED, JobState.NO_SPEECH, JobState.FAILED}
        removed = 0
        with self._lock:
            to_remove = [
                jid
                for jid, job in self._jobs.items()
                if job.state in terminal_states
                or (not keep_waiting_user and job.state == JobState.WAITING_FOR_USER)
            ]
            for jid in to_remove:
                job = self._jobs.pop(jid, None)
                if job is not None:
                    self._pending = [j for j in self._pending if j != jid]
                    self._processing.discard(jid)
                    removed += 1
                    self._notify(job, "removed")
        return removed

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------
    def _notify(self, job: DictationJob, event: str) -> None:
        for listener in self._listeners:
            try:
                listener(job, event)
            except Exception:
                _logger.exception("Queue listener failed for job=%s", job.job_id)
