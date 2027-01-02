# 拾言 / Scripta — HUD Design Specification

- **文档版本**：v1.3
- **状态**：设计基线（供 M2 UI 实现与验证使用）
- **适用范围**：Windows 桌面端浮动 HUD、快捷键交互、转录任务状态反馈
- **视觉基线**：方案 A「宣纸磨砂」，见 `docs/hud_ui_design/`
- **M2 范围**：HUD 状态聚合与自动恢复、队列容量对齐、Success/Blocking 状态管理；Toggle 改为双击触发；Idle/Recording 默认紧凑、Hover 展开；Customizing 编辑面板推迟到 M4/M5
- **项目定位**：个人兴趣开源项目
- **产品标语**：Words worth keeping.

---

## 1. 产品目标

拾言 HUD 是一个轻量、非模态的语音输入状态栏（Floating HUD）。它不是主窗口，也不是任务管理器；它存在的主要目的是让用户在使用其他应用时，仍然清楚地知道拾言正在做什么，并能完成最必要的交互。

### 1.1 设计目标

1. **状态清晰**：用户能迅速分辨空闲、录音、转录、阻塞和编辑等状态。
2. **低干扰**：HUD 尽可能小，不遮挡用户当前应用，不要求用户频繁操作。
3. **快捷优先**：开始和结束录音主要通过全局快捷键完成。
4. **快速上屏**：默认使用 Direct Mode，转录完成后自动尝试将文本插入目标应用。
5. **可靠恢复**：上屏失败、任务失败或队列已满时，不静默丢失用户内容。
6. **可扩展**：HUD 展示层与录音、转录、队列、文本注入等业务模块解耦。

### 1.2 非目标

HUD v1.0 不负责：

- 展示完整任务历史或详细队列列表。
- 展示复杂的 ASR 参数、模型状态或调试信息。
- 代替设置窗口、历史记录窗口或日志查看器。
- 要求用户逐条审核每次转录结果。
- 在 HUD 中提供完整的音频编辑能力。
- 在 HUD 中显示完整转录文本预览（避免泄露敏感内容，也避免分散注意力）。仅在上屏失败时显示简短提示和复制入口。

---

## 2. 已确定的产品决策

| 主题 | 决策 |
|---|---|
| 默认上屏模式 | **Direct Mode**：转录完成后自动尝试上屏 |
| 录音方式 | **Push-to-Talk 与 Toggle 均支持**，由用户在设置中选择 |
| 队列展示 | **只显示未完成任务数量**，不在 HUD 中展开任务列表 |
| HUD 形态 | 小型、横向、悬浮胶囊；编辑状态可展开为面板 |
| 默认交互 | 全局快捷键优先，鼠标操作作为补充 |
| 编辑结果 | Customizing 编辑面板 **推迟到 M4/M5**，M2 仅预留接口；上屏失败恢复通过历史面板完成 |
| 成功反馈 | 短暂显示“已上屏”，随后回到常态 |
| 失败处理 | 保留转录文本，提供复制或重新上屏等恢复方式 |

---

## 3. HUD 状态与任务状态

需要区分 **HUD 当前交互状态** 和 **后台 Dictation Job 生命周期**。二者不能合并成一个互斥状态枚举。

例如：用户可能正在编辑任务 A，而后台仍在转录任务 B。因此 HUD 可以处于 Customizing，后台任务仍然处于 Transcribing。

### 3.1 HUD 交互状态

建议实现以下四种核心交互状态：

```python
from enum import Enum


class HUDState(str, Enum):
    IDLE = "idle"
    RECORDING = "recording"
    BLOCKED = "blocked"
    CUSTOMIZING = "customizing"  # M4/M5 实现，M2 仅预留接口
    # PROCESSING 是展示状态/后台活动指示，不是独立交互状态
```

**Processing 是一种 HUD 展示状态/后台活动指示，不一定是独立的交互状态。** 当 HUD 没有处于 Recording、Blocked 或 Customizing，且存在未完成任务时，可以显示 Processing 外观。

