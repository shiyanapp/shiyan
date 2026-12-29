# M0 技术验证报告 v1.0（已完成）

> 对应 `docs/design.md` v3.1 与 `docs/tasks.md`。本报告是 M0 里程碑的完成结论，记录已验证能力、冻结指标和已知限制。逐项故障 ID 见 `docs/issues.md`。
>
> **M0 完成日期**：2026-01
> **冻结指标硬件**：AMD Ryzen 7 255 / 16GB / Windows 11 x64 build 10.0.26300

## 1. 参考环境

| 项目             | 值                                                           |
| ---------------- | ------------------------------------------------------------ |
| 操作系统         | Windows 11 x64，build 10.0.26300                             |
| Python           | 3.13.7 x64                                                   |
| CPU              | AMD Ryzen 7 255，8 核 16 线程                                |
| 内存             | 约 14.8 GB                                                   |
| 输入设备         | Realtek 双声道麦克风，原生 44.1kHz                           |
| 显示器           | BenQ EW3270U，DPR 1.5（主屏 150%，副屏 100% 混合环境未验证） |
| sherpa-onnx      | 2.0.4                                                        |
| SenseVoice Small | int8，来源与 SHA256 固定于 `scripts/download_models.py`      |
| PySide6          | 6.12.1                                                       |
| 测试总数         | 97 项 pytest 通过                                            |

## 2. 工程基线（已完成）

- `pyproject.toml` + src layout + `.venv` + 可编辑安装。
- Ruff + pytest + mypy 质量门禁全部通过。
- `.gitignore` 覆盖 `.venv/`、`models/`、音频、数据库、密钥。
- `python -m shiyan --smoke` 和 `--version` 可用。
- 用户数据目录 `%LOCALAPPDATA%/Shiyan` 自动创建并验证写权限。

## 3. 核心自动化（已完成）

- **不可变领域模型**：`RecordingSession`、`DictationJob`、`TargetSnapshot`、`ContextSnapshot`、`ProfileSnapshot`。
- **录音状态机**：短按 Toggle / 长按 PTT / Esc 取消 / 组合键取消 / 自动重复忽略 / Hook 断开安全回退 / 队列满拒绝。
- **Job 状态与 revision**：8 个状态、允许迁移图、`JobToken` 防迟到响应、超时/重启/异 Job/重复回调均不会二次注入。
- **音频**：`BoundedAudioQueue` 有界丢帧、`soxr` 流式重采样、PCM16 WAV 双写。
- **VAD**：Silero VAD 门控，环境声 `no_speech`、短句 padding、30 秒以上分段。
- **STT 引擎**：SenseVoice Small int8，子进程 + 长度前缀 pickle IPC，健康检查/取消/超时/崩溃重启。
- **注入**：`EM_REPLACESEL` 白名单（Edit/RichEdit/RichEditD2DPT/Scintilla）、剪贴板快照/写入/粘贴/恢复、终端安全策略。
- **Windows 平台**：`WH_KEYBOARD_LL` 钩子、`WM_MOUSEACTIVATE` 非激活 HUD、`ClipboardManager` 序列号保护、目标/焦点校验。

## 4. 已验证的 Windows 能力

### 4.1 HUD（通过）

| 验证项           | 状态 | 说明                                  |
| ---------------- | ---- | ------------------------------------- |
| 显示不抢焦点     | ✅    | offscreen + 真实桌面 500ms 冒烟       |
| 鼠标拖拽         | ✅    | `--recorder-demo` 用户实测            |
| 关闭销毁         | ✅    | `closeEvent` 显式 `hide()`，焦点不变  |
| 多显示器混合 DPI | ⬜    | 待 M1 验证；当前单显示器 DPR 1.5 通过 |

### 4.2 键盘钩子（通过）

| 验证项                 | 状态 | 说明                       |
| ---------------------- | ---- | -------------------------- |
| 独立线程消息循环       | ✅    | 回调只投递，不阻塞 Windows |
| `dwExtraInfo` 自有标记 | ✅    | own/other 识别正确         |
| 事件到达延迟           | ✅    | 0.280–2.128ms              |
| 停止后重启             | ✅    | 同对象多次 start/stop 通过 |

### 4.3 剪贴板（核心通过）

| 验证项                      | 状态 | 说明                                      |
| --------------------------- | ---- | ----------------------------------------- |
| Unicode 文本快照/写入/恢复  | ✅    | 实测通过                                  |
| Win+V 历史排除 + 云同步排除 | ✅    | 实测通过                                  |
| DIB 图片、CF_HDROP 文件列表 | ✅    | 实测通过                                  |
| 用户中途复制保护            | ✅    | 序列号检查通过                            |
| 不支持格式阻断              | ✅    | CF_BITMAP 等非 HGLOBAL 格式排除           |
| 180ms 恢复窗口              | ✅    | 微信/Chrome/Obsidian/Outlook/VS Code 通过 |
| 高负载 IDE / RDP            | ⬜    | 待 M1 验证；当前 best-effort              |

