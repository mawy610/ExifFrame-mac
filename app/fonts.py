"""跨平台字体发现与中文字形回退。

macOS / Windows / Linux 的字体文件名完全不同 —— 找不到就退化成点阵字体，
所以这里按平台维护「字体族 -> 候选文件名」的映射，并允许按文本内容回退到
含中文字形的字体族（避免豆腐块）。
"""
from __future__ import annotations

import os
import re
import sys
from typing import Any, Dict, List

__all__ = [
    "FONT_DIRS", "FONT_FAMILIES", "find_font_file", "has_cjk",
    "resolve_family_for_text",
]


def _font_dirs() -> List[str]:
    """各平台的系统字体目录。

    macOS 上没有 C:\\Windows\\Fonts，字体文件名也完全是另一套 ——
    这正是这个工具移植到 mac 时最容易静默出错的地方（找不到就退化成点阵字体）。
    """
    if sys.platform == "darwin":
        return [
            "/System/Library/Fonts",
            "/System/Library/Fonts/Supplemental",
            "/Library/Fonts",
            os.path.expanduser("~/Library/Fonts"),
        ]
    if sys.platform.startswith("win"):
        return [
            r"C:\Windows\Fonts",
            os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Windows", "Fonts"),
        ]
    return [
        "/usr/share/fonts",
        "/usr/local/share/fonts",
        os.path.expanduser("~/.local/share/fonts"),
        os.path.expanduser("~/.fonts"),
    ]


def _generic_fallback() -> List[str]:
    """整族都找不到时的最后兜底字体名（各平台不同）。"""
    if sys.platform == "darwin":
        return ["PingFang.ttc", "Hiragino Sans GB.ttc", "HelveticaNeue.ttc", "Arial.ttf"]
    if sys.platform.startswith("win"):
        return ["msyh.ttc", "arial.ttf"]
    return ["NotoSansCJK-Regular.ttc", "DejaVuSans.ttf"]


FONT_DIRS = _font_dirs()
_GENERIC_FALLBACK = _generic_fallback()


def _family(label: str, regular: List[str], bold: List[str], cjk: bool,
            variation_bold: str = "") -> Dict[str, Any]:
    """字体族描述（键顺序与旧配置一致，variation_bold 仅可变字体才有）。"""
    d: Dict[str, Any] = {"label": label, "regular": regular, "bold": bold, "cjk": cjk}
    if variation_bold:
        d["variation_bold"] = variation_bold
    return d


_WIN_FONT_FAMILIES: Dict[str, Dict[str, Any]] = {
    "sans": _family("微软雅黑 · 现代无衬线", ["msyh.ttc", "msyh.ttf", "Deng.ttf"],
                    ["msyhbd.ttc", "msyhbd.ttf", "Dengb.ttf"], True),
    "modern": _family("Segoe UI · 西文现代", ["segoeui.ttf", "segoeuil.ttf"],
                      ["seguisb.ttf", "segoeuib.ttf"], False),
    "condensed": _family("Bahnschrift · DIN 窄体", ["bahnschrift.ttf"],
                         ["bahnschrift.ttf"], False, "Bold"),
    "serif": _family("Georgia · 衬线优雅", ["georgia.ttf"], ["georgiab.ttf"], False),
    "deng": _family("等线 · 简洁中文", ["Deng.ttf"], ["Dengb.ttf"], True),
    "mono": _family("Consolas · 等宽", ["consola.ttf"], ["consolab.ttf"], False),
}