这样可以避免后台任务正在处理时，HUD 被强制锁定在 Processing，无法表达用户正在进行的其他交互。

### 3.2 Dictation Job 状态

每次录音形成一个独立任务。建议使用以下生命周期：

```python
class JobState(str, Enum):
    RECORDED = "recorded"
    QUEUED = "queued"
    TRANSCRIBING = "transcribing"
    READY = "ready"
    INSERTING = "inserting"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
```

状态含义：

| Job 状态 | 含义 |
|---|---|
| RECORDED | 音频已完成录制，尚未进入队列 |
| QUEUED | 等待转录 |
| TRANSCRIBING | ASR 正在处理 |
| READY | 已得到文本，等待上屏或用户操作 |
| INSERTING | 正在尝试将文本插入目标应用 |
| COMPLETED | 已成功完成上屏 |
| FAILED | 转录或上屏失败，需要恢复处理 |
| CANCELLED | 用户取消任务 |

任务状态应由任务/服务层维护，HUD 只订阅状态变化并渲染，不直接承担任务调度职责。

### 3.3 状态优先级

当多个条件同时成立时，HUD 应按以下优先级决定主视觉：

1. **CUSTOMIZING**：用户正在编辑文本，不能被后台 Processing 覆盖。
2. **RECORDING**：正在采集音频，必须提供最明确的录音反馈。
3. **BLOCKED**：当前不能开始新录音，需要解释原因。
4. **PROCESSING**：没有更高优先级交互状态，但后台存在未完成任务。
5. **IDLE**：没有录音、编辑或后台任务。

注意：队列容量是否已满，应在接受新的录音请求时进行判断。若录音已经开始，不应仅因为后台任务数量变化而突然中断当前录音。容量策略必须避免“开始录音后才发现无法提交”的情况。

**实现映射**：
- `IDLE`：无录音、无未完成任务
- `RECORDING`：`RecordingStateMachine` 处于 `RECORDING_PENDING/PTT/TOGGLE`
- `BLOCKED`：队列满（`DictationJobQueue.has_capacity == False`）
- `CUSTOMIZING`：用户主动打开编辑面板（M4/M5 实现，M2 仅预留接口）
- `PROCESSING`（展示状态）：`active_job_count > 0` 且非上述状态

状态判定伪代码：

```python
def compute_state(self) -> HUDState:
    if self._customizing:  # M4/M5
        return HUDState.CUSTOMIZING
    if self._recording:
        return HUDState.RECORDING
    if not self._queue.has_capacity:
        return HUDState.BLOCKED
    if self._queue.active_count > 0:
        return HUDState.PROCESSING  # 展示状态
    return HUDState.IDLE
```

---

## 4. 视觉与布局规范

### 4.1 基础形态

- 默认采用横向圆角胶囊，视觉高度 **44px**，圆角半径 22px。
- 使用宣纸半透明米白底、细棕边和轻量投影；透明窗口四周额外预留阴影边距，不能把阴影计入胶囊高度。
- 品牌图标使用小尺寸 SVG 毛笔直接渲染；「拾言」使用宋体/思源宋体回退及适度字距。
- HUD 应始终处于非模态状态，不抢占键盘焦点。
- 采用内容驱动的自然宽度，优先显示图标、短标签和必要数字，避免固定宽度留下空白。
- 颜色用于区分状态，但不能成为唯一的状态表达方式；同时使用文字和图标。
- 允许用户拖动 HUD；具体停靠、屏幕边缘吸附可在后续版本实现。
- HUD 不应遮挡当前输入区域；位置和屏幕边界处理应由窗口层负责。

### 4.2 尺寸与动效

- Idle 未 Hover：仅显示「毛笔 + 拾言」，使用紧凑自然宽度。
- Recording 未 Hover：显示「毛笔 + 拾言 + 分隔线 + 四根律动声波 + 聆听中」，隐藏秒数、结束提示和队列信息。
- Idle / Recording Hover：保持左边缘不动，向右展开快捷键提示、录音时长和结束/取消操作。
- Processing / Blocked：保持完整状态信息，不套用 Idle/Recording 的 Hover 折叠规则。
- Customizing：展开为独立编辑面板。
- 状态切换使用短促、克制的过渡动画。
- 不使用持续闪烁、强烈弹跳或高频动画。
- 动画不能影响快捷键响应或录音流程。

