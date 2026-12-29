"""Native microphone capture with bounded handoff and streaming resampling."""

import queue
import threading
import time
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import sounddevice as sd  # type: ignore[import-untyped]
import soxr  # type: ignore[import-untyped]

_TARGET_RATE = 16_000
_DEFAULT_QUEUE_CHUNKS = 128


@dataclass(frozen=True, slots=True)
class AudioDeviceInfo:
    index: int | None
    name: str
    native_sample_rate: int
    native_channels: int


@dataclass(frozen=True, slots=True)
class RecordingResult:
    audio_path: Path
    audio: np.ndarray
    device: AudioDeviceInfo
    dropped_frames: int
    max_duration_reached: bool
    max_rms: float
    status_messages: tuple[str, ...] = ()

    @property
    def duration_ms(self) -> int:
        return int(round(self.audio.shape[0] * 1000 / _TARGET_RATE))


class AudioDeviceError(RuntimeError):
    pass


class BoundedAudioQueue:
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


class NativeAudioRecorder:
    """Record native float32 input; only the consumer performs resampling and file IO."""

    def __init__(
        self,
        output_path: Path,
        *,
        device: int | None = None,
        max_duration_seconds: float = 300.0,
        queue_chunks: int = _DEFAULT_QUEUE_CHUNKS,
    ) -> None:
        if max_duration_seconds <= 0:
            raise ValueError("max_duration_seconds must be positive")
        self._output_path = output_path
        self._requested_device = device
        self._max_frames = round(max_duration_seconds * _TARGET_RATE)
        self._queue = BoundedAudioQueue(queue_chunks)
        self._accepting = False
        self._stream: sd.InputStream | None = None
        self._consumer: threading.Thread | None = None
        self._device: AudioDeviceInfo | None = None
        self._status_messages: list[str] = []
        self._consumer_error: Exception | None = None
        self._max_reached = False
        self._result: RecordingResult | None = None

    @property
    def output_path(self) -> Path:
        return self._output_path

    def start(self) -> None:
        if self._consumer is not None:
            raise RuntimeError("recorder has already been started")
        try:
            raw_device = (
                sd.query_devices(self._requested_device)
                if self._requested_device is not None
                else sd.query_devices(kind="input")
            )
            if raw_device["max_input_channels"] <= 0:
                raise AudioDeviceError("selected device has no input channels")
            native_rate = round(float(raw_device["default_samplerate"]))
            native_channels = min(2, int(raw_device["max_input_channels"]))
            index = (
                self._requested_device
                if self._requested_device is not None
                else int(sd.default.device[0])
            )
            self._device = AudioDeviceInfo(
                index=index if index >= 0 else None,
                name=str(raw_device["name"]),
                native_sample_rate=native_rate,
                native_channels=native_channels,
            )
            self._output_path.parent.mkdir(parents=True, exist_ok=True)
            self._accepting = True
            self._consumer = threading.Thread(
                target=self._consume,
                name="shiyan-audio-consumer",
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
            self._queue.close()
            if self._consumer is not None:
                self._consumer.join(timeout=2.0)
            raise

    def stop(self) -> RecordingResult:
        if self._consumer is None or self._device is None:
            raise RuntimeError("recorder has not been started")
        self._accepting = False
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
        self._queue.close()
        self._consumer.join(timeout=5.0)
        if self._consumer.is_alive():
            raise TimeoutError("audio consumer did not stop")
        if self._consumer_error is not None:
            raise RuntimeError("audio consumer failed") from self._consumer_error
        if self._result is None:
            raise RuntimeError("audio consumer produced no result")
        return self._result

    def record_for(self, duration_seconds: float) -> RecordingResult:
        """Synchronous M0 helper; production orchestration will use start/stop events."""
        if duration_seconds <= 0:
            raise ValueError("duration_seconds must be positive")
        deadline = time.monotonic() + duration_seconds
        while time.monotonic() < deadline and not self._max_reached:
            time.sleep(min(0.02, max(0.0, deadline - time.monotonic())))
        return self.stop()

    def _on_audio(
        self,
        indata: np.ndarray,
        frames: int,
        time_info: Any,
        status: sd.CallbackFlags,
    ) -> None:
        if status:
            self._status_messages.append(str(status))
        if self._accepting:
            self._queue.put_from_callback(indata.tobytes(), frames)

    def _consume(self) -> None:
        assert self._device is not None
        chunks: list[np.ndarray] = []
        total_frames = 0
        max_rms = 0.0
        try:
            with wave.open(str(self._output_path), "wb") as wav_file:
                wav_file.setnchannels(1)
                wav_file.setsampwidth(2)
                wav_file.setframerate(_TARGET_RATE)
                resampler = soxr.ResampleStream(
                    self._device.native_sample_rate,
                    _TARGET_RATE,
                    1,
                    dtype="float32",
                    quality="HQ",
                )
                while True:
                    try:
                        item = self._queue.get()
                    except queue.Empty:
                        continue
                    if item is None:
                        tail = resampler.resample_chunk(np.empty(0, dtype=np.float32), last=True)
                        total_frames += self._write_samples(wav_file, chunks, tail)
                        break
                    payload, frames = item
                    native = np.frombuffer(payload, dtype=np.float32).reshape(
                        frames, self._device.native_channels
                    )
                    mono = native.mean(axis=1, dtype=np.float32)
                    converted = resampler.resample_chunk(mono)
                    remaining = self._max_frames - total_frames
                    if converted.shape[0] > remaining:
                        converted = converted[:remaining]
                    total_frames += self._write_samples(wav_file, chunks, converted)
                    if converted.size:
                        rms = float(np.sqrt(np.mean(np.square(converted))))
                        max_rms = max(max_rms, rms)
                    if total_frames >= self._max_frames:
                        self._max_reached = True
                        self._accepting = False
                        if self._stream is not None:
                            self._stream.stop()
                        break
            audio = (
                np.concatenate(chunks).astype(np.float32, copy=False)
                if chunks
                else np.empty(0, dtype=np.float32)
            )
            self._result = RecordingResult(
                audio_path=self._output_path,
                audio=audio,
                device=self._device,
                dropped_frames=self._queue.dropped_frames,
                max_duration_reached=self._max_reached,
                max_rms=max_rms,
                status_messages=tuple(self._status_messages),
            )
        except Exception as exc:
            self._consumer_error = exc
            self._accepting = False
            if self._stream is not None:
                self._stream.stop()

    @staticmethod
    def _write_samples(
        wav_file: wave.Wave_write,
        chunks: list[np.ndarray],
        samples: np.ndarray,
    ) -> int:
        if not samples.size:
            return 0
        owned = np.asarray(samples, dtype=np.float32).copy()
        pcm = (np.clip(owned, -1.0, 1.0) * 32767.0).astype("<i2")
        wav_file.writeframes(pcm.tobytes())
        chunks.append(owned)
        return int(owned.shape[0])


def read_wav_float32(path: Path) -> np.ndarray:
    """Read the temporary PCM16 mono WAV back to STT-ready float32."""
    with wave.open(str(path), "rb") as wav_file:
        if wav_file.getnchannels() != 1 or wav_file.getframerate() != _TARGET_RATE:
            raise ValueError("expected a 16kHz mono WAV")
        if wav_file.getsampwidth() != 2:
            raise ValueError("expected PCM16 WAV")
        pcm = np.frombuffer(wav_file.readframes(wav_file.getnframes()), dtype="<i2")
    return (pcm.astype(np.float32) / 32768.0).astype(np.float32, copy=False)