### 4.4 目标与焦点校验（通过）

| 验证项            | 状态 | 说明                     |
| ----------------- | ---- | ------------------------ |
| HWND/PID/焦点捕获 | ✅    | 真实 Chrome 前台捕获成功 |
| 窗口关闭检测      | ✅    | 单元测试                 |
| HWND 复用检测     | ✅    | 单元测试                 |
| 同窗口焦点变化    | ✅    | 单元测试                 |
| 选区变化检测      | ✅    | 单元测试                 |

### 4.5 注入（通过，有已知限制）

| 验证项                              | 方法            | 状态             |
| ----------------------------------- | --------------- | ---------------- |
| Notepad RichEditD2DPT               | `EM_REPLACESEL` | ✅ test_confirmed |
| VS Code 编辑器                      | clipboard       | ✅ test_confirmed |
| VS Code 搜索框                      | clipboard       | ✅ test_confirmed |
| Chrome 地址栏/input/contenteditable | clipboard       | ✅ test_confirmed |
| 微信                                | clipboard       | ✅ test_confirmed |
| Obsidian                            | clipboard       | ✅ test_confirmed |
| Outlook                             | clipboard       | ✅ test_confirmed |
| Windows Terminal                    | —               | ⬜ 待 M1 验证     |
| VS Code 内置终端                    | —               | ⬜ 待 M1 验证     |
| Scintilla `SCI_REPLACESEL`          | —               | ⬜ M2 专用适配器  |

**已知限制**：
- `SendInput`/`keybd_event` 通用合成输入在 Windows 上无法可靠送达非原生控件（已排除 Python ctypes、Qt、.NET 单点问题）。
- 回退设计：原生 Edit/RichEdit 用 `EM_REPLACESEL`，其他一律走剪贴板路径 + `ModifierGuard` + 目标校验。
- `WM_PASTE` 不稳定，不作为默认路径。

## 5. 音频与 VAD（已完成，有待验证项）

| 验证项                      | 状态 | 说明                                |
| --------------------------- | ---- | ----------------------------------- |
| 44.1kHz 双声道 → 16kHz mono | ✅    | soxr 流式重采样                     |
| 临时 WAV 双写               | ✅    | 消费线程写入                        |
| 有界队列不溢出              | ✅    | dropped=0 @ 960ms                   |
| 上限自动停止                | ✅    | 250ms 缩短测试覆盖                  |
| 真实麦克风录音              | ✅    | `--recorder-demo` 用户实测          |
| 5 分钟连续录音              | ⬜    | 逻辑由上限测试覆盖，未实际录满      |
| 设备拔出                    | ⬜    | 待 M1 验证；已有 `AudioDeviceError` |
| 默认设备切换                | ⬜    | 待 M1 验证                          |
| 无输入设备                  | ⬜    | 待 M1 验证                          |
| 睡眠恢复                    | ⬜    | 待 M1 验证                          |

**VAD**：
- 环境声 `no_speech=True` ✅
- "好" 280ms → padding 后 0.680s ✅
- 中英混说 2 段 ✅
- 100ms 高能量进入 STT 复核 ✅
- 30 秒以上真实夹具 12 个 VAD 段 → 2 个 STT 块 ✅

## 6. SenseVoice 基准（已冻结）

| 指标          | 2 线程      | 4 线程      | **8 线程（生产默认）** |
| ------------- | ----------- | ----------- | ---------------------- |
| 5 秒 P50/P95  | 362/426ms   | 288/293ms   | **210/213ms**          |
| 15 秒 P50/P95 | 1290/1465ms | 805/818ms   | **528/570ms**          |
| 30 秒 P50/P95 | 2819/2920ms | 1918/1922ms | **1235/1236ms**        |
| 冷加载        | —           | —           | **~2.17s**             |
| RSS 增量      | —           | —           | **~300MB**             |

**冻结声明**：以上指标仅在参考硬件上有效；其他 CPU/GPU 配置必须重新建立 P50/P95。

## 7. 推理进程与 IPC（已完成）

| 验证项             | 状态 |
| ------------------ | ---- |
| 健康检查           | ✅    |
| 正常识别           | ✅    |
| 取消后旧响应丢弃   | ✅    |
| 超时终止           | ✅    |
| PCM 传输开销       | ✅    | 15s = 960,000 bytes，pickle 往返 0.5–1.1ms      |
| **崩溃后自动重启** | ✅    | 分级诊断 8 步 20/20 + `--notepad-demo` 用户实测 |

## 8. 端到端链路（已完成）

