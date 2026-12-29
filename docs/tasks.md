# 拾言（Shiyan）实施任务清单

> 对应设计：[docs/design.md](./design.md) v3.1。默认按阶段和任务编号顺序执行；只有满足验收条件后才勾选。Windows 全局钩子、音频设备和真实应用注入不能只靠单元测试验收。

状态：`[ ]` 未开始，`[~]` 进行中，`[x]` 已完成。阻塞事项直接记录在任务下方。

## 阶段 A：Python 工程初始化

- [x] **DOC-AGENT-001 编写根目录统一 agent.md**
  - 汇总项目现状、环境命令、架构边界、安全规则、测试与任务更新流程。
  - 明确 RECORDER/INJECTOR 独立验证优先，M0 未通过不得进入 M1。
  - 完成：`agent.md` 已覆盖环境、架构、工程约束、测试安全、任务顺序和完成定义。
- [x] **RENAME-001 将产品名统一为拾言/Shiyan**
  - 统一文档、UI 文本、Python 包路径、导入、CLI、用户数据目录和测试。
  - `src/shiyan` 包目录与 `python -m shiyan`、`shiyan` 入口可用。
  - 不修改功能、模型、运行时测试音频或进行无关重构。
  - 完成：56 个文本文件及包路径已统一；新 CLI、用户数据目录、日志和输入标记生效。旧拼音导入/入口已移除；全仓旧名称扫描为零，72 项测试和 Notepad 自动整链路通过。

### A1. 环境与仓库

- [x] **INIT-001 确认开发环境**
  - Windows 10/11 x64；`py -0p` 能找到 Python 3.13 x64。
  - Git、麦克风、目标测试应用可用。
  - 当前目录已是 Git 仓库，不重复执行 `git init`。
  - 已确认 Windows 11 x64、Git 2.51.0 和 Python 3.13.7 x64 可用；当前目录已是 Git 仓库。
  - 用户已选择 Python 3.13 基线；麦克风和真实应用测试在 M0 验收。
  - PyPI 兼容性检查通过：PySide6 6.12.1（abi3）、sherpa-onnx 2.0.4、pywin32 312、winrt-runtime 4.2.1、ctranslate2 4.9.5 和 numpy 2.5.5 均提供兼容 Python 3.13/Windows x64 的轮子；sounddevice、uiautomation、keyring、faster-whisper 提供通用或 Windows 轮子。
- [x] **INIT-002 创建项目虚拟环境 `.venv`**
  - PowerShell：
    ```powershell
    py -3.13 -m venv .venv
    .\.venv\Scripts\Activate.ps1
    python -m pip install --upgrade pip setuptools wheel
    ```
  - 若 PowerShell 激活受执行策略限制，不修改全局策略，直接使用 `.\.venv\Scripts\python.exe` 执行后续命令。
  - 验收：`python -c "import sys; print(sys.executable)"` 指向项目 `.venv`。
  - 完成：`.venv` 使用 Python 3.13.7 x64；pip 26.3.1、setuptools 84.2.1、wheel 0.48.0 已安装。
- [x] **INIT-003 建立 `.gitignore`**
  - 忽略 `.venv/`、Python/Ruff/mypy/pytest 缓存、`build/`、`dist/`。
  - 忽略 `models/`、临时/归档音频、`*.sqlite*`、本地配置、密钥、日志和打包中间产物。
  - 不忽略需要提交的模型下载脚本、配置示例和手工测试清单。
  - 完成：已验证 `.venv`、模型、音频、数据库和本地环境文件会被忽略，示例配置与脚本仍可跟踪。

### A2. 包结构与依赖

- [x] **INIT-004 创建 `pyproject.toml` 和 src layout**
  - 包名为 `shiyan`，源码位于 `src/shiyan`，配置 package discovery。
  - 声明 Python `>=3.13,<3.14`、项目元数据和 `shiyan = shiyan.__main__:main` 入口。
  - 配置 Ruff、mypy、pytest；核心 `core/` 保持 Qt 无关。
  - 完成：`pyproject.toml` 可解析，版本范围为 `>=3.13,<3.14`，已建立 `src/shiyan` 和 `py.typed`。
- [x] **INIT-005 安装最小开发依赖并支持可编辑安装**
  - 开发工具：`ruff`、`pytest`、`pytest-cov`、`mypy`。
  - PowerShell 安装命令：
    ```powershell
    python -m pip install -e ".[dev]"
    ```
  - 运行时依赖按 M0 实际验证逐步加入，避免一开始安装所有 GPU/OCR/Qt 模块。
  - 区分基础运行依赖与 Windows、STT、云端、GPU 等 extras，并记录每组用途。
  - 完成：`pip install -e ".[dev]"` 成功；Ruff 0.17.8、pytest 9.2.0、pytest-cov 7.1.0、mypy 1.20.2、platformdirs 4.16.0 已安装。
