# Third-Party Licenses

This document lists the open-source components and their licenses used by
**拾言 (Shiyan)**. Unless otherwise noted, these are runtime or development
dependencies and are not distributed as part of this repository.

---

## Models

### Silero VAD
- **Upstream:** [snakers4/silero-vad](https://github.com/snakers4/silero-vad)
- **ONNX package:** [k2-fsa/sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx)
- **License:** MIT
- **Files in use:** `vad/silero_vad.onnx`

### SenseVoice
- **Upstream:** [FunAudioLLM/SenseVoice](https://github.com/FunAudioLLM/SenseVoice)
- **ONNX package:** [csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17](https://huggingface.co/csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17)
- **License:** Apache-2.0 (verify upstream model license before redistribution)
- **Files in use:**
  - `sensevoice-small/model.int8.onnx`
  - `sensevoice-small/tokens.txt`

> **Note:** Model files are downloaded at install time and are **not** included
> in this repository. See `scripts/download_models.py` for download sources,
> pinned versions, and SHA-256 checksums. Redistribution of model files may be
> subject to additional upstream terms.

---

## Python Dependencies

The following packages are referenced in `pyproject.toml` and are installed via
`pip` into the user environment.

| Package | License | Purpose |
|---------|---------|---------|
| **PySide6** (Qt for Python) | LGPL-3.0-only **OR** GPL-2.0-only **OR** GPL-3.0-only | GUI framework (HUD, system tray, settings) |
| **sherpa-onnx** | Apache-2.0 | STT inference engine |
| **numpy** | BSD-3-Clause | Array computing |
| **sounddevice** | MIT | Audio device I/O |
| **soxr** | LGPL-2.1-or-later | High-quality audio resampling |
| **psutil** | BSD-3-Clause | Process and system monitoring |
| **uiautomation** | Apache-2.0 | Windows UI Automation |
| **keyring** | MIT | Credential storage (Windows Credential Manager) |
| **platformdirs** | MIT | Platform-specific user directories |
| **comtypes** | MIT | Pure Python COM package |
| **winrt-runtime** | MIT | WinRT projection runtime |
| **httpx** | BSD-3-Clause | HTTP client (optional `cloud` extra) |
| **faster-whisper** | MIT | GPU whisper backend (optional `gpu` extra) |

---

## Development Dependencies

| Package | License | Purpose |
|---------|---------|---------|
| **pytest** | MIT | Testing framework |
| **pytest-cov** | MIT | Coverage reporting |
| **mypy** | MIT | Static type checking |
| **ruff** | MIT | Linter and code formatter |

---

## Qt License Obligations

拾言 uses **PySide6**, which is provided under the
**LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only** tri-license.

If you distribute a compiled / bundled version of 拾言 that includes PySide6
binaries, you must comply with the license terms you choose. For most users,
choosing the **LGPL-3.0-only** path requires that recipients can relink against
modified Qt libraries. Please consult the
[Qt Licensing](https://www.qt.io/licensing/) page for details.

---

## Disclaimer

This list is provided for informational purposes. The 拾言 authors are not the
authors of the third-party packages listed above. Please refer to the original
source repositories for the full license texts and any redistribution
conditions.
