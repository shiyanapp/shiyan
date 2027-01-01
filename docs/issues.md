# 拾言故障与风险清单

> 用于后续排查，不替代 [任务清单](./tasks.md) 或 [M0 验证报告](./m0-validation.md)。修复后保留条目并更新“状态/验证记录”，不要直接删除历史。

## 状态与优先级

- **已确认**：在当前机器上实际复现。
- **阻塞**：阻止 M0/MVP 或通用使用。
- **待验证**：有明确风险，但不能在测试前称为故障。
- **未实现**：设计所需能力尚未完成。
- **已缓解**：存在补偿措施，仍需保留监控。
- **已修复**：已有修复和回归验证。

优先级：P0 = 核心链路受阻；P1 = 可靠性/数据安全；P2 = 兼容性、体验或性能。

## 总览

| ID | 问题 | 状态 | 优先级 | 主要代码 |
| --- | --- | --- | --- | --- |
| BUG-INJ-001 | 通用合成键盘输入未送达 | 已缓解、有回退 | P0 | `platform_win/input.py` |
| BUG-STT-001 | worker 崩溃后第二次启动 exit 15 | 已修复 | P0 | `stt/worker.py` |
| BUG-INJ-002 | WM_PASTE 跨进程注入不稳定 | 已确认 | P1 | `platform_win/injector.py` |
| BUG-TERM-001 | 真实终端和 IDE 内置终端未验证 | 待验证、M1 | P1 | `platform_win/terminal.py` |
| BUG-CLIP-001 | 180ms 剪贴板恢复窗口无通用保证 | 待验证、M1 | P1 | `platform_win/clipboard.py` |
| BUG-REC-001 | 主进程崩溃恢复和 worker 进程树清理未完成 | 未实现、M1 | P1 | `storage/recovery.py`、`stt/worker.py` |
| BUG-REC-002 | 测试版只有 JSONL，缺少 SQLite 事务与保留策略 | 已缓解、M1 | P1 | `storage/history.py` |
| BUG-FOCUS-001 | 用户并发输入、选区变化和 Notepad 多标签页 | 待验证、M1 | P1 | `context/window.py`、`ui/notepad_demo.py` |
| BUG-HUD-001 | HUD 拖拽、混合 DPI 和多应用焦点 | 已验证/待验证、M1 | P1 | `ui/hud.py` |
| BUG-AUDIO-001 | 拔设备、默认设备变化、无设备、睡眠恢复 | 待验证、M1 | P1 | `audio/recorder.py` |
| BUG-AUDIO-002 | 完整长录音和队列过载压力 | 待验证、M1 | P2 | `audio/recorder.py` |
| BUG-UIA-001 | Notepad 启动早期 UIA 编辑树可能未就绪 | 已观察一次 | P2 | `context/notepad.py` |
| BUG-HOTKEY-001 | Esc 取消时不保证拦截目标按键 | 已知限制 | P2 | `platform_win/hotkey.py`、`ui/notepad_demo.py` |
| BUG-STT-002 | 静音/环境声直送 STT 会产生幻觉文本 | 已缓解 | P1 | `audio/vad.py`、`stt/sensevoice.py` |
| BUG-PERF-001 | 首次模型加载和常驻内存开销 | 已测量、待优化 | P2 | `stt/sensevoice.py`、`stt/worker.py` |
| BUG-PRIV-001 | 历史清理、敏感应用和严格离线总开关不完整 | 未实现、M1 | P1 | `storage/recovery.py`、`context/privacy.py`（待实现） |
| BUG-CLIP-002 | 第三方剪贴板管理器只能 best-effort 排除 | 已知限制 | P2 | `platform_win/clipboard.py` |
| BUG-APP-001 | 多次点击 EXE 会启动多个应用实例 | 已修复 | P1 | `platform_win/single_instance.py`、`ui/main_app.py` |
| BUG-HOTKEY-002 | 单击进入 Toggle 容易误触，导致麦克风持续工作 | 已修复 | P1 | `core/coordinator.py`、`ui/main_app.py` |
| BUG-HUD-002 | Idle/Recording HUD 始终展开，视觉干扰偏大 | 已修复 | P2 | `ui/hud.py`、`ui/hud_controller.py` |

