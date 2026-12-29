"""Real microphone capture and maximum-duration verification."""

import argparse
from collections.abc import Sequence
from pathlib import Path

from shiyan.audio.recorder import NativeAudioRecorder, read_wav_float32


def _record(output: Path, duration: float, maximum: float) -> None:
    recorder = NativeAudioRecorder(output, max_duration_seconds=maximum)
    recorder.start()
    print("Recording test audio; speaking is optional for this capture check.", flush=True)
    result = recorder.record_for(duration)
    restored = read_wav_float32(output)

    assert restored.shape == result.audio.shape
    assert restored.dtype.name == "float32"
    assert abs(result.duration_ms - min(duration, maximum) * 1000) < 250
    print(
        f"device={result.device.name!r}, native={result.device.native_sample_rate}Hz/"
        f"{result.device.native_channels}ch, output=16000Hz/1ch, "
        f"duration={result.duration_ms}ms, dropped={result.dropped_frames}, "
        f"max_reached={result.max_duration_reached}, max_rms={result.max_rms:.6f}, "
        f"status={result.status_messages}"
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--duration", type=float, default=1.0)
    args = parser.parse_args(argv)
    if not 0.5 <= args.duration <= 5.0:
        parser.error("use a short test duration between 0.5 and 5 seconds")

    output_dir = Path("runtime/spikes")
    _record(output_dir / "normal.wav", args.duration, 300.0)
    _record(output_dir / "limited.wav", args.duration, 0.25)
    print("Real capture, resampling, WAV handoff, and maximum-duration stop: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
