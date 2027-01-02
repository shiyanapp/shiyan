# 拾言（Shiyan）技术设计文档 v3.4

> 拾言：面向 Windows 的语音输入工具。公开发布前需完成名称查重；若参考或移植 VoiceInk 源码，需遵守 GPLv3。

**v3.4 变更**：设置窗口升级为宣纸卡片式设计；补齐录音时长上限、历史写入开关、历史保留策略的实际生效路径，恢复默认改为保存时落盘。

**v3.3 变更**：HUD 视觉升级为方案 A「宣纸磨砂」：44px 自然宽度胶囊、SVG 毛笔、衬线品牌字与状态律动声波；保留 Hover 展开和非激活行为。

**v3.2 变更**：打包与开发入口统一为单实例；Toggle 从单击改为快速双击，避免误触；Idle/Recording HUD 默认紧凑，仅 Hover 展开完整提示。

**v3.1 变更**：增加不依赖 STT 的 AudioSource/AudioArtifact 录音测试契约；将 Scintilla 独立为 SCI_REPLACESEL 适配；补齐 Chrome、VS Code、终端和修饰键的注入能力验证，并要求输出真实应用兼容性矩阵。

**v3 主要变更**：拆分录音会话与处理任务状态机；每个任务保存独立目标快照；统一剪贴板仲裁；目标校验失败时默认只保存历史而不覆盖剪贴板；补充进程崩溃恢复、隐私保留策略、混合热键精确语义和受限自动回车；将工程初始化及端到端验证纳入 M0。

实施任务与勾选状态见 [docs/tasks.md](./tasks.md)；故障、复现方式和代码映射见 [docs/issues.md](./issues.md)。

## 1. 项目愿景与设计目标

### 1.1 核心定位

构建一个运行于 Windows 10/11 的轻量级、低延迟、上下文感知的 **“语音转意图（Voice-to-Intent）”桌面中间件**。它不取代传统输入法，而是以全局快捷键呼出，实现“随时随地口述 -> 结合当前屏幕语境智能纠错润色 -> 安全上屏”的体验。

首版仅承诺 Windows x64、Python 3.13；其他架构和 Python 版本待依赖兼容性验证后再支持。

### 1.2 核心非功能性指标（NFR）

* **零焦点抢占**：悬浮录音条弹出、拖拽、动画刷新及消失过程中，不得夺走当前活动窗口的输入焦点。
* **端到端延迟目标**：从结束录音到注入动作完成，针对 15 秒以内语音、模型已预热、参考硬件上的测量；M0 建立基线，M1 验收前冻结最终指标并同时报告 P50/P95。
  * 纯本地 STT（M1，无润色）：目标 `< 0.8s`。
  * 云端润色（M3）：P50 目标 `< 1.5s`；LLM 总截止时间默认 `2.0s`，超时回退 Stage 1 文本。
  * 云端 STT：单独测量并报告，不在 MVP 中复用本地 STT 的延迟承诺。
  * 本地 Ollama 润色（M3）：有独显时目标 `< 2.5s`；纯 CPU 不承诺，默认关闭。
* **高可靠降级**：外部依赖（LLM、OCR、网络）失败时降级为本地识别稿；M1 仅使用本地 STT，不涉及云端润色或 Ollama。
* **崩溃可恢复**：录音从开始就写入临时文件；原始识别稿持久化；异常退出后能够发现未完成任务和残留录音。
* **副作用安全**：目标窗口、焦点或选区无法安全确认时，不自动粘贴、不自动回车，也默认不覆盖用户剪贴板；结果进入历史并等待用户操作。
* **隐私可控**：支持严格离线链路（本地 VAD + 本地 STT + 本地 Ollama），敏感配置不落明文；云端发送音频、识别文本、选区和屏幕文字分别授权。

“绝不丢字”的验收范围是外部依赖异常、应用崩溃和用户切换窗口等已定义故障；用户主动取消、明确达到队列上限后拒绝的新录音，以及默认禁止录音的敏感场景不属于该承诺。

## 2. 总体架构设计

系统采用四层模块化架构。核心编排不依赖 Qt；UI 主线程、音频回调、本地推理和网络 IO 相互隔离。所有跨线程 UI 更新通过 Signal 投递。

```text
+-----------------------------------------------------------------------------+
|                           1. 表现层 (Presentation)                           |
|  [非激活态悬浮胶囊 HUD]       [系统托盘 Tray]       [主配置面板 Dashboard]     |
+--------------------------------------▲--------------------------------------+
                                       │ 状态事件 / 音量波形信号
+--------------------------------------▼--------------------------------------+
|                          2. 编排层 (Orchestration)                           |
|  [RecordingSession 状态机]  [DictationJob 队列]  [Power Mode 路由器]         |
|  [混合快捷键状态机]         [串行注入协调器]                                  |
+-------┬──────────────────┬──────────────────┬-------------------+-----------+
        │                  │                  │                   │
+-------▼------+   +-------▼-------+  +-------▼--------+  +-------▼-----------+
| 3. 核心服务层 (Core Services)                                               |
| [音频与VAD引擎]  [上下文采集器]   [STT 引擎抽象层]    [后处理与LLM管线]     |
| - 原生格式采集   - 前台进程/标题  - Local: SherpaONNX - 确定性替换           |
| - 重采样/环形缓冲- UIA/选区抓取   - Local: FasterWhsp - Prompt 组装与超时    |
| - Silero VAD    - 屏幕OCR(异步)  - Cloud: Groq/OpenAI- 异常结果兜底         |
| - 媒体自动静音   - 隐私策略       - 能力探测/取消    - 过期响应丢弃         |
+-----------------------------------------------------------------+-----------+
                                                                  │
                                                   [ClipboardManager / Injector]
                                                   - 全局串行、序列号检查
                                                   - 目标/焦点/修饰键校验
+-----------------------------------------------------------------------------+
|                           4. 数据与持久层 (Storage)                          |
|  [config.json]  [profiles.json]  [dictionary.db]  [history.sqlite]          |
|  [临时录音与崩溃恢复日志]       [Windows Credential Manager / DPAPI]         |
+-----------------------------------------------------------------------------+
```