---

## P0：核心阻塞

### BUG-INJ-001：通用合成键盘输入未送达

- **现象**：`SendInput` 和 `keybd_event` 返回成功，但隔离 Qt 编辑器没有键事件；外部 Tk 获得前台后，普通字符 A 和 Ctrl+V 都未进入。独立 .NET `SendKeys.SendWait` 也失败。
- **已排除**：不仅是 Python `ctypes`、Qt 控件、Ctrl+V 绑定或前台 HWND 获取错误。
- **状态**：已缓解（M0 结论）。这不是可立即修复的单点 bug，而是 Windows 平台级限制。
- **当前可用补偿**：
  - 原生 Edit/RichEdit 用 `EM_REPLACESEL`（Notepad 实测通过）。
  - 其他应用一律走 `ClipboardManager` 剪贴板路径（微信/Chrome/Obsidian/Outlook/VS Code 实测通过）。
  - `ModifierGuard` 等待修饰键释放后才执行粘贴，不伪造 keyup。
- **影响**：Chrome、VS Code、Windows Terminal 等非原生控件**通过剪贴板回退路径**实现自动上屏，不依赖通用合成输入。
- **关联文件**：
  - `src/shiyan/platform_win/input.py`：SendInput、扫描码和修饰键。
  - `src/shiyan/platform_win/injector.py`：EM_REPLACESEL/WM_PASTE 备用通道。
  - `src/shiyan/platform_win/clipboard.py`：剪贴板回退路径。
- **下一步（M1+）**：继续探索 UIA 定向输入、原生 C/C++ SendInput 对照；任何通用结论必须至少在两个非自研目标应用验证。
- **验收**：剪贴板回退路径在目标应用矩阵中 test_confirmed；不将 SendInput 成功等同于文本到达。

### BUG-STT-001：worker 崩溃后第二次启动 exit 15

- **现象**：早期版本中，真实识别中终止 worker 后，自动第二次启动在 spawn 阶段退出，exit code 15，无 loading/stderr。
- **已验证正常**：健康检查、正常识别、取消后迟到响应丢弃、超时终止。
- **已尝试**：multiprocessing 与 subprocess、真实 PID、控制线程和主线程调度。
- **诊断结果（2026-01）**：
  - Step 1 空进程 kill+restart：20/20 通过
  - Step 2 numpy import kill+restart：20/20 通过
  - Step 3 sherpa_onnx import kill+restart：20/20 通过
  - Step 4 模型加载 kill+restart：20/20 通过
  - Step 5 完整 IPC + fd dup + reader/stderr 线程 kill+restart：20/20 通过
  - Step 6 推理过程中 kill + 重启 + 再次推理：20/20 通过
  - Step 7 真实 SenseVoiceWorker + taskkill /F + 同一对象重启：20/20 通过
  - Step 8 daemon 线程上下文 + taskkill /F：20/20 通过
  - Step 9 `--notepad-demo` 真实 Qt 上下文用户实测：kill worker 后再次录音可正常识别并上屏
  - **结论**：当前代码版本下 worker 崩溃后重启功能正常工作。exit code 15 问题已被间接修复。
- **影响**：worker 崩溃后**可以**自动重试同一音频（最多一次）；任务进入 failed 时仍保留 WAV 作为兜底。
- **关联文件**：
  - `src/shiyan/stt/worker.py`：子进程生命周期、framed IPC、重启。
  - `src/shiyan/stt/sensevoice.py`：原生引擎加载与推理。
  - `scripts/worker_crash_probe_*.py`：分级诊断脚本。
- **状态**：已修复
- **验收**：连续 20 次崩溃注入均能重启，同一音频最多重试一次，无孤儿进程，原始音频和历史可恢复。

### BUG-INJ-002：WM_PASTE 跨进程注入不稳定