建议的初始视觉方向：

| 状态 | 视觉语义 | 宣纸版色彩策略 |
|---|---|---|
| Idle | 安静、可用 | 米白宣纸底、墨色文字 |
| Recording | 麦克风正在采集 | 宣纸底 + 赭石/朱砂律动声波 |
| Processing | 后台处理中 | 宣纸底 + 蓝灰状态文字 |
| Blocked | 暂时不能开始新录音 | 浅琥珀底 + 琥珀提示 |
| Customizing | 文本编辑 | 淡紫宣纸底（M4/M5） |
| Success | 已成功上屏 | 淡绿宣纸底 + 绿色勾选 |
| Error | 操作失败 | 淡朱砂底 + 朱砂错误提示 |

首版使用 92% 左右不透明宣纸底与阴影模拟磨砂，不强依赖 DWM Acrylic；避免在不同壁纸和透明圆角窗口上出现兼容问题。

---

## 5. 各状态交互设计

### 5.1 Idle — 空闲

**目标**：让用户知道拾言已就绪，但不持续吸引注意力。

展示内容：

- 拾言图标或简短品牌标识。
- Ready / 就绪提示。
- 当前录音快捷键提示（仅 Hover 展开时显示）。

行为：

- 不显示 `0` 个任务。
- 未 Hover 时默认只显示图标和「拾言」，Hover 后展开；离开后恢复紧凑。
- 用户按住或快速双击配置好的录音快捷键后进入 Recording。
- HUD 不应要求用户点击它才能开始录音。

### 5.2 Recording — 录音中

**目标**：明确提示麦克风正在工作，并清晰说明如何结束或取消录音。

展示内容：

- 未 Hover：毛笔、「拾言」、分隔线、四根律动声波和「聆听中」，不显示秒数。
- Hover：额外显示录音时长、当前模式对应的结束提示和取消操作提示。
- 律动声波由状态驱动，不展示真实 RMS 波形；动画仅更新声波区域，不重绘整个胶囊。

行为：

- Push-to-Talk：按住快捷键开始；松开后结束录音并提交任务。
- Toggle：快速双击快捷键开始；启动后单击同一快捷键结束录音并提交任务。
- 用户可通过取消快捷键取消当前录音，不创建转录任务。
- 录音结束后，音频交给任务层，HUD 根据后台任务情况转为 Processing 或 Idle。

注意事项：

- 波形没有输入时可能保持较低幅度，但不能让用户误以为录音已停止。
- 录音时长必须真实反映当前录音会话。
- 快捷键状态需要正确处理按键重复、修饰键释放和窗口切换。
- Push-to-Talk 的按下/松开必须成对处理；应用失焦、快捷键钩子异常等情况需要有安全收尾策略。

### 5.3 Processing — 转录处理中

**目标**：告知用户后台仍有任务，不阻碍用户继续工作或发起下一次录音。

展示内容：

- “正在处理”或“正在转录”短标签。
- 未完成任务数量，例如 `2`。
- 可选的轻量进度动画。

队列数量定义：

> HUD 数字表示当前未完成的 Dictation Job 总数，不是等待队列长度，也不是仅指正在运行的 ASR 数量。

建议计数包含：

- QUEUED
- TRANSCRIBING
- READY（尚未完成上屏或后续处理）
- INSERTING

不包含：

- COMPLETED
- FAILED（失败任务已从活动队列移出并进入可恢复结果/历史区时）
- CANCELLED

实现时必须明确 FAILED 的归属：如果失败任务仍占用队列容量，则它也必须计入数量；更推荐失败任务从活动队列释放容量，同时保留结果和错误信息供用户恢复。

行为：

