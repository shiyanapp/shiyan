# 拾言 M1 Windows 分发包说明

## 快速开始

1. **解压分发包**到任意目录（如 `C:\Tools\Shiyan`）
2. **放置模型文件**：将以下模型文件放到 `models/` 目录：
   ```
   models/
   ├── vad/
   │   └── silero_vad.onnx
   └── sensevoice-small/
       ├── model.int8.onnx
       └── tokens.txt
   ```
   模型获取方式：
   - 从开发环境复制 `models/` 目录
   - 或运行 `download_models.bat`（需要 Python 环境）
3. **双击 `启动拾言.bat` 或 `Shiyan.exe`**
4. **使用方法**：按住右 Ctrl 说话，松手即识别并注入

## 目录结构

```
Shiyan/
├── Shiyan.exe          # 主程序
├── 启动拾言.bat        # 快捷启动脚本
├── download_models.py  # 模型下载脚本（需 Python）
├── models/             # 模型目录（首次使用需放置模型）
│   └── README.txt
└── _internal/          # 运行依赖（勿删除）
```

## 系统要求

- Windows 10/11 x64
- 麦克风
- **无需安装 Python**

## 用户数据

首次启动会自动创建：
```
%LOCALAPPDATA%\Shiyan\
├── config.json         # 用户配置
├── history.sqlite      # 历史记录
├── recordings\         # 临时录音
└── logs\               # 运行日志
```

## 常见问题

### 启动后提示找不到模型
确保 `models/vad/silero_vad.onnx` 和 `models/sensevoice-small/model.int8.onnx` 存在。

### 无法录音
检查麦克风权限：设置 → 隐私 → 麦克风 → 允许桌面应用访问麦克风。

### 无法注入到某些应用
部分应用（如 Qt/Tk）不支持通用合成输入，已自动回退剪贴板路径。确保目标应用支持粘贴操作。

## 卸载

直接删除 `Shiyan` 文件夹即可。用户数据在 `%LOCALAPPDATA%\Shiyan`，如需彻底清理请一并删除。
