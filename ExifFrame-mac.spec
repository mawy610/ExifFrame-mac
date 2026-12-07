# -*- mode: python ; coding: utf-8 -*-
"""macOS 打包配置（产出 ExifFrame.app）。

只能在 macOS 上跑 —— PyInstaller 不支持交叉编译。
用 tools/build_mac.py 调用本文件，别直接手敲 pyinstaller。
"""
import os

try:  # PyInstaller 注入的 spec 路径；没有就退回当前目录
    HERE = os.path.dirname(os.path.abspath(SPEC))  # noqa: F821  type: ignore[name-defined]
except NameError:
    HERE = os.getcwd()

from PyInstaller.utils.hooks import collect_all

datas = []
binaries = []
hiddenimports = [
    "exifread", "piexif",
    "PySide6.QtCore", "PySide6.QtGui", "PySide6.QtWidgets",
]
for pkg in ("PIL", "pillow_heif", "rawpy"):
    t = collect_all(pkg)
    datas += t[0]
    binaries += t[1]
    hiddenimports += t[2]

a = Analysis(
    [os.path.join(HERE, "main.py")],
    pathex=[HERE],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib"],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ExifFrame",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,                  # macOS 上 UPX 会让签名/公证出问题，别开
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,           # None = 跟随本机架构（Apple Silicon 出 arm64）
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="ExifFrame",
)

app = BUNDLE(
    coll,
    name="ExifFrame.app",
    icon=os.path.join(HERE, "assets", "ExifFrame.icns"),
    bundle_identifier="cn.mawy.exifframe",
    version="1.1.0",
    info_plist={
        "CFBundleName": "ExifFrame",
        "CFBundleDisplayName": "ExifFrame",
        "CFBundleShortVersionString": "1.1.0",
        "CFBundleVersion": "1.1.0",
        "CFBundleDevelopmentRegion": "zh_CN",
        "NSHighResolutionCapable": True,
        "LSMinimumSystemVersion": "11.0",
        "LSApplicationCategoryType": "public.app-category.photography",
        "NSHumanReadableCopyright": "ExifFrame",
    },
)