- 只显示数字，不显示任务列表。
- 用户可以在后台处理期间继续录音，直到达到容量上限。
- 任务完成后数量自动更新。
- 如果没有未完成任务，回到 Idle 外观。

### 5.4 Blocking — 队列已满

**目标**：明确解释为什么无法开始新录音，而不是让快捷键看起来失灵。

展示内容：

- 警示图标。
- “暂时无法开始录音”或“队列已满”。
- 当前未完成任务数，例如“当前有 5 个任务正在处理中”。
- 可选的“稍后重试”提示。

行为：

- 新的录音请求被拒绝，不创建新的录音会话。
- 通过 HUD 文字/短暂提示反馈快捷键被拒绝。
- 已存在的任务继续处理。
- 当活动任务数低于容量上限后自动解除阻塞。
- **实现机制**：`HUDController` 订阅队列事件（`submitted`/`removed`/`updated`），在每次事件后重新计算状态。当 `has_capacity` 从 `False` 变为 `True` 时，自动从 `BLOCKED` 恢复到 `PROCESSING` 或 `IDLE`。
- 不要求用户手动点击“恢复”。
- Blocking 不应阻止用户查看历史、复制已有结果或处理失败任务。

容量策略：

- 初始实现可将最大未完成任务数设为配置项，**当前默认值为 3**。
- `3` 是 M2 的工程默认值，与当前 `DictationJobQueue.MAX_UNFINISHED` 对齐；后续 M3 设置界面可开放用户配置。
- 该值应根据真实 ASR 性能、音频时长和内存使用情况调整。
- 容量检查应发生在开始新录音之前。
- 对 Toggle 模式，开始录音时检查容量；录音过程中不要因计数变化而强行中断。
- 对 Push-to-Talk，按下时检查容量；若被拒绝，应忽略对应的松开事件，避免状态错乱。

### 5.5 Customizing — 编辑转录结果

> **M2 范围**：Customizing 状态在 `HUDState` 枚举中预留，但不实现编辑面板 UI。上屏失败后的恢复通过历史面板（M2-004 已实现）完成。Customizing 完整实现推迟到 M4/M5。

**目标**：提供可选的文本编辑和恢复能力，不改变 Direct Mode 的默认体验。

进入方式：

- 用户通过快捷键或 HUD 操作主动打开最近一次结果。
- 上屏失败后，用户选择编辑/处理结果。
- 后续可增加设置项，让用户选择某些场景下先审核再上屏；该能力不属于默认路径。

展示内容：

- 可编辑的转录文本区域。
- 字数/字符数等轻量统计（可选）。
- 取消按钮。
- “确认并上屏”按钮。

行为：

- 编辑状态下，后台其他任务仍可继续处理。
- 编辑文本应与原始 ASR 结果区分保存，避免覆盖原始结果导致无法恢复。
- 用户确认后进入上屏流程。
- 用户取消编辑时，应按明确的产品规则处理：建议关闭编辑面板但保留结果，不默认删除文本。
- 如果目标应用/输入焦点已变化，应在上屏前进行安全检查；无法确认安全时，提示用户复制文本或重新选择目标。

### 5.6 Success — 成功反馈

成功不是长期驻留状态，而是短暂反馈。

展示内容：

- 绿色勾选图标。
- “已上屏”。

行为：

- 建议显示约 **1.2 秒**，之后回到 Processing 或 Idle。
- **实现归属**：由 `HUDController` 通过 `QTimer.singleShot(1200, self._restore_state)` 实现。恢复时重新计算当前应展示的状态（Processing 或 Idle），而不是简单清空文本。
- 如果还有其他未完成任务，回到 Processing 外观并显示最新数量。
- 不应因成功提示而阻止下一次录音。
- 成功反馈不能抢走目标应用的键盘焦点。

### 5.7 Error — 失败反馈

错误反馈需要区分至少两类情况：

1. **转录失败**：没有得到可用文本。
2. **上屏失败**：已经得到文本，但未能可靠插入目标应用。

上屏失败尤其重要：文本必须保留，不能因为注入失败而丢失用户内容。

