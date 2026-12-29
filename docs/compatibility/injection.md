# 拾言（Shiyan）应用兼容性矩阵

> 规则：不将调用成功等同于文本一定到达；每个单元格记录实际观察结果和限制。
> 测试驱动：`python -m shiyan --injector-demo`

## 1. 矩阵格式

```text
app / version / control_class
  method
  text_types
  attempts / successes
  success_rate
  prerequisites
  limitations
  tested_at
```

状态定义：
- `test_confirmed`：文本确实出现在目标控件中（人工确认）。
- `attempted`：注入动作已执行，但未人工确认文本到达。
- `blocked`：目标校验、控件类白名单或安全策略阻止了注入。
- `unknown`：无法判断控件类型或结果。

## 2. 实测结果

### 2.1 Notepad

| 属性 | 值 |
|------|-----|
| app | Notepad |
| version | Windows 11 默认 |
| control_class | `RichEditD2DPT` |
| method | `EM_REPLACESEL` |
| text_types | ASCII / CJK / emoji / multiline |
| attempts / successes | 3 / 3 |
| success_rate | 100% |
| prerequisites | 焦点在 Notepad 正文区域；目标窗口未切换；修饰键已释放 |
| limitations | 仅验证 RichEditD2DPT；旧版 Notepad 的 Edit 类未测试 |
| tested_at | 2026-01 |
| status | `test_confirmed` |

### 2.2 VS Code

| 属性 | 值 |
|------|-----|
| app | Visual Studio Code |
| version | 最新稳定版 |
| control_class | `Chrome_WidgetWin_1`（编辑器区域） |
| method | `clipboard(ctrl+v)` |
| text_types | ASCII / CJK / emoji / multiline |
| attempts / successes | 3 / 3 |
| success_rate | 100% |
| prerequisites | 焦点在编辑器或搜索框；目标窗口未切换 |
| limitations | 编辑器内部为 Chromium 渲染，非原生 Edit/Scintilla；当前走剪贴板路径而非 `SCI_REPLACESEL` |
| tested_at | 2026-01 |
| status | `test_confirmed` |

### 2.3 Chrome

| 属性 | 值 |
|------|-----|
| app | Google Chrome |
| version | 最新稳定版 |
| control_class | `Chrome_WidgetWin_1` |
| method | `clipboard(ctrl+v)` |
| text_types | ASCII / CJK / emoji / multiline |
| attempts / successes | 3 / 3 |
| success_rate | 100% |
| prerequisites | 焦点在地址栏或普通 input/textarea/contenteditable |
| limitations | 所有控件均为 Chromium 渲染，无原生 Edit 路径；未覆盖 Shadow DOM 复杂场景 |
| tested_at | 2026-01 |
| status | `test_confirmed` |

### 2.4 微信

| 属性 | 值 |
|------|-----|
| app | 微信 (WeChat) |
| version | Windows 桌面版 |
| control_class | 未知（Electron/Qt 混合） |
| method | `clipboard(ctrl+v)` |
| text_types | ASCII / CJK / emoji / multiline |
| attempts / successes | 3 / 3 |
| success_rate | 100% |
| prerequisites | 焦点在聊天输入框 |
| limitations | 控件类未知，无法走原生消息路径；多行文本在微信中可能被拆分为多条消息 |
| tested_at | 2026-01 |
| status | `test_confirmed` |

### 2.5 Obsidian

| 属性 | 值 |
|------|-----|
| app | Obsidian |
| version | 最新稳定版 |
| control_class | `Chrome_WidgetWin_1`（Electron） |
| method | `clipboard(ctrl+v)` |
| text_types | ASCII / CJK / emoji / multiline |
| attempts / successes | 3 / 3 |
| success_rate | 100% |
| prerequisites | 焦点在笔记编辑区 |
| limitations | Electron 应用，无原生 Edit 路径 |
| tested_at | 2026-01 |
| status | `test_confirmed` |

### 2.6 Outlook

| 属性 | 值 |
|------|-----|
| app | Microsoft Outlook |
| version | Microsoft 365 / 新版 Outlook |
| control_class | 未知（Electron/WebView2 混合） |
| method | `clipboard(ctrl+v)` |
| text_types | ASCII / CJK / emoji / multiline |
| attempts / successes | 3 / 3 |
| success_rate | 100% |
| prerequisites | 焦点在邮件正文或新建邮件编辑区 |
| limitations | 新版 Outlook 为 Web 技术栈，无原生 Edit 路径；旧版 Outlook 未测试 |
| tested_at | 2026-01 |
| status | `test_confirmed` |

## 3. 已知限制与待验证项

| 应用/场景 | 状态 | 说明 |
|-----------|------|------|
| Windows Terminal | `unknown` | 终端安全策略已单元测试，真实手工验证待补 |
| VS Code 内置终端 | `unknown` | 同进程内终端需单独验证，不得与编辑器共享结论 |
| Scintilla `SCI_REPLACESEL` | `unknown` | 需独立适配器，当前通过剪贴板回退而非原生消息 |
| 高负载 IDE 粘贴恢复 | `unknown` | 180ms 恢复窗口在重度编译/索引场景下待测 |
| 修饰键按下时注入 | `unknown` | `ModifierGuard` 单元测试通过，真实场景待测 |
| 用户切窗后注入 | `unknown` | 目标校验单元测试通过，真实快速切换待测 |
| 剪贴板竞争（用户中途复制） | `unknown` | 序列号保护单元测试通过，真实并发操作待测 |
| UAC / 高权限窗口 | `blocked` | 设计层面不支持，明确回退到历史保存 |
| RDP 会话 | `unknown` | 剪贴板在 RDP 中的行为差异待测 |

## 4. 注入路径决策树

```text
热键释放
  │
  ▼
目标校验（HWND/PID/焦点）
  │
  ├─ 校验失败 ──> 保存历史，不注入，不覆盖剪贴板
  │
  ▼
探测焦点控件类名
  │
  ├─ Edit / RichEdit / RichEditD2DPT ──> EM_REPLACESEL
  │
  ├─ Scintilla（未来）────> SCI_REPLACESEL（UTF-8）
  │
  └─ 其他 / 未知 ──────────> 剪贴板路径
       │
       ▼
   修饰键是否释放？
       │
       ├─ 否 ──> 等待 0.5s 或超时回退
       │
       ▼
   剪贴板快照 -> 写入文本 -> Ctrl+V -> 延迟 180ms -> 恢复剪贴板（若未被用户修改）
       │
       ▼
   终端安全：强制单行，禁自动回车
```
