# 仅 Notepad 受限测试版手工验收

## 启动

```powershell
# 在项目根目录打开 PowerShell
.\.venv\Scripts\Activate.ps1
python scripts/download_models.py --model all
python -m shiyan --notepad-demo
```

启动后会显示非激活 HUD 和托盘图标。首次识别需要加载本地模型，可能等待约 2 秒。

## 正常路径

- [ ] 打开一个全新的空白 Notepad，点击正文。
- [ ] 按住右 Ctrl，说“你好，拾言”，松开后等待识别。
- [ ] 录音期间 HUD 不改变 Notepad 光标焦点。
- [ ] 松开后文字只插入当前光标/选区，不覆盖其他全文。
- [ ] 中文和 English 混合输入可识别。
- [ ] 再次录音时模型已预热，延迟明显低于首次。

## Toggle 与取消

- [ ] 短按右 Ctrl 进入免提，HUD 明确显示录音状态。
- [ ] 再次短按结束同一录音，不创建两个任务。
- [ ] Esc 取消当前录音；本测试版只验证取消，不保证 Esc 被目标应用拦截。
- [ ] 处理期间新热键请求显示“仍在处理”，不创建并行任务。

## 失败与恢复

- [ ] 在浏览器、VS Code 或其他非 Notepad 前台按热键，明确拒绝且不改文本。
- [ ] 录音后、识别前切换到其他窗口，不自动注入，原文和 WAV 保留。
- [ ] 在 Notepad 中切换到其他标签页或控件后，不写入错误位置。
- [ ] 无语音时提示并保留 WAV；短“好”不会被误杀。
- [ ] 强制结束 STT worker 后，任务失败但 WAV 和历史仍可找回；当前自动重启仍是已知 M0 阻塞。
- [ ] 正常退出后无残留 `shiyan.stt.worker` 进程。

## 本地数据

`%LOCALAPPDATA%\Shiyan` 下：

- `notepad-demo-history.jsonl`：带本地时间、状态和原文的测试记录。
- `notepad-demo-latest.txt`：最近一次识别文本。
- `recordings\*.wav`：失败/未注入任务保留的录音；成功后默认删除。

该测试版没有云端、LLM、OCR 和自动回车，也不应被当作通用 MVP。
