<h1 align="center">
  <strong style="font-size: 2em;">拾言</strong>
</h1>

<h1 align="center">Scripta</h1>

<p align="center">
  <em>Words worth keeping.</em>
</p>

<p align="center">
  An open-source, local-first voice input tool for Windows.
</p>

---

## 关于拾言

拾言（Scripta）是一个由个人兴趣驱动的开源项目。

没有商业化目标，也没有什么利益驱动。只是想借着 AI 浪潮，尝试把一些有趣的想法变成真正能用的东西。

所以，拾言就这样开始了。从一个简单的语音输入想法出发，慢慢探索本地语音识别、Windows 桌面交互，以及更多可能性。

**Build something interesting. Learn something new. Have fun along the way.**

这就是拾言目前最简单的初衷。

---

## 项目简介

拾言是一款面向 Windows 的隐私可控、本地优先语音输入工具。

它希望让语音输入像键盘输入一样自然：通过全局快捷键随时开始口述，将语音转换为文字，并在安全校验后注入当前目标窗口。

项目关注三个方向：

- **Local-first**：优先使用本地语音识别，尽可能减少对云端服务的依赖。
- **Privacy-conscious**：重视用户数据、录音和识别内容的隐私保护。
- **Extensible**：采用模块化设计，为后续接入不同语音识别引擎、文本处理能力和使用场景留出空间。

目前重点支持中文语音输入，并为中英文混合输入及后续扩展持续探索。

## 当前状态：M1 MVP（纯本地语音转文字）

<badge color="success">M1 已完成</badge>

M1 已实现统一应用入口，默认启动为完整桌面应用，不再是仅限 Notepad 的测试版本。

**M1 已实现的能力：**

- 全局热键（右 Ctrl）呼出录音，松手即开始识别
- 非激活 HUD + 系统托盘，不抢占输入焦点
- 本地 SenseVoice STT，纯 CPU 运行
- 确定性文本清理（去除幻觉前缀、折叠重复标点）
- 自动目标校验、安全粘贴、剪贴板恢复
- SQLite 历史记录与启动恢复
- 终端自动识别与单行保护

**M1 暂不包含的能力：**

| 功能                    | 计划版本 |
| ----------------------- | -------- |
| LLM / Ollama 文本润色   | M2       |
| 连续录音队列            | M2       |
| 混合热键                | M2       |
| 隐私控制 / 敏感应用检测 | M2       |
| 自动回车                | M3       |
| 选区指令模式            | M3       |
| Profile 路由与词库      | M3       |
| 屏幕 OCR                | M4       |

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

模型使用固定来源、版本和 SHA256 校验，不纳入 Git 仓库。

### 3. 启动应用

**默认应用入口：**

```powershell
python -m shiyan
```

首次启动会创建用户数据目录：

```text
%LOCALAPPDATA%\Shiyan
```

可以通过 `SHIYAN_DATA_DIR` 环境变量覆盖该目录。用户数据包括配置、历史数据库、录音和日志。

**基本用法：**

1. 打开目标窗口，例如记事本、VS Code、Chrome 或微信。
2. 按住 **右 Ctrl** 开始说话。
3. 松开按键，应用自动完成语音识别。
4. 通过目标校验后，识别结果会注入目标窗口；若目标不满足安全条件，则保存到历史记录，等待用户处理。
5. 右键系统托盘图标，可以查看历史、复制最近结果或退出应用。

目标窗口的输入兼容性取决于具体应用和控件。应用会优先采用经过校验的注入路径；无法安全注入时，不会强行覆盖目标内容。

**独立测试入口（保留用于开发和验证）：**

```powershell
python -m shiyan --notepad-demo   # 仅限记事本的 M0 测试版
python -m shiyan --recorder-demo  # 仅录音，不接 STT
python -m shiyan --injector-demo  # 仅注入固定字符串
```

### 4. 使用隔离测试目录

开发和测试时，可以将用户数据隔离到项目目录：

```powershell
$env:SHIYAN_DATA_DIR = "$PWD\runtime\dev-data"
python -m shiyan
Remove-Item Env:\SHIYAN_DATA_DIR
```

---

## 开发质量检查

运行以下命令进行代码质量检查：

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