建议操作：

- 复制文本。
- 重新尝试上屏。
- 打开编辑面板。

错误提示应简短，不在 HUD 中展示堆栈或技术日志。详细错误留给日志/诊断界面。

---

## 6. 录音模式与快捷键

### 6.1 Push-to-Talk

典型流程：

1. 用户按住录音快捷键。
2. HUD 进入 Recording。
3. 用户说话。
4. 用户松开快捷键。
5. 录音结束，创建任务并进入后台处理。

必须处理：

- 快捷键按下和释放事件配对。
- 快捷键重复触发。
- 用户切换窗口。
- 应用失焦或快捷键监听异常。
- 用户在录音过程中触发取消快捷键。

### 6.2 Toggle

典型流程：

1. 用户在默认 300ms 窗口内快速双击快捷键。
2. HUD 进入 Recording。
3. 用户说话。
4. 用户再单击一次快捷键。
5. 录音结束并提交任务。

必须处理：

- 第一次单击只形成候选；超时后回到 Idle，不保留录音任务或临时音频。
- 第二次按下才启动正式 Toggle 会话，而不是误把第一次短按当成免提。
- Toggle 启动后的下一次单击结束当前录音，不创建第二个录音会话。
- 自动重复 keydown 不得被计为第二次点击。
- 取消快捷键与结束快捷键不能产生歧义。

### 6.3 快捷键原则

- 快捷键应可在设置中修改。
- HUD 显示的快捷键提示必须来自实际配置，不应硬编码。
- **M2 实现**：`HUDViewModel.shortcut_hint` 从 `Config` 读取当前热键配置，HUD 启动时动态生成提示文本。
- 全局快捷键监听层不应直接操作 UI 控件；应发送明确的应用事件。
- 快捷键事件应在录音服务和 HUD 之间通过控制器/协调层分发。

---

## 7. Direct Mode 与文本上屏

Direct Mode 是拾言默认工作路径：

1. 录音结束。
2. 创建 Dictation Job。
3. ASR 处理音频。
4. 生成文本。
5. 尝试将文本插入录音开始时关联的目标应用/输入上下文。
6. 成功则短暂显示 Success。
7. 失败则保留文本并显示可恢复的错误状态。

### 7.1 目标窗口与焦点

不要简单地在 ASR 完成时向“当前焦点窗口”盲目注入文本。

建议在录音开始时记录必要的目标窗口/焦点上下文，并在真正上屏前重新验证目标是否仍然有效、是否适合插入。具体可用信息和安全策略由 injection 模块定义。

如果用户在转录期间主动切换到了另一个窗口，不应默认把文本插入新窗口。无法安全判断时，应保留文本并要求用户手动处理。

### 7.2 上屏失败的恢复

- 文本结果必须先可靠保存，再执行注入。
- 注入失败不等于转录失败。
- 不自动无限重试，避免重复插入。
- 用户主动重试时，应提示可能的重复插入风险（如果无法确认目标应用是否已接收文本）。
- 提供复制文本的路径。

---

## 8. 状态转换与事件

### 8.1 主要流程

```mermaid
stateDiagram-v2
    [*] --> Idle
    Idle --> Recording: Start recording
    Recording --> Idle: Cancel
    Recording --> Processing: Stop and enqueue
    Idle --> Processing: Job submitted
    Processing --> Idle: No active jobs
    Processing --> Blocking: Capacity reached
    Blocking --> Processing: Capacity available
    Blocking --> Idle: No active jobs
    Idle --> Customizing: Open result
    Processing --> Customizing: Open result
    Customizing --> Processing: Confirm / close, jobs remain
    Customizing --> Idle: Confirm / close, no jobs remain
```

说明：

- Processing 是后台任务活动的呈现状态。
- Customizing 可以与后台 Processing 并行。
- Blocking 是对新录音请求的限制，不应取消或暂停现有任务。
- 具体状态由协调层综合当前交互状态和任务状态决定。

### 8.2 建议事件

