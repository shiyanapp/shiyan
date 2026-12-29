"""Silero VAD segmentation, conservative no-speech handling, and padding."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import sherpa_onnx  # type: ignore[import-untyped]

_SAMPLE_RATE = 16_000
_WINDOW_SIZE = 512


@dataclass(frozen=True, slots=True)
class SpeechSegment:
    start_sample: int
    end_sample: int

    @property
    def duration_ms(self) -> int:
        return int(round((self.end_sample - self.start_sample) * 1000 / _SAMPLE_RATE))


@dataclass(frozen=True, slots=True)
class VadAnalysis:
    segments: tuple[SpeechSegment, ...]
    padded_segments: tuple[SpeechSegment, ...]
    trimmed_audio: np.ndarray
    total_speech_ms: int
    no_speech: bool
    needs_stt_review: bool


def apply_padding(
    segments: tuple[SpeechSegment, ...],
    total_samples: int,
    *,
    padding_ms: int = 200,
) -> tuple[SpeechSegment, ...]:
    padding = round(padding_ms * _SAMPLE_RATE / 1000)
    padded: list[SpeechSegment] = []
    for segment in segments:
        start = max(0, segment.start_sample - padding)
        end = min(total_samples, segment.end_sample + padding)
        if padded and start <= padded[-1].end_sample:
            previous = padded[-1]
            padded[-1] = SpeechSegment(previous.start_sample, max(previous.end_sample, end))
        else:
            padded.append(SpeechSegment(start, end))
    return tuple(padded)


def chunk_segments(
    segments: tuple[SpeechSegment, ...],
    *,
    max_duration_seconds: float = 30.0,
    overlap_ms: int = 200,
) -> tuple[SpeechSegment, ...]:
    """Group VAD segments into bounded STT chunks without splitting a speech segment."""
    if max_duration_seconds <= 0:
        raise ValueError("max_duration_seconds must be positive")
    maximum = round(max_duration_seconds * _SAMPLE_RATE)
    overlap = round(overlap_ms * _SAMPLE_RATE / 1000)
    if not segments:
        return ()

    chunks: list[SpeechSegment] = []
    chunk_start = max(0, segments[0].start_sample - overlap)
    chunk_end = min(segments[0].end_sample + overlap, chunk_start + maximum)
    for segment in segments[1:]:
        proposed_end = min(segment.end_sample + overlap, chunk_start + maximum)
        if proposed_end - chunk_start >= maximum:
            chunks.append(SpeechSegment(chunk_start, chunk_end))
            chunk_start = max(0, segment.start_sample - overlap)
            chunk_end = min(segment.end_sample + overlap, chunk_start + maximum)
        else:
            chunk_end = proposed_end
    chunks.append(SpeechSegment(chunk_start, chunk_end))
    return tuple(chunks)


class SileroVadAnalyzer:
    def __init__(
        self,
        model_path: Path,
        *,
        threshold: float = 0.5,
        energy_review_threshold: float = 0.003,
    ) -> None:
        if not model_path.is_file():
            raise FileNotFoundError(model_path)
        self._energy_review_threshold = energy_review_threshold
        config = sherpa_onnx.VadModelConfig(
            silero_vad=sherpa_onnx.SileroVadModelConfig(
                model=str(model_path),
                threshold=threshold,
                min_silence_duration=0.3,
                min_speech_duration=0.1,
                window_size=_WINDOW_SIZE,
                max_speech_duration=20,
            ),
            sample_rate=_SAMPLE_RATE,
            num_threads=1,
            provider="cpu",
            debug=False,
        )
        self._config = config

    def analyze(self, audio: np.ndarray, *, padding_ms: int = 200) -> VadAnalysis:
        samples = np.ascontiguousarray(audio, dtype=np.float32)
        if samples.ndim != 1:
            raise ValueError("VAD input must be mono")
        vad = sherpa_onnx.VoiceActivityDetector(
            self._config,
            buffer_size_in_seconds=max(60, samples.shape[0] / _SAMPLE_RATE + 5),
        )
        padding = (-samples.shape[0]) % _WINDOW_SIZE
        padded_input = np.pad(samples, (0, padding))
        for start in range(0, padded_input.shape[0], _WINDOW_SIZE):
            vad.accept_waveform(padded_input[start : start + _WINDOW_SIZE])
        vad.flush()

        segments: list[SpeechSegment] = []
        while not vad.empty():
            native_segment = vad.front
            start = int(native_segment.start)
            end = min(samples.shape[0], start + len(native_segment.samples))
            if end > start:
                segments.append(SpeechSegment(start, end))
            vad.pop()

        raw_segments = tuple(segments)
        speech_ms = sum(segment.duration_ms for segment in raw_segments)
        padded_segments = apply_padding(raw_segments, samples.shape[0], padding_ms=padding_ms)
        rms = float(np.sqrt(np.mean(np.square(samples)))) if samples.size else 0.0
        needs_review = samples.size > 0 and speech_ms < 250 and rms >= self._energy_review_threshold
        no_speech = speech_ms < 250 and not needs_review

        if needs_review:
            trimmed = samples.copy()
        elif no_speech or not padded_segments:
            trimmed = np.empty(0, dtype=np.float32)
        else:
            trimmed = samples[
                padded_segments[0].start_sample : padded_segments[-1].end_sample
            ].copy()
        return VadAnalysis(
            segments=raw_segments,
            padded_segments=padded_segments,
            trimmed_audio=trimmed,
            total_speech_ms=speech_ms,
            no_speech=no_speech,
            needs_stt_review=needs_review,
        )
