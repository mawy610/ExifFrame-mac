"""图片像素解码（预览与导出共用）。

只负责「文件 -> PIL Image」，不涉及 EXIF 归一化。RAW（rawpy）与 HEIF
（pillow_heif）都是可选依赖，缺失时给出可读的错误说明而不是崩溃。
"""
from __future__ import annotations

import os
from typing import Optional, Tuple

from PIL import Image

try:  # 可选：HEIC/HEIF 解码（Pillow 本身不支持）
    import pillow_heif  # type: ignore

    pillow_heif.register_heif_opener()
    HEIF_OK = True
except Exception:  # pragma: no cover
    HEIF_OK = False

try:  # 可选：相机 RAW 解码
    import rawpy  # type: ignore

    RAWPY_OK = True
except Exception:  # pragma: no cover
    rawpy = None  # type: ignore
    RAWPY_OK = False

# 需要 rawpy 才能解码的 RAW
RAW_EXT = {
    ".arw", ".srf", ".sr2", ".cr2", ".cr3", ".crw", ".nef", ".nrw", ".dng", ".raf",
    ".rw2", ".orf", ".pef", ".srw", ".raw", ".3fr", ".iiq", ".mos", ".mrw", ".x3f", ".rwl",
}

# Pillow 会把 16 位/浮点模式读成这些，直接 convert("RGB") 会整张变白
_HIGH_DEPTH_MODES = ("I;16", "I;16B", "I;16L", "I;16N", "I;16S", "I", "F")


def _deep_to_8bit(im: Image.Image) -> Image.Image:
    """高位深图像 -> 8 位。

    ⚠️ 坑：`im.convert("RGB")` 对 I;16 / I / F 会**把超过 255 的值统统截断到 255**，
    一张 16 位 TIFF 会整张变成纯白。这里按位深做正确的线性缩放。

    刻意不用 numpy：numpy 只是 rawpy 的附带依赖，基础安装里不保证存在。
    """
    if im.mode == "F":
        # 浮点 TIFF 的通行约定是 0.0-1.0
        return im.point(lambda v: 0.0 if v < 0.0 else (255.0 if v > 1.0 else v * 255.0), "F") \
                 .convert("L").convert("RGB")
    try:
        # 16 位满量程 65535 -> 255
        return im.convert("I").point(lambda v: v * (255.0 / 65535.0)).convert("L").convert("RGB")
    except Exception:
        return im.convert("L").convert("RGB")


def load_render_image(path: str) -> Tuple[Optional[Image.Image], str]:
    """加载用于渲染的图片，返回 (image, 错误说明)。会自动按 EXIF 方向摆正。"""
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext in RAW_EXT:
            if not RAWPY_OK:
                return None, "RAW 需要 rawpy 解码（pip install rawpy），可先导出为 JPEG 再处理"
            with rawpy.imread(path) as raw:
                rgb = raw.postprocess(use_camera_wb=True, half_size=False, no_auto_bright=False)
            return Image.fromarray(rgb), ""
        im = Image.open(path)
        im.load()
        try:
            from PIL import ImageOps

            im = ImageOps.exif_transpose(im)
        except Exception:
            pass
        if im.mode in _HIGH_DEPTH_MODES:
            im = _deep_to_8bit(im)
        if im.mode not in ("RGB", "RGBA"):
            im = im.convert("RGB")
        return im, ""
    except Exception as e:
        return None, f"无法解码像素：{e}"


def prepare_preview_source(path: str, max_edge: int = 1800):
    """加载并降到预览尺寸，返回 (img, 缩放系数 k, 错误)。GUI 可缓存结果，
    调整参数时只需重绘，不必反复解码几千万像素的原图。"""
    img, err = load_render_image(path)
    if img is None:
        return None, 1.0, err
    w, h = img.size
    k = 1.0
    if max(w, h) > max_edge:
        k = max_edge / float(max(w, h))
        img = img.resize((max(1, int(round(w * k))), max(1, int(round(h * k)))), Image.LANCZOS)
    return img, k, ""
