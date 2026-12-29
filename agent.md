# 拾言（Shiyan）开发 Agent 指南

本文件是根目录的统一开发约定。任何 coding agent 在本仓库工作时，先阅读本文件，再按任务阅读对应设计、故障和验证记录。

## 1. 项目与当前状态

拾言是 Windows 10/11 x64 上的本地优先语音输入工具，目标是全局热键录音、VAD、STT、可选上下文增强和安全文本注入。

当前真实状态：

- Python 工程、核心 Job/热键状态机、真实录音、VAD、SenseVoice 和 Notepad 原生注入已建立。
- `python -m shiyan --notepad-demo` 是**仅支持 Notepad 的受限测试版**，用户已实测真实语音可识别并输入。
- 通用 MVP 尚未完成，M0 仍有阻塞，不能声称支持 Chrome、VS Code、终端或所有 Windows 应用。
- 通用合成键盘输入和 STT worker 崩溃自动重启仍有已确认问题。
- 当前测试版使用 JSONL 保存恢复信息，不是正式 SQLite 历史系统。

权威文档：

1. `docs/design.md`：当前设计与架构（v3.1）。
2. `docs/tasks.md`：任务状态和下一步。
3. `docs/issues.md`：故障 ID、复现和代码映射。
4. `docs/m0-validation.md`：真实测量、限制和未完成验证。
5. `tests/manual/`：真实应用与设备手工验收。

如文档冲突，以用户最新明确要求和最新设计为准；不要用旧的“已完成”描述掩盖新故障。

## 2. 命名和范围

- 中文产品名固定为“拾言”，Python/CLI/包名固定为 `shiyan`。
- 源码包是 `src/shiyan`，不要恢复旧拼音命名。
- 只做当前任务直接需要的改动，不做无关重构、格式化、功能扩展或依赖升级。
- 未经用户明确要求，不创建 Git 提交、不改仓库根目录、不修改系统级配置。

## 3. 环境与安装

基线：Windows x64、Python `>=3.13,<3.14`、src layout、项目 `.venv`。