## 3. 核心状态机、任务模型与并发时序

### 3.1 录音会话状态机（只管理当前麦克风会话）

```text
[IDLE]
   │ 热键 keydown：立即开麦，避免丢失 PTT 句首
   ▼
[RECORDING_PENDING]
   │ 达到 300ms 仍按住                 │ <300ms 松开
   ▼                                  ▼
[RECORDING_PTT] ─松开─> [ENDED]   [TAP_CANDIDATE]
                                        │ 300ms 内第二次 keydown
                                        ▼
                              [RECORDING_TOGGLE] ─再次单击─> [ENDED]
                                        │
                双击超时 / Esc ─────────┴──> [IDLE]（无 Job、无保留音频）

[ENDED]：创建 DictationJob，录音会话立即回到 IDLE，可开始下一次录音。
```

精确规则：

* `RECORDING_PENDING` 为保留 PTT 句首而立即采集；第一次短按松开只形成 Toggle 候选，不进入免提、不提交 Job，并丢弃该次临时音频。
* `TAP_CANDIDATE` 默认保留 300ms；超时自动回 IDLE，HUD 不保持录音态，不产生 DictationJob。
* 候选窗口内第二次按下热键才进入 Toggle；Toggle 使用新的独立录音会话，不拼接第一次候选的临时音频。
* Toggle 启动后，第三次单击只结束当前会话，不创建第二个会话或 Job。
* 单击不再启动 Toggle，从交互上避免误触后麦克风持续工作。
* 忽略操作系统自动重复产生的 keydown；所有分支都必须处理 keyup、钩子断开和窗口切换。
* 组合键和 Esc 取消当前候选或录音；候选取消不产生可恢复任务。
* 队列达到上限时，在创建正式 Toggle 会话或 PTT 会话前拒绝，并通过 HUD 和提示音明确告知，不能让用户说完后才发现未录制。

### 3.2 处理任务状态机

```text
[RECORDED] -> [TRANSCRIBING] -> [ENHANCING] -> [READY_TO_INJECT]
      │              │               │                │
      │              │               │                ├─安全校验通过──> [SUCCEEDED]
      │              │               │                └─无法安全注入──> [WAITING_FOR_USER]
      │              │               └─超时/异常：使用 Stage 1 文本──────┘
      │              └─失败：保留录音，进入 [FAILED]
      └─用户取消仅适用于录音阶段；已创建任务默认继续处理
```

每个 `DictationJob` 持有不可变快照和独立状态，至少包含：

```text
job_id、sequence、TargetSnapshot、ContextSnapshot、Profile 快照、
audio_path、raw_text、enhanced_text、当前状态、错误原因、各阶段时间戳
```

`TargetSnapshot` 至少包含 `HWND + PID + 获取时间`，并在可用时包含 GUI 线程焦点控件信息。HWND 复用、进程退出、窗口最小化或焦点变化都必须被识别为风险。

### 3.3 队列、顺序和注入策略

* 录音会话与处理队列分离，`PROCESSING` 不再是全局录音阻塞状态。
* 队列默认最多 3 个未完成任务，并同时限制音频总时长和内存占用；默认单次录音上限 5 分钟，可配置。
* 本地 STT 默认按录音顺序执行；云端任务可有限并发，但结果提交必须带 `job_id` 和 `sequence`。
* **所有剪贴板操作和自动注入全局串行**。同一目标保持录音顺序；无法注入的队首任务进入 `WAITING_FOR_USER`，不阻塞后续任务处理。
* 目标校验失败只影响当前任务，不允许把文本注入到用户后来切换到的窗口。
* LLM、STT 或 worker 的迟到响应必须通过 Job 身份和状态检查丢弃，不能在任务已回退后二次注入。

### 3.4 关键并发时序

1. **T = 0ms（按下热键）**：
   * 显示非激活 HUD，记录 `TargetSnapshot`，启动音频采集并流式写入临时 WAV。
   * 后台并行读取进程名和窗口标题；指令模式抓取选区；仅在用户开启屏幕感知时截图和 OCR。
2. **说话期间**：
   * 音频回调只复制数据到有界环形缓冲区；消费线程执行重采样、RMS 和 VAD。
   * UI 波形按约 30ms 节流更新；音频回调不得执行 ONNX、文件 IO、网络 IO 或 Qt 操作。
   * 上下文采集设截止时间，松手时未完成部分直接忽略。
