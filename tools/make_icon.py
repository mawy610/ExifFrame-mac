"""生成 macOS 应用图标（assets/ExifFrame.icns）。

图形语汇直接对应产品本身：一块深色画框 + 照片区 + 底部说明文字，
外沿加一道细线（就是「银河暗框」预设里那道内线）。

用法：
    python tools/make_icon.py
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from PIL import Image, ImageDraw, ImageFilter  # noqa: E402

S = 1024
OUT_DIR = os.path.join(ROOT, "assets")


def vgrad(w: int, h: int, top: tuple, bottom: tuple) -> Image.Image:
    """竖向渐变（用 1px 列拉伸，避免引入 numpy）。"""
    col = Image.new("RGB", (1, h))
    px = col.load()
    for y in range(h):
        t = y / max(1, h - 1)
        px[0, y] = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
    return col.resize((w, h), Image.BILINEAR)


def rounded(img: Image.Image, radius: int) -> Image.Image:
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, img.size[0] - 1, img.size[1] - 1],
                                           radius=radius, fill=255)
    out = Image.new("RGBA", img.size, (0, 0, 0, 0))
    out.paste(img, (0, 0), mask)
    return out


def build(size: int = S) -> Image.Image:
    k = size / S
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))

    # ---- 画框主体（深色渐变）—— 必须最先铺底，否则会盖住后面的内容
    m = int(100 * k)
    bw = size - 2 * m
    body = vgrad(bw, bw, (42, 46, 56), (11, 11, 13))
    body = rounded(body, int(186 * k))
    canvas.alpha_composite(body, (m, m))

    # ---- 照片区（夜空白底 + 一点星点）
    pad = int(88 * k)
    pw = bw - 2 * pad
    ph = int(pw * 0.72)
    text_h = int(127 * k)                      # 两行说明文字占的高度
    px0 = m + pad
    py0 = m + max(int(36 * k), (bw - ph - text_h) // 2)   # 整块内容竖直居中
    photo = vgrad(pw, ph, (30, 40, 74), (8, 12, 24))
    pd = ImageDraw.Draw(photo)
    stars = [(0.18, 0.22, 2), (0.34, 0.14, 1), (0.52, 0.30, 2), (0.71, 0.18, 1),
             (0.82, 0.38, 2), (0.26, 0.48, 1), (0.60, 0.52, 1), (0.44, 0.38, 1)]
    for fx, fy, r in stars:
        cx, cy = fx * pw, fy * ph
        rr = max(1, int(r * k * 2))
        pd.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=(228, 234, 246))
    # 斜向的银河带
    band = Image.new("L", (pw, ph), 0)
    bd = ImageDraw.Draw(band)
    bd.polygon([(0, ph * 0.78), (pw, ph * 0.26), (pw, ph * 0.44), (0, ph * 0.96)], fill=90)
    band = band.filter(ImageFilter.GaussianBlur(int(22 * k)))
    photo.paste(Image.new("RGB", (pw, ph), (150, 160, 200)), (0, 0), band)

    # 照片区外那道细线 —— 对应产品里的 inner_line
    pd2 = ImageDraw.Draw(photo)
    pd2.rectangle([0, 0, pw - 1, ph - 1], outline=(58, 64, 72), width=max(1, int(3 * k)))

    canvas.paste(photo, (px0, py0))

    # ---- 底部说明文字（两条线代表两行水印）
    d = ImageDraw.Draw(canvas)
    ty = py0 + ph + int(58 * k)
    d.rounded_rectangle([px0, ty, px0 + int(pw * 0.52), ty + int(17 * k)],
                        radius=int(6 * k), fill=(230, 230, 230))
    ty2 = ty + int(40 * k)
    d.rounded_rectangle([px0, ty2, px0 + int(pw * 0.33), ty2 + int(12 * k)],
                        radius=int(5 * k), fill=(122, 128, 140))

    return canvas


def main() -> int:
    os.makedirs(OUT_DIR, exist_ok=True)
    master = build(S)

    png = os.path.join(OUT_DIR, "ExifFrame-1024.png")
    master.save(png)
    print("母图:", png)

    icns = os.path.join(OUT_DIR, "ExifFrame.icns")
    sizes = [(16, 16), (32, 32), (64, 64), (128, 128), (256, 256), (512, 512), (1024, 1024)]
    try:
        master.save(icns, format="ICNS", sizes=sizes)
        print("图标:", icns, os.path.getsize(icns), "字节")
    except Exception as e:
        print("ICNS 写入失败：", e)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