- **现象**：WinForms TextBox 曾成功插入，后续运行又出现内容不变；EM_SETFOCUS/UIA SetFocus 尚未使它稳定。
- **判断**：不能凭一次成功将其列为默认注入方式。
- **关联文件**：`src/shiyan/platform_win/injector.py`、`scripts/message_input_spike.py`。
- **下一步**：记录实际 focused HWND、控件类、消息返回值和剪贴板序列；与 EM_REPLACESEL 分离测试。
- **验收**：支持的应用连续 50 次无漏粘贴；不稳定应用进入历史回退而非重试乱写。

---

## P1：可靠性与安全

### BUG-TERM-001：真实终端和 IDE 内置终端未验证

- **现状**：已知终端强制单行、禁回车；IDE 无法区分编辑器/终端时禁自动回车。这些只有单元测试。
- **风险**：Windows Terminal、PowerShell、cmd、VS Code 内置终端可能既不支持通用合成输入，也不支持 EM_REPLACESEL。
- **代码**：`src/shiyan/platform_win/terminal.py`、`src/shiyan/platform_win/input.py`、`tests/unit/platform_win/test_terminal.py`。
- **验收**：多行命令不会意外执行；不能安全注入时只保存历史；`force_off` 不得绕过安全底线。

### BUG-CLIP-001：180ms 剪贴板恢复窗口无通用保证

- **风险**：目标尚未读取时恢复会漏粘贴；恢复过晚又增加用户复制竞争。
- **代码**：`src/shiyan/platform_win/clipboard.py`、`scripts/clipboard_spike.py`、`scripts/injector_spike.py`。
- **待测**：高负载 IDE、Electron、RDP、文件/图片剪贴板、用户中途复制。
- **验收**：形成分应用延迟表；超时/序列变化不覆盖新内容；无法可靠时使用原生注入或历史。

### BUG-REC-001：主进程崩溃恢复和 worker 进程树清理未完成

- **现状**：测试版异常时尽力保留 WAV，但没有完整启动恢复 UI；硬杀主进程后的孤儿 worker 未系统验证。
- **代码**：`src/shiyan/ui/notepad_demo.py`、`src/shiyan/storage/recovery.py`、`src/shiyan/stt/worker.py`。
- **下一步**：实现持久化 Job 状态、启动孤儿扫描、进程树/Job Object 管理和用户重试/删除入口。
- **验收**：主进程被杀、worker 被杀、录音中退出均有确定结果，无静默丢失和孤儿进程。

### BUG-REC-002：测试版只有 JSONL，缺少正式历史与保留策略

- **现状**：`notepad-demo-history.jsonl` 和 latest 文本可用，M1 已补齐 SQLite WAL、迁移、事务更新。
- **代码**：
  - `src/shiyan/storage/history.py`：`HistoryStore` 实现 WAL、有序迁移、事务保护、失败备份。
  - `src/shiyan/storage/migrations/migration_001_initial.py`：初始 transcriptions schema。
  - `src/shiyan/storage/recovery.py`：M0 临时 JSONL，M1 逐步迁移到 SQLite。
- **状态**：已缓解（核心 SQLite 存储已完成；保留天数/容量上限待 `STORE-003`）。
- **验收**：原始稿在 LLM/注入前可恢复；并发写入不损坏；崩溃后状态一致；保留/清空策略生效。

### BUG-FOCUS-001：用户并发输入、选区变化和 Notepad 多标签页

- **风险**：顶层 HWND 不变时，焦点、标签页、光标或选区仍可能变化；自动粘贴/回车会写到错误位置。
- **代码**：`src/shiyan/context/window.py`、`src/shiyan/context/notepad.py`、`src/shiyan/ui/notepad_demo.py`、`tests/unit/context/test_window.py`。
- **验收**：焦点或选区变化时进入 WAITING_FOR_USER；用户继续输入不被意外发送或覆盖。

### BUG-HUD-001：HUD 拖拽、混合 DPI 和多应用焦点

- **现状**：真实桌面显示前后前台 HWND 不变；Chrome 校验 safe。
- **代码**：`src/shiyan/ui/hud.py`、`scripts/hud_spike.py`、`tests/integration/test_hud.py`、`tests/manual/hud.md`。
- **待测**：真实鼠标拖拽、100%/150% 混合 DPI、记事本/VS Code/微信、HUD 销毁。
- **验收**：显示、拖拽和消失均不抢焦点，位置始终位于目标屏幕。