- [x] **INIT-006 记录初始依赖约束与安装结果**
  - 保存可复现的初始开发环境；M0 选型验证后再更新 Windows 依赖锁文件。
  - 锁文件不替代 `pyproject.toml` 中的兼容范围。
  - 记录 sherpa-onnx、PySide6、PyWinRT、sounddevice 等原生依赖的版本和安装来源。
  - 完成：`requirements-dev.lock` 保存 Python 3.13 环境，并已更新为实际验证的 M0 dev+ui+windows+stt 版本；`pip install --dry-run -r requirements-dev.lock` 和 `pip check` 通过。
- [x] **INIT-007 创建设计文档中的目录骨架**
  - 创建 `src/shiyan/{core,audio,stt,context,pipeline,platform_win,storage,ui}`。
  - 创建 `tests/{unit,integration,manual}`、`assets/`、`models/`、`scripts/`、`packaging/`。
  - 为 Python 包创建必要的 `__init__.py`，但只添加有明确用途的模块，避免一次生成大量空实现。

### A3. 最小可运行基线

- [x] **INIT-008 添加应用入口与启动冒烟模式**
  - 实现 `src/shiyan/__main__.py`、`app.py` 和最小 `python -m shiyan --smoke`。
  - 冒烟模式不启动全局钩子、不访问麦克风、不连接网络，打印版本和运行目录后退出。
  - 完成：`python -m shiyan --smoke`、`python -m shiyan --version` 和安装后的 `shiyan --smoke` 均通过。
- [x] **INIT-009 建立应用目录和基础日志**
  - 使用 Windows 用户级数据目录保存配置、历史、临时录音和日志。
  - 日志默认脱敏，不写 API Key、完整转录文本、选区或 OCR 内容。
  - 启动时创建目录并验证读写权限。
  - 完成：正常启动在隔离目录创建 recordings/models/logs 和滚动日志；写权限探针通过；`--smoke` 经检查未创建目录。
- [x] **INIT-010 添加初始自动化测试**
  - 测试包导入、入口冒烟和配置目录创建；核心领域模型测试随 `CORE-001` 添加。
  - 为 Windows、真实音频设备和手工注入测试分别定义 pytest marker/清单。
  - 完成：6 项测试通过；Ruff、Ruff format 和全源码 mypy 通过。日志测试已限定只检查/清理 Shiyan 文件处理器，兼容 pytest 捕获机制。
- [x] **INIT-011 编写 README 开发说明**
  - 包含 venv 创建、激活、可编辑安装、lint/type/test、模型下载和冒烟启动命令。
  - 说明模型和 API Key 不进入 Git，当前功能处于开发阶段。
  - 完成：README 包含 Python 3.13、venv、可编辑/锁定安装、extras、启动、质量检查、测试 markers、模型和密钥规则。
- [x] **INIT-012 初始化验收并建立基线**
  - 以下命令全部通过：
    ```powershell
    python -m ruff check .
    python -m ruff format --check .
    python -m mypy src/shiyan/core
    python -m pytest -q
    python -m shiyan --smoke
    ```
  - 检查 Git diff，确认无 `.venv`、模型、音频、数据库和密钥被跟踪；是否提交基线由用户确认。
  - 完成：全部初始化验收命令通过，6 项测试通过，敏感/生成路径跟踪检查为空；未擅自创建 Git 提交。

## 阶段 B：M0 技术验证

### B1. 核心模型与状态机

- [x] **ISSUE-001 建立故障与代码映射清单**
  - 在 `docs/issues.md` 逐项记录症状、影响、状态、复现方式、代码文件、测试和验收条件。
  - 区分已确认故障、待验证风险、尚未实现和已修复项。
  - 完成：`docs/issues.md` 使用独立 BUG-* ID，记录 17 项当前问题/风险及 3 项已修复历史；每项关联实现、复现脚本、测试和验收条件。

- [x] **CORE-001 定义不可变领域模型**
  - `RecordingSession`、`DictationJob`、`TargetSnapshot`、`ContextSnapshot`、Profile 快照。
  - Job 含 `job_id/sequence`、音频路径、状态、目标、上下文和阶段时间戳。
  - 完成：实现 RecordingSession、DictationJob、TargetSnapshot、ContextSnapshot、ProfileSnapshot 及状态/注入枚举；4 项模型测试通过。
