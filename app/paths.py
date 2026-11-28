"""运行时目录：程序目录、便携模式判定、配置/预设/缓存位置。

判定顺序（与历史行为逐字一致）：
  - 源码运行时程序目录 = 项目根目录；打包后 = 可执行文件所在目录
  - 打包成 macOS .app 时绝不往 bundle 里写，改用
    ~/Library/Application Support/ExifFrame
  - 程序目录不可写（如 C:\\Program Files）时退到用户目录，仍不可写则退回程序目录
"""
from __future__ import annotations

import os
import sys
from typing import List

__all__ = [
    "APP_DIR", "CACHE_DIR", "CONFIG_PATH", "PORTABLE", "PRESET_DIR",
    "_app_dir", "_base_dir", "_fallback_dir", "_writable",
]


def _writable(d: str) -> bool:
    """真写一个探针文件来判断目录可写 —— 比查权限位靠谱。"""
    try:
        os.makedirs(d, exist_ok=True)
        probe = os.path.join(d, ".exifframe_write_probe")
        with open(probe, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(probe)
        return True
    except Exception:
        return False


def _fallback_dir() -> str:
    if sys.platform == "darwin":
        # macOS 的规范位置，别直接扔在 ~ 下面
        return os.path.expanduser("~/Library/Application Support/ExifFrame")
    if not sys.platform.startswith("win"):
        xdg = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
        return os.path.join(xdg, "ExifFrame")
    for env in ("APPDATA", "LOCALAPPDATA", "USERPROFILE", "TEMP"):
        base = os.environ.get(env)
        if base and os.path.isdir(base):
            return os.path.join(base, "ExifFrame")
    return os.path.expanduser("~")


def _base_dir() -> str:
    """程序所在目录：打包后是 exe 旁边，源码运行时是项目根目录。"""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _app_dir() -> str:
    """配置/预设/缓存放哪。

    - 打包成 exe 后优先放在 exe 旁边（**便携模式**，拷到 U 盘也能带着配置走）
    - 但如果 exe 被放进 `C:\\Program Files` 这类普通用户不可写的目录，
      就自动退到 %APPDATA%\\ExifFrame，绝不因为写不进去而报错或崩溃
    """
    base = _base_dir()
    if getattr(sys, "frozen", False) and sys.platform == "darwin":
        # .app 是个（可能已签名的）包，绝不能往里写：重装会丢配置，
        # 而且往 bundle 里加文件会让代码签名失效。
        return _fallback_dir()
    if _writable(base):
        return base
    alt = _fallback_dir()
    return alt if _writable(alt) else base


APP_DIR = _app_dir()
PORTABLE = os.path.normcase(APP_DIR) == os.path.normcase(_base_dir())
PRESET_DIR = os.path.join(APP_DIR, "presets")
CONFIG_PATH = os.path.join(APP_DIR, "config.json")
CACHE_DIR = os.path.join(APP_DIR, "cache")