PowerShell 中执行：

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip setuptools wheel
python -m pip install -e ".[dev,ui,windows,stt]"
```

若激活脚本受限，不修改全局执行策略，直接使用：

```powershell
.\.venv\Scripts\python.exe --version
```

依赖按 `dev/ui/windows/stt/cloud/gpu` extras 分阶段引入，不无差别安装所有重型依赖。

模型：

```powershell
python scripts/download_models.py --model all
```

模型文件、运行时音频、数据库、日志、密钥和 `.venv` 不得提交 Git。模型下载必须保留来源、版本和 SHA256 校验。

## 4. 常用命令

```powershell
python -m ruff check .
python -m ruff format --check .
python -m mypy src/shiyan
python -m pytest -q
python -m pip check
python -m shiyan --smoke
python -m shiyan --notepad-demo
```

默认测试不应修改真实剪贴板、真实用户文档或访问真实麦克风。此类 Spike 必须显式运行并符合第 8 节安全规则。

## 5. 架构边界

```text
core/            RecordingSession、DictationJob、状态机、不可变快照；不依赖 Qt
audio/           AudioSource、录音、AudioArtifact、VAD；不得导入 STT/LLM
stt/             STT 抽象、SenseVoice、独立推理子进程
context/         窗口、焦点、UIA、Notepad 目标和隐私
platform_win/    键盘钩子、修饰键、剪贴板和各注入适配器
pipeline/        替换、Prompt、LLM、后处理和 Profile 路由
storage/         配置、历史、恢复、凭据
ui/              HUD、托盘、受限 demo；跨线程更新只用 Qt Signal
scripts/         显式下载、Spike 和兼容性验证，不是正式产品入口
```

计划新增的 `audio/source.py`、`audio/artifact.py` 和注入矩阵实现，必须先遵守 `docs/design.md` v3.1，而不是把临时 Spike 结构直接当成最终架构。

## 6. 不可违反的工程约束

### 6.1 状态与可靠性

- RecordingSession 与 DictationJob 分离；每个 Job 持有不可变 Target/Context/Profile 快照。
- 异步回调校验 `job_id + revision + stage`；取消、超时、重启或回退后的旧响应不得二次注入。
- 音频从开始写入临时文件；原始识别文本在 LLM/注入前持久化。
- 失败时保留可用的音频或原文，不静默删除。部分文件必须标记 partial，不能冒充完成品。
- 不吞异常；回退路径必须可诊断、可恢复。

### 6.2 音频与线程

- AudioSource 可替换，MockAudioSource 能在无声卡、无 STT 条件下重复测试。
- 音频回调只复制到有界队列，不做 ONNX、VAD、文件 IO、网络或 Qt 操作。
- 重采样、RMS、VAD、WAV 写入在消费线程；队列必须有界，丢弃和错误必须记录。
- Qt UI 不直接执行 STT、设备 IO 或长等待。

### 6.3 注入与剪贴板

- 不假设通用注入能力；按真实应用/控件/版本验证。
- Notepad 原生编辑控件使用 `EM_REPLACESEL`；Scintilla 必须使用独立 `SCI_REPLACESEL` 和 UTF-8 buffer，不能混用。
- 不用 UIA `SetValue` 冒充光标插入；不得覆盖全文或错误选区。
- `WM_PASTE` 和 `SendInput` 只有经过矩阵验证才能启用；attempted 不等于 test_confirmed。
- 剪贴板操作全局串行；序列号在 `CloseClipboard` 后读取；用户新复制内容不得被旧快照覆盖。
- 非 HGLOBAL 格式不得调用 GlobalSize/GlobalLock；不能可靠快照时停止写入。
- 用户切窗、焦点变化或选区变化时停止自动操作并保存历史。
- 终端强制单行、禁自动回车；Ctrl/Shift/Alt 按下时等待或回退，不伪造 keyup。

### 6.4 隐私与数据

- 默认本地处理；屏幕 OCR、录音长期归档和云端能力默认关闭。
- 云端音频、识别文本、选区、OCR 分别授权；Profile 不得扩大全局权限。
- API Key 只能进入 Windows Credential Manager/DPAPI/keyring，不写 JSON、源码或日志。
- 日志不得记录完整转录、选区、OCR 或密钥。
- 模型、历史、录音和运行时产物均按 `.gitignore` 处理。

## 7. 当前任务顺序

先完成独立能力验证，再组合功能：

1. `RECORDER-001`～`RECORDER-004`：不接 STT，证明 AudioSource、Session、Artifact、异常与恢复可独立重复测试。
2. `INJECTOR-001`～`INJECTOR-008`：不接 STT，形成真实应用兼容性矩阵。
3. 完成其余 `WIN-*`、`AUDIO-*`、`STT-*` 和 `STT-003`。
4. `M0-REVIEW` 通过后，才进入 M1。
5. M1 完成持久化、隐私、生产注入和故障矩阵；M2+ 再做连续录音、Profile、词库、OCR 和发布。

当前已知阻塞：

- `BUG-INJ-001`：通用合成键盘输入未送达。
- `BUG-STT-001`：worker 崩溃后第二次启动 exit 15。
- `BUG-REC-001/002`：正式崩溃恢复和历史存储未完成。

不得为了勾选进度而跳过这些阻塞。

## 8. 测试安全规则

- 单元测试使用确定性 PCM、MockAudioSource、假时钟和伪造目标，不依赖 STT 或声卡。
- 集成测试使用隔离创建的目标进程和明确测试文档。
- 真实应用注入只输入固定测试字符串，每单元默认至少 20 次，记录 attempts/successes/limitations。
- 真实剪贴板测试前必须获得用户确认；用户应保存重要内容，测试期间不得复制其他内容。
- 不主动关闭已有 Notepad/浏览器/IDE 文档；只能操作明确新建的测试实例。
- 设备拔出、睡眠恢复、UAC、RDP、混合 DPI 等无法自动复现时，保留手工任务并请求用户配合。
- 不通过修改系统安全设置、提权或关闭输入过滤来“修复”测试。

## 9. 任务执行与状态更新

每个任务按以下流程：

1. 阅读设计和相关 BUG，确认范围及验收条件。
2. 将任务改为 `[~]`，避免同时展开无关联任务。
3. 小步实现并补充直接相关测试。
4. 运行 Ruff、format check、mypy、pytest；需要时运行真实 Spike。
5. 只有全部验收条件满足才改为 `[x]`，写明自动/人工证据。
6. 部分完成保持 `[~]`，记录已通过项、剩余项和阻塞，不能提前勾选。
7. 新故障在 `docs/issues.md` 分配新 BUG ID，关联代码、复现和验收；修复后保留历史。
8. 需要真实测量时更新 `docs/m0-validation.md` 和兼容性矩阵。

如果环境、依赖、权限或测试行为与预期不一致，先向用户确认；不得反复执行有副作用的操作来碰运气。

## 10. 代码风格与完成定义

- Python 3.13、明确类型标注、strict mypy；不可变 dataclass 使用 frozen/slots，时间使用 aware UTC。
- Ruff 管理导入和格式；不为消错而全局放宽 lint/type 规则。
- Windows ctypes 必须声明 64 位正确的句柄、参数和返回类型。
- IPC 有界、可取消、可恢复；pickle 类型使用规范模块名，原生日志不得污染二进制帧。
- 文档、代码、测试和故障 ID 同步；不把 Spike 自动标记为生产支持。
- 未经用户明确要求，不提交、不推送、不发布安装包。

一个任务只有“代码 + 测试 + 质量检查 + 文档证据 + 必要的手工验收”全部满足才算完成。