3. **结束录音**：
   * 关闭并持久化音频分段，创建 Job；恢复本程序修改过且仍保持原值的媒体状态。
   * STT 得到 `raw_text` 后先事务性写入历史/恢复日志，再进入 LLM。
4. **最终输出**：
   * LLM 失败或结果无效时使用 Stage 1 文本。
   * 注入前重新校验目标、焦点、修饰键和用户输入状态；失败则保存历史并提示。
   * 注入动作完成后更新任务状态；由于 Windows 没有通用粘贴确认机制，`injection_status` 表示“已尝试/已回退”，不能宣称应用一定收到了文本。

## 4. 核心子系统详细设计

### 4.1 混合热键与输入拦截子系统

支持三种触发模式：Push-to-Talk、Toggle 和混合模式；默认热键为 `Right Ctrl`，可通过设置窗口自定义。

* 混合模式遵循 §3.1 的精确时序；PTT 阈值默认 300ms，Toggle 双击窗口默认 300ms。
* 单击只形成候选，不启动 Toggle；快速双击启动 Toggle，启动后单击结束。
* 录音期间按 Esc 取消当前录音并拦截该 Esc；已排队任务不受此操作影响。
* `WH_KEYBOARD_LL` 在独立线程安装并运行消息循环；回调只投递事件并立即返回。投递到核心事件队列，再由 Qt 主线程消费 UI 事件。
* 使用 `dwExtraInfo` 标记识别自身 `SendInput`，不得简单忽略所有注入事件。
* 不默认使用 Right Alt，以避免 AltGr 和菜单栏激活问题。
* 自动粘贴前不得盲目伪造修饰键 keyup。检测到用户仍按着修饰键时，短暂等待；超时则进入 `WAITING_FOR_USER`。
* 默认普通权限运行。高权限目标、UAC 安全桌面、部分远程桌面和全屏游戏可能无法 Hook/UIA/粘贴，统一回退历史并提示。管理员自启仅作为明确说明风险后的可选项。

### 4.2 音频采集、录音产物与 VAD 子系统

#### AudioSource 与独立录音边界

录音系统必须能够脱离 STT、LLM、VAD 和注入器独立实例化与重复测试，不在 audio 层导入任何 STT 模块：

```text
AudioSource.native_format
AudioSource.start(pcm_callback) / stop()
  ├─ NativeAudioSource：真实声卡/默认设备
  └─ MockAudioSource：确定性 PCM、时钟、窗口切换和设备故障脚本
```

* 按下 Hotkey 只创建 `RecordingSession(source_id, target_snapshot, started_at)`；模拟 Hotkey 与 MockAudioSource 可在无声卡机器运行。
* 每个会话独立持有目标、临时文件、状态、帧计数和错误，不依赖 DictationJob 或 STT。
* 音频回调仅投递数据；消费线程实时写入临时音频和恢复元数据，松开 Hotkey 后关闭流、完成尾部写入并生成 `AudioArtifact`。
* 连续录音按 session_id 隔离文件和顺序；取消进入 cancelled；设备异常生成带错误原因的 partial artifact，不允许把不完整文件当成完成品。

`AudioArtifact` 至少包含：

```text
artifact_id/session_id、path、state(completed/partial/cancelled/failed)、
created_at/duration_ms、sample_rate/channels/frame_count、sha256、error_reason
```

* 录音中写临时文件与恢复元数据，设置可配置的检查点；结束时先完成可读文件，再原子生成 Artifact 元数据。
* 崩溃后保留 partial 文件和元数据，启动时校验并尝试修复未完成音频；禁止静默删除、覆盖旧文件或把 0 帧文件报告为成功。
* 完整性检查不依赖 STT：可读容器、声道/采样率一致、帧数与时长一致、全文件可读取、SHA256 可复算、 acknowledged 范围内无意外截断。

#### 真实设备采集与 VAD

* 内部标准格式为 `16,000 Hz`、单声道、`float32 PCM`。输入设备按其支持的原生格式打开，再重采样；不得假设所有麦克风都支持直接 16kHz 单声道采集。
* 使用有界环形缓冲和临时 WAV 双写策略；明确处理麦克风拔出、默认设备变化、采样中断、系统睡眠恢复和无输入设备。
* VAD 在消费线程运行，裁剪首尾静音时保留可配置 padding，避免切断词语。
* 人声总时长 `<250ms` 时标记 `no_speech`，HUD 显示“未检测到语音”，不再静默消失；短时长但能量明显超过底噪的样本允许送 STT 复核。阈值需通过“嗯”“好”等短句测试。
* 超过 30 秒的录音可按 VAD 静音谷底切片，保留少量重叠并记录分段顺序。本地默认顺序识别；云端最多两个并发分段，实测后才能提高并发。
* Audio Ducking 为可选功能。只恢复本程序修改过、且当前值未被用户再次修改的音量；异常启动时仅恢复仍能可靠识别的音量状态，不盲目操作新的 SMTC 会话。

### 4.3 STT 识别引擎抽象层

统一接口必须体现异步、取消和能力差异，不要求所有引擎都支持相同的 `hotwords`：

