"""SenseVoice-Small local transcription through sherpa-onnx."""

import os
import re
import threading
import time
from pathlib import Path
from uuid import UUID

import numpy as np
import sherpa_onnx  # type: ignore[import-untyped]

from shiyan.audio.recorder import read_wav_float32
from shiyan.stt.base import (
    BaseTranscriber,
    CancellationToken,
    TranscriberCapabilities,
    TranscriptionResult,
)

_ENGINE_ID = "sensevoice-small-int8"
_TAG_PATTERN = re.compile(r"<\|[^|]*\|>")


class SenseVoiceTranscriber(BaseTranscriber):
    def __init__(
        self,
        model_path: Path,
        tokens_path: Path,
        *,
        num_threads: int | None = None,
    ) -> None:
        if not model_path.is_file() or not tokens_path.is_file():
            raise FileNotFoundError("SenseVoice model or tokens file is missing")
        num_threads = num_threads or min(8, os.cpu_count() or 2)
        if num_threads <= 0:
            raise ValueError("num_threads must be positive")
        self._recognizer = sherpa_onnx.OfflineRecognizer.from_sense_voice(
            model=str(model_path),
            tokens=str(tokens_path),
            num_threads=num_threads,
            sample_rate=16_000,
            decoding_method="greedy_search",
            debug=False,
            provider="cpu",
            language="auto",
            use_itn=True,
        )
        self._lock = threading.Lock()

    @property
    def capabilities(self) -> TranscriberCapabilities:
        return TranscriberCapabilities(
            streaming=False,
            hotwords=False,
            languages=("auto", "zh", "en", "ja", "ko", "yue"),
            requires_network=False,
        )

    def is_available(self) -> bool:
        return self._recognizer is not None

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
        del revision  # The direct engine needs no IPC revision; the Job gate still applies.
        cancel_token.raise_if_cancelled()
        if language not in self.capabilities.languages:
            raise ValueError(f"unsupported SenseVoice language: {language}")
        samples = read_wav_float32(audio) if isinstance(audio, Path) else audio
        samples = np.ascontiguousarray(samples, dtype=np.float32)
        if samples.ndim != 1:
            raise ValueError("SenseVoice input must be mono")
        warnings = ["hotwords_not_supported"] if hints else []
        if not samples.size:
            return TranscriptionResult(
                job_id=job_id,
                text="",
                language=language,
                segments=(),
                warnings=(*warnings, "empty_audio"),
                engine_id=_ENGINE_ID,
                latency_ms=0,
            )

        started = time.perf_counter()
        with self._lock:
            cancel_token.raise_if_cancelled()
            stream = self._recognizer.create_stream()
            stream.accept_waveform(16_000, samples)
            self._recognizer.decode_stream(stream)
            native_result = stream.result
            raw_text = str(native_result.text)
            native_language = str(getattr(native_result, "lang", language))
        cancel_token.raise_if_cancelled()
        return TranscriptionResult(
            job_id=job_id,
            text=self._clean_engine_tags(raw_text).strip(),
            language=self._clean_engine_tags(native_language) or language,
            segments=(),
            warnings=tuple(warnings),
            engine_id=_ENGINE_ID,
            latency_ms=int(round((time.perf_counter() - started) * 1000)),
        )

    @staticmethod
    def _clean_engine_tags(text: str) -> str:
        return _TAG_PATTERN.sub("", text)
