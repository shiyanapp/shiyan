# M0 里程碑验收检查清单

> 对应 `docs/m0-validation.md` v1.0。验收分为**自动化门禁**（必须全部通过）和**手工测试**（逐项勾选）。
>
> 执行环境：Windows 10/11 x64、Python 3.13、麦克风可用、目标测试应用已安装。

---

## 0. 自动化门禁（一键执行）

在项目根目录的 PowerShell 中依次执行：

```powershell
# 0.1 代码质量
python -m ruff check .
python -m ruff format --check .
python -m mypy src/shiyan/core src/shiyan/audio src/shiyan/platform_win

# 0.2 全量测试
python -m pytest -q

# 0.3 入口冒烟
python -m shiyan --smoke
python -m shiyan --version
```

**通过标准**：
- [ ] `ruff check .` 无错误
- [ ] `ruff format --check .` 无格式化问题
- [ ] `mypy` 核心模块无类型错误
- [ ] `pytest -q` **97 项测试全部通过**
- [ ] `--smoke` 正常退出（returncode=0），不创建用户数据目录
- [ ] `--version` 输出版本号

---

## A. 工程基线验收

### A1 用户数据目录

```powershell
# 临时覆盖数据目录，验证创建和清理
$env:SHIYAN_DATA_DIR = "$env:TEMP\shiyan-test-$(Get-Random)"
python -m shiyan --smoke
# 然后检查目录是否未创建（smoke 不应创建）
Test-Path $env:SHIYAN_DATA_DIR   # 应返回 False
```

- [ ] `--smoke` 不创建用户数据目录
- [ ] 正常启动（如 `--notepad-demo`）会创建 `%LOCALAPPDATA%\Shiyan\{recordings,models,logs}`
- [ ] `logs\shiyan.log` 可写入且不包含 API Key、完整转录文本、选区或 OCR 内容

### A2 可编辑安装

```powershell
python -c "import shiyan; print(shiyan.__version__)"
python -c "from shiyan.stt.worker import SenseVoiceWorker; print('import OK')"
```

- [ ] `shiyan` 包可导入，版本号正确
- [ ] 所有子模块导入无异常

---

## B. Recorder 独立测试（不接 STT）

### B1 自动化测试

```powershell
python -m pytest tests/unit/audio/ -v
```

- [ ] `test_source.py` 7 项通过（Mock/Native AudioSource）
- [ ] `test_artifact.py` 9 项通过（AudioArtifact 校验）
- [ ] `test_session.py` 7 项通过（AudioRecordingSession 生命周期）
- [ ] `test_recorder.py` 6 项通过（BoundedQueue + WAV 往返）

### B2 手工验证 `--recorder-demo`

```powershell
python -m shiyan --recorder-demo
```

- [ ] 按住右 Ctrl，HUD 显示录音状态，**不抢占当前活动窗口焦点**
- [ ] 说话 3-5 秒后松手，控制台输出录音路径、时长、帧数、SHA256
- [ ] 用播放器打开输出的 WAV 文件，**音频可正常播放**
- [ ] 用 `ffprobe` 或类似工具检查：16kHz、mono、PCM16
- [ ] 多次录音，每次文件独立，帧数 > 0
- [ ] 按 Esc 取消录音，文件状态为 cancelled
- [ ] 关闭 HUD（点击 X 或托盘退出），**目标窗口焦点不变**

---

## C. Injector 独立测试（不接 STT）

### C1 自动化测试

```powershell
python -m pytest tests/unit/platform_win/ -v
```

- [ ] `test_injector.py` 通过（EM_REPLACESEL 类名白名单）
- [ ] `test_input.py` 通过（ModifierGuard、paste_stroke）
- [ ] `test_terminal.py` 通过（终端安全策略）

### C2 手工验证 `--injector-demo`

```powershell
python -m shiyan --injector-demo
```

在以下应用中分别测试：

| 应用 | 操作 | 预期结果 | 状态 |
|------|------|----------|------|
| **Notepad** | 点击正文，按住右 Ctrl | 固定文本 `Hello 世界 🎉\n第二行 text` 插入光标处 | [ ] |
| **VS Code 编辑器** | 打开空白文件，聚焦编辑区，按住右 Ctrl | 同上文本通过剪贴板粘贴 | [ ] |
| **Chrome 地址栏** | 聚焦地址栏，按住右 Ctrl | 同上文本粘贴到地址栏 | [ ] |
| **微信** | 打开聊天窗口，聚焦输入框，按住右 Ctrl | 同上文本粘贴到输入框 | [ ] |

每个应用验证：
- [ ] 注入过程中目标窗口**不失去焦点**
- [ ] 中文、emoji、换行均正确到达
- [ ] 控制台输出注入方式和成功/失败状态