# macOS 自带字体是另一套文件名。这里按 Apple 系统字体的实际文件名映射：
#   微软雅黑 -> PingFang（苹方）      Bahnschrift/DIN -> DIN Alternate（系统只有 Bold 字重）
#   Segoe UI -> Helvetica Neue        Georgia -> Georgia（mac 自带，同名）
#   等线 -> PingFang                  Consolas -> Menlo
# 注意：mac 上没有 DIN 的常规字重，标题和正文都用 DIN Alternate Bold，
# 靠字号 + 字距拉开层次（宁可少一档粗细，也不要退回点阵字体）。
_MAC_FONT_FAMILIES: Dict[str, Dict[str, Any]] = {
    "sans": _family("苹方 · 中文无衬线", ["PingFang.ttc", "Hiragino Sans GB.ttc"],
                    ["PingFang.ttc", "Hiragino Sans GB.ttc"], True),
    "modern": _family("Helvetica Neue · 西文现代", ["HelveticaNeue.ttc", "Helvetica.ttc"],
                      ["HelveticaNeue.ttc", "Helvetica.ttc"], False),
    "condensed": _family("DIN Alternate · 窄体", ["DIN Alternate Bold.ttf", "DIN Condensed Bold.ttf"],
                         ["DIN Alternate Bold.ttf", "DIN Condensed Bold.ttf"], False),
    "serif": _family("Georgia · 衬线优雅", ["Georgia.ttf"],
                     ["Georgia Bold.ttf", "Georgia.ttf"], False),
    "deng": _family("苹方 · 简洁中文", ["PingFang.ttc", "Hiragino Sans GB.ttc"],
                    ["PingFang.ttc", "Hiragino Sans GB.ttc"], True),
    "mono": _family("Menlo · 等宽", ["Menlo.ttc", "SFNSMono.ttf"],
                    ["Menlo.ttc", "SFNSMono.ttf"], False),
}

# Linux 兜底（免费可再分发的 Noto / DejaVu，装在发行版仓库里）
_LINUX_FONT_FAMILIES: Dict[str, Dict[str, Any]] = {
    "sans": _family("Noto Sans CJK · 中文无衬线",
                    ["NotoSansCJK-Regular.ttc", "NotoSansCJKsc-Regular.otf", "DejaVuSans.ttf"],
                    ["NotoSansCJK-Bold.ttc", "NotoSansCJKsc-Bold.otf", "DejaVuSans-Bold.ttf"], True),
    "modern": _family("DejaVu Sans · 西文现代", ["DejaVuSans.ttf"],
                      ["DejaVuSans-Bold.ttf", "DejaVuSans.ttf"], False),
    "condensed": _family("DejaVu Sans Condensed · 窄体",
                         ["DejaVuSansCondensed.ttf", "DejaVuSans.ttf"],
                         ["DejaVuSansCondensed-Bold.ttf", "DejaVuSans-Bold.ttf"], False),
    "serif": _family("DejaVu Serif · 衬线", ["DejaVuSerif.ttf"],
                     ["DejaVuSerif-Bold.ttf", "DejaVuSerif.ttf"], False),
    "deng": _family("Noto Sans CJK · 简洁中文",
                    ["NotoSansCJK-Regular.ttc", "NotoSansCJKsc-Regular.otf"],
                    ["NotoSansCJK-Bold.ttc", "NotoSansCJKsc-Bold.otf"], True),
    "mono": _family("DejaVu Sans Mono · 等宽", ["DejaVuSansMono.ttf"],
                    ["DejaVuSansMono-Bold.ttf", "DejaVuSansMono.ttf"], False),
}

FONT_FAMILIES: Dict[str, Dict[str, Any]] = (
    _MAC_FONT_FAMILIES if sys.platform == "darwin"
    else _LINUX_FONT_FAMILIES if not sys.platform.startswith("win")
    else _WIN_FONT_FAMILIES
)


def find_font_file(family_key: str, bold: bool = False, custom_path: str = "") -> str:
    if custom_path and os.path.isfile(custom_path):
        return custom_path
    fam = FONT_FAMILIES.get(family_key) or FONT_FAMILIES["sans"]
    names = fam["bold"] if bold else fam["regular"]
    for d in FONT_DIRS:
        if not d or not os.path.isdir(d):
            continue
        for n in names:
            p = os.path.join(d, n)
            if os.path.isfile(p):
                return p
    # 最后兜底：按平台找一款保证有中文字形的字体
    for d in FONT_DIRS:
        for n in _GENERIC_FALLBACK:
            p = os.path.join(d, n)
            if os.path.isfile(p):
                return p
    return ""


_CJK_RE = re.compile(r"[\u2e80-\u9fff\uff00-\uffef\u3000-\u303f]")


def has_cjk(text: str) -> bool:
    return bool(_CJK_RE.search(text or ""))


def resolve_family_for_text(family_key: str, text: str) -> str:
    """字体不含中文字形时自动回退到中文字体，避免出现豆腐块。"""
    if not has_cjk(text):
        return family_key
    fam = FONT_FAMILIES.get(family_key) or {}
    if fam.get("cjk"):
        return family_key
    return "sans"
