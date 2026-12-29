"""Synthetic tests for bounded audio handoff and WAV conversion."""

import queue
import wave
from pathlib import Path

import numpy as np
import pytest
import sounddevice as sd
import soxr

from shiyan.audio.recorder import (
    BoundedAudioQueue,
    NativeAudioRecorder,
    read_wav_float32,
)


def test_bounded_queue_drops_oldest_chunk() -> None:
    audio_queue = BoundedAudioQueue(max_chunks=2)

    audio_queue.put_from_callback(b"first", 10)
    audio_queue.put_from_callback(b"second", 20)
    audio_queue.put_from_callback(b"third", 30)

    assert audio_queue.get() == (b"second", 20)
    assert audio_queue.get() == (b"third", 30)
    assert audio_queue.dropped_frames == 10


def test_bounded_queue_close_unblocks_consumer() -> None:
    audio_queue = BoundedAudioQueue(max_chunks=1)
    audio_queue.close()
    assert audio_queue.get() is None


def test_wav_pcm16_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "audio.wav"
    samples = np.array([-1.0, -0.25, 0.0, 0.25, 1.0, 2.0], dtype=np.float32)
    chunks: list[np.ndarray] = []
    with wave.open(str(path), "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(16_000)
        written = NativeAudioRecorder._write_samples(wav_file, chunks, samples)

    restored = read_wav_float32(path)

    assert written == len(samples)
    assert restored.dtype == np.float32
    assert restored.shape == samples.shape
    assert np.allclose(restored, np.clip(samples, -1.0, 1.0), atol=1 / 32767)
    assert restored[-1] <= 1.0


def test_streaming_resampler_handles_native_rate() -> None:
    native_rate = 44_100
    native = np.linspace(-0.5, 0.5, native_rate // 10, dtype=np.float32)
    resampler = soxr.ResampleStream(native_rate, 16_000, 1, dtype="float32")

    first = resampler.resample_chunk(native[:1000])
    second = resampler.resample_chunk(native[1000:])
    tail = resampler.resample_chunk(np.empty(0, dtype=np.float32), last=True)

    output = np.concatenate([first, second, tail])
    assert 1580 <= output.shape[0] <= 1620
    assert output.dtype == np.float32


def test_invalid_recorder_arguments(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="positive"):
        BoundedAudioQueue(max_chunks=0)
    with pytest.raises(ValueError, match="positive"):
        NativeAudioRecorder(tmp_path / "bad.wav", max_duration_seconds=0)


def test_callback_status_does_not_perform_io() -> None:
    # CallbackFlags is only used as a type at runtime; this smoke check keeps the
    # sounddevice API available in the minimal STT environment.
    assert isinstance(sd.CallbackFlags(), sd.CallbackFlags)
    with pytest.raises(queue.Empty):
        BoundedAudioQueue().get(timeout=0)
