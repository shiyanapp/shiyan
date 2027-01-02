<p align="center">
  <img src="assets/branding/shiyan-horizontal-light.svg" alt="拾言 Scripta" width="420">
</p>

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

## 当前状态：M2 核心体验已完成

当前版本：**0.2.0-beta.1**

拾言已经具备完整的本地语音输入主链路，并支持连续录音、热键自定义、历史管理和可配置的桌面交互。当前版本采用统一的宣纸品牌视觉，提供可直接使用的 Windows 分发版。

**当前已实现的能力：**

- **本地语音识别**：SenseVoice-Small INT8 + Silero VAD，纯 CPU 离线运行
- **两种录音方式**：按住热键 Push-to-Talk；快速双击进入 Toggle，再次单击结束
- **热键自定义**：右 Ctrl、左 Ctrl、Caps Lock、Alt、Shift、F13-F20，可在设置窗口修改
- **连续录音队列**：默认最多 3 个未完成任务，可在设置中调整；先进先出，队列满时在录音前拦截
- **宣纸磨砂 HUD**：44px 自然宽度胶囊、SVG 毛笔和状态律动声波；Idle/Recording 默认紧凑，鼠标 Hover 向左缘不动向右展开，不抢占输入焦点
- **应用单实例**：重复启动 EXE 或开发入口不会创建多个 HUD、托盘和全局热键
- **宣纸卡片设置**：热键、队列容量、录音时长、历史保留和严格离线选项，保存后热重载；录音到期自动结束，历史开关和保留策略真实生效
- **历史与性能面板**：搜索、复制、删除、清空、保留策略，以及 STT/E2E P50/P95 统计
- **安全文本注入**：目标校验、剪贴板恢复、终端单行保护；失败时保留文本并等待用户处理
- **SQLite 持久化**：历史记录、有序迁移、原始文本保存和启动恢复

**后续规划：**

| 功能 | 计划版本 |
| ---- | -------- |
| Ollama 本地润色与严格离线增强 | M3 |
| Audio Ducking、云端分级授权与敏感场景 | M3 |
| Profile 路由、词库、选区指令模式 | M4 |
| 受限自动回车 | M4 |
| 屏幕 OCR、URL 匹配、faster-whisper、安装包 | M5 |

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
2. 使用默认 **右 Ctrl**，或在「设置」中选择其他热键：
   - **Push-to-Talk**：按住热键说话，松开后自动识别。
   - **Toggle**：快速双击热键开始免提录音，再单击一次结束。
3. 录音中按 **Esc** 可取消，不会创建识别任务。
4. 通过目标校验后，识别结果会注入目标窗口；若目标不满足安全条件，则保存到历史记录，等待用户处理。
5. 空闲和录音时 HUD 默认保持紧凑；鼠标 Hover 后向右展开完整提示。
6. 右键系统托盘图标，可以打开设置、查看历史、复制最近结果或退出应用。

重复启动应用不会打开第二个实例。目标窗口的输入兼容性取决于具体应用和控件；无法安全注入时，不会强行覆盖目标内容。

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

## 构建 Windows 分发版

当前使用 **PyInstaller onedir + windowed** 构建，生成免安装文件夹版本。请在 Windows 10/11 x64 和项目 `.venv` 中执行。

### 1. 安装构建依赖

先完成「快速开始」中的依赖安装和模型下载，再安装 PyInstaller：

```powershell
.\.venv\Scripts\python.exe -m pip install pyinstaller
```

### 2. 执行构建

```powershell
.\.venv\Scripts\python.exe scripts\build.py
```

构建脚本会清理旧的 `build/` 和 `dist/`，然后生成：

```text
dist\Shiyan\
├── Shiyan.exe
├── 启动拾言.bat
├── download_models.py
├── models\
└── _internal\
```

### 3. 将模型放入分发目录

构建脚本**不会自动复制模型文件**。开发机验证或制作免安装包时，将已下载的模型复制到 EXE 同级目录：

```powershell
Copy-Item -Recurse -Force .\models\* .\dist\Shiyan\models\
```

最终应至少包含：

```text
dist\Shiyan\models\
├── vad\
│   └── silero_vad.onnx
└── sensevoice-small\
    ├── model.int8.onnx
    └── tokens.txt
```

将整个 `dist\Shiyan` 文件夹复制到其他 Windows x64 机器后，目标机器无需安装 Python，直接运行 `Shiyan.exe` 即可。首次启动前请确认模型文件已放置完整，并允许桌面应用访问麦克风。

> 当前分发形式是免安装文件夹，不包含安装向导、自动升级或模型自动下载；这些能力将在后续发布里程碑中完善。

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
- `audio`：需要真实音频设备的测试
- `manual`：需要人工执行的验收项目