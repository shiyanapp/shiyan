"""SenseVoice warm/cold latency and output-quality baseline on generated fixtures."""

import argparse
import json
import math
import platform
import statistics
import sys
import time
import winreg
from collections.abc import Sequence
from pathlib import Path
from uuid import uuid4

import numpy as np
import psutil

from shiyan.audio.recorder import read_wav_float32
from shiyan.stt.base import CancellationToken, TranscriptionCancelledError
from shiyan.stt.sensevoice import SenseVoiceTranscriber


def _cpu_name() -> str:
    try:
        key = winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
        )
        with key:
            return str(winreg.QueryValueEx(key, "ProcessorNameString")[0])
    except OSError:
        return platform.processor()


def _transcribe(engine: SenseVoiceTranscriber, audio: np.ndarray | Path) -> object:
    return engine.transcribe(
        audio,
        language="auto",
        hints=(),
        job_id=uuid4(),
        cancel_token=CancellationToken(),
    )


def _p95(values: list[int]) -> int:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, math.ceil(0.95 * len(ordered)) - 1)]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--threads", type=int, default=2)
    args = parser.parse_args(argv)
    if args.runs < 3:
        parser.error("use at least 3 runs for an exploratory P50/P95 baseline")
    if args.threads <= 0:
        parser.error("--threads must be positive")
    sys.stdout.reconfigure(encoding="utf-8")

    process = psutil.Process()
    rss_before = process.memory_info().rss
    started = time.perf_counter()
    engine = SenseVoiceTranscriber(
        Path("models/sensevoice-small/model.int8.onnx"),
        Path("models/sensevoice-small/tokens.txt"),
        num_threads=args.threads,
    )
    load_ms = round((time.perf_counter() - started) * 1000)
    rss_after = process.memory_info().rss

    root = Path("runtime/spikes")
    warmup = _transcribe(engine, root / "short-speech.wav")
    mixed = _transcribe(engine, root / "long-speech.wav")
    ambient = _transcribe(engine, root / "normal.wav")
    empty = _transcribe(engine, np.empty(0, dtype=np.float32))

    assert warmup.text
    assert mixed.text
    assert "<|" not in mixed.text
    assert empty.text == ""
    assert "empty_audio" in empty.warnings

    cancelled = CancellationToken()
    cancelled.cancel()
    try:
        engine.transcribe(
            np.zeros(1600, dtype=np.float32),
            language="auto",
            hints=(),
            job_id=uuid4(),
            cancel_token=cancelled,
        )
    except TranscriptionCancelledError:
        pass
    else:
        raise AssertionError("cancelled transcription was not rejected")

    print(f"Load: {load_ms}ms; warmup: {warmup.latency_ms}ms")
    print(f"Warmup text: {warmup.text!r}")
    print(f"Mixed text: {mixed.text!r}")
    print(f"Ambient direct-STT text (normally gated by VAD): {ambient.text!r}")
    print(f"Mixed inference: {mixed.latency_ms}ms; empty audio and cancellation: OK")

    source = read_wav_float32(root / "over-30-seconds.wav")
    benchmark: dict[str, object] = {}
    for seconds in (5, 15, 30):
        audio = source[: seconds * 16_000].copy()
        latencies: list[int] = []
        last_text = ""
        for _ in range(args.runs):
            result = _transcribe(engine, audio)
            latencies.append(result.latency_ms)
            last_text = result.text
        p50 = int(round(statistics.median(latencies)))
        p95 = _p95(latencies)
        benchmark[str(seconds)] = {
            "runs_ms": latencies,
            "p50_ms": p50,
            "p95_ms": p95,
            "last_text": last_text,
        }
        print(f"{seconds}s STT: runs={latencies}, P50={p50}ms, P95={p95}ms")

    manifest = json.loads(Path("models/manifest.json").read_text(encoding="utf-8"))
    report = {
        "hardware": {
            "cpu": _cpu_name(),
            "logical_cpus": psutil.cpu_count(logical=True),
            "physical_cpus": psutil.cpu_count(logical=False),
            "memory_bytes": psutil.virtual_memory().total,
            "platform": platform.platform(),
            "python": sys.version,
        },
        "engine": "sensevoice-small-int8",
        "sherpa_onnx": "2.0.4",
        "num_threads": args.threads,
        "model_sha256": manifest["models"]["sensevoice-small-int8"]["sha256"],
        "load_ms": load_ms,
        "warmup_ms": warmup.latency_ms,
        "rss_before_load": rss_before,
        "rss_after_load": rss_after,
        "mixed_text": mixed.text,
        "ambient_direct_stt_text": ambient.text,
        "benchmark_note": "Exploratory nearest-rank P95; freeze production targets after more M1 runs.",
        "benchmark": benchmark,
    }
    report_path = root / f"stt_benchmark_t{args.threads}.json"
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Report: {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