```python
# Illustrative event names; implementation may use signals or typed events.

RecordingStarted
RecordingStopped
RecordingCancelled

JobCreated
JobQueued
JobTranscriptionStarted
JobTranscriptionSucceeded
JobTranscriptionFailed

InsertionStarted
InsertionSucceeded
InsertionFailed

QueueCapacityReached
QueueCapacityAvailable

CustomizationOpened
CustomizationConfirmed
CustomizationCancelled
```

HUD 应订阅状态/事件并更新显示，不应直接调用 ASR、录音设备或文本注入实现。

---

## 9. 建议的模块边界

建议保持以下职责边界：

| 模块 | 职责 |
|---|---|
| HUD View | 绘制界面、动画、按钮和文本 |
| HUD Controller / Presenter | 将应用状态映射为 HUD 展示模型 |
| Hotkey Manager | 监听并解释全局快捷键 |
| Recording Service | 录音开始、停止、取消和音频文件管理 |
| Job Manager / Queue | 创建任务、容量控制、任务调度 |
| Transcription Service | 执行 ASR 和文本后处理 |
| Text Injection Service | 验证目标并尝试上屏 |
| Result Store | 保存转录文本、原始结果和错误状态 |

HUD View 不应直接持有 ASR 模型或录音设备对象。

建议 HUD 使用单一的展示模型，例如：

```python
@dataclass
class HUDViewModel:
    state: HUDState
    active_job_count: int
    recording_duration_ms: int | None  # 来源：AudioRecordingSession.frame_count / 16000 * 1000
    recording_mode: str  # "ptt" | "toggle"
    shortcut_hint: str  # 来源：Config，动态生成
    message: str | None
```

具体字段可随实现调整；展示模型不应暴露不必要的内部任务对象。

**M2 实现**：新建 `ui/hud_controller.py`，订阅录音状态机、队列和注入结果，计算 `HUDViewModel` 并驱动 `NonActivatingHud` 更新。

---

## 10. 可访问性与易用性

- 状态不能只靠颜色区分；必须配合文字或图标。
- 文本和图标应有足够对比度。
- 关键操作应有快捷键，不应只依赖鼠标。
- 录音开始/结束应提供明确的视觉反馈。
- 不应使用过多动画或声音提示。
- 用户应能在设置中关闭非必要提示音（如果未来实现提示音）。
- 高 DPI 和 Windows 缩放比例下，HUD 不应模糊或错位。
- 多显示器、屏幕边缘和不同缩放比例需要纳入测试。

---

## 11. 非功能要求

### 11.1 响应性

- 快捷键响应不能等待 UI 动画完成。
- HUD 状态更新不应阻塞录音或 ASR 工作线程。
- ASR 不得在 UI 主线程执行。
- 长时间任务不能导致 HUD 无响应。

### 11.2 稳定性

- HUD 隐藏、缩小或移动不应影响录音任务。
- 关闭 HUD 展示不应意外丢弃正在处理的任务。
- 任务完成/失败事件应可安全地多次到达，不得造成重复插入。
- 任务数量应从任务管理器的真实状态计算，不应仅依赖 HUD 自己累加/递减。

### 11.3 隐私

- HUD 不展示不必要的转录内容预览。
- 不在 HUD 中暴露敏感音频或完整日志。
- 录音状态必须明确可见，避免用户不清楚麦克风是否正在工作。

---

## 12. 验收标准（Acceptance Criteria）

### Idle

- [ ] 启动后显示 Ready / 就绪。
- [ ] 空闲时不显示 `0` 个任务。
- [ ] HUD 不抢占当前应用的键盘焦点。
- [ ] 可通过快捷键开始录音。
- [ ] 连续录音 3 次后，HUD 状态自动从 Recording → Processing(3) → Processing(2) → Processing(1) → Idle，无需手动刷新。

### Recording