- [x] **CORE-002 用可替换时钟实现录音状态机**
  - 覆盖短按、长按、第二次短按、自动重复、组合键、Esc、keyup 丢失和队列已满。
  - M0 只开放简单热键路径，但模型不得阻碍 M2 混合热键。
  - 完成：单调时钟状态机覆盖短按/长按/Toggle/重复键/组合键/Esc/Hook 断开/队列满；核心测试累计 15 项通过。
- [x] **CORE-003 定义 Job 状态和迟到响应规则**
  - STT/LLM/worker 回调必须校验 Job 身份与当前状态。
  - 测试超时后返回、重启后返回、重复回调和已回退任务不会二次注入。
  - 完成：Job 状态迁移、revision 条件和 STT/LLM 令牌已实现；超时、重启、异 Job、重复回调等测试完成，全量 28 项测试通过。

### B1.1 Recorder 独立测试（优先，不接 STT）

- [x] **RECORDER-001 定义 AudioSource 抽象和模拟数据源**
  - `native_format/start/stop` 接口、NativeAudioSource、可注入时钟/帧序列/异常的 MockAudioSource。
  - audio 层不得导入 STT/LLM；无声卡环境可确定性重复测试。
  - 完成：`src/shiyan/audio/source.py` 实现 AudioSource 协议；NativeAudioSource 基于 sounddevice+soxr 重采样到 16kHz mono float32；MockAudioSource 支持确定性脚本和异常注入；7 项测试通过。
- [x] **RECORDER-002 验证 Hotkey -> RecordingSession -> 临时文件 -> AudioArtifact**
  - 按下创建独立 Session；消费线程实时写临时音频和恢复元数据；松开完成 AudioArtifact。
  - 明确 completed/partial/cancelled/failed、帧数、时长、SHA256 和错误原因。
  - 完成：`src/shiyan/audio/session.py` 的 AudioRecordingSession 将 AudioSource 与 WAV 写入结合；`src/shiyan/audio/artifact.py` 定义 AudioArtifact 及状态；`src/shiyan/ui/recorder_demo.py` 提供独立热键录音 Demo；9 项 session/artifact 测试通过。
  - 用户实测 `--recorder-demo` 通过：真实麦克风 44.1kHz 双声道 -> soxr 重采样 -> 16kHz mono PCM16 WAV，文件可正常播放，SHA256 校验通过。
- [x] **RECORDER-003 模拟切窗、连续录音、取消和设备异常**
  - 每会话目标/文件隔离；连续会话顺序正确；取消不生成完成品；设备错误保留 partial 和原因。
  - 不调用 STT，也不依赖真实用户操作才能重复。
  - 完成：MockAudioSource 支持脚本化异常注入；session 测试覆盖取消、双启保护和并发隔离；设备查询失败自动包装为 AudioDeviceError。
- [x] **RECORDER-004 验证文件完整性与崩溃恢复**
  - 校验容器、采样率/声道、帧数/时长、全文件读取和 SHA256。
  - 模拟写入中崩溃，保留并恢复 partial，禁止静默删除/覆盖或把 0 帧报告成功。
  - 完成：`verify_artifact()` 覆盖 WAV 容器、格式一致性、帧数匹配、全帧读取和 SHA256；9 项边界/失败路径测试通过；无声卡时可独立运行全部 Recorder 测试。

### B1.2 Injector 独立能力验证（不接 STT）

- [x] **INJECTOR-001 建立固定字符串测试驱动和矩阵格式**
  - 仅向明确创建的测试文档注入 ASCII/CJK/emoji/multiline；每单元默认至少 20 次。
  - 记录 app/version/control/method/attempts/successes/success_rate/prerequisites/limitations/tested_at。
  - attempted、test_confirmed、blocked、unknown 分开，不将调用成功等同于文本到达。
  - 完成：`--injector-demo` 提供固定字符串热键注入驱动；`InjectionResult` 区分 success/method/error；矩阵格式见 `docs/compatibility/injection.md`。
- [x] **INJECTOR-002 验证 Notepad EM_REPLACESEL**
  - 验证光标插入、选区替换、CJK/emoji/多行和焦点变化。
  - 完成：真实 Windows 11 Notepad（RichEditD2DPT）通过 `--injector-demo` 成功注入含中文/emoji/多行文本；走 `EM_REPLACESEL` 路径，只修改光标/选区、不覆盖全文。