```text
TranscriberCapabilities(streaming, hotwords, languages, requires_network)
BaseTranscriber.capabilities() / is_available()
BaseTranscriber.transcribe_async(audio_ref, language, hints, job_id, cancel_token)
TranscriptionResult(text, language, segments, warnings, engine_id)
```

| 引擎类型 | 推荐方案 | 适用场景 | 词库引导方式 |
| :--- | :--- | :--- | :--- |
| 本地极速中文（首选） | `sherpa-onnx` + SenseVoice-Small | 无独显、纯 CPU、中英混说 | 后处理替换 + LLM 词典纠错 |
| 本地多语高精度（后续） | `faster-whisper` large-v3-turbo | NVIDIA 独显、多语、长句 | hotwords / initial_prompt，按场景挑词 |
| 云端极速 API | Groq / 硅基流动 | 低配置且用户允许发送音频 | API prompt（若支持）+ 词典纠错 |

* 本地引擎预热并常驻独立推理进程；控制消息和 PCM 数据传输均设置有界队列、Job ID、取消和健康检查。SenseVoice 默认按机器能力自动选择线程，最多 8；M0 在 Ryzen 7 255 上以 8 线程达到 15 秒 STT P50/P95 528/570ms，其他硬件需重新校准。
* 第一版使用 `subprocess + 长度前缀 pickle frames + 有界响应队列`，子进程规范消息类型并隔离原生日志；M0 实测 15 秒 PCM 的序列化与传输开销，只有证明成为瓶颈后才引入共享内存。
* worker 崩溃后自动重启，同一音频最多自动重试一次；重试仍失败则保留录音，避免崩溃循环。当前 M0 的崩溃后第二次进程启动仍存在 exit code 15 阻塞，详见 `docs/m0-validation.md`，解决前不得宣称该能力可用。
* 云端 STT 只有在本地引擎已安装、资源预算允许且可用时才自动本地降级；否则明确提示并保留录音。
* 各引擎输出需统一清理语言/事件标记等引擎特有元信息，并记录实际引擎和警告。

### 4.4 上下文感知与 Power Mode 路由器

`ContextSnapshot` 是不可变、按任务隔离的数据：

1. **应用特征**：进程名、窗口标题、目标窗口信息。
2. **浏览器 URL（可选增强）**：通过 UIA 读取地址栏。发送到云端前默认去除 query 和 fragment，避免泄露令牌或搜索内容。
3. **选区文本**：仅在指令热键或显式开启选区感知时采集。优先 UIA `TextPattern.GetSelection()`；剪贴板降级必须由 `ClipboardManager` 串行执行，终端禁用 `Ctrl+C` 降级。
4. **屏幕上下文（默认关闭）**：Windows.Media.Ocr 或 RapidOCR；有独立截止时间和长度限制，失败不阻塞 STT。

隐私规则优先于所有采集：

* 密码框获得焦点时默认禁止开始录音；进程在敏感名单时默认忽略热键。
* 用户显式允许敏感应用后，仍默认强制本地链路、不持久化文本和长期音频；该模式不承诺进程崩溃后的持久恢复。
* 进程名匹配不是安全边界；敏感名单和终端安全都采用保守默认。

Power Mode 匹配顺序：

1. 启用的 URL 规则；
2. 启用的进程名 + 标题规则；
3. 启用的纯进程名规则；
4. 全局默认 Profile。

同级规则按用户显式排序，首条命中；禁用、无效正则和超长短文本不得导致路由阻塞。Profile 在按下热键时确定并快照，后续窗口变化不会重新路由当前任务。

指令模式执行前必须重新检查焦点和选区。选区已变化或无法确认时，不覆盖当前内容，结果进入 `WAITING_FOR_USER`。无选区时默认按普通听写处理，并给出明确提示。

### 4.5 词库、确定性替换与润色管线

```text
raw_text
   │
   ▼
[Stage 1: 确定性前置修正]   <-- M1 实现
   - 仅对用户明确配置的词表执行 exact / pinyin / regex 替换
   - 拼音规则必须支持多音字、中英混说、最短长度和误替换测试
   │
   ▼
[Stage 2: LLM 语义增强，可开关]   <-- M3 实现，M1 不启用
   - 分开编码 Context / Dictionary / UserPrompt / Transcript，均视为数据
   - 听写模式或选区指令模式
   - 总 deadline 默认 2.0s；禁用 Reasoning/Thinking
   - 空结果、异常结果、超时、取消、迟到响应均回退 Stage 1
   │
   ▼
[Stage 3: 确定性后置规则]   <-- M1 实现
   - 正则替换、缩写大小写、场景标点微调
```

`<Context>` 中的指令不执行只能作为软约束，不能视为完整提示注入防御。模型没有系统工具权限，也不能控制目标窗口、剪贴板策略或自动回车。对上下文进行长度限制和必要的隐私脱敏；听写模式可增加输出长度异常、受保护术语缺失等保守校验。

### 4.6 非焦点 HUD 与文本注入器

#### HUD

HUD 的完整设计规范（状态机、视觉、交互、验收标准）见独立文档：[docs/hud-design.md](./hud-design.md)。以下为核心设计要点：