- [ ] Push-to-Talk 按住开始、松开结束。
- [ ] 单击热键不会进入 Toggle，也不会留下录音任务。
- [ ] 300ms 内快速双击进入 Toggle，启动后单击结束。
- [ ] 自动重复 keydown 不计为双击。
- [ ] 未 Hover 显示毛笔、「拾言」、律动声波与「聆听中」；Hover 后显示时长和结束提示。
- [ ] 胶囊视觉高度为 44px，阴影不被透明窗口裁切，SVG 在混合 DPI 下清晰。
- [ ] 取消操作不会创建转录任务。
- [ ] 录音过程中切换窗口不会导致快捷键状态错乱。

### Processing

- [ ] 录音结束后任务进入后台处理。
- [ ] HUD 显示准确的未完成任务数量。
- [ ] 后台处理期间仍可开始新录音，直到达到容量上限。
- [ ] 任务结束后数量正确更新。

### Blocking

- [ ] 达到容量上限后拒绝新的录音请求。
- [ ] 用户能看到队列已满的原因。
- [ ] 已有任务继续处理。
- [ ] 容量恢复后自动解除阻塞。
- [ ] 被拒绝的 Push-to-Talk 请求不会留下未配对的按键状态。

### Customizing

- [ ] 用户可以主动打开可编辑结果。
- [ ] 编辑文本不会覆盖或破坏原始 ASR 结果。
- [ ] 确认后执行上屏。
- [ ] 取消后结果仍按设计保留。
- [ ] 编辑期间后台任务仍可正常运行。

### Direct Mode / Injection

- [ ] 默认转录完成后自动尝试上屏。
- [ ] 不会盲目向 ASR 完成时的任意当前焦点窗口注入。
- [ ] 上屏失败时文本不会丢失。
- [ ] 用户可以复制或重新尝试上屏。
- [ ] 不会因重复事件而意外重复插入。

### Success / Error

- [ ] 成功时显示短暂“已上屏”反馈（约 1.2 秒）。
- [ ] 成功提示结束后自动回到正确的 Idle 或 Processing 外观。
- [ ] 转录失败和上屏失败可以区分。
- [ ] 错误提示不会展示技术堆栈。
- [ ] 队列满时进入 Blocking，容量恢复后自动解除。

---

## 13. 暂定参数与待验证事项

以下参数是开发起点，不是最终承诺：

| 参数 | 初始建议 | 后续验证 |
|---|---:|---|
| 最大未完成任务数 | **3** | 根据 ASR 速度、音频长度和资源占用调整；M3 设置界面可开放配置 |
| Success 提示时长 | 1–1.5 秒 | 可用性测试 |
| Toggle 双击窗口 | 300ms | 真实键盘误触与可用性测试 |
| HUD Hover 展开/收起 | 短促、克制 | 混合 DPI、多显示器与焦点测试 |
| HUD 默认位置 | 屏幕上方偏中或上次位置 | 多显示器/遮挡测试 |
| 动画时长 | 短促、克制 | 性能与可访问性测试 |

待验证问题：

1. Push-to-Talk 快捷键在不同应用和键盘布局下的可靠性。
2. Toggle 模式与取消快捷键是否存在冲突。
3. 不同 DPI、缩放比例和多显示器场景下的 HUD 定位。
4. 目标应用切换期间的安全上屏策略。
5. 队列容量与实际 ASR 性能之间的关系。
6. HUD 自动缩小/唤醒是否会干扰用户。

---

## 14. 设计原则总结

> 拾言不应该让用户觉得自己正在使用一个语音识别软件，而应该让用户觉得自己只是多了一种自然的文字输入方式。

落实到 HUD：

- **Visible when needed**：需要反馈时清晰可见。
- **Invisible when not needed**：不需要反馈时尽可能安静。
- **Shortcut first**：快捷键优先，鼠标交互补充。
- **Direct by default**：默认快速上屏，不强制审核。
- **Never lose text**：转录成功后，即使上屏失败，也必须保留结果。
- **Separate UI from work**：界面状态不能绑死后台任务生命周期。

这份文档是 HUD v1.0 的设计基线。实现过程中若发现交互或技术约束需要调整，应更新本文档及相应验收标准，避免设计文档与实际行为长期不一致。