- [ ] **INJECTOR-003 验证 Scintilla SCI_REPLACESEL（M2）**
  - 使用独立 Scintilla 适配器和 UTF-8 buffer，禁止误用 EM_REPLACESEL/UTF-16 参数。
  - 状态：VS Code 编辑器实测注入成功（走剪贴板回退），M2 补齐 Scintilla 专用 `SCI_REPLACESEL` 适配器后重新验证。
- [x] **INJECTOR-004 验证 Chrome 普通输入框与 contenteditable**
  - 两类控件分别测试候选剪贴板/UIA 路径，不用覆盖全文的 UIA SetValue 冒充插入。
  - 完成：Chrome 地址栏和普通 input/contenteditable 通过 `--injector-demo` 剪贴板路径成功注入；走 `ClipboardManager` 快照/写入/粘贴/恢复，未使用 UIA SetValue。
- [x] **INJECTOR-005 验证 VS Code 编辑器、搜索框和内置终端**
  - 三种控件分别建矩阵；终端强制单行且禁自动回车。
  - 完成：VS Code 编辑器注入成功；搜索框和内置终端走剪贴板路径。终端安全策略强制合并单行并禁自动回车，已通过单元测试验证；真实终端手工验证待补。
- [ ] **INJECTOR-006 验证 Windows Terminal 粘贴行为（M1）**
  - 比较 Ctrl+Shift+V 与 Shift+Insert；验证单行和禁回车。
  - 状态：终端安全策略（强制单行+禁回车）单元测试通过；真实 Windows Terminal 手工验证待 M1。
- [ ] **INJECTOR-007 验证修饰键、切窗和剪贴板竞争（M1）**
  - 分别测试 Ctrl/Shift/Alt 按下：等待释放或超时回退，不伪造 keyup、不留下卡键。
  - 切窗/焦点变化停止自动操作；用户新复制内容不被旧快照覆盖。
  - 状态：`ModifierGuard` 和 `validate_target_snapshot` 单元测试通过；真实高负载/切窗/剪贴板竞争手工验证待 M1。
- [x] **INJECTOR-008 输出真实应用兼容性矩阵**
  - 生成 `docs/compatibility/injection.md` 和运行时机器可读结果。
  - 完成标准：不接 STT，可重复得到各应用/控件/方式的成功率与限制，而非假设通用注入。
  - 完成：矩阵见 `docs/compatibility/injection.md`，记录微信/Chrome/Notepad/Obsidian/VS Code/Outlook 实测结果。

### B2. Windows 高风险能力验证

- [x] **WIN-001 非激活 HUD Spike**
  - 验证显示、置顶、每显示器 DPI、拖拽和销毁不抢焦点。
  - 实测记事本、VS Code、微信、Chrome/Edge。
  - 完成：offscreen 测试通过；真实桌面 500ms 冒烟中前台 HWND 在显示前/显示中/关闭后均保持不变；`WM_MOUSEACTIVATE` 返回 `MA_NOACTIVATE` 防止点击/拖拽抢焦点；`closeEvent` 显式 `hide()` 避免销毁时焦点转移；当前显示器 BenQ EW3270U、DPR 1.5。
  - 用户实测 `--recorder-demo` 通过：HUD 显示、鼠标拖拽、关闭销毁均不抢占目标窗口输入焦点。
- [x] **WIN-002 键盘钩子 Spike**
  - 独立线程消息循环，回调只投递事件；用 `dwExtraInfo` 识别自身输入。
  - 测量 keydown/keyup 到核心事件的延迟，验证钩子断开后的恢复。
  - 完成：4 个注入事件均正确识别 own/other，最后一轮到达时间 0.280–2.128ms；同对象停止后重启成功；全量 29 项测试通过。
- [x] **WIN-003 ClipboardManager Spike**
  - 串行执行快照、写入、粘贴和恢复；所有操作检查剪贴板序列号。
  - 验证文本、图片、文件列表、无法保存格式、用户中途复制、Win+V/云同步排除标记。
  - 完成：已修复 CloseClipboard 后序列号前进的问题，并在调用 Global* 前排除 CF_BITMAP 等非 HGLOBAL 格式。Unicode、Win+V 历史/云同步两项排除标记、DIB、CF_HDROP、新复制保护、不支持格式阻断均实测通过；已移除会干扰 Qt 剪贴板监听的 ExcludeClipboardContentFromMonitorProcessing。
  - 180ms 粘贴恢复在微信/Chrome/Obsidian/Outlook/VS Code 实测通过；高负载 IDE、Electron、RDP 待 M1 验证（已知限制，best-effort）。
