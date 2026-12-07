"""图片像素解码（预览与导出共用）。

只负责「文件 -> PIL Image」，不涉及 EXIF 归一化。RAW（rawpy）与 HEIF
（pillow_heif）都是可选依赖，缺失时给出可读的错误说明而不是崩溃。

预览（P1-2）走单独的**低分辨率解码**通道：JPEG 用 ``Image.draft()`` 让解码器
直接降采样、RAW 用 ``half_size=True``、HEIC 优先用内嵌缩略图。两条通道共用
同一套归一化（EXIF 方向 -> 8bit -> RGB）和同一个缩放系数 ``k``，所以预览与
成片构图一致；导出侧的 ``load_render_image()`` / ``prepare_preview_source()``
像素结果保持不变。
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

# ---------------------------------------------------------------- 解码质量档位

#: 预览长边（界面源图缓存用的尺寸）
PREVIEW_MAX_EDGE = 1800
#: 缓存键里的「低清预览」标记：预览缓存绝不能与导出全清结果混用（P1-2）。
PREVIEW_QUALITY = "preview"
#: 缓存键里的「全清导出」标记。
EXPORT_QUALITY = "export"

_ORIENTATION_TAG = 0x0112
#: 这几个方向会把宽高对调（90°/270° 旋转 + 镜像）
_SWAP_ORIENTATIONS = (5, 6, 7, 8)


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


def _read_orientation(im: Image.Image) -> int:
    """只读读取 EXIF Orientation（不触发像素解码）。"""
    try:
        return int(im.getexif().get(_ORIENTATION_TAG) or 1)
    except Exception:
        return 1


def _oriented_size(size: Tuple[int, int], orientation: int) -> Tuple[int, int]:
    """文件里存的是未摆正的宽高；EXIF 方向 5–8 会把宽高对调。"""
    if orientation in _SWAP_ORIENTATIONS:
        return (int(size[1]), int(size[0]))
    return (int(size[0]), int(size[1]))


def _request_draft(im: Image.Image, full_size: Tuple[int, int], max_edge: int) -> None:
    """让解码器直接按缩小尺寸解码（只对 JPEG / HEIC 生效，必须在 load() 前调用）。

    Pillow 的 JPEG draft 只有 1/2、1/4、1/8 三档整数降采样（按 ``w // tw`` 取整），
    所以目标尺寸要按比例给；1/2 仍然比目标大时才会真的降采样 —— 这正是我们要的：
    能省就省，省不了（降完会小于目标、只能放大变糊）就退回全尺寸解码。
    HEIC 走 pillow-heif 的实现：尺寸对得上时直接解内嵌缩略图，对不上则原样返回。
    """
    long_edge = max(full_size) if full_size else 0
    if long_edge <= max_edge or max_edge <= 0:
        return
    k = max_edge / float(long_edge)
    target = (max(1, int(round(full_size[0] * k))), max(1, int(round(full_size[1] * k))))
    try:
        im.draft("RGB", target)
    except Exception:  # 格式不支持 draft：保持全尺寸解码
        pass


def _load_image(path: str, preview_max_edge: Optional[int] = None):
    """解码像素，返回 (image, 错误说明, 摆正后的全尺寸宽高)。

    ``preview_max_edge`` 非空时请求解码阶段降采样（预览通道）；为空时行为与
    改造前完全一致（导出通道）。
    """
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext in RAW_EXT:
            if not RAWPY_OK:
                return None, "RAW 需要 rawpy 解码（pip install rawpy），可先导出为 JPEG 再处理", (0, 0)
            with rawpy.imread(path) as raw:
                try:
                    full = (int(raw.sizes.width), int(raw.sizes.height))
                except Exception:
                    full = (0, 0)
                # 预览：能半尺寸就半尺寸（45MP 的 RAW 半尺寸仍有 4000px，远大于 1800）。
                half = bool(preview_max_edge) and max(full) // 2 >= preview_max_edge
                rgb = raw.postprocess(use_camera_wb=True, half_size=half,
                                      no_auto_bright=False, output_bps=8)
            # RAW 的方向由相机元数据（rawpy flip）在解码时摆正，与导出侧一致，
            # 这里不能再做一次 exif_transpose，否则会转两遍。
            return Image.fromarray(rgb), "", full
        im = Image.open(path)
        file_size = tuple(im.size)
        orientation = _read_orientation(im)
        if preview_max_edge:
            _request_draft(im, _oriented_size(file_size, orientation), preview_max_edge)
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
        return im, "", _oriented_size(file_size, orientation)
    except Exception as e:
        return None, f"无法解码像素：{e}", (0, 0)


def _fit_to_max_edge(img: Image.Image, full_size: Tuple[int, int], max_edge: int):
    """按**全尺寸**长边算出缩放系数并缩小；返回 (img, k, 错误)。

    k 相对成片全尺寸而不是相对解码结果，所以低清解码与全清解码得到同一个 k，
    边框宽度、字号、留白的比例因此完全一致。解码图已小于目标时不再放大。
    """
    w, h = img.size
    long_full = max(full_size) if full_size else max(w, h)
    k = 1.0
    if long_full > max_edge > 0:
        k = max_edge / float(long_full)
        fw = full_size[0] if full_size else w
        fh = full_size[1] if full_size else h
        tw = max(1, int(round(fw * k)))
        th = max(1, int(round(fh * k)))
        tw, th = min(tw, w), min(th, h)  # 低清解码可能刚好比目标小，不许放大
        if (tw, th) != (w, h):
            img = img.resize((tw, th), Image.LANCZOS)
    return img, k, ""


def load_render_image(path: str) -> Tuple[Optional[Image.Image], str]:
    """加载用于渲染的图片，返回 (image, 错误说明)。会自动按 EXIF 方向摆正。

    导出通道：始终全尺寸解码，与改造前逐像素一致（质量红线）。
    """
    img, err, _ = _load_image(path)
    return img, err


def prepare_preview_source(path: str, max_edge: int = 1800):
    """加载并降到预览尺寸，返回 (img, 缩放系数 k, 错误)。GUI 可缓存结果，
    调整参数时只需重绘，不必反复解码几千万像素的原图。

    导出侧仍走这条全尺寸解码的路径（``batch.export_one`` 用 max_long_edge 调用），
    保证成片像素不变；界面预览请用 :func:`load_preview_source`。
    """
    img, err, full = _load_image(path)
    if img is None:
        return None, 1.0, err
    return _fit_to_max_edge(img, full, max_edge)


def load_preview_source(path: str, max_edge: int = PREVIEW_MAX_EDGE):
    """预览专用：解码阶段就降采样，返回 (img, 缩放系数 k, 错误)。

    与 :func:`prepare_preview_source` 的唯一区别是「先解码整图再缩」变成
    「解码器直接缩」，输出尺寸、k、EXIF 方向都相同（P1-2）。
    """
    img, err, full = _load_image(path, preview_max_edge=max_edge)
    if img is None:
        return None, 1.0, err
    return _fit_to_max_edge(img, full, max_edge)