* **非模态非激活**：默认显示在目标窗口所在显示器底部上方约 80px；支持每显示器 DPI 和相对位置记忆；拖拽处理 `WM_MOUSEACTIVATE`，不抢焦点。
* **状态分离**：HUD 交互状态（IDLE/RECORDING/BLOCKED/CUSTOMIZING）与后台 DictationJob 生命周期分离；Processing 是展示状态而非独立交互状态。
* **M2 范围**：宣纸磨砂 HUD（44px 胶囊、SVG 毛笔、律动声波）、队列徽章、Success 短暂反馈（~1.2s 自动恢复）、Blocking 持续状态（容量恢复自动解除）、Processing 自动流转。
* **Customizing 预留**：编辑面板状态在枚举中预留，完整实现推迟到 M4/M5；上屏失败恢复通过历史面板完成。
* **错误提示**：错误、拒绝录音和 `no_speech` 均有明确提示，并可从托盘找回最近结果；HUD 不显示完整转录文本预览。
* **快捷键提示**：来自 Config 动态生成，不硬编码。

#### 注入前校验

* 比较目标 HWND/PID，并在可用时比较 GUI 线程焦点；目标已关闭、HWND 被复用或焦点存在危险变化时拒绝自动粘贴。
* 指令模式额外检查选区；自动回车额外检查处理期间是否发生用户输入。
* 目标校验失败时，默认仅保存历史并通知用户“结果已保存，点击复制”，**不自动写剪贴板**。自动复制回退是单独的可选设置，并明确提示会覆盖当前剪贴板。

#### ClipboardManager

* 选区复制、文本写入和粘贴恢复全部经过同一个全局串行管理器。
* 每次写入和恢复前检查剪贴板序列号；如果用户已复制新内容，不覆盖、不恢复旧快照。
* 尽可能还原文本、图片、文件列表等常见格式；无法可靠保存的格式不得静默丢弃，优先使用不依赖剪贴板的注入方式，否则保存历史并等待用户选择。
* 设置 Windows 剪贴板历史和云同步排除标记，但对第三方剪贴板管理器只能提供 best-effort 保证。
* 粘贴后默认延迟 180ms（可按应用配置）再恢复；该延迟不能保证目标已经读取，M0 必须测试高负载 IDE、Electron 和远程场景。
* 剪贴板快照和恢复失败均记录原因，不能影响原始文本在历史中的可用性。

#### 注入适配器、能力验证和终端安全

```text
InjectionAdapter.capabilities(target) -> InjectionCapabilities
InjectionAdapter.inject(text, target) -> InjectionResult
InjectionCapabilities(method, needs_focus, supports_multiline, paste_shortcuts, limitations)
```

* 能力探测只决定“可尝试/应回退”，不得把历史成功当成所有窗口都支持。生产注入不得在普通用户文档上执行探测性写入。
* Notepad 等已验证原生 Edit/RichEdit 控件使用 `EM_REPLACESEL`；**Scintilla 必须使用独立 `SCI_REPLACESEL` 适配器**，向 Scintilla 控件传递 UTF-8 buffer，不能混用 EM_REPLACESEL 或 UTF-16 参数。
* Chrome 普通 input/textarea 与 contenteditable 分开验证候选剪贴板/UIA 路径；不得用会覆盖全文的 UIA SetValue 冒充插入。VS Code 编辑器、搜索框和内置终端分别建矩阵，不因进程相同而共享结论。
* Windows Terminal 验证 Ctrl+Shift+V、Shift+Insert 和粘贴安全，强制合并单行并禁自动回车；无法区分 IDE 编辑器和终端时禁用自动回车。
* Ctrl/Shift/Alt 按下期间分别测试：等待用户释放或超时回退，不伪造 keyup，不留下卡住的修饰键。
* 用户切窗、焦点变化或复制新内容时停止自动操作；旧剪贴板快照不覆盖新内容。
* `WM_PASTE`、`SendInput` 和其他方式只按真实矩阵启用。`auto_press_enter` 不属于 MVP，且模型输出不能改变该安全决策。

独立 Injector 验证不加载音频/STT，仅向明确创建的测试文档输入固定字符串。兼容性矩阵按“应用版本 + 控件类型 + 注入方式 + 文本类型”记录，每单元默认至少重复 20 次：

```text
app/version/control、method、ASCII/CJK/emoji/multiline、attempts/successes、
success_rate、focus/modifier prerequisites、limitations、tested_at
```

结果保存到 `docs/compatibility/injection.md`；原始机器可读结果放运行时目录。`InjectionResult` 必须区分 attempted、test_confirmed、blocked 和 unknown，生产环境不得把 attempted 等同于目标已收到。

## 5. 核心数据模型与持久化

### 5.1 Power Mode 配置（Profile）

```json
{
  "id": "coding-vscode",
  "name": "编程与技术文档模式",
  "enabled": true,
  "order": 100,
  "match_rules": {
    "processes": ["code.exe", "cursor.exe", "pycharm64.exe"],
    "title_regex": "",
    "url_regex": ""
  },
  "stt_override": null,
  "enable_enhancement": true,
  "llm_model": "deepseek-chat",
  "system_prompt": "保留英文技术名词、变量名和驼峰命名；将口述代码注释整理为精炼技术表述。",
  "use_screen_context": false,
  "paste_shortcut": "ctrl+v",
  "terminal_mode": "auto",
  "strip_trailing_period": false,
  "auto_press_enter": false
}
```

