"""AudioSource abstraction with native microphone and deterministic mock implementations."""

import queue
import threading
import time
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import numpy as np
import sounddevice as sd  # type: ignore[import-untyped]
import soxr  # type: ignore[import-untyped]

_TARGET_RATE = 16_000
_DEFAULT_QUEUE_CHUNKS = 128


@dataclass(frozen=True, slots=True)
class AudioFormat:
    sample_rate: int
    channels: int
    dtype: str


@dataclass(frozen=True, slots=True)
class AudioDeviceInfo:
    index: int | None
    name: str
    native_sample_rate: int
    native_channels: int


class AudioSource(ABC):
    """Abstraction for audio capture. Implementations must be testable without a sound card."""

    @property
    @abstractmethod
    def native_format(self) -> AudioFormat:
        """Return the target format delivered to the callback (16 kHz mono float32)."""

    @abstractmethod
    def start(self, pcm_callback: Callable[[np.ndarray], None]) -> None:
        """Start capture. pcm_callback receives 16kHz mono float32 chunks in a consumer thread."""

    @abstractmethod
    def stop(self) -> None:
        """Stop capture and ensure all buffered chunks are flushed through pcm_callback before returning."""

    @property
    @abstractmethod
    def dropped_frames(self) -> int:
        """Frames dropped due to back-pressure."""

    @property
    @abstractmethod
    def status_messages(self) -> tuple[str, ...]:
        """Driver status messages accumulated during capture."""


class AudioDeviceError(RuntimeError):
    pass


class _BoundedAudioQueue:
    """Drop the oldest chunk under pressure instead of growing without bound."""

    def __init__(self, max_chunks: int = _DEFAULT_QUEUE_CHUNKS) -> None:
        if max_chunks <= 0:
            raise ValueError("max_chunks must be positive")
        self._queue: queue.Queue[tuple[bytes, int] | None] = queue.Queue(max_chunks)
        self._dropped_frames = 0

    @property
    def dropped_frames(self) -> int:
        return self._dropped_frames

    def put_from_callback(self, payload: bytes, frames: int) -> None:
        item = (payload, frames)
        while True:
            try:
                self._queue.put_nowait(item)
                return
            except queue.Full:
                try:
                    dropped = self._queue.get_nowait()
                except queue.Empty:
                    continue
                if dropped is not None:
                    self._dropped_frames += dropped[1]

    def get(self, timeout: float = 0.1) -> tuple[bytes, int] | None:
        return self._queue.get(timeout=timeout)

    def close(self) -> None:
        while True:
            try:
                self._queue.put_nowait(None)
                return
            except queue.Full:
                try:
                    dropped = self._queue.get_nowait()
                except queue.Empty:
                    continue
                if dropped is not None:
                    self._dropped_frames += dropped[1]


