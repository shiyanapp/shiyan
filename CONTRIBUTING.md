# Contributing to 拾言 (Shiyan)

感谢你对 拾言 的兴趣！这是一个由个人兴趣驱动的开源项目，目标是让语音输入在 Windows 上像键盘输入一样自然。

## 项目定位

- **Local-first**：优先本地语音识别，减少对云端服务的依赖。
- **Privacy-conscious**：用户数据、录音和识别内容的隐私保护是第一优先级。
- **Windows-only**：目前仅支持 Windows 10/11 x64，因为涉及大量平台原生交互（热键、剪贴板、UIA 注入等）。

> 当前状态：**M1 MVP（纯本地语音转文字）已完成**。M2+ 的功能路线图见 `README.md`。

---

## 如何参与

### 报告问题

在提交 Issue 前，请先搜索是否已有重复报告。一个良好的 Bug Report 应包含：

- **环境**：Windows 版本、Python 版本、拾言版本（或 commit hash）
- **复现步骤**：最小可复现的操作序列
- **预期行为** vs **实际行为**
- **日志**：`%LOCALAPPDATA%\Shiyan\logs\` 下的相关日志（**请脱敏，不要上传包含个人隐私或密钥的日志**）

### 提交功能建议

欢迎讨论，但请注意：
- 项目当前优先修复 M1 已知阻塞（见 `docs/issues.md`），而非无限扩展功能。
- 涉及云端传输、录音长期归档、屏幕 OCR 等敏感功能，默认必须可关闭，且需单独授权。

---

## 开发环境

### 前置要求

- Windows 10/11 x64
- Python 3.13 x64
- 麦克风（用于手动测试）

### 初始化

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip setuptools wheel
python -m pip install -e ".[dev,ui,windows,stt]"
```

### 下载模型

```powershell
python scripts/download_models.py --model all
```

模型文件使用固定来源、版本和 SHA-256 校验，**不纳入 Git 仓库**。

### 隔离测试数据（可选）

```powershell
$env:SHIYAN_DATA_DIR = "$PWD\runtime\dev-data"
python -m shiyan
```

---

## 代码规范

### 质量检查

提交前请确保以下检查全部通过：

```powershell
python -m ruff check src tests
python -m ruff format --check src tests
python -m mypy src/shiyan
python -m pytest -q
python -m pip check
```

### 类型标注

- 使用 Python 3.13 语法，**必须**带有明确的类型标注。
- `mypy --strict` 必须零错误。
- 不可变数据类优先使用 `@dataclass(frozen=True, slots=True)`。

### 代码风格

- 由 **Ruff** 统一管理导入排序和代码格式。
- 行长度限制：**100** 字符。
- 不为消错而全局放宽 lint/type 规则。

---

## 架构边界

修改代码时，请遵守以下模块边界：

| 模块 | 职责 | 禁止 |
|------|------|------|
| `core/` | RecordingSession、DictationJob、状态机、不可变快照 | 不得导入 Qt |
| `audio/` | AudioSource、录音、AudioArtifact、VAD | 不得导入 STT/LLM |
| `stt/` | STT 抽象、SenseVoice、独立推理子进程 | — |
| `context/` | 窗口、焦点、UIA、Notepad 目标和隐私 | — |
| `platform_win/` | 键盘钩子、修饰键、剪贴板和各注入适配器 | — |
| `pipeline/` | 替换、Prompt、LLM、后处理和 Profile 路由 | — |
| `storage/` | 配置、历史、恢复、凭据 | API Key 不得写入 JSON/源码/日志 |
| `ui/` | HUD、托盘、demo；跨线程更新只用 Qt Signal | 不得直接执行 STT、设备 IO 或长等待 |
| `scripts/` | 显式下载、Spike 和兼容性验证 | 不是正式产品入口 |

---

## 测试要求

- **单元测试**：使用确定性 PCM、MockAudioSource、假时钟和伪造目标，不依赖 STT 或声卡。
- **集成测试**：使用隔离创建的目标进程和明确测试文档。
- **真实设备测试**：手动执行，记录于 `tests/manual/`。

pytest markers：

- `integration`：真实操作系统组件集成测试
- `win32`：只能在 Windows 上运行的测试
- `audio`：需要真实音频设备的测试
- `manual`：默认不收集的手工检查

---

## 提交规范

### Commit Message

推荐格式（非强制，但有助于生成 CHANGELOG）：

```
<type>(<scope>): <subject>

<body>
```

常用 type：
- `feat`：新功能
- `fix`：Bug 修复
- `docs`：文档变更
- `style`：代码格式（不影响功能）
- `refactor`：重构
- `test`：测试相关
- `chore`：构建、依赖、工具链

示例：

```
fix(injector): resolve clipboard sequence race on rapid hotkey presses

When the user presses the hotkey twice in <100ms, the second
injection could read the clipboard snapshot from the first job.
Now each job holds its own snapshot token.
```

### Pull Request

1. 一个 PR 只做一件事，不要 bundled 无关改动。
2. 确保 CI（如有）或本地质量检查通过。
3. 如涉及架构变更，请在 PR 描述中说明对模块边界的影响。

---

## 隐私与安全红线

以下规则不可违反：

- **API Key** 只能进入 Windows Credential Manager / DPAPI / keyring，**不写 JSON、源码或日志**。
- **日志不得记录**完整转录、选区、OCR 或密钥。
- **默认本地处理**；云端音频、识别文本、选区、OCR 分别授权。
- 模型、历史、录音和运行时产物均按 `.gitignore` 处理，**不得提交 Git**。

---

## 获取帮助

- 技术设计问题：先阅读 `docs/design.md`（v3.1）
- 已知故障：查阅 `docs/issues.md`
- 验证状态：查阅 `docs/m0-validation.md`、`docs/m1-validation.md`

---

再次感谢你的贡献！
