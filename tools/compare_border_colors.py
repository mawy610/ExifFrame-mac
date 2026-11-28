"""边框配色对比工具。

给同一张照片渲染多组「边框色 + 文字色」组合，拼成一张对比图，
方便挑出最适合这张照片的画框配色。

用法：
    python tools/compare_border_colors.py <照片> [--out 输出目录] [--edge 760]
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from app.config import FONT_DIRS, WatermarkConfig  # noqa: E402
from app.exif_reader import read_exif  # noqa: E402
from app.renderer import render_preview  # noqa: E402

# (名称, 边框色, 文字色)
SCHEMES = [
    ("纯白（当前）",   "#FFFFFF", "#1A1A1A"),
    ("近黑 · 无框感",  "#0B0B0D", "#E6E6E6"),
    ("午夜蓝",        "#0A1424", "#DCE6F2"),
    ("暖米白",        "#F4EFE6", "#2A2420"),
    ("中性炭灰",      "#1A1A1C", "#CFCFCF"),
    ("暗紫 · 呼应银河", "#150E1E", "#D8CCE8"),
]

BG = (122, 122, 122)
GAP = 22
LABEL_H = 46
COLS = 3


def _font(size: int):
    for d in FONT_DIRS:
        p = os.path.join(d, "msyh.ttc")
        if os.path.isfile(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("photo")
    ap.add_argument("--out", default=os.path.join(ROOT, "testoutput"))
    ap.add_argument("--edge", type=int, default=760)
    ap.add_argument("--location", default="")
    ap.add_argument("--stack", default="")
    ap.add_argument("--only", default="", help="只渲染指定序号，如 2,3,5（从 1 开始）；留空=全部")
    ap.add_argument("--inner-line", default="", help="给每套配色加一道内细线，如 #3A4048")
    ap.add_argument("--list", action="store_true", help="列出所有配色方案后退出")
    a = ap.parse_args()

    if a.list:
        for i, (n, b, t) in enumerate(SCHEMES, 1):
            print(f"  {i}. {n:16s} 边框 {b}  文字 {t}")
        return 0

    want = {int(x) for x in a.only.replace("，", ",").split(",") if x.strip().isdigit()}
    chosen = [(i, s) for i, s in enumerate(SCHEMES, 1) if not want or i in want]

    info = read_exif(a.photo)
    if not info.ok:
        print(f"读取失败：{info.error}")
        return 1

    tpl = "{camera} | {lens}\n{aperture} · {stack} · {iso} · {focal} | {datetime}"
    if a.location:
        tpl += "\n{location}"

    thumbs = []
    for idx, (name, border, text) in chosen:
        cfg = WatermarkConfig()
        cfg.template = tpl
        cfg.border_color = border
        cfg.text_color = text
        if a.inner_line:
            cfg.inner_line = True
            cfg.inner_line_color = a.inner_line
            cfg.inner_line_width = 2
        if a.location:
            cfg.location_override = a.location
        if a.stack:
            cfg.stack = a.stack
        img, err = render_preview(info, cfg, max_edge=a.edge)
        if img is None:
            print(f"  ! {name} 渲染失败：{err}")
            continue
        label = f"{idx}. {name}" + ("｜内线" if a.inner_line else "")
        thumbs.append((label, img))
        print(f"  ✓ {label}")

    if not thumbs:
        return 1

    tw = max(t.size[0] for _n, t in thumbs)
    th = max(t.size[1] for _n, t in thumbs)
    rows = (len(thumbs) + COLS - 1) // COLS
    W = GAP + COLS * (tw + GAP)
    H = GAP + rows * (th + LABEL_H + GAP)

    sheet = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(sheet)
    f = _font(26)
    for i, (name, t) in enumerate(thumbs):
        r, c = divmod(i, COLS)
        x = GAP + c * (tw + GAP)
        y = GAP + r * (th + LABEL_H + GAP)
        sheet.paste(t, (x, y))
        # 缩略图外沿描一条细线，深色框才不会和背景糊在一起
        d.rectangle([x - 1, y - 1, x + t.size[0], y + t.size[1]], outline=(60, 60, 60))
        d.text((x + 2, y + t.size[1] + 10), name, fill=(255, 255, 255), font=f)

    os.makedirs(a.out, exist_ok=True)
    base = os.path.splitext(os.path.basename(a.photo))[0]
    out = os.path.join(a.out, f"{base}_边框配色对比.jpg")
    sheet.save(out, quality=94)
    print(f"\n对比图：{out}  {sheet.size}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