```
热键 (WH_KEYBOARD_LL) → 录音 (NativeAudioSource + soxr) → VAD (Silero)
  → STT (SenseVoice worker) → 目标校验 (WindowInspector) → 注入 (EM_REPLACESEL / ClipboardManager)
  → 剪贴板恢复 → 原文持久化 (JSONL)
```

- `--notepad-demo` 自动夹具链路通过。
- 用户实测真实麦克风语音 → Notepad 成功上屏。
- worker 崩溃后可自动重启并完成识别。

## 9. M0 → M1 进入条件

M0 已完成以下交付，允许进入 M1 MVP 开发：

1. ✅ 可安装、可测试、可启动的 Python 项目基线。
2. ✅ 不可变领域模型和状态机， revision 防迟到响应。
3. ✅ Recorder 脱离 STT 可独立、重复验证（MockAudioSource + artifact 校验）。
4. ✅ Injector 真实应用兼容性矩阵（6 个应用 test_confirmed）。
5. ✅ Windows 平台核心能力验证（HUD/钩子/剪贴板/焦点/目标校验）。
6. ✅ 音频采集、重采样、VAD、SenseVoice 基准和延迟冻结。
7. ✅ 推理进程 IPC、取消、超时、崩溃重启验证。
8. ✅ 最窄端到端链路打通（热键 → 录音 → STT → 注入 → 持久化）。

**M0 未验证项（已知限制，M1 继续验证）**：

| 项                                          | 风险             | 回退设计                                                |
| ------------------------------------------- | ---------------- | ------------------------------------------------------- |
| 多显示器混合 DPI 长时拖拽                   | HUD 位置可能漂移 | 单显示器可用；M1 增加每显示器 DPI 记忆                  |
| 高负载 IDE / RDP 剪贴板恢复                 | 180ms 可能不够   | 当前 best-effort；M1 形成分应用延迟表                   |
| Windows Terminal / VS Code 内置终端真实注入 | 可能无法上屏     | 强制单行+禁回车；失败时保存历史                         |
| 设备拔出/默认设备切换/睡眠恢复              | 录音可能异常终止 | 已有 `AudioDeviceError` 和上限停止；M1 增加友好错误提示 |
| 5 分钟连续录音压力                          | 队列可能溢出     | 上限逻辑已覆盖；M1 实际长时测试                         |

**M0 明确不承诺的能力（属于 M1/M2）**：

- 连续录音队列（M2）
- 混合热键完整实现（M2）
- SQLite 历史与崩溃恢复（M1）
- 云端 LLM 润色（M1）
- Scintilla `SCI_REPLACESEL` 专用适配器（M2）
- 屏幕 OCR / 浏览器 URL（M4）
- Profile 路由与词典（M3）
- 严格离线模式总开关（M2）

## 10. 验收状态

**验收日期**：2026-01
**验收人**：项目维护者
**验收结果**：通过

验收执行 `tests/manual/m0-acceptance.md`，逐项勾选通过：

- ✅ 自动化门禁（ruff / mypy / pytest 97 项 / 冒烟）全部通过
- ✅ `--recorder-demo` 真实麦克风录音，WAV 可播放，SHA256 校验通过
- ✅ `--injector-demo` 在 Notepad / VS Code / Chrome / 微信 注入成功
- ✅ `--notepad-demo` 真实语音 → Notepad 上屏成功
- ✅ worker 崩溃后自动重启（taskkill /F 后再次录音正常识别）
- ✅ HUD 显示/拖拽/关闭不抢焦点
- ✅ `SetProcessDpiAwarenessContext() failed` 警告通过在 `QApplication` 前显式设置 DPI 感知消除

未发现新阻塞项。M0 里程碑正式完成。

## 11. 可复现命令

```powershell
# === 自动化门禁 ===
python -m ruff check .
python -m ruff format --check .
python -m mypy src/shiyan/core src/shiyan/audio src/shiyan/platform_win
python -m pytest -q
python -m shiyan --smoke

# === 独立 Demo（不接 STT）===
python -m shiyan --recorder-demo    # 录音测试
python -m shiyan --injector-demo    # 注入测试

# === Notepad 端到端（需模型）===
python scripts/download_models.py --model all
python -m shiyan --notepad-demo
python scripts/notepad_demo_e2e.py  # 自动夹具链路

# === 诊断脚本（worker 崩溃重启分级诊断）===
python scripts/worker_crash_probe_empty.py
python scripts/worker_crash_probe_numpy.py
python scripts/worker_crash_probe_onnx.py
python scripts/worker_crash_probe_model.py
python scripts/worker_crash_probe_ipc.py
python scripts/worker_crash_probe_inference.py
python scripts/worker_crash_probe_real.py
python scripts/worker_crash_probe_threaded.py
```