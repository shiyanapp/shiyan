# 拾言（Shiyan）

面向 Windows 的隐私可控、本地优先语音输入工具。

- [技术设计 v3.1](docs/design.md)
- [实施任务与实时状态](docs/tasks.md)
- [M0 技术验证报告](docs/m0-validation.md)
- [M1 MVP 手工验收清单](tests/manual/m1-acceptance.md)
- [故障与代码映射清单](docs/issues.md)

## 当前状态：M1 MVP（纯本地语音转文字）

M1 已实现**生产级统一入口**，默认启动为完整应用，不再是仅限 Notepad 的测试版。

**M1 能力：**
- 全局热键（右 Ctrl）呼出录音，松手即识别
- 非激活 HUD + 系统托盘，不抢占输入焦点
- 本地 SenseVoice STT，纯 CPU 运行
- 确定性文本清理（去除幻觉前缀、折叠重复标点）
- 自动目标校验、安全粘贴、剪贴板恢复
- SQLite 历史记录与启动恢复
- 终端自动识别与单行保护

**M1 不做的事（移到后续版本）：**
- LLM/Ollama 润色（M2）
- 连续录音队列（M2）
- 混合热键（M2）
- 隐私控制/敏感应用检测（M2）
- 自动回车（M3）
- 选区指令模式（M3）
- Profile 路由与词库（M3）
- 屏幕 OCR（M4）

---

## 快速开始

### 1. 环境准备

- Windows 10/11 x64
- Python 3.13 x64
- 麦克风

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip setuptools wheel
python -m pip install -e ".[dev,ui,windows,stt]"
```

### 2. 下载模型

```powershell
python scripts/download_models.py --model all
```

模型固定来源、版本和 SHA256，不入 Git。

### 3. 启动应用

**生产入口（默认）：**

```powershell
python -m shiyan
```

首次启动会创建用户数据目录 `%LOCALAPPDATA%\Shiyan`（可通过 `SHIYAN_DATA_DIR` 覆盖），包含配置、历史数据库、录音和日志。

**用法：**
1. 打开任意目标窗口（记事本、VS Code、Chrome、微信等）。
2. 按住 **右 Ctrl** 说话，松手即开始识别。
3. 识别结果自动注入目标窗口；若目标不安全则进入历史等待用户处理。
4. 右键系统托盘图标可查看历史、复制最近结果或退出。

**测试入口（保留，用于独立验证）：**

```powershell
python -m shiyan --notepad-demo   # 仅限记事本的 M0 测试版
python -m shiyan --recorder-demo  # 仅录音，不接 STT
python -m shiyan --injector-demo  # 仅注入固定字符串
```

### 4. 隔离测试目录

```powershell
$env:SHIYAN_DATA_DIR = "$PWD\runtime\dev-data"
python -m shiyan
Remove-Item Env:\SHIYAN_DATA_DIR
```

---

## 开发质量检查

```powershell
python -m ruff check src tests
python -m ruff format --check src tests
python -m mypy src/shiyan
python -m pytest -q
python -m pip check
```

pytest markers：

- `integration`：真实操作系统组件集成测试
- `win32`：只能在 Windows 上运行的测试
- `audio`：需要真实音频设备
- `manual`：不自动执行的手工检查，步骤记录在 `tests/manual/`

---

## 安全与隐私规则

- **API Key** 不得写入 `pyproject.toml`、JSON、源码、日志或 Git。凭据通过 Windows Credential Manager 管理（`keyring`），不可用时回退内存存储。
- **日志脱敏**：默认日志不记录完整识别文本、选区内容、OCR 结果或剪贴板片段；仅记录长度、状态、延迟和进程名。
- **终端安全**：在终端中自动合并多行为单行，绝不自动回车。
- **失败回退**：目标校验失败、焦点变化或注入异常时，结果进入 `WAITING_FOR_USER` 状态，可从历史复制。

---

## 已知限制

| 限制 | 说明 | 计划版本 |
|------|------|----------|
| 无润色 | M1 仅做语音转文字，不做 LLM/Ollama 语义增强 | M2 |
| 单任务 | 每次仅处理一个录音，无连续队列 | M2 |
| 简单热键 | 仅支持右 Ctrl，不支持混合热键 | M2 |
| 无隐私控制面板 | 敏感应用检测、密码框识别待完善 | M2 |
| 无自动回车 | 所有场景默认禁用 | M3 |
| 无选区指令 | 不支持"选中这段文字并替换" | M3 |
| 无 Profile 路由 | 所有场景使用同一配置 | M3 |
| 无词库替换 | 仅基础确定性清理规则 | M3 |
| 无屏幕 OCR | 不使用屏幕内容辅助识别 | M4 |
| 通用合成输入限制 | Qt/Tk 等框架不接受 `SendInput` 字符；已回退剪贴板路径 | 已知平台限制 |

---

## 项目结构

```text
src/shiyan/
├── app.py                  # CLI 入口与路由
├── core/                   # 编排层（Qt 无关）
│   ├── coordinator.py      # 录音状态机
│   ├── models.py           # DictationJob、TargetSnapshot 等
│   └── events.py           # 核心事件
├── audio/                  # 音频采集与 WAV 持久化
│   ├── source.py           # AudioSource 抽象
│   ├── session.py          # AudioRecordingSession
│   ├── artifact.py         # AudioArtifact 校验
│   └── vad.py              # Silero VAD 门控
├── stt/                    # STT 引擎与 IPC
│   ├── base.py             # 异步接口协议
│   ├── worker.py           # SenseVoice 子进程 worker
│   └── sensevoice.py       # 本地推理封装
├── pipeline/               # 文本处理管线
│   └── cleaner.py          # Stage 1/3 确定性清理（M1）
├── platform_win/           # Windows 平台能力
│   ├── hotkey.py           # 低层键盘钩子
│   ├── clipboard.py        # 串行剪贴板管理
│   ├── injector.py         # EM_REPLACESEL 注入
│   ├── production_injector.py  # 生产注入器（路径选择+安全）
│   ├── terminal.py         # 终端检测与安全
│   ├── focus.py            # 焦点校验
│   └── dpi.py              # DPI 感知
├── storage/                # 持久化
│   ├── config.py           # 配置加载/校验/原子写入
│   ├── history.py          # SQLite + WAL + 迁移
│   ├── recovery.py         # 启动恢复扫描
│   ├── secrets.py          # 凭据存储（keyring）
│   ├── paths.py            # 用户数据目录
│   └── logging_setup.py    # 滚动日志与脱敏
├── ui/                     # Qt UI
│   ├── main_app.py         # ShiyanApp 生产入口
│   ├── hud.py              # 非激活悬浮窗
│   ├── notepad_demo.py     # M0 Notepad 测试版
│   ├── recorder_demo.py    # 仅录音测试
│   └── injector_demo.py    # 仅注入测试
└── context/                # 上下文采集
    ├── window.py           # 窗口焦点/进程/校验
    └── notepad.py          # Notepad 专用目标
```

---

## 版本与里程碑

| 里程碑 | 状态 | 关键交付 |
|--------|------|----------|
| M0 技术验证 | ✅ 完成 | 录音、VAD、STT、注入、HUD、端到端链路 |
| M1 MVP | ✅ 完成 | 统一入口、历史记录、文本清理、终端识别、手工验收通过 |
| M2 核心体验 | 计划中 | 连续队列、混合热键、LLM/Ollama、隐私控制、波形 HUD |
| M3 场景与词库 | 计划中 | Profile 路由、词库替换、选区指令、自动回车 |
| M4 完善与发布 | 计划中 | OCR、设置界面、faster-whisper、安装包 |