---

## D. STT 与端到端测试（接 SenseVoice）

### D1 模型与基准

```powershell
# 下载模型（如尚未下载）
python scripts/download_models.py --model all

# 验证模型文件存在
Test-Path models\sensevoice-small\model.int8.onnx   # True
Test-Path models\sensevoice-small\tokens.txt         # True
Test-Path models\vad\silero_vad.onnx                 # True
```

- [ ] 模型文件存在且 SHA256 与脚本中一致

### D2 自动夹具链路

```powershell
python scripts/notepad_demo_e2e.py
```

- [ ] 自动测试通过（使用离线语音夹具，不依赖麦克风）

### D3 手工验证 `--notepad-demo`

```powershell
python -m shiyan --notepad-demo
```

**前提**：打开空白 Notepad，点击正文确保焦点。

- [ ] 按住右 Ctrl 说"你好，拾言"，松开后文字插入 Notepad
- [ ] 中文和 English 混合可识别
- [ ] 录音期间 HUD **不改变 Notepad 光标焦点**
- [ ] 文字只插入光标/选区，**不覆盖全文**
- [ ] 第二次录音延迟明显低于首次（模型已预热）
- [ ] 短按右 Ctrl Toggle 模式：第一次短按开始，第二次短按结束，不创建两个任务
- [ ] Esc 取消当前录音
- [ ] 在浏览器/VS Code 等非 Notepad 前台按热键，明确拒绝且不改文本

### D4 Worker 崩溃重启（关键验收）

```powershell
# 启动 Notepad Demo
python -m shiyan --notepad-demo
```

在另一个 PowerShell 中：

```powershell
# 找到 worker 子进程 PID
Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like "*shiyan.stt.worker*" } | Select-Object ProcessId

# 强制结束 worker（替换 <PID>）
taskkill /F /PID <PID>
```

- [ ] 杀死 worker 后，**再次按住右 Ctrl 录音**，可正常识别并上屏
- [ ] 控制台无 exit code 15 或 spawn 错误
- [ ] 无残留孤儿 `python.exe` 进程（`Get-Process python | Where-Object { $_.Parent.Id -eq (Get-Process "shiyan*").Id }`）

---

## E. 平台能力验收

### E1 HUD 焦点

运行 `--recorder-demo` 或 `--notepad-demo`：

- [ ] HUD 显示时，当前前台 HWND **不变**
- [ ] 点击 HUD 不激活它（不抢焦点）
- [ ] 拖拽 HUD 到不同位置，释放后目标应用焦点仍在原处
- [ ] 关闭 HUD（托盘退出或点击 X），焦点回到原窗口

### E2 键盘钩子

运行 `--notepad-demo`：

- [ ] 右 Ctrl 短按/长按/Toggle 均正确响应
- [ ] 自动重复（按住不放）不创建多个录音会话
- [ ] Esc 取消当前录音

### E3 剪贴板

运行 `--injector-demo`，在任意应用中注入：

- [ ] 注入前用户的剪贴板内容在注入后**被恢复**（如果用户未复制新内容）
- [ ] 注入过程中用户复制新内容，**旧内容不被覆盖**

### E4 目标与焦点校验

运行 `--notepad-demo`：

- [ ] 录音后、识别前切换到其他窗口，**不自动注入**，原文保留
- [ ] 在 Notepad 中切换到其他标签页，不写入错误位置

---

## F. 数据与日志验收

检查 `%LOCALAPPDATA%\Shiyan`（或 `SHIYAN_DATA_DIR` 覆盖目录）：

- [ ] `logs/shiyan.log` 存在且滚动写入
- [ ] 日志中**找不到** API Key、完整转录文本、选区内容、OCR 结果
- [ ] 日志中**找得到** Job ID、状态迁移、注入方式、延迟毫秒数

---

## 验收结论

**通过标准**：
- 自动化门禁（0.1–0.3）**全部通过**
- 手工测试 A–F **逐项勾选，无阻塞项**
- 发现的新问题分配 BUG-* ID 并记录在 `docs/issues.md`

**验收人**：________________
**日期**：________________
**硬件**：________________

---

## 附录：问题排查

| 症状 | 排查步骤 |
|------|----------|
| `pytest` 失败 | 确认 `.venv` 已激活，`pip install -e ".[dev]"` 已执行 |
| `--notepad-demo` 找不到模型 | 运行 `python scripts/download_models.py --model all` |
| 录音无声音 | 检查 Windows 默认输入设备；确认麦克风权限 |
| 注入失败 | 确认目标应用有键盘焦点；检查控制台错误输出 |
| worker 崩溃后无法重启 | 检查是否有残留 `python.exe`；查看控制台完整堆栈 |
