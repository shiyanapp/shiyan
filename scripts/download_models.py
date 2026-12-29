"""Download pinned upstream model files with atomic writes and a SHA256 manifest."""

import argparse
import hashlib
import json
import urllib.request
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

_USER_AGENT = "Shiyan-Model-Setup/0.1"
_BUFFER_BYTES = 1024 * 1024


@dataclass(frozen=True, slots=True)
class ModelFile:
    key: str
    group: str
    version: str
    relative_path: str
    url: str
    sha256: str
    license_note: str


_FILES = (
    ModelFile(
        key="silero-vad",
        group="vad",
        version="sherpa-onnx-asr-models-silero-vad",
        relative_path="vad/silero_vad.onnx",
        url="https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/silero_vad.onnx",
        sha256="9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6",
        license_note="Silero VAD upstream MIT; verify redistribution terms before release",
    ),
    ModelFile(
        key="sensevoice-small-int8",
        group="sensevoice",
        version="2024-07-17",
        relative_path="sensevoice-small/model.int8.onnx",
        url="https://huggingface.co/csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17/resolve/main/model.int8.onnx",
        sha256="c71f0ce00bec95b07744e116345e33d8cbbe08cef896382cf907bf4b51a2cd51",
        license_note="Verify SenseVoice and sherpa-onnx upstream model licenses before release",
    ),
    ModelFile(
        key="sensevoice-small-tokens",
        group="sensevoice",
        version="2024-07-17",
        relative_path="sensevoice-small/tokens.txt",
        url="https://huggingface.co/csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17/resolve/main/tokens.txt",
        sha256="f449eb28dc567533d7fa59be34e2abca8784f771850c78a47fb731a31429a1dc",
        license_note="Verify SenseVoice and sherpa-onnx upstream model licenses before release",
    ),
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        while chunk := file.read(_BUFFER_BYTES):
            digest.update(chunk)
    return digest.hexdigest()


def _load_manifest(root: Path) -> dict[str, object]:
    path = root / "manifest.json"
    if not path.exists():
        return {"models": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("models"), dict):
        raise ValueError(f"invalid model manifest: {path}")
    return data


def _download(spec: ModelFile, root: Path, *, force: bool = False) -> dict[str, str]:
    manifest = _load_manifest(root)
    models = manifest["models"]
    assert isinstance(models, dict)
    destination = root / spec.relative_path
    previous = models.get(spec.key)
    if destination.exists() and not force and isinstance(previous, dict):
        expected = previous.get("sha256")
        if isinstance(expected, str) and _sha256(destination) == expected:
            print(f"Verified existing {spec.key}: {destination}")
            return previous
    elif destination.exists() and not force:
        raise RuntimeError(f"untracked existing model file; verify or use --force: {destination}")

    destination.parent.mkdir(parents=True, exist_ok=True)
    partial = destination.with_suffix(destination.suffix + ".part")
    digest = hashlib.sha256()
    request = urllib.request.Request(spec.url, headers={"User-Agent": _USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=60) as response, partial.open("wb") as file:
            while chunk := response.read(_BUFFER_BYTES):
                digest.update(chunk)
                file.write(chunk)
        actual_hash = digest.hexdigest()
        if actual_hash != spec.sha256:
            raise RuntimeError(
                f"SHA256 mismatch for {spec.key}: expected {spec.sha256}, got {actual_hash}"
            )
        partial.replace(destination)
    finally:
        partial.unlink(missing_ok=True)

    entry = {
        "version": spec.version,
        "url": spec.url,
        "path": spec.relative_path,
        "sha256": actual_hash,
        "bytes": str(destination.stat().st_size),
        "license_note": spec.license_note,
    }
    models[spec.key] = entry
    manifest_path = root / "manifest.json"
    manifest_partial = root / "manifest.json.part"
    manifest_partial.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    manifest_partial.replace(manifest_path)
    print(f"Downloaded {spec.key}: {destination} ({entry['bytes']} bytes)")
    print(f"SHA256 {entry['sha256']}")
    return entry


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", choices=["vad", "sensevoice", "all"], default="vad")
    parser.add_argument("--root", type=Path, default=Path("models"))
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)

    selected = [
        spec
        for spec in _FILES
        if args.model == "all" or spec.group == args.model or spec.group == "all"
    ]
    for spec in selected:
        _download(spec, args.root, force=args.force)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