`terminal_mode` 支持 `auto / force_on / force_off`；即使 `force_off` 也不得绕过全局终端安全底线。`auto_press_enter` 是保留字段，默认 false，MVP 不执行。

### 5.2 个人词典与替换规则

* `Vocabulary`：词条列表，可按实际引擎能力提供给 Whisper prompt 和 LLM。
* `WordReplacement`：`{ "pattern": "库伯内特斯", "replacement": "Kubernetes", "match_mode": "pinyin | exact | regex" }`。
* 替换规则必须记录优先级、启用状态和测试样例；用户正则需限制长度和异常处理。

### 5.3 历史与恢复记录（history.sqlite -> transcriptions）

| 字段 | 类型 | 说明 |
| :--- | :--- | :--- |
| `id` | TEXT (UUID) | Job ID |
| `sequence` | INTEGER | 单调递增的录音顺序 |
| `created_at` / `updated_at` | DATETIME | 创建和最后更新时间，统一 UTC |
| `audio_path` | TEXT | 临时或归档音频路径，音频本身不是 SQLite BLOB |
| `duration_ms` | INTEGER | 有效语音时长 |
| `app_process` | TEXT | 触发时前台进程名 |
| `profile_id` | TEXT | 命中 Profile |
| `raw_text` | TEXT | STT 原始识别文本，在 LLM 前写入 |
| `enhanced_text` | TEXT | 最终输出文本，未润色时同 raw_text |
| `stt_engine` | TEXT | 实际使用的 STT 引擎 |
| `stt_latency_ms` / `llm_latency_ms` | INTEGER | 分阶段耗时 |
| `end_to_end_latency_ms` | INTEGER | 松手到注入动作结束或安全回退 |
| `status` | TEXT | transcribing / enhancing / waiting_for_user / success / llm_fallback / no_speech / cancelled / failed |
| `injection_status` | TEXT | not_attempted / attempted / blocked_target / blocked_focus / blocked_clipboard / copied_by_user |
| `error_reason` | TEXT | 可诊断但不包含密钥的错误摘要 |

* SQLite 使用事务和 WAL；Job 创建、原始稿保存、最终状态更新分别可恢复。
* 本地文本历史默认开启用于防丢字，并在首次启动时明确告知；支持关闭、保留天数和一键清空。
* 成功任务的临时音频默认删除；长期录音归档默认关闭。
* 失败或崩溃残留录音默认保留 7 天并设置总容量上限（默认 500 MB），提供重试、删除和立即清理入口。
* 敏感应用模式不持久化文本和长期音频，例外行为必须明确展示。

#### 5.3.1 Schema 版本与迁移机制

数据库必须支持**顺序迁移**，每次启动时检查 `schema_version` 并按序执行 `migration_001`、`migration_002` 等脚本。

```text
schema_migrations
  version: INTEGER PRIMARY KEY
  applied_at: DATETIME
  checksum: TEXT   -- 脚本 SHA256，防止意外篡改
```

规则：

1. **顺序执行**：从当前版本 +1 开始，依次执行到最新 migration；禁止跳过中间版本。
2. **事务保护**：每个 migration 在独立事务中运行；失败时 ROLLBACK，数据库保持 migration 前状态。
3. **失败处理**：
   - 迁移失败时保留原始数据库文件（重命名为 `history.sqlite.bak.<timestamp>`）。
   - 向用户展示明确错误（如"数据库升级失败，历史记录未受影响"），不静默降级。
   - 应用进入只读或受限模式，禁止在未知 schema 上继续写入。
4. **版本识别**：启动日志和诊断面板可查询当前 `schema_version`。
5. **向后兼容**：新增字段必须有默认值或允许 NULL；删除字段先标记弃用，保留至少一个 major 版本。

示例 migration 脚本：

```python
# src/shiyan/storage/migrations/migration_001_initial.py
def apply(conn: sqlite3.Connection) -> None:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS transcriptions (
            id TEXT PRIMARY KEY,
            ...
        )
    """)
```

## 6. 安全、隐私与边界条件

### 6.1 本地数据存储策略

统一用户数据目录（默认 `%LOCALAPPDATA%\Shiyan`，可通过环境变量覆盖）：

```text
%LOCALAPPDATA%/Shiyan/
├── config/
│   └── config.json          # 用户配置（API Key 不在此文件）
├── database/
│   ├── history.sqlite       # 听写历史与恢复记录
│   └── history.sqlite.bak.* # 迁移失败时的自动备份
├── audio/
│   ├── recordings/          # 临时/失败录音（默认保留 7 天，上限 500 MB）
│   └── archived/            # 长期归档录音（默认关闭）
├── models/                  # 本地模型（开发时，用户可自定义路径）
└── logs/
    └── shiyan.log           # 滚动日志，默认保留 7 天
```

数据保留策略：

| 数据类型 | 默认保留 | 用户可控 | 敏感模式行为 |
|----------|----------|----------|--------------|
| 文本历史（transcriptions） | 永久（可关闭） | 关闭、保留天数、一键清空 | 不写入数据库 |
| 成功任务录音 | 不保留 | 可开启归档 | 不保留 |
| 失败/崩溃录音 | 7 天 / 500 MB | 立即清理、调整上限 | 不保留 |
| 日志 | 7 天 | 调整级别和保留天数 | 不记录识别文本 |
| 配置 | 永久 | 导出/导入/重置 | 强制本地链路 |