class NativeAudioSource(AudioSource):
    """Real microphone capture with internal resampling to 16kHz mono float32."""

    def __init__(
        self,
        *,
        device: int | None = None,
        queue_chunks: int = _DEFAULT_QUEUE_CHUNKS,
    ) -> None:
        self._requested_device = device
        self._queue_chunks = queue_chunks
        self._queue: _BoundedAudioQueue | None = None
        self._stream: sd.InputStream | None = None
        self._device_info: AudioDeviceInfo | None = None
        self._consumer: threading.Thread | None = None
        self._pcm_callback: Callable[[np.ndarray], None] | None = None
        self._accepting = False
        self._status_messages: list[str] = []

    @property
    def native_format(self) -> AudioFormat:
        return AudioFormat(sample_rate=_TARGET_RATE, channels=1, dtype="float32")

    @property
    def dropped_frames(self) -> int:
        return self._queue.dropped_frames if self._queue is not None else 0

    @property
    def status_messages(self) -> tuple[str, ...]:
        return tuple(self._status_messages)

    def start(self, pcm_callback: Callable[[np.ndarray], None]) -> None:
        if self._consumer is not None:
            raise RuntimeError("source has already been started")
        self._pcm_callback = pcm_callback
        try:
            raw_device = (
                sd.query_devices(self._requested_device)
                if self._requested_device is not None
                else sd.query_devices(kind="input")
            )
        except Exception as exc:
            raise AudioDeviceError(f"could not query audio device: {exc}") from exc
        try:
            if raw_device["max_input_channels"] <= 0:
                raise AudioDeviceError("selected device has no input channels")
            native_rate = round(float(raw_device["default_samplerate"]))
            native_channels = min(2, int(raw_device["max_input_channels"]))
            index = (
                self._requested_device
                if self._requested_device is not None
                else int(sd.default.device[0])
            )
            self._device_info = AudioDeviceInfo(
                index=index if index >= 0 else None,
                name=str(raw_device["name"]),
                native_sample_rate=native_rate,
                native_channels=native_channels,
            )
            self._accepting = True
            self._queue = _BoundedAudioQueue(self._queue_chunks)
            self._consumer = threading.Thread(
                target=self._consume,
                name="shiyan-native-audio-consumer",
                daemon=True,
            )
            self._consumer.start()
            self._stream = sd.InputStream(
                device=self._requested_device,
                samplerate=native_rate,
                channels=native_channels,
                dtype="float32",
                blocksize=round(native_rate * 0.03),
                callback=self._on_audio,
            )
            self._stream.start()
        except Exception:
            self._accepting = False
            if self._queue is not None:
                self._queue.close()
            if self._consumer is not None:
                self._consumer.join(timeout=2.0)
            raise

    def stop(self) -> None:
        if self._consumer is None or self._device_info is None:
            raise RuntimeError("source has not been started")
        self._accepting = False
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
        if self._queue is not None:
            self._queue.close()
        self._consumer.join(timeout=5.0)
        if self._consumer.is_alive():
            raise TimeoutError("audio consumer did not stop")
        self._consumer = None
        self._stream = None
        self._queue = None

    def _on_audio(
        self,
        indata: np.ndarray,
        frames: int,
        time_info: Any,
        status: sd.CallbackFlags,
    ) -> None:
        if status:
            self._status_messages.append(str(status))
        if self._accepting and self._queue is not None:
            self._queue.put_from_callback(indata.tobytes(), frames)

    def _consume(self) -> None:
        assert self._device_info is not None
        assert self._pcm_callback is not None
        resampler = soxr.ResampleStream(
            self._device_info.native_sample_rate,
            _TARGET_RATE,
            1,
            dtype="float32",
            quality="HQ",
        )
        assert self._queue is not None
        while True:
            try:
                item = self._queue.get()
            except queue.Empty:
                continue
            if item is None:
                tail = resampler.resample_chunk(np.empty(0, dtype=np.float32), last=True)
                if tail.size:
                    self._pcm_callback(tail)
                break
            payload, frames = item
            native = np.frombuffer(payload, dtype=np.float32).reshape(
                frames, self._device_info.native_channels
            )
            mono = native.mean(axis=1, dtype=np.float32)
            converted = resampler.resample_chunk(mono)
            if converted.size:
                self._pcm_callback(converted)


class MockAudioSource(AudioSource):
    """Deterministic audio source for environments without a sound card."""

    def __init__(
        self,
        script: list[np.ndarray | Exception],
        *,
        clock: Callable[[], float] = time.monotonic,
        frame_interval_ms: float = 30.0,
    ) -> None:
        self._script = script
        self._clock = clock
        self._frame_interval_ms = frame_interval_ms
        self._thread: threading.Thread | None = None
        self._running = False
        self._pcm_callback: Callable[[np.ndarray], None] | None = None
        self._dropped = 0
        self._status_messages: list[str] = []
        self._thread_error: Exception | None = None

    @property
    def native_format(self) -> AudioFormat:
        return AudioFormat(sample_rate=_TARGET_RATE, channels=1, dtype="float32")

    @property
    def dropped_frames(self) -> int:
        return self._dropped

    @property
    def status_messages(self) -> tuple[str, ...]:
        return tuple(self._status_messages)

    def start(self, pcm_callback: Callable[[np.ndarray], None]) -> None:
        if self._thread is not None:
            raise RuntimeError("mock source has already been started")
        self._pcm_callback = pcm_callback
        self._running = True
        self._thread_error = None
        self._thread = threading.Thread(
            target=self._run,
            name="shiyan-mock-audio-consumer",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        if self._thread is None:
            raise RuntimeError("mock source has not been started")
        self._running = False
        self._thread.join(timeout=2.0)
        if self._thread.is_alive():
            raise TimeoutError("mock consumer did not stop")
        self._thread = None
        if self._thread_error is not None:
            raise self._thread_error

    def _run(self) -> None:
        assert self._pcm_callback is not None
        try:
            start = self._clock()
            for idx, item in enumerate(self._script):
                if not self._running:
                    break
                if isinstance(item, Exception):
                    raise item
                self._pcm_callback(item)
                deadline = start + (idx + 1) * (self._frame_interval_ms / 1000.0)
                now = self._clock()
                if now < deadline:
                    time.sleep(deadline - now)
        except Exception as exc:
            self._thread_error = exc
