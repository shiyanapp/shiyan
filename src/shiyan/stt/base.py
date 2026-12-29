"""Engine-neutral asynchronous transcription contracts."""

import asyncio
import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

import numpy as np


class TranscriptionCancelledError(RuntimeError):
    pass


class CancellationToken:
    def __init__(self) -> None:
        self._event = threading.Event()

    def cancel(self) -> None:
        self._event.set()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def raise_if_cancelled(self) -> None:
        if self.cancelled:
            raise TranscriptionCancelledError


@dataclass(frozen=True, slots=True)
class TranscriberCapabilities:
    streaming: bool
    hotwords: bool
    languages: tuple[str, ...]
    requires_network: bool


@dataclass(frozen=True, slots=True)
class TranscriptionSegment:
    start_ms: int
    end_ms: int
    text: str


@dataclass(frozen=True, slots=True)
class TranscriptionResult:
    job_id: UUID
    text: str
    language: str
    segments: tuple[TranscriptionSegment, ...]
    warnings: tuple[str, ...]
    engine_id: str
    latency_ms: int


class BaseTranscriber(ABC):
    @property
    @abstractmethod
    def capabilities(self) -> TranscriberCapabilities:
        raise NotImplementedError

    @abstractmethod
    def is_available(self) -> bool:
        raise NotImplementedError

    @abstractmethod
    def transcribe(
        self,
        audio: np.ndarray | Path,
        *,
        language: str,
        hints: tuple[str, ...],
        job_id: UUID,
        cancel_token: CancellationToken,
        revision: int = 0,
    ) -> TranscriptionResult:
        raise NotImplementedError

    async def transcribe_async(
        self,
        audio: np.ndarray | Path,
        *,
        language: str = "auto",
        hints: tuple[str, ...] = (),
        job_id: UUID,
        cancel_token: CancellationToken,
        revision: int = 0,
    ) -> TranscriptionResult:
        """Run blocking native inference off the event loop; discard on cancellation."""
        return await asyncio.to_thread(
            self.transcribe,
            audio,
            language=language,
            hints=hints,
            job_id=job_id,
            cancel_token=cancel_token,
            revision=revision,
        )
