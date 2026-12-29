"""Tests for AudioSource abstraction and MockAudioSource determinism."""

import time

import numpy as np
import pytest

from shiyan.audio.source import (
    AudioDeviceError,
    AudioFormat,
    MockAudioSource,
    NativeAudioSource,
)


class _CustomError(RuntimeError):
    pass


def test_mock_source_delivers_script_frames() -> None:
    frames = [np.ones(160, dtype=np.float32) * 0.1 for _ in range(5)]
    source = MockAudioSource(script=frames, frame_interval_ms=10.0)
    received: list[np.ndarray] = []
    source.start(received.append)
    time.sleep(0.15)
    source.stop()
    assert len(received) == 5
    for i, frame in enumerate(frames):
        assert np.allclose(received[i], frame)


def test_mock_source_honours_stop_mid_script() -> None:
    frames = [np.ones(160, dtype=np.float32) for _ in range(100)]
    source = MockAudioSource(script=frames, frame_interval_ms=10.0)
    received: list[np.ndarray] = []
    source.start(received.append)
    time.sleep(0.05)
    source.stop()
    assert 1 <= len(received) < 100


def test_mock_source_raises_injected_exception() -> None:
    frames = [np.ones(160, dtype=np.float32), _CustomError("boom")]
    source = MockAudioSource(script=frames, frame_interval_ms=10.0)
    received: list[np.ndarray] = []
    source.start(received.append)
    time.sleep(0.05)
    with pytest.raises(_CustomError, match="boom"):
        source.stop()


def test_mock_source_rejects_double_start() -> None:
    source = MockAudioSource(script=[np.zeros(160, dtype=np.float32)])
    source.start(lambda c: None)
    with pytest.raises(RuntimeError, match="already"):
        source.start(lambda c: None)
    source.stop()


def test_native_source_format_is_target_format() -> None:
    source = NativeAudioSource()
    fmt = source.native_format
    assert fmt == AudioFormat(sample_rate=16_000, channels=1, dtype="float32")


def test_native_source_rejects_double_start() -> None:
    pytest.importorskip("sounddevice")
    import sounddevice as sd

    try:
        sd.query_devices(kind="input")
    except Exception as exc:
        pytest.skip(f"no input device: {exc}")
    source = NativeAudioSource()
    received: list[np.ndarray] = []
    try:
        source.start(received.append)
        with pytest.raises(RuntimeError, match="already"):
            source.start(received.append)
    finally:
        source.stop()


def test_native_source_requires_input_device() -> None:
    pytest.importorskip("sounddevice")
    source = NativeAudioSource(device=999_999)
    with pytest.raises(AudioDeviceError):
        source.start(lambda chunk: None)
