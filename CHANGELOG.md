# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/lang/zh-CN/).

## [Unreleased]

### Planned

- LLM / Ollama 文本润色（M2）
- 连续录音队列（M2）
- 混合热键支持（M2）
- 隐私控制 / 敏感应用检测（M2）
- 自动回车（M3）
- 选区指令模式（M3）
- Profile 路由与词库（M3）
- 屏幕 OCR（M4）

## [0.1.0] - 2025-01-??

### Added — M1 MVP

- 统一应用入口 `python -m shiyan`，默认启动完整桌面应用。
- 全局热键（右 Ctrl）呼出录音，松手即开始识别。
- 非激活 HUD + 系统托盘，不抢占输入焦点。
- 本地 SenseVoice STT，纯 CPU 运行。
- 确定性文本清理（去除幻觉前缀、折叠重复标点）。
- 自动目标校验、安全粘贴、剪贴板恢复。
- SQLite 历史记录与启动恢复。
- 终端自动识别与单行保护。
- 模型下载脚本（`scripts/download_models.py`）带 SHA-256 校验。
- 配置原子读写与损坏回退（`storage/config.py`）。
- 凭据管理封装（`storage/secrets.py`），优先 Windows Credential Manager。

### Changed

- 项目从仅限 Notepad 的 M0 测试版升级为通用 MVP。
- 源码包从 `luozi` 重命名为 `shiyan`。

## [0.0.2] - 2024-12-28

### Added — M0 完成

- Notepad 原生编辑控件注入（`EM_REPLACESEL`）。
- 通用合成键盘输入和剪贴板回退路径。
- RecordingSession 与 DictationJob 分离，不可变快照。
- 异步回调校验 `job_id + revision + stage`，防迟到响应二次注入。
- 音频从开始写入临时文件，原始识别文本持久化。
- SenseVoice 独立 worker 子进程，带崩溃探测和重启机制。
- VAD（Silero）接入录音流程。

## [0.0.1] - 2024-12-27

### Added — 初始版

- 项目初始化：Python 3.13、src layout、pytest、ruff、mypy strict。
- 核心状态机与 Job 迁移图。
- 基础音频录制与 AudioSource 抽象。
- Windows 全局热键原型（`scripts/hotkey_spike.py`）。
- Notepad demo：`python -m shiyan --notepad-demo` 可完成端到端语音输入。

---

[Unreleased]: https://github.com/yourusername/shiyan/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/yourusername/shiyan/compare/v0.0.2...v0.1.0
[0.0.2]: https://github.com/yourusername/shiyan/compare/v0.0.1...v0.0.2
[0.0.1]: https://github.com/yourusername/shiyan/releases/tag/v0.0.1
