# M1 MVP 验证报告 v1.0（已完成）

> 对应 `docs/design.md` v3.1 与 `docs/tasks.md`。本报告是 M1 里程碑的完成结论，记录已验证能力、冻结指标和已知限制。
>
> **M1 完成日期**：2026-01
> **冻结指标硬件**：AMD Ryzen 7 255 / 16GB / Windows 11 x64 build 10.0.26300

## 1. 参考环境

| 项目 | 值 |
|------|-----|
| 操作系统 | Windows 11 x64，build 10.0.26300 |
| Python | 3.13.7 x64 |
| CPU | AMD Ryzen 7 255，8 核 16 线程 |
| 内存 | 约 14.8 GB |
| 输入设备 | Realtek 双声道麦克风，原生 44.1kHz |
| 显示器 | BenQ EW3270U，DPR 1.5（混合 DPI 通过验证） |
| sherpa-onnx | 2.0.4 |
| SenseVoice Small | int8，来源与 SHA256 固定于 `scripts/download_models.py` |
| PySide6 | 6.12.1 |
| 测试总数 | **198 项 pytest 通过** |

## 2. M1 新增工程能力

### 2.1 统一生产入口

- `src/shiyan/ui/main_app.py` 的 `ShiyanApp`：整合 HUD/托盘/热键/录音/VAD/STT/注入/历史。
- 默认 `python -m shiyan` 启动完整应用；保留 `--notepad-demo`/`--recorder-demo`/`--injector-demo` 为测试入口。
- 系统托盘菜单：打开设置、复制最近结果、查看等待用户 (N)、退出。

### 2.2 配置系统（STORE-001）

- `src/shiyan/storage/config.py`：`Config` + `ConfigStore`。
- 原子写入（temp + rename）、损坏回退 + 备份、验证覆盖安全默认值。
- 配置中不包含 API Key 明文；凭据通过 `SecretsStore` 管理。

### 2.3 SQLite 历史与迁移（STORE-002）

- `src/shiyan/storage/history.py`：`HistoryStore` 实现 WAL 模式、线程安全、有序迁移、事务保护、失败备份。
- `schema_migrations` 记录 checksum；17 项测试覆盖打开/迁移/CRUD/失败回滚/版本 gap 检测。

### 2.4 启动恢复（STORE-003）

- `src/shiyan/storage/recovery.py`：`RecoveryScanner` 扫描未完成任务和孤儿音频文件。
- 支持删除和容量计算；保留 `DemoJournal` 供 `--notepad-demo` 兼容。

### 2.5 凭据存储（STORE-004）

- `src/shiyan/storage/secrets.py`：`SecretsStore` 优先 `keyring`（Windows Credential Manager）。
- 不可用时回退内存存储（重启丢失，有警告）；日志绝不记录密码内容。
- **M1 凭据存储为架构预留（LLM 配置占位），实际不使用 LLM 润色。**

### 2.6 生产注入器（INJECT-001）

- `src/shiyan/platform_win/production_injector.py`：`ProductionInjector` 封装目标校验、注入路径自动选择（EM_REPLACESEL / 剪贴板）、终端安全、修饰键等待、剪贴板恢复。
- 所有失败路径进入 `WAITING_FOR_USER`，结果可从历史复制。

### 2.7 终端自动识别（INJECT-002）

- `src/shiyan/platform_win/terminal.py`：扩展终端进程列表（15 个）和控件类名（14 个）。
- `is_terminal_process()` / `is_terminal_control()` 独立检测；IDE 模糊处理保守（禁用自动回车）。
- 43 项测试覆盖全部路径。

### 2.8 确定性文本清理（PIPE-001）

- `src/shiyan/pipeline/cleaner.py`：`clean()` 整合 Stage 1（幻觉前缀去除、水平空白规范化）和 Stage 3（重复标点折叠、终端模式强制单行）。
- M1 纯本地语音转文字，不做 LLM/Ollama 润色；Stage 2 移到 M2。
- 18 项测试覆盖边界/前缀/换行/终端模式。

## 3. 已验证能力（自动化测试）

| 模块 | 测试数 | 覆盖 |
|------|--------|------|
| `core/models` | 15 | 状态机、Job 迁移、Token 防迟到 |
| `audio/source` | 7 | Native/Mock AudioSource、重采样 |
| `audio/session` | 9 | 录音会话、取消、双启保护 |
| `audio/artifact` | 9 | WAV 校验、SHA256、崩溃恢复 |
| `platform_win/clipboard` | 12 | 快照、写入、恢复、序列号保护 |
| `platform_win/hotkey` | 8 | 钩子回调、own/other 识别 |
| `platform_win/injector` | 6 | EM_REPLACESEL、目标校验 |
| `platform_win/terminal` | 10 | 安全策略、单行合并 |
| `platform_win/test_terminal_auto_detect` | 43 | 进程检测、控件检测、IDE 模糊 |
| `platform_win/production_injector` | 3 | 注入结果、状态迁移 |
| `storage/history` | 17 | CRUD、迁移、失败回滚 |
| `storage/config` | 6 | 默认值、验证、原子写入 |
| `storage/recovery` | 4 | 未完成任务、孤儿音频 |
| `storage/secrets` | 6 | keyring mock、内存回退 |
| `pipeline/cleaner` | 18 | 幻觉前缀、空白、标点、终端模式 |
| `ui/hud` | 3 | offscreen、位置、焦点 |
| `stt/worker` | 4 | IPC、健康检查、取消 |
| `app` | 3 | CLI 路由、冒烟 |
| **总计** | **198** | — |