### BUG-AUDIO-001：设备与系统电源异常

- **代码**：`src/shiyan/audio/recorder.py`、`scripts/audio_spike.py`。
- **待测**：录音中拔设备、默认设备变化、无设备、睡眠恢复、PortAudio status。
- **验收**：不会卡死或无限等待；已录数据写入 WAV；HUD 给出可读错误。

### BUG-PRIV-001：隐私和历史控制不完整

- **现状**：受限版全本地，但文本历史默认写 JSONL；正式敏感应用、保留期限、清空和严格离线总开关未完成。
- **代码**：`src/shiyan/storage/recovery.py`；后续 `src/shiyan/context/privacy.py`、`src/shiyan/storage/history.py`。
- **验收**：敏感应用不泄露音频/文本；严格离线无云请求；用户可查看、删除和清空历史。

### BUG-APP-001：多次点击 EXE 会启动多个应用实例

- **复现**：反复双击打包后的 Shiyan EXE，会出现多个 HUD、托盘图标和热键监听。
- **影响**：热键可能触发多次录音/注入；多个音频设备消费者和 SQLite 连接增加不可预期行为。
- **预期**：同一用户会话内只允许一个主实例；第二次启动立即退出并 best-effort 唤起已有 HUD。
- **方案**：在 Qt、数据库、worker 和全局热键初始化前获取 Windows Named Mutex；主进程异常退出由 OS 释放，worker 不继承。
- **验收**：连续双击 EXE、开发命令与 EXE 交叉启动、异常退出后重启均无重复实例。
- **状态**：已修复。新增 `platform_win/single_instance.py` Windows Named Mutex；3 项锁生命周期测试通过；用户已使用打包 EXE 验证连续启动只能运行一个实例。

### BUG-HOTKEY-002：单击进入 Toggle 容易误触

- **复现**：单击当前录音热键即进入免提 Toggle；用户可能无意识地让麦克风持续工作。
- **预期**：单击不启动 Toggle、不留下任务；默认 300ms 内快速双击启动，启动后单击结束；PTT 行为不变。
- **实现约束**：第一次短按形成的候选超时自动清理，自动重复 keydown 不计入双击，不拼接第一次候选音频。
- **代码**：`src/shiyan/core/coordinator.py`、`src/shiyan/core/models.py`、`src/shiyan/ui/main_app.py`。
- **验收**：单击/双击/长按/自动重复/Esc/Hook 断开均有确定结果；真实键盘测试通过。
- **状态**：已修复。新增 `TAP_CANDIDATE` 状态与双击窗口；第一次候选音频取消并删除，第二次按下创建独立 Toggle 会话。17 项状态机测试及全量 200 项单元测试通过；用户已验证单击不启动、双击启动、再次单击结束和 PTT 长按行为。

---

## P2：兼容性、体验与性能

### BUG-AUDIO-002：完整长录音和队列过载压力

- **现状**：缩短上限测试通过，未实际连续录满 5 分钟，也未人为造成消费队列持续溢出。
- **代码**：`src/shiyan/audio/recorder.py`、`tests/unit/audio/test_recorder.py`。
- **验收**：达到上限准确停止； dropped_frames 有提示；无无限内存增长；WAV 可恢复。

### BUG-UIA-001：Notepad 启动早期 UIA 编辑树可能未就绪

- **现象**：首次 Spike 曾找不到编辑控件，后续同一版本连续成功；更像启动时序问题，尚无充分证据认定为 Notepad 故障。
- **代码**：`src/shiyan/context/notepad.py`、`scripts/notepad_message_spike.py`。
- **下一步**：在测试启动器中有界等待控件出现；正式路径保留明确“稍后重试”，不能无限等待。

### BUG-HOTKEY-001：Esc 取消时不保证拦截目标按键

- **现状**：取消当前录音有效，但低级 Hook 当前总是 CallNextHookEx，Esc 可能继续传给 Notepad。
- **代码**：`src/shiyan/platform_win/hotkey.py`、`src/shiyan/ui/notepad_demo.py`。
- **验收**：若产品要求拦截，增加有界、可测试的 suppress 决策；Hook 断开时不得留下按键状态。

