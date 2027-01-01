"""Build Shiyan as a standalone Windows folder distribution."""

import shutil
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = PROJECT_ROOT / "src"
DIST_DIR = PROJECT_ROOT / "dist"
BUILD_DIR = PROJECT_ROOT / "build"
MODELS_DIR = PROJECT_ROOT / "models"
BRANDING_DIR = PROJECT_ROOT / "assets" / "branding"


def clean() -> None:
    """Remove previous build artifacts."""
    for directory in (DIST_DIR, BUILD_DIR):
        if directory.exists():
            shutil.rmtree(directory)
            print(f"Removed {directory}")


def build() -> None:
    """Run PyInstaller to create the distribution folder."""
    clean()

    entry = SRC_DIR / "shiyan" / "__main__.py"
    if not entry.exists():
        raise FileNotFoundError(f"Entry point not found: {entry}")

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--name=Shiyan",
        "--onedir",
        "--windowed",
        "--noconfirm",
        "--clean",
        f"--icon={BRANDING_DIR / 'shiyan.ico'}",
        # Hidden imports that PyInstaller may miss
        "--hidden-import=sherpa_onnx",
        "--hidden-import=sounddevice",
        "--hidden-import=soxr",
        "--hidden-import=uiautomation",
        "--hidden-import=win32api",
        "--hidden-import=win32con",
        "--hidden-import=win32gui",
        "--hidden-import=win32process",
        "--hidden-import=psutil",
        "--hidden-import=keyring",
        "--hidden-import=PySide6",
        "--hidden-import=PySide6.QtCore",
        "--hidden-import=PySide6.QtGui",
        "--hidden-import=PySide6.QtWidgets",
        # Data files
        f"--add-data={SRC_DIR / 'shiyan'};shiyan",
        f"--add-data={BRANDING_DIR};assets/branding",
        str(entry),
    ]

    print(f"Running: {' '.join(cmd)}")
    subprocess.run(cmd, check=True)

    # Post-build: copy model directory structure (without model files)
    dist_app = DIST_DIR / "Shiyan"
    dist_models = dist_app / "models"
    dist_models.mkdir(parents=True, exist_ok=True)

    # Write a placeholder README for models
    placeholder = dist_models / "README.txt"
    placeholder.write_text(
        "模型文件说明\n"
        "===========\n\n"
        "请将模型文件放到以下目录：\n"
        "  models/vad/silero_vad.onnx\n"
        "  models/sensevoice-small/model.int8.onnx\n"
        "  models/sensevoice-small/tokens.txt\n\n"
        "下载方式：\n"
        "  1. 运行 download_models.bat（需 Python 环境）\n"
        "  2. 或从其他已安装环境复制 models/ 目录\n"
    )

    # Copy download script
    download_script = PROJECT_ROOT / "scripts" / "download_models.py"
    if download_script.exists():
        shutil.copy2(download_script, dist_app / "download_models.py")

    # Create a convenience batch file
    batch = dist_app / "启动拾言.bat"
    batch.write_text('@echo off\ncd /d "%~dp0"\nstart "" "Shiyan.exe"\n')

    print(f"\nBuild complete: {dist_app}")
    print(
        f"Distribution size: {sum(f.stat().st_size for f in dist_app.rglob('*') if f.is_file()) / 1024 / 1024:.1f} MB"
    )
    print("\n注意：模型文件不包含在分发包中")
    print("用户需要运行 download_models.bat 或手动放置模型文件到 models/ 目录")


def main() -> int:
    try:
        build()
        return 0
    except subprocess.CalledProcessError as exc:
        print(f"Build failed: {exc}")
        return 1
    except Exception as exc:
        print(f"Error: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
