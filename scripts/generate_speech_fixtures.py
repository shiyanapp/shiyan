"""Generate repeatable offline speech fixtures with Windows System.Speech."""

import subprocess
from pathlib import Path

_FIXTURES = {
    "short-speech": "好",
    "long-speech": "你好，这是拾言的语音活动检测测试。测试中文和 English 混合输入。",
    "over-30-seconds": " ".join(["拾言长录音测试，包含中文和 English 混合语音。"] * 6),
}


def main() -> int:
    root = Path("runtime/spikes").resolve()
    root.mkdir(parents=True, exist_ok=True)
    for name, text in _FIXTURES.items():
        path = root / f"{name}.wav"
        command = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "$f = [System.Speech.AudioFormat.SpeechAudioFormatInfo]::new(16000, "
            "[System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, "
            "[System.Speech.AudioFormat.AudioChannel]::Mono); "
            f"$s.SetOutputToWaveFile('{path}', $f); "
            f"$s.Speak('{text}'); $s.Dispose();"
        )
        subprocess.run(["powershell.exe", "-NoProfile", "-Command", command], check=True)
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
