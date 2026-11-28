"""把项目打包成「拷到 Mac 上就能构建」的精简源码包。

只收源码、资源、样片和构建脚本，**排除** Windows 构建产物
（dist / build / testoutput / __pycache__ / *.bat），否则包会从 3 MB 涨到 330 MB。

用法：
    python tools/make_mac_bundle.py
    python tools/make_mac_bundle.py --out D:/somewhere
"""
from __future__ import annotations

import argparse
import os
import sys
import time
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOP = "ExifFrame-mac"          # zip 里的顶层目录，避免解压后文件散一地

# 需要带走的（相对路径）
INCLUDE_FILES = [
    "main.py",
    "requirements.txt",
    "README.md",
    "config.json",
    "ExifFrame-mac.spec",
]
INCLUDE_DIRS = [
    "app",
    "tools",
    "assets",
    "presets",
    "testdata",     # 带上样片，Mac 上可以顺手跑 verify_render / smoke_gui
]

# 收内容时一律跳过
SKIP_DIRS = {"__pycache__", ".git", ".idea", ".vscode"}
SKIP_EXT = {".pyc", ".pyo", ".bat", ".cmd", ".exe", ".dll", ".pyd", ".so"}
SKIP_NAMES = {".DS_Store", "Thumbs.db", "desktop.ini"}

GUIDE = """ExifFrame · macOS 打包说明
================================

前提
----
  · macOS + Apple Silicon（M 系列）；Python 3.11 或更高（3.12 / 3.13 均可）
  · 不需要提前装任何依赖，脚本会自动装

步骤
----
  1. 解压，进入 ExifFrame-mac 目录

  2. 打包（--dmg 会顺手出一个安装镜像，可省略）
       python3 tools/build_mac.py --dmg

  3. 关键：跑一次自检，重点看「2. 字体」那节
       dist/ExifFrame.app/Contents/MacOS/ExifFrame --selftest
     每一族字体都应该指向 /System/Library/Fonts 下的真实文件。
     若有「找不到字体文件」，把整段发出来。

  4. 打开应用
       open dist/ExifFrame.app

产物
----
  dist/ExifFrame.app                          应用本体
  dist/ExifFrame-1.0.0-macOS-arm64.dmg        安装镜像（加了 --dmg 才有）

说明
----
  · 配置和预设存在 ~/Library/Application Support/ExifFrame/
    （.app 不往自己包里写配置，否则重装丢配置、还会破坏代码签名）
  · 构建脚本会自动把 presets/ 里的预设复制过去（只在用户目录还没有配置时做），
    所以打开就能看到「银河暗框」。
  · 这个包不含 dist/ build/ testoutput/ —— 那些是 Windows 上的构建产物，
    对 Mac 没有用，而且体积很大。
"""


def add_dir(zf: zipfile.ZipFile, rel_dir: str, count: list) -> None:
    abs_dir = os.path.join(ROOT, rel_dir)
    for dp, dns, fns in os.walk(abs_dir):
        dns[:] = [d for d in dns if d not in SKIP_DIRS]
        for f in fns:
            if f in SKIP_NAMES or os.path.splitext(f)[1].lower() in SKIP_EXT:
                continue
            full = os.path.join(dp, f)
            rel = os.path.relpath(full, ROOT).replace("\\", "/")
            zf.write(full, f"{TOP}/{rel}")
            count[0] += 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "dist"))
    a = ap.parse_args()

    os.makedirs(a.out, exist_ok=True)
    stamp = time.strftime("%Y%m%d")
    dst = os.path.join(a.out, f"ExifFrame-mac-源码包-{stamp}.zip")

    count = [0]
    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for f in INCLUDE_FILES:
            p = os.path.join(ROOT, f)
            if os.path.isfile(p):
                zf.write(p, f"{TOP}/{f}")
                count[0] += 1
            else:
                print(f"  ! 缺少 {f}")
        for d in INCLUDE_DIRS:
            if os.path.isdir(os.path.join(ROOT, d)):
                add_dir(zf, d, count)
            else:
                print(f"  ! 缺少目录 {d}")
        zf.writestr(f"{TOP}/Mac-第一步看这里.txt", GUIDE)
        count[0] += 1

    mb = os.path.getsize(dst) / 1e6
    print(f"已生成：{dst}")
    print(f"  {count[0]} 个文件，{mb:.2f} MB（未压缩约 2.9 MB）")
    print("\n包含：main.py / requirements.txt / README.md / config.json /"
          "\n      ExifFrame-mac.spec / app / tools / assets / presets / testdata")
    print("不含：dist / build / testoutput / __pycache__ / *.bat")
    return 0


if __name__ == "__main__":
    sys.exit(main())