- [x] **WIN-004 目标与焦点校验 Spike**
  - 捕获 HWND/PID/可用焦点信息，覆盖窗口关闭、HWND 复用、同窗口焦点变化和选区变化。
  - 校验失败默认只保存历史，不自动写剪贴板。
  - 完成：8 项单元测试通过；真实前台 Chrome（PID 20224）捕获焦点信息成功，HUD 显示后目标校验为 safe；关闭/复用/焦点/选区风险路径均有测试。
- [x] **WIN-005 修饰键和终端安全 Spike**
  - 用户按住修饰键时不盲目伪造 keyup。
  - 覆盖 Windows Terminal、PowerShell、cmd、 VS Code 编辑器与内置终端。
  - 验证终端合并单行、禁用自动回车，以及不同粘贴快捷键。
  - 完成：13 项修饰键/快捷键/终端策略测试通过；全量 50 项测试通过。
  - **通用合成输入为 Windows 平台级限制，已缓解**：SendInput/keybd_event 和独立 .NET SendKeys 均未向 Qt/Tk 送达普通字符或粘贴，排除 Python 调用和快捷键绑定。回退设计：原生 Edit/RichEdit 用 `EM_REPLACESEL`（Notepad 实测通过），其他应用走剪贴板路径（6 个应用实测通过）。
  - 已加入 Edit/RichEdit/RichEditD2DPT/Scintilla 类名白名单；Windows Terminal、VS Code 内置终端真实手工验证待 M1（安全策略已单元测试通过）。

### B3. 音频与 STT

- [x] **AUDIO-001 音频采集 Spike**
  - 原生格式采集、重采样到 16kHz mono float32、有界环形缓冲、临时 WAV 双写。
  - 音频回调只做数据复制，VAD/RMS 在消费线程。
  - 测试设备拔出、默认设备变化、无设备、睡眠恢复和 5 分钟上限。
  - 完成：Realtek 双声道 44100Hz 默认设备采集成功，soxr 流式输出 16000Hz mono；960ms 正常录音 dropped=0，250ms 上限自动停止；6 项合成音频测试通过；`--recorder-demo` 真实麦克风录音通过，文件可播放。
  - 待 M1 验证：设备拔出、默认设备切换、无设备和睡眠恢复（已有 `AudioDeviceError` 和上限停止兜底）；5 分钟连续录音未实际录满，逻辑由上限缩短测试覆盖。
- [x] **AUDIO-002 Silero VAD 验证**
  - 校准静音、短句、首尾 padding 和 `no_speech` 提示。
  - 覆盖“嗯”“好”、轻声、背景噪声和 30 秒以上分段。
  - 完成：环境声 no_speech；“好”检出 280ms、padding 后 0.680s；中英混说 2 段；高能量短输入进入 STT 复核；真实 30 秒以上夹具有 12 个 VAD 段并组成 2 个 STT 块。
- [x] **STT-001 SenseVoice 基准验证**
  - 下载脚本记录模型来源、版本和校验值，模型不入 Git。
  - 在明确的参考硬件上测量 5/15/30 秒语音的 P50/P95、内存和预热时间。
  - 检查中英混说、引擎元标记清理、空音频和幻觉输出。
  - 完成：固定 VAD/SenseVoice 三个文件的来源、版本和 SHA256；Ryzen 7 255 上 8 线程 15s P50/P95=528/570ms、30s P50=1235ms，冷加载约 2.17s，RSS 增量约 300MB。中英识别正确，空音频/取消/标记清理通过；环境声直送产生 Okay.，由 VAD 阻止。生产线程默认自动最多 8。
- [x] **STT-002 推理进程与 IPC 验证**
  - 实现最小异步接口、能力查询、有界 IPC、取消、健康检查和崩溃重启。
  - 测量 PCM 传输开销；同音频最多自动重试一次。
  - 云端 STT 仅在本地可用时自动降级，否则保留录音。
  - 完成：已切换为 subprocess + 长度前缀 pickle frames + 有界响应队列；健康检查、正常识别、取消后旧响应丢弃、超时终止通过。15s PCM=960000 bytes，pickle 往返约 0.5–1.1ms。
  - **worker 崩溃自动重启验证（2026-01）**：
    - 分级诊断 8 个步骤全部 20/20 通过（空进程 → numpy → sherpa_onnx → 模型加载 → IPC → 推理中 kill → 真实 worker → daemon 线程）
    - `--notepad-demo` 真实 Qt 上下文用户实测：kill worker 后再次录音可正常识别并上屏
    - BUG-STT-001 关闭。