### 6.2 日志内容边界

默认日志**不得**记录以下内容：

- 完整识别文本（`raw_text` / `enhanced_text`）—— 可记录长度和状态，不记录内容。
- 选区文本或屏幕 OCR 结果。
- API Key 或凭据（即使脱敏也不得记录）。
- 用户剪贴板内容的任何片段。

允许记录的内容示例：

- Job ID、状态迁移、注入方式、延迟毫秒数。
- 目标进程名（不含窗口标题中的敏感信息）。
- 错误类型和原因（不含完整堆栈中的用户数据）。
- 音频时长、帧数、采样率等设备元数据。

### 6.3 API Key 保护

- 生产环境 API Key 必须存储在 **Windows Credential Manager**（`keyring`）或 **DPAPI** 加密数据中，不得以明文出现在 `config.json`、日志或异常报告中。
- 首次输入 API Key 时明确告知用户存储方式；支持删除和重新录入。
- 严格离线模式下，即使配置文件中残留云端 Key，也不发起任何云请求。

### 6.4 隐私与边界条件

1. **严格离线模式**：配置层禁止听写链路的一切云 STT/LLM 请求；模型下载和更新检查必须单独授权，不得隐式绕过。
2. **分级云端授权**：分别记录发送音频、识别文本、选区、屏幕 OCR 的授权；Profile 不能越权扩大全局授权。
3. **多显示器和 DPI**：按目标窗口显示器几何和 DPR 计算，覆盖副屏 100%、主屏 150% 的混合环境。
4. **远程桌面、UAC 和游戏**：Hook、UIA 和注入不可用时安全回退；支持黑名单进程忽略热键。
5. **焦点与并发输入**：覆盖处理期间用户继续输入、切换焦点、修改选区、复制新内容、目标窗口关闭和程序退出。
6. **测试矩阵**：至少覆盖 Notepad/RichEdit、Scintilla、Chrome 普通输入框与 contenteditable、VS Code 编辑器/搜索框/终端、Windows Terminal、微信、Word，以及高权限目标、RDP、混合 DPI、修饰键状态和常见剪贴板格式。注入矩阵记录重复次数与成功率，不能只记录“支持/不支持”。
7. **发布合规**：PyInstaller/Nuitka 使用文件夹模式；保留 PySide6/Qt 的 LGPL 声明和对应源码/重新链接所需信息，发布前完成第三方模型与代码许可证清单。

### 6.5 进程生命周期与单实例

* 打包 EXE、`python -m shiyan` 和安装后的 `shiyan` 命令共享同一用户级单实例标识；同一 Windows 用户会话内只允许一个主进程。
* 在创建 `QApplication`、打开数据库、启动 STT worker 和安装全局热键之前获取 Windows Named Mutex。第二次启动检测到锁已存在时立即退出，并 best-effort 唤起已有实例的 HUD。
* 主进程异常退出后由操作系统释放 Mutex，不依赖正常退出清理；STT worker 子进程不得持有或继承该锁。
* 单实例不得用数据库文件锁代替：数据库锁只保护存储，不能阻止重复全局热键、HUD 和音频设备占用。
* 验收包括连续双击 EXE、`python -m shiyan` 与 EXE 交叉启动、主进程异常退出后重启，均不会出现多个托盘图标、多个 HUD 或重复热键响应。

## 7. 技术栈与开发里程碑

### 7.1 技术栈

* Python `>=3.13,<3.14`，src layout，核心逻辑不依赖 Qt；其他解释器版本验证后再放宽。
* PySide6：HUD、托盘和设置；首版不做背景模糊。
* UI/热键主进程 + 独立本地推理进程。
* `sounddevice` + `sherpa-onnx`（SenseVoice + Silero VAD）；`faster-whisper` 为后续可选 GPU 引擎。
* `pywin32` + `ctypes` + `psutil` + `uiautomation` + PyWinRT。
* `config.json`、`profiles.json`、SQLite；密钥进入 Windows 凭据管理器。
* Ruff + pytest + mypy 作为基础质量工具；PyInstaller/Nuitka 文件夹模式 + Inno Setup。

### 7.2 Milestone 0：工程初始化与技术验证

* 建立 venv、pyproject、src layout、开发依赖、lint/type/test、Git 忽略规则和启动冒烟测试。
* 验证非激活 HUD 的显示、拖拽和销毁，以及钩子线程到核心/Qt 的事件传递。
* 先完成不接 STT 的 Recorder 独立测试：MockAudioSource、Hotkey 创建会话、实时临时文件、AudioArtifact、切窗/连续/取消/设备异常、文件完整性和崩溃恢复。
* 先完成不接 STT 的 Injector 能力矩阵：Notepad EM_REPLACESEL、Scintilla SCI_REPLACESEL、Chrome 两类输入、VS Code 三类控件、Windows Terminal、修饰键和剪贴板竞争。
* 验证真实麦克风原生格式、重采样、环形缓冲、临时 WAV 和 SenseVoice 延迟。
* 验证推理进程 IPC、超时、取消、崩溃重启和迟到响应丢弃。
* 打通最窄端到端链路：热键 -> 录音 -> STT -> 安全粘贴 -> 剪贴板恢复。
* 在真实应用中测量焦点、剪贴板、终端和延迟，形成基线报告。

