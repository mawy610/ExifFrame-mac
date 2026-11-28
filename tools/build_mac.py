"""在 macOS 上把 ExifFrame 打包成 ExifFrame.app。

只能在 macOS 上运行 —— PyInstaller 不支持交叉编译，
在 Windows 上再怎么配也出不了 .app。

用法（在项目根目录）：
    python3 tools/build_mac.py
    python3 tools/build_mac.py --dmg          # 顺手打一个 .dmg
    python3 tools/build_mac.py --selftest     # 打完自动跑一遍环境自检

依赖装在项目内的 .venv 里（首次运行自动创建，约 450 MB），
不往系统 / Homebrew Python 里写任何东西 —— 否则 Homebrew 会以
error: externally-managed-environment（PEP 668）拒绝 pip install。
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPEC = os.path.join(ROOT, "ExifFrame-mac.spec")
ICON = os.path.join(ROOT, "assets", "ExifFrame.icns")
APP = os.path.join(ROOT, "dist", "ExifFrame.app")
VERSION = "1.0.0"

VENV_DIR = os.path.join(ROOT, ".venv")
VENV_FLAG = "EXIFRAME_BUILD_REEXEC"   # 防止切换解释器后无限套娃

REQUIRED = [
    "PySide6-Essentials>=6.6",
    "pillow>=10.3",
    "exifread>=3.0",
    "requests>=2.28",
    "piexif>=1.1.3",        # 自检里造测试照片要写 EXIF，缺了 --selftest 会挂
]
OPTIONAL = ["pillow-heif", "rawpy"]


def sh(cmd, **kw):
    print("$ " + " ".join(cmd))
    return subprocess.run(cmd, **kw)


def _venv_python():
    for name in ("python3", "python"):
        p = os.path.join(VENV_DIR, "bin", name)
        if os.path.isfile(p) and os.access(p, os.X_OK):
            return p
    return None


def _venv_usable(py: str) -> bool:
    """venv 里的解释器还能跑，而且确实指向本目录（版本升级后可能失效）。"""
    try:
        r = subprocess.run([py, "-c", "import sys; print(sys.prefix)"],
                           capture_output=True, text=True, timeout=120)
    except Exception:
        return False
    return (r.returncode == 0
            and os.path.realpath(r.stdout.strip()) == os.path.realpath(VENV_DIR))


def ensure_venv() -> None:
    """切到项目内的 .venv，绕开 Homebrew 的 PEP 668 限制。

    Homebrew 的 Python 带 EXTERNALLY-MANAGED 标记，pip 直接装包会报
    error: externally-managed-environment。PyInstaller 又必须和运行时依赖
    装在同一个解释器里，所以这里建一个项目专用的 venv，再用它重新执行
    本脚本；此后所有 pip / PyInstaller 调用都用 sys.executable（= .venv 的
    python3），系统 Python 一个包都不动。
    """
    if os.environ.get(VENV_FLAG) == "1":
        return

    py = _venv_python()
    if py and not _venv_usable(py):
        print(f"已有的 {VENV_DIR} 不可用（Python 版本可能变了），重建…")
        shutil.rmtree(VENV_DIR, ignore_errors=True)
        py = None

    if not py:
        print(f"正在创建构建用虚拟环境：{VENV_DIR}")
        r = sh([sys.executable, "-m", "venv", VENV_DIR])
        if r.returncode != 0:
            print("创建虚拟环境失败。可以手动执行：")
            print(f"  {sys.executable} -m venv {VENV_DIR}")
            print("装好后再跑本脚本，或加 --no-venv 自行准备依赖环境。")
            sys.exit(1)
        py = _venv_python()

    if not py:
        print(f"虚拟环境里没有 python3：{VENV_DIR}/bin/")
        sys.exit(1)

    print(f"切换解释器：{py}（依赖只装在这里，不动系统 Python）", flush=True)
    env = dict(os.environ)
    env[VENV_FLAG] = "1"
    os.execve(py, [py, os.path.abspath(__file__), *sys.argv[1:]], env)


def ensure_deps(install_optional: bool) -> None:
    try:
        import PyInstaller  # noqa: F401
        have_pyinstaller = True
    except Exception:
        have_pyinstaller = False

    missing = []
    for mod, pkg in (("PySide6", REQUIRED[0]), ("PIL", REQUIRED[1]),
                     ("exifread", REQUIRED[2]), ("requests", REQUIRED[3]),
                     ("piexif", REQUIRED[4])):
        try:
            __import__(mod)
        except Exception:
            missing.append(pkg)

    if missing or not have_pyinstaller:
        pkgs = list(missing) + ([] if have_pyinstaller else ["pyinstaller"])
        print("正在安装缺少的依赖：", ", ".join(pkgs))
        r = sh([sys.executable, "-m", "pip", "install", *pkgs])
        if r.returncode != 0:
            print("依赖安装失败。先看上面的 pip 报错：")
            print("  · 网络问题 —— 换镜像重试，例如")
            print("      pip config set global.index-url https://pypi.tuna.tsinghua.edu.cn/simple")
            print(f"  · 环境问题 —— 删掉 {VENV_DIR} 后重跑本脚本（会自动重建）")
            sys.exit(1)

    if install_optional:
        for pkg in OPTIONAL:
            mod = "pillow_heif" if pkg == "pillow-heif" else pkg
            try:
                __import__(mod)
            except Exception:
                print(f"提示：{pkg} 未安装，正在尝试安装（可跳过）…")
                sh([sys.executable, "-m", "pip", "install", pkg])


def build_icon() -> None:
    if os.path.isfile(ICON):
        return
    print("没有图标，正在生成…")
    sh([sys.executable, os.path.join(ROOT, "tools", "make_icon.py")], cwd=ROOT)
    if not os.path.isfile(ICON):
        print("图标生成失败，BUNDLE 会用一个空白图标继续。")


def seed_user_dir() -> None:
    """把项目里的预设灌进用户目录。

    .app 的配置目录是 ~/Library/Application Support/ExifFrame，
    和源码目录是分开的 —— 不灌的话首次打开 preset 列表是空的。
    只在用户目录还没有配置时做，避免覆盖后来改过的设置。
    """
    dst = os.path.expanduser("~/Library/Application Support/ExifFrame")
    if os.path.isdir(os.path.join(dst, "presets")) or os.path.isfile(os.path.join(dst, "config.json")):
        print(f"用户目录已有配置，跳过预设灌入：{dst}")
        return
    src = os.path.join(ROOT, "presets")
    if not os.path.isdir(src):
        return
    try:
        os.makedirs(os.path.join(dst, "presets"), exist_ok=True)
        n = 0
        for f in sorted(os.listdir(src)):
            if f.endswith(".json"):
                shutil.copy2(os.path.join(src, f), os.path.join(dst, "presets", f))
                n += 1
    except OSError as e:
        # 目录不可写（受管机器、沙箱、异常权限）不该把已经打好的包判失败
        print(f"提示：无法写入 {dst}（{e}）。")
        print("      首次打开应用后，把 presets/ 里的 json 手动放进该目录的 presets/ 即可。")
        return
    print(f"已把 {n} 个预设复制到 {dst}/presets")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dmg", action="store_true", help="额外打一个 .dmg")
    ap.add_argument("--selftest", action="store_true", help="打包后跑一遍自检")
    ap.add_argument("--clean", action="store_true", help="构建前清理缓存（较慢）")
    ap.add_argument("--no-optional", action="store_true", help="不安装 HEIC/RAW 可选依赖")
    ap.add_argument("--no-venv", action="store_true",
                    help="不用项目内 .venv，直接在当前 Python 里装依赖（不推荐）")
    a = ap.parse_args()

    if sys.platform != "darwin":
        print("这个脚本只能在 macOS 上跑。PyInstaller 不支持交叉编译，")
        print("Windows 上出不了 .app —— 请把项目拷到 Mac 上执行。")
        return 2

    if not a.no_venv:
        ensure_venv()          # 内部会 os.execve 切到 .venv，正常不会返回

    # PyInstaller 默认把缓存写到 ~/Library/Application Support/pyinstaller，
    # 在受管机器 / 沙箱里可能不可写（PermissionError）。改放项目内 build/ 下，
    # 顺便让构建缓存跟着项目走，清 build/ 就是彻底重来。
    os.environ.setdefault("PYINSTALLER_CONFIG_DIR", os.path.join(ROOT, "build", "pyinstaller-cache"))

    arch = subprocess.run(["uname", "-m"], capture_output=True, text=True).stdout.strip()
    print(f"平台 macOS / {arch} / Python {sys.version.split()[0]}（{sys.executable}）")
    if arch == "x86_64":
        print("提示：这是 Intel Mac。rawpy 官方只提供 arm64 的 macOS 轮子，")
        print("      RAW 解码可能装不上；装不上也不影响 JPEG/HEIC。")

    ensure_deps(install_optional=not a.no_optional)
    build_icon()

    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm"]
    if a.clean:
        cmd.append("--clean")
    cmd.append(SPEC)
    r = sh(cmd, cwd=ROOT)
    if r.returncode != 0:
        print("打包失败，看上面的 PyInstaller 输出。")
        return r.returncode

    if not os.path.isdir(APP):
        print(f"没找到产物：{APP}")
        return 1

    # ad-hoc 签名：Apple Silicon 上没签名的包容易直接被系统拒掉
    print("ad-hoc 签名…")
    sh(["codesign", "--force", "--deep", "--sign", "-", APP])

    # 去掉可能残留的隔离属性，免得本机双击被 Gatekeeper 拦
    sh(["xattr", "-cr", APP])

    # 跳过符号链接：bundle 里 Qt/Python.framework 的链接名与真实文件重复，
    # 直接 getsize 会把同一份体积算两遍（120 MB 的包会报成 300 MB）。
    size_mb = sum(
        os.path.getsize(os.path.join(dp, f))
        for dp, _dn, fn in os.walk(APP) for f in fn
        if not os.path.islink(os.path.join(dp, f))
    ) / 1e6
    print(f"\n完成：{APP}  （约 {size_mb:.0f} MB）")

    seed_user_dir()

    if a.selftest:
        print("\n---- 环境自检 ----")
        r = sh([os.path.join(APP, "Contents", "MacOS", "ExifFrame"), "--selftest"], cwd=ROOT)
        print("自检退出码：", r.returncode)

    if a.dmg:
        dmg = os.path.join(ROOT, "dist", f"ExifFrame-{VERSION}-macOS-{arch}.dmg")
        if os.path.exists(dmg):
            os.remove(dmg)
        print("正在打 dmg…")
        r = sh(["hdiutil", "create", "-volname", "ExifFrame",
                "-srcfolder", APP, "-ov", "-format", "UDZO", dmg])
        # hdiutil 在沙箱/受管机器里可能直接失败；别把没生成的路径当成功打印
        if r.returncode != 0 or not os.path.isfile(dmg):
            print(f"dmg 未生成（hdiutil 返回 {r.returncode}）。.app 本身可用；")
            print("可在普通终端重跑 --dmg，或把 dist/ExifFrame.app 直接拷贝分发。")
        else:
            print("dmg：", dmg)

    print("\n下一步：")
    print(f"  1) 先自检：  {APP}/Contents/MacOS/ExifFrame --selftest")
    print("     —— 重点看「2. 字体」那节，每族都应该指向 /System/Library/Fonts 下的真实文件；")
    print("        如果哪一族显示「找不到字体文件」，把这段发我，我按实际文件名校准。")
    print("  2) 打开应用：open dist/ExifFrame.app")
    print("  3) 配置和预设存在 ~/Library/Application Support/ExifFrame/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