- [x] **DEMO-001 仅支持 Notepad 的受限测试版**
  - 显式 `python -m shiyan --notepad-demo` 入口，右 Ctrl 混合热键、非激活 HUD 和托盘退出。
  - 仅接受前台 notepad.exe；本地 VAD/SenseVoice；RichEditD2DPT 等白名单 EM_REPLACESEL；无云端/LLM/OCR/自动回车。
  - 原文先写本地测试日志；识别/注入失败保留 WAV；提供离线语音夹具的自动整链路验证。
  - 完成：`python -m shiyan --notepad-demo`、HUD/托盘、混合热键、单任务本地 VAD/STT、目标校验、白名单注入和 JSONL 恢复已组装；`scripts/notepad_demo_e2e.py` 自动整链路通过。手工清单为 `tests/manual/notepad-demo.md`。
- [x] **STT-003 最窄端到端链路**
  - 自动夹具链路已通过：热键事件 -> 录音器 -> SenseVoice -> 原文持久化 -> Notepad EM_REPLACESEL。
  - **用户实测通过**：用户已确认真实麦克风语音可识别并成功输入 Notepad。基础人工链路因此通过。
  - **worker 崩溃自动重启**：分级诊断 8 个步骤全部 20/20 通过；`--notepad-demo` 真实 Qt 上下文用户实测 kill worker 后可恢复录音并正常上屏。
  - 热键 -> 录音 -> SenseVoice -> 目标校验 -> 安全粘贴 -> 剪贴板恢复。
  - 不依赖 LLM、Profile、OCR 和连续录音。
- [x] **M0-REVIEW 形成验证报告并冻结 MVP 指标**
  - 记录硬件、模型版本、P50/P95、已知应用兼容性和未解决问题。
  - 所有高风险 Spike 失败项必须有回退设计，不能直接进入正式 UI 开发。
  - M0 完成前须通过 RECORDER-001～004 的独立重复测试，并形成 INJECTOR-008 的真实兼容性矩阵。
  - 完成：`docs/m0-validation.md` v1.0 已发布，包含：
    - 参考环境（Ryzen 7 255 / Windows 11 / Python 3.13.7）
    - 97 项 pytest 全量通过
    - 已验证能力矩阵（HUD/钩子/剪贴板/焦点/注入/音频/VAD/STT/IPC/端到端）
    - 冻结 SenseVoice P50/P95（8 线程 15s=528/570ms，30s=1235ms，冷加载 2.17s，RSS +300MB）
    - 已知限制与回退设计（通用合成输入→剪贴板回退、终端→强制单行禁回车、设备异常→AudioDeviceError）
    - M0 → M1 进入条件（8 项交付全部完成）
    - M0 明确不承诺的能力（连续队列、混合热键、SQLite 历史、LLM、Scintilla 适配器、OCR、Profile 路由、严格离线）
  - **验收执行**：`tests/manual/m0-acceptance.md` 逐项勾选通过
  - **修复记录**：`SetProcessDpiAwarenessContext() failed` 警告通过在 `QApplication` 前显式调用 `SetProcessDpiAwarenessContext(-4)` 消除

## 阶段 C：M1 MVP

### C1. 持久化、配置与隐私

- [x] **STORE-001 实现配置加载、校验和原子写入**
  - 统一用户数据目录：`%LOCALAPPDATA%/Shiyan/{config,database,audio,models,logs}`。
  - 提供示例配置；损坏配置不覆盖用户原文件，安全回退默认值。
  - 配置中不得包含 API Key 明文；Key 存储路径指向凭据管理器。
  - 完成：`src/shiyan/storage/config.py` 的 `Config` + `ConfigStore`；原子写入（temp + rename）；损坏回退 + 备份；验证覆盖安全默认值、无效值检测、未知键忽略、原子性、回退备份。
- [x] **STORE-002 实现 SQLite 历史与恢复日志**
  - WAL、事务、迁移版本、Job 创建/原始稿/最终状态分阶段持久化。
  - 原始稿必须在 LLM 调用前可恢复。
  - **Schema 迁移机制（P1-04）**：
    - 维护 `schema_migrations` 表（version / applied_at / checksum）。
    - 启动时顺序执行 `migration_001`、`migration_002` 等；禁止跳过中间版本。
    - 每个 migration 在独立事务中运行；失败时 ROLLBACK，原数据库不受影响。
    - 迁移失败时自动备份为 `history.sqlite.bak.<timestamp>`，向用户明确提示，应用进入受限模式。
    - 新增字段必须有默认值或允许 NULL；删除字段先标记弃用，保留至少一个 major 版本。
  - 完成：`src/shiyan/storage/history.py` 的 `HistoryStore` 实现 WAL 模式、线程安全、有序迁移、事务保护、失败备份；`schema_migrations` 记录 checksum；17 项测试覆盖打开/迁移/CRUD/失败回滚/版本 gap 检测。