### 7.3 Milestone 1：MVP

* 简单热键、基础 HUD、托盘、录音/VAD、SenseVoice、安全粘贴。
* 纯本地语音转文字，不做 LLM/Ollama 润色；文本清理仅使用 Stage 1/3 确定性规则。
* 最小但完整的 SQLite 历史与崩溃恢复，不等待 M2。
* 基础终端进程识别、目标/焦点校验、ClipboardManager、最近结果找回。
* 不含连续录音、混合热键、自动回车、选区指令和屏幕 OCR。

### 7.4 Milestone 2：核心体验

* 混合热键（可自定义，支持右 Ctrl / 左 Ctrl / Caps Lock / F13-F20 等）、连续录音队列和完整性能面板。
* 历史管理、清理策略、恢复入口。
* **设置窗口**：宣纸卡片式布局，支持热键选择、队列容量、录音时长上限、历史保留策略和严格离线开关；录音上限自动结束会话，历史开关控制实际写入，保留策略启动及每日执行，配置热重载无需重启。
* **HUD 状态管理优化**：状态聚合（HUDController）、Success 自动恢复（~1.2s）、Blocking 持续状态与自动解除、Processing 自动流转。Customizing 编辑面板推迟到 M4/M5。
* 详见 [docs/hud-design.md](./hud-design.md) M2 范围。

### 7.5 Milestone 3：严格离线与本地润色

* Ollama 本地润色、严格离线开关和资源调度。
* 可选 Audio Ducking。

### 7.6 Milestone 4：场景与词库

* Profile 路由、词典与确定性替换、选区指令模式。
* 受限自动回车作为独立可选功能，完成用户输入和焦点变化测试后才能启用。

### 7.7 Milestone 5：完善与发布

* 可选 OCR、URL 匹配、设置界面、faster-whisper、模型管理、安装包和许可证材料。

### 7.8 MVP 验收标准

* 断网、worker 崩溃、主进程重启和切换窗口时，已有录音或识别文本均可按隐私策略恢复。
* M1 不涉及云端 LLM，因此无 LLM 超时场景；M3 接入 LLM 后补充该项。
* HUD 显示、拖拽和消失不改变输入焦点。
* 目标失焦时不会写入错误窗口，也默认不覆盖剪贴板。
* 用户处理期间复制的新内容不会被恢复操作覆盖。
* 用户继续输入、选区变化或焦点不确定时不会自动回车或覆盖选区。
* 在终端中听写不会自动执行命令。
* 严格离线模式产生零云端听写请求；敏感配置不出现在明文配置和日志中。

## 8. 项目目录结构

```text
shiyan/
├── pyproject.toml
├── README.md
├── .gitignore
├── docs/
│   ├── design.md
│   ├── tasks.md
│   ├── issues.md
│   ├── m0-validation.md
│   └── compatibility/
│       └── injection.md
├── assets/                  # 图标、提示音
├── models/                  # 开发用模型，加入 .gitignore
├── src/shiyan/
│   ├── __main__.py          # 程序入口
│   ├── app.py               # 组装模块、管理生命周期
│   ├── core/                # 编排层，不依赖 Qt
│   │   ├── coordinator.py   # RecordingSession
│   │   ├── job_queue.py     # DictationJob 队列和顺序
│   │   ├── events.py        # 核心事件
│   │   └── models.py        # Job、TargetSnapshot、Profile、ContextSnapshot
│   ├── audio/
│   │   ├── source.py       # AudioSource / NativeAudioSource / MockAudioSource
│   │   ├── artifact.py     # AudioArtifact 与完整性校验
│   │   ├── recorder.py
│   │   ├── vad.py
│   │   └── ducking.py
│   ├── stt/
│   │   ├── base.py
│   │   ├── sensevoice.py
│   │   ├── faster_whisper.py
│   │   ├── cloud.py
│   │   └── worker.py
│   ├── context/
│   │   ├── window.py
│   │   ├── selection.py
│   │   ├── browser_url.py
│   │   ├── ocr.py
│   │   └── privacy.py
│   ├── pipeline/
│   │   ├── replacements.py
│   │   ├── prompt.py
│   │   ├── llm.py
│   │   ├── postprocess.py
│   │   └── router.py
│   ├── platform_win/
│   │   ├── hotkey.py
│   │   ├── injector.py
│   │   ├── clipboard.py     # 唯一 ClipboardManager
│   │   ├── injection_matrix.py
│   │   └── elevation.py
  ├── storage/
  │   ├── config.py
  │   ├── history.py           # SQLite 连接、WAL、事务和 schema_version 管理
  │   ├── migrations/          # 顺序迁移脚本
  │   │   ├── migration_001_initial.py
  │   │   └── migration_002_add_recovery_fields.py
  │   ├── dictionary.py
  │   ├── recovery.py          # 崩溃残留 WAV 和未完成 Job 恢复
  │   └── secrets.py           # Windows Credential Manager / DPAPI 封装