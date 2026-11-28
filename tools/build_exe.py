"""把 ExifFrame 打包成 Windows 独立程序（免安装 Python）。

    python tools/build_exe.py
产物：dist/ExifFrame/ExifFrame.exe

用 --onefile 可打成单文件，但启动时要解包，会慢 3-5 秒，按需选择。
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ONEFILE = "--onefile" in sys.argv
SLIM = "--slim" in sys.argv      # 不带 HEIC/RAW 解码库，体积小一半左右


def main() -> int:
    # 确认 PyInstaller 可用，缺了就装
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print("未检测到 PyInstaller，正在安装…")
        r = subprocess.run([sys.executable, "-m", "pip", "install", "pyinstaller"])
        if r.returncode != 0:
            print("PyInstaller 安装失败，请检查网络。")
            return 1

    # 不显式删除 dist/build：--noconfirm 会让 PyInstaller 自己覆盖，
    # 也避免误删正在使用的文件或其他目录内容。
    args = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean",
        "--windowed",                     # 不弹黑色控制台窗口
        "--name", "ExifFrame",
        "--collect-all", "PIL",           # Pillow 的字体/编解码插件
        "--hidden-import", "exifread",
        "--hidden-import", "piexif",
        "--hidden-import", "PySide6.QtCore",
        "--hidden-import", "PySide6.QtGui",
        "--hidden-import", "PySide6.QtWidgets",
        "--exclude-module", "tkinter",
        "--exclude-module", "matplotlib",
    ]
    # 装了就带上 HEIC / RAW 支持（注意 rawpy 依赖 numpy，不能排除 numpy）
    if SLIM:
        print("【精简模式】不带 HEIC / RAW 解码库，产物更小")
    else:
        try:
            import pillow_heif  # noqa: F401

            args += ["--collect-all", "pillow_heif"]
        except ImportError:
            print("提示：未装 pillow-heif，打包产物将不支持 HEIC")
        try:
            import rawpy  # noqa: F401

            args += ["--collect-all", "rawpy"]
        except ImportError:
            print("提示：未装 rawpy，打包产物将不支持 RAW 原图解码")
    if ONEFILE:
        args.append("--onefile")
    args.append(os.path.join(ROOT, "main.py"))

    print("执行：\n  " + " ".join(args) + "\n")
    t0 = time.time()
    r = subprocess.run(args, cwd=ROOT)
    if r.returncode != 0:
        print("\n打包失败。")
        return r.returncode

    exe = os.path.join(ROOT, "dist", "ExifFrame.exe" if ONEFILE else "ExifFrame", "ExifFrame.exe")
    print(f"\n打包完成，用时 {time.time() - t0:.0f} 秒")
    print(f"可执行文件：{exe}")
    if not ONEFILE:
        print("分发时整个 dist\\ExifFrame 文件夹一起拷走即可。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