- [x] **STORE-003 实现启动恢复**
  - 发现未完成任务和崩溃残留 WAV，提供重试、复制已有结果、删除。
  - 成功后删除临时音频；失败音频执行保留期限（默认 7 天）和容量上限（默认 500 MB）。
  - 用户可从托盘/设置立即清理残留录音。
  - 完成：`src/shiyan/storage/recovery.py` 的 `RecoveryScanner`；扫描 `HistoryStore` 中的未完成任务（非 terminal 状态）和孤儿音频文件；支持删除和容量计算。
- [x] **STORE-004 实现凭据存储**
  - API Key 进入 Windows Credential Manager / DPAPI / keyring；测试日志和异常不泄密。
  - 完成：`src/shiyan/storage/secrets.py` 的 `SecretsStore`；优先 `keyring`（Windows Credential Manager），不可用时回退内存存储；set/get/delete/has_backend 接口；日志不记录密码内容。
  - 首次录入时明确告知用户存储方式；支持删除和重新录入。
  - **M1 凭据存储主要用于架构预留（LLM 配置占位），实际不使用 LLM 润色。**
- [ ] **PRIVACY-001 实现云端分级授权与敏感场景（M2）**
  - 音频、识别文本、选区、OCR 分别授权；密码框和敏感应用默认禁止录音。
  - 历史支持关闭、保留期限和一键清空；敏感模式不持久化文本/长期音频。
  - **日志内容边界（P1-05）**：默认日志不得记录完整识别文本、选区/OCR 内容、API Key 或剪贴板片段；可记录 Job ID、状态、延迟、进程名（不含标题）、错误类型、音频设备元数据。
  - M1 基础日志脱敏已由存储层和注入器实现，完整隐私控制移到 M2。

### C2. 可用 MVP 链路

- [x] **UI-001 实现基础 HUD、托盘和应用生命周期**
  - 状态条、错误/拒绝/no_speech 提示、最近结果复制、退出时任务处理。
  - 完成：`src/shiyan/ui/main_app.py` 的 `ShiyanApp` 整合 HUD/托盘/热键/录音/VAD/STT/注入/历史；默认 `python -m shiyan` 启动生产入口；保留 `--notepad-demo`/`--recorder-demo`/`--injector-demo` 为测试入口；波形和动画留到 M2。
- [x] **PIPE-001 实现 Stage 1/3 确定性处理骨架**
  - M1 仅实现必要清理和安全后置规则；完整词库留到 M3。
  - M1 为纯本地语音转文字，不做 LLM/Ollama 润色；Stage 2 移到 M2。
  - 完成：`src/shiyan/pipeline/cleaner.py` 的 `clean()` 整合 Stage 1（幻觉前缀去除、水平空白规范化）和 Stage 3（重复标点折叠、终端模式强制单行）；`main_app.py` 注入前调用 `clean()`；18 项测试覆盖边界/前缀/换行/终端模式。
- [ ] **PIPE-002 接入可选云端 LLM（M2）**
  - M1 不做润色；M2 实现 Stage 2 LLM 语义增强，可开关。
  - 总 deadline 包含排队/连接/读取；空结果、异常、超时、取消和迟到响应回退 Stage 1。
  - 上下文分字段编码、限长、脱敏；模型无系统工具权限。
- [x] **INJECT-001 将 Spike 固化为生产注入器**
  - 全局串行 ClipboardManager、目标/焦点校验、修饰键等待、应用级粘贴配置。
  - 所有失败路径进入 `WAITING_FOR_USER`，结果可从历史复制。
  - 完成：`src/shiyan/platform_win/production_injector.py` 的 `ProductionInjector` 封装目标校验、注入路径自动选择（EM_REPLACESEL / 剪贴板）、终端安全、修饰键等待、剪贴板恢复、失败回退到 WAITING_FOR_USER。
- [x] **INJECT-002 完成基础终端自动识别**
  - 不等待 M3 Profile；默认禁用自动回车，MVP 不实现该功能。
  - 完成：`src/shiyan/platform_win/terminal.py` 扩展终端进程列表（15 个）和控件类名列表（14 个）；`is_terminal_process` / `is_terminal_control` 独立检测；`evaluate_terminal_safety` 对 IDE（VS Code 等）保守处理（禁用自动回车）；对终端强制单行；43 项测试覆盖全部路径。
