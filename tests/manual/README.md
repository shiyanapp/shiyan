# 手工验证清单

## 快速导航

- **`m0-acceptance.md`** — **M0 里程碑完整验收检查清单**（逐项勾选）
- `hud.md` — WIN-001：非激活 HUD 焦点验证
- `notepad-demo.md` — DEMO-001：Notepad 受限测试版验证

## M0 验收执行顺序

1. 先执行 **自动化门禁**（`ruff` / `mypy` / `pytest` / `--smoke`）
2. 再按 **`m0-acceptance.md`** 逐项执行手工测试
3. 每项勾选并记录结果
4. 发现的新问题分配 BUG-* ID，记录在 `docs/issues.md`

## M1 及后续

- 断网、崩溃恢复、用户并发输入、敏感应用和 MVP 故障矩阵 → M1
- 连续录音队列、混合热键、波形 HUD → M2
- Profile 路由、词典、选区指令 → M3
