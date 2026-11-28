"""把 dist/ExifFrame 打成可分发的便携版 ZIP。

    python tools/make_portable_package.py

产物：dist/ExifFrame-便携版-v1.0.zip
内含 ExifFrame.exe + _internal 运行库 + 使用说明 + README。
注意：一定要整个文件夹一起拷，只拷 exe 是跑不起来的。
"""
from __future__ import annotations

import os
import shutil
import sys
import time
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "dist", "ExifFrame")

README_TXT = """ExifFrame · 照片 EXIF 图框水印工具 —— 便携版
================================================

【怎么运行】
1. 把整个 ExifFrame 文件夹解压到任意位置（桌面、D 盘、U 盘都行）。
   重要：不要只拷 ExifFrame.exe 这一个文件！
   _internal 文件夹里是运行库和解码器，必须和 exe 放在一起。
2. 双击 ExifFrame.exe 就能用。不需要安装 Python，不需要联网。

【第一次运行可能遇到的提示】
· Windows 弹出「Windows 已保护你的电脑」
  —— 这是程序没有购买数字签名的正常提示。
  点「更多信息」→「仍要运行」即可，之后不再提示。
· 杀毒软件报警
  —— 本程序由 PyInstaller 打包，部分杀软对这类打包方式较敏感，
  加入信任区即可。

【系统要求】
Windows 10 / 11 64 位。
（Windows 7 / 8 需要额外补丁，不保证可用。）

【自检】
万一运行异常，在这个文件夹里打开命令行执行：
    ExifFrame.exe --selftest
会生成 selftest.txt，记录依赖、字体、渲染、目录读写的结果。

【配置存在哪】
程序目录下会生成：
    config.json            上次关闭时的配置
    presets\\               你保存的水印预设
    cache\\gps_cache.json    GPS 地名解析缓存
把 presets 文件夹一起拷走，预设就跟着过去了。
若程序被放在 Program Files 这类不可写的目录，
配置会自动改存到 %APPDATA%\\ExifFrame。

【怎么卸载】
直接删掉整个文件夹。程序不写注册表、不写系统目录，无残留。
"""


def main() -> int:
    if not os.path.isfile(os.path.join(SRC, "ExifFrame.exe")):
        print(f"找不到 {SRC}\\ExifFrame.exe")
        print("请先运行 tools/build_exe.py（或双击『打包成 EXE.bat』）生成程序。")
        return 1

    ver = "1.0"
    try:
        sys.path.insert(0, ROOT)
        from app import __version__

        ver = __version__
    except Exception:
        pass
    dst = os.path.join(ROOT, "dist", f"ExifFrame-便携版-v{ver}.zip")
    if os.path.exists(dst):
        os.remove(dst)

    files = []
    for root, _dirs, names in os.walk(SRC):
        for n in names:
            p = os.path.join(root, n)
            files.append((p, os.path.relpath(p, SRC)))
    total = sum(os.path.getsize(p) for p, _ in files)
    print(f"待打包：{len(files)} 个文件，原始 {total / 1048576:.1f} MB")
    print("压缩中（大文件较多，请稍候）…")

    t0 = time.time()
    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for p, rel in files:
            z.write(p, os.path.join("ExifFrame", rel))
        # UTF-8 BOM：新旧版记事本都能正确显示中文
        z.writestr("ExifFrame/第一步看这里.txt",
                   b"\xef\xbb\xbf" + README_TXT.replace("\n", "\r\n").encode("utf-8"))
        rp = os.path.join(ROOT, "README.md")
        if os.path.isfile(rp):
            z.write(rp, "ExifFrame/详细说明.md")

    size = os.path.getsize(dst)
    print(f"\n完成，用时 {time.time() - t0:.0f} 秒")
    print(f"分发文件：{dst}")
    print(f"压缩后   ：{size / 1048576:.1f} MB  "
          f"（压缩率 {100 * size / max(1, total):.0f}%）")
    print("\n拿到这个 zip 的人：解压 → 双击 ExifFrame.exe 即可，无需装 Python。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
