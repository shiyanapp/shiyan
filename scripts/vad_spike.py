"""Run Silero against ambient, offline short-speech, and mixed-language fixtures."""

from pathlib import Path

import numpy as np

from shiyan.audio.recorder import read_wav_float32
from shiyan.audio.vad import SileroVadAnalyzer, chunk_segments


def main() -> int:
    root = Path("runtime/spikes")
    analyzer = SileroVadAnalyzer(Path("models/vad/silero_vad.onnx"))

    ambient = analyzer.analyze(read_wav_float32(root / "normal.wav"))
    print(
        f"ambient: speech={ambient.total_speech_ms}ms, no_speech={ambient.no_speech}, "
        f"review={ambient.needs_stt_review}"
    )
    assert ambient.no_speech

    short = analyzer.analyze(read_wav_float32(root / "short-speech.wav"))
    print(
        f"short 好: speech={short.total_speech_ms}ms, segments={len(short.segments)}, "
        f"trimmed={short.trimmed_audio.shape[0] / 16_000:.3f}s, review={short.needs_stt_review}"
    )
    assert not short.no_speech
    assert short.segments
    assert 0 < short.trimmed_audio.shape[0] < 1.205 * 16_000

    long = analyzer.analyze(read_wav_float32(root / "long-speech.wav"))
    print(
        f"mixed Chinese/English: speech={long.total_speech_ms}ms, "
        f"segments={len(long.segments)}, trimmed={long.trimmed_audio.shape[0] / 16_000:.3f}s"
    )
    assert not long.no_speech
    assert len(long.segments) >= 2

    loud_non_speech = analyzer.analyze(np.full(1600, 0.1, dtype=np.float32))
    print(
        f"100ms high-energy input: speech={loud_non_speech.total_speech_ms}ms, "
        f"review={loud_non_speech.needs_stt_review}"
    )
    assert loud_non_speech.needs_stt_review
    assert not loud_non_speech.no_speech
    assert loud_non_speech.trimmed_audio.shape[0] == 1600

    over_30 = analyzer.analyze(read_wav_float32(root / "over-30-seconds.wav"))
    chunks = chunk_segments(over_30.segments)
    print(
        f"long recording: input={root / 'over-30-seconds.wav'}, "
        f"speech={over_30.total_speech_ms}ms, VAD_segments={len(over_30.segments)}, "
        f"STT_chunks={len(chunks)}"
    )
    assert read_wav_float32(root / "over-30-seconds.wav").shape[0] > 30 * 16_000
    assert len(chunks) >= 2

    print("Silence, short speech, padding, mixed speech, long chunking, and review: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