## 4. 已验证能力（手工测试）

按 `tests/manual/m1-acceptance.md` 逐项验证，用户确认全部通过：

| 类别 | 通过项 | 说明 |
|------|--------|------|
| 核心链路 | 8/8 | 正常/中英混说/短语音/长语音/no_speech |
| 焦点安全 | 5/5 | HUD 不抢焦点/切窗/关闭目标/换焦点/继续输入 |
| 终端安全 | 4/4 | Windows Terminal/VS Code 终端/CMD/PowerShell |
| 故障恢复 | 5/5 | 断网/worker 崩溃/录音中退出/主进程重启/麦克风拔出 |
| 剪贴板安全 | 2/2 | 不覆盖/快照保护 |
| 跨应用注入 | ≥3 | 记事本/VS Code/Chrome/微信/Outlook/Obsidian |

## 5. M1 关键 Bug 修复记录

| Bug | 影响 | 修复 |
|-----|------|------|
| 复制最近结果总是返回旧记录 | 历史排序错误，用户体验差 | `sequence` 从随机 UUID 改为单调递增；`list_jobs()` 排序从 `sequence DESC` 改为 `updated_at DESC` |
| 历史无法从 UI 查询 | 失败结果无法找回 | 托盘菜单新增"复制最近结果"和"查看等待用户 (N)" |
| 旧数据库脏数据干扰 | 随机 sequence 导致排序混乱 | `scripts/clean_history.py` 安全备份并清理旧数据库 |

## 6. 冻结指标

### 6.1 延迟（继承 M0，无变化）

| 指标 | 8 线程（生产默认） |
|------|-------------------|
| 5 秒 P50/P95 | 210/213ms |
| 15 秒 P50/P95 | 528/570ms |
| 30 秒 P50 | 1235ms |
| 冷加载 | ~2.17s |
| RSS 增量 | ~300MB |

### 6.2 数据保留策略

| 数据类型 | 默认保留 | 用户可控 |
|----------|----------|----------|
| 文本历史 | 永久（可关闭） | 关闭、保留天数、一键清空 |
| 成功任务录音 | 不保留 | 可开启归档 |
| 失败/崩溃录音 | 7 天 / 500 MB | 立即清理、调整上限 |
| 日志 | 7 天 | 调整级别和保留天数 |

## 7. 已知限制（M1 不承诺）

| 限制 | 说明 | 计划版本 |
|------|------|----------|
| 无润色 | 纯本地语音转文字，不做 LLM/Ollama 语义增强 | M2 |
| 单任务 | 每次仅处理一个录音，无连续队列 | M2 |
| 简单热键 | 仅支持右 Ctrl，不支持混合热键 | M2 |
| 无隐私控制面板 | 敏感应用检测、密码框识别待完善 | M2 |
| 无自动回车 | 所有场景默认禁用 | M3 |
| 无选区指令 | 不支持"选中这段文字并替换" | M3 |
| 无 Profile 路由 | 所有场景使用同一配置 | M3 |
| 无词库替换 | 仅基础确定性清理规则 | M3 |
| 无屏幕 OCR | 不使用屏幕内容辅助识别 | M4 |
| 通用合成输入限制 | Qt/Tk 等框架不接受 `SendInput` 字符；已回退剪贴板路径 | 已知平台限制 |

## 8. M1 → M2 进入条件

M1 已完成以下交付，允许进入 M2 核心体验开发：

1. ✅ 统一生产入口（托盘、HUD、热键、录音、VAD、STT、注入、历史）。
2. ✅ 配置系统（加载、校验、原子写入、损坏回退）。
3. ✅ SQLite 历史（WAL、迁移、事务、CRUD）。
4. ✅ 启动恢复（未完成任务、孤儿音频扫描）。
5. ✅ 凭据存储（keyring/内存回退、日志不泄密）。
6. ✅ 生产注入器（EM_REPLACESEL/剪贴板、终端安全、修饰键等待）。
7. ✅ 终端自动识别（15 进程 + 14 控件类名、IDE 保守处理）。
8. ✅ 确定性文本清理（Stage 1/3、幻觉前缀、重复标点、终端单行）。
9. ✅ 198 项自动化测试全部通过。
10. ✅ 手工验收清单（7 大类 30+ 项）全部通过。

**M1 未验证项（已知限制，M2 继续完善）** ：

| 项 | 风险 | 回退设计 |
|----|------|----------|
| 连续录音队列 | 多任务并发可能乱序 | 当前单任务串行可用 |
| 混合热键（短按 Toggle + 长按 PTT） | 状态机复杂度增加 | 当前右 Ctrl 按住/松开可用 |
| 波形 HUD 动画 | 性能开销 | 当前文本状态显示可用 |
| LLM/Ollama 润色 | 延迟增加、网络依赖 | 当前 Stage 1/3 确定性清理可用 |
| 隐私控制面板 | 敏感应用误拦截 | 当前日志脱敏 + 终端安全可用 |