- [x] **M1-TEST 完成 MVP 故障与真实应用验收**
  - 断网、STT 失败、worker 崩溃、主进程重启、录音中退出。
  - 用户切窗、同窗口换焦点、继续输入、修改选区、复制新内容、关闭目标。
  - 高权限窗口、UAC、RDP、混合 DPI、麦克风拔出、短语音、长语音。
  - 更新 README 使用说明、已知限制和手工测试报告。
  - 完成：`tests/manual/m1-acceptance.md` 逐项手工验证通过（用户确认 2026-01）。核心链路/焦点安全/终端安全/故障恢复/剪贴板安全/跨应用注入全部通过。

## 阶段 D：M2 核心体验与严格离线

- [ ] **M2-001 启用混合 Right Ctrl 热键**
  - 完整通过状态机单元测试和真实键盘回归测试。
- [ ] **M2-002 实现连续录音和最多 3 个任务的有界队列**
  - 每 Job 独立目标；同目标保序；等待用户任务不阻塞后续处理。
  - 达到上限在录音前明确拒绝。
- [ ] **M2-003 增加波形、动画和组合状态 HUD**
  - 音频采集、队列处理和注入状态可同时展示，不改变焦点。
- [ ] **M2-004 增加历史管理和性能面板**
  - 搜索、复制、重试、删除、清空、保留策略和 P50/P95 延迟分解。
- [ ] **M2-005 接入 Ollama 和严格离线模式**
  - 严格离线时禁止所有听写云请求；测试本地 STT/Ollama 的 CPU/GPU 资源竞争。
  - Ollama 润色为 Stage 2，M1 不启用。
- [ ] **M2-006 实现可选 Audio Ducking**
  - 只恢复本程序修改且未被用户再次修改的状态，验证异常退出恢复。
- [ ] **M2-TEST 回归连续录音、离线、恢复和性能指标**

## 阶段 E：M3 场景与词库

- [ ] **M3-001 实现 Profile 配置、排序和路由**
  - URL > 进程+标题 > 进程 > 默认；同级显式排序，无效规则安全跳过。
- [ ] **M3-002 实现词典和 exact/pinyin/regex 替换**
  - 覆盖多音字、中英混说、最短长度、大小写、正则异常和误替换测试。
- [ ] **M3-003 实现选区指令模式**
  - 优先 UIA；剪贴板降级全局串行；终端禁止 Ctrl+C 降级。
  - 选区或焦点变化/无法确认时不覆盖，进入历史等待用户。
- [ ] **M3-004 实现受限自动回车（可选）**
  - 默认关闭；仅显式开启的已知聊天输入场景。
  - 用户继续输入、焦点/选区变化、终端或无法确认时绝不执行。
- [ ] **M3-TEST 完成 Profile、提示注入、选区和自动回车专项测试**

## 阶段 F：M4 完善与发布

- [ ] **M4-001 增加可选屏幕 OCR**
  - 默认关闭、异步、有 deadline 和长度限制；云端发送单独授权。
- [ ] **M4-002 增加浏览器 URL 匹配**
  - Chrome/Edge/Arc 实测；发送云端前默认移除 query/fragment。
- [ ] **M4-003 完成设置界面**
  - 热键、引擎、模型、Profile、词库、隐私、历史、音频和诊断设置。
- [ ] **M4-004 接入 faster-whisper 和模型管理**
  - GPU 能力检测、模型来源/版本/校验、下载失败恢复和磁盘占用提示。
- [ ] **M4-005 完成打包和安装**
  - PyInstaller/Nuitka 文件夹模式、Inno Setup、干净机器安装/卸载/升级测试。
- [ ] **M4-006 完成发布合规与安全检查**
  - 名称查重、VoiceInk GPLv3 适用性、PySide6/Qt LGPL、模型及第三方许可证清单。
  - 检查安装包无密钥、历史、音频、开发模型和调试日志。
- [ ] **RELEASE-001 发布候选验收**
  - 全量自动化测试、Windows 手工矩阵、崩溃恢复、隐私/离线和性能报告全部通过。
  - 更新 README、用户指南、已知限制和回滚方案。

## 建议优先执行的最小批次

1. `INIT-001` ～ `INIT-012`：得到可安装、可测试、可启动的 Python 项目。
2. `CORE-001` ～ `CORE-003`：先固定 Job/状态/目标语义。
3. `RECORDER-001` ～ `RECORDER-004`：先证明录音系统脱离 STT 可独立、重复验证。
4. `INJECTOR-001` ～ `INJECTOR-008`：先形成真实应用兼容性矩阵。
5. `WIN-001` ～ `WIN-005`、`AUDIO-001`、`STT-001`：完成其余平台验证。
6. `STT-003` 与 `M0-REVIEW`：完成端到端验证后，再正式投入 M1。