### BUG-STT-002：静音/环境声直送 STT 会产生幻觉文本

- **现象**：环境录音直接识别产生 `Okay.`。
- **当前补偿**：VAD 默认门控；短时长高能量输入进入 STT 复核，短“好”已验证不会被误杀。
- **代码**：`src/shiyan/audio/vad.py`、`src/shiyan/stt/sensevoice.py`、`scripts/vad_spike.py`。
- **后续**：覆盖更多背景噪声、音乐和轻声；空文本/异常文本不得自动注入。

### BUG-PERF-001：首次模型加载和常驻内存开销

- **测量**：8 线程冷加载约 2.17s，RSS 增量约 300MB；15s STT P50/P95=528/570ms。
- **代码**：`src/shiyan/stt/sensevoice.py`、`src/shiyan/stt/worker.py`、`scripts/stt_spike.py`。
- **验收**：预热状态明确可见；低配置设备自动调整线程；其他硬件重新建立 P50/P95。

### BUG-CLIP-002：第三方剪贴板管理器只能 best-effort 排除

- **现状**：设置 Win+V 历史和云同步排除标记；不能控制所有第三方管理器。
- **代码**：`src/shiyan/platform_win/clipboard.py`、`scripts/clipboard_spike.py`。
- **验收**：文档明确限制；敏感场景优先使用不经过剪贴板的 EM_REPLACESEL。

### BUG-HUD-002：Idle/Recording HUD 始终展开，视觉干扰偏大

- **现象**：空闲时完整快捷键提示、录音时秒数和结束提示始终占用 HUD 宽度。
- **预期**：未 Hover 时 Idle 仅显示「🪶 拾言」、Recording 仅显示「🎙️ 正在录音」；Hover 展开完整提示，离开恢复。
- **约束**：Recording 状态必须持续明确；Hover 不得抢焦点或影响录音；Processing/Blocked 保持完整信息。
- **代码**：`src/shiyan/ui/hud.py`、`src/shiyan/ui/hud_controller.py`、`tests/integration/test_hud.py`。
- **验收**：Idle/Recording 宽度随 Hover 正确切换；秒数仅 Hover 显示；拖拽、混合 DPI 和焦点行为不回归。
- **状态**：已修复。Idle/Recording 紧凑宽度均为 156px，Hover 保持左边缘不动、向右展开至 420px；录音秒数和提示仅 Hover 显示，Processing/Blocked 始终完整。新增 3 项 HUD 集成测试，全量 204 项测试通过；用户已确认实际 Hover 展开/收起效果符合预期。

---

## 已修复：保留回归，不重复排查

### FIXED-CLIP-001：CloseClipboard 后序列号变化

- **原问题**：租约保存 Close 前序列号，导致恢复误判。
- **修复**：关闭后重新读取序列号。
- **代码/验证**：`src/shiyan/platform_win/clipboard.py`、`scripts/clipboard_spike.py`。

### FIXED-CLIP-002：对 HBITMAP 调用 GlobalSize 导致原生退出

- **原问题**：CF_BITMAP 等 GDI 句柄被当作 HGLOBAL，进程以原生错误退出。
- **修复**：在 Global* 前排除位图、调色板、图元文件和 owner-display 等格式，阻止不安全写入。
- **代码/验证**：`src/shiyan/platform_win/clipboard.py`、`scripts/clipboard_spike.py`。

### FIXED-INJ-001：ExcludeClipboardContentFromMonitorProcessing 干扰监听

- **修复**：移除该标记，只保留 Win+V 历史和云同步排除；不要为“更强排除”重新引入而不做目标兼容测试。
- **代码**：`src/shiyan/platform_win/clipboard.py`。

---

## 排查时的更新规则

1. 先写复现环境、实际结果和预期结果，再修改代码。
2. 自动测试通过不等于真实应用通过；两者分别记录。
3. 修复后链接对应提交/测试，并更新状态和验证次数。
4. 不删除历史故障；将状态改为“已修复”，保留回归脚本。
5. 发现新问题分配新 ID，不复用已有 ID。
