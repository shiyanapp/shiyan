# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/lang/zh-CN/).

## [Unreleased]

### Planned — M3 严格离线与本地润色

- Ollama 本地润色（Stage 2）
- 严格离线开关
- Audio Ducking
- 云端分级授权与敏感场景检测
- 自动回车（M4）
- 选区指令模式（M4）
- Profile 路由与词库（M4）
- 屏幕 OCR（M5）
- 设置界面扩展（M5）

## [0.2.0] - 2026-01-XX

### Added — M2 核心体验

- **混合热键**：Push-to-Talk（长按）与 Toggle（短按）双模式，300ms 阈值自动区分。
- **热键自定义**：支持右 Ctrl / 左 Ctrl / Caps Lock / 左右 Alt / 左右 Shift / F13-F20，适配无右 Ctrl 的紧凑键盘。
- **连续录音队列**：录音会话与处理队列分离，最多 3 个未完成任务，FIFO 顺序，队列满时录音前拦截并提示。
- **HUD 状态管理**：HUDController 状态聚合，Processing 自动流转，Success 短暂反馈（1.2s）自动恢复，Blocking 持续状态与容量恢复自动解除。
- **设置窗口**：热键选择、队列容量、录音时长上限、历史保留策略、严格离线开关；配置热重载无需重启。
- **历史管理面板**：搜索、复制、删除、清空、按保留策略清理；底部实时 P50/P95 延迟统计。
- **性能指标**：STT 延迟和端到端延迟记录到 SQLite，支持 P50/P95 统计。

### Changed

- HUD 视觉重构：彩色状态胶囊、圆形徽章、状态图标（🎙️ 录音 / 🪶 空闲 / ✓ 成功 / ⚠️ 阻塞 / ⏳ 处理中）。
- 录音时长显示从硬编码改为 ViewModel 驱动，避免周期刷新覆盖。
- 队列终态任务（SUCCEEDED/FAILED/NO_SPEECH）自动清理，不再占用容量。

### Fixed

- 修复 Timer 跨线程问题：所有 HUD 更新通过 Signal 投递到 Qt 主线程。
- 修复 Toggle 模式 HUD 提示不显示的问题。
- 修复录音时长被周期刷新覆盖导致始终显示 0.0s 的问题。
- 修复队列数字只增不减的问题。

## [0.1.0-alpha] - 2026-12-30

## [0.1.0-alpha] - 2026-12-30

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

## [0.0.2] - 2026-12-28

### Added — M0 完成

- Notepad 原生编辑控件注入（`EM_REPLACESEL`）。
- 通用合成键盘输入和剪贴板回退路径。
- RecordingSession 与 DictationJob 分离，不可变快照。
- 异步回调校验 `job_id + revision + stage`，防迟到响应二次注入。
- 音频从开始写入临时文件，原始识别文本持久化。
- SenseVoice 独立 worker 子进程，带崩溃探测和重启机制。
- VAD（Silero）接入录音流程。

## [0.0.1] - 2026-12-27

### Added — 初始版

- 项目初始化：Python 3.13、src layout、pytest、ruff、mypy strict。
- 核心状态机与 Job 迁移图。
- 基础音频录制与 AudioSource 抽象。
- Windows 全局热键原型（`scripts/hotkey_spike.py`）。
- Notepad demo：`python -m shiyan --notepad-demo` 可完成端到端语音输入。

