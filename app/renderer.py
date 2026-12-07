"""图框水印渲染引擎。

两种模式：
  frame   —— 给照片加留白画框，文字排布在留白里（经典胶片/杂志排版）
  overlay —— 文字直接压在照片上，可带半透明底衬

所有尺寸都支持「自动」：按图片短边的比例推导，因此同一套配置
在不同分辨率的照片上得到视觉一致的结果。
"""
from __future__ import annotations

import functools
import os
import re
import threading
from typing import Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .config import (
    WatermarkConfig,
    find_font_file,
    hex_to_rgb,
    render_template,
    resolve_family_for_text,
)
from .exif_reader import ExifInfo, build_fields
from .image_loader import load_render_image, prepare_preview_source

# ---------------------------------------------------------------- 字体缓存


# FreeType 字体对象不是线程安全的：多个导出线程共享同一个 FreeTypeFont
# 绘制可能崩溃或出现花字。改为每线程独立缓存（架构 §6.4）。
_thread_local = threading.local()
_FONT_CACHE_MAX = 64


def _load_font(path: str, size: int, bold_variation: str = "") -> ImageFont.FreeTypeFont:
    cache = getattr(_thread_local, "fonts", None)
    if cache is None:
        cache = _thread_local.fonts = {}
    key = (path, size, bold_variation)
    font = cache.get(key)
    if font is None:
        font = ImageFont.truetype(path, size)
        if bold_variation:
            try:
                font.set_variation_by_name(bold_variation)
            except Exception:
                pass
        if len(cache) >= _FONT_CACHE_MAX:
            cache.clear()
        cache[key] = font
    return font


def _font_for(cfg: WatermarkConfig, family: str, text: str, size: int, bold: bool) -> ImageFont.FreeTypeFont:
    fam = resolve_family_for_text(family, text)
    path = find_font_file(fam, bold=bold)
    if not path:
        return ImageFont.load_default()
    variation = ""
    if bold and not fam == "sans":
        from .config import FONT_FAMILIES

        variation = FONT_FAMILIES.get(fam, {}).get("variation_bold", "")
    return _load_font(path, max(8, int(size)), variation)


_NOTDEF = "\ufffe"  # 不存在的码位，各家字体都会画成 .notdef 方框，用来做“缺字”探针
_FALLBACK_FAMILIES = ("modern", "sans", "serif", "mono")


@functools.lru_cache(maxsize=16384)
def _has_glyph(path: str, ch: str) -> bool:
    """字体文件里是否真有这个字符。

    Pillow 没有查 cmap 的接口，就用“把字符画出来，跟 .notdef 的位图比”的办法：
    同一款字体缺字永远画成同一个方框，一张 40px 的小图 + 缓存，开销可以忽略。
    （DIN Alternate Bold 就没有 U+00B7 中点，直接画会变成一个空心方框。）
    """
    if ch in (" ", "\t", "\n", "\u00a0", "\u200b"):
        return True
    try:
        font = _load_font(path, 40)
    except Exception:
        return False

    def _bits(c: str) -> bytes:
        im = Image.new("L", (96, 96), 0)
        ImageDraw.Draw(im).text((16, 72), c, font=font, fill=255, anchor="ls")
        return im.tobytes()

    try:
        return _bits(ch) != _bits(_NOTDEF)
    except Exception:
        return True


def _fallback_fonts(primary, size: int, bold: bool = False) -> List[ImageFont.FreeTypeFont]:
    """主字体缺字形时按顺序顶上的字体（同字号，排除与主字体同文件的）。"""
    out: List[ImageFont.FreeTypeFont] = []
    seen = {getattr(primary, "path", "")}
    for key in _FALLBACK_FAMILIES:
        path = find_font_file(key, bold=bold)
        if not path or path in seen:
            continue
        seen.add(path)
        try:
            out.append(_load_font(path, max(8, int(size))))
        except Exception:
            continue
    return out


def _runs(text: str, font, fallbacks=()) -> List[Tuple[str, object]]:
    """把文本切成 (字符, 画它的字体)：主字体缺的字逐个换字体，避免出现方框。"""
    path = getattr(font, "path", "")
    if not text or not path or not fallbacks:
        return [(ch, font) for ch in text]
    out: List[Tuple[str, object]] = []
    for ch in text:
        use = font
        if not _has_glyph(path, ch):
            for cand in fallbacks:
                cp = getattr(cand, "path", "")
                if cp and _has_glyph(cp, ch):
                    use = cand
                    break
        out.append((ch, use))
    return out


def _measure(draw: ImageDraw.ImageDraw, text: str, font, tracking: float, fallbacks=()) -> float:
    if not text:
        return 0.0
    total = 0.0
    for ch, f in _runs(text, font, fallbacks):
        try:
            total += draw.textlength(ch, font=f)
        except Exception:
            total += font.getbbox(ch)[2]
    return total + tracking * max(0, len(text) - 1)


def _draw_tracked(
    draw: ImageDraw.ImageDraw,
    x: float,
    baseline_y: float,
    text: str,
    font,
    fill,
    tracking: float,
    align: str = "left",
    box_width: Optional[float] = None,
    fallbacks=(),
) -> float:
    """带字间距的绘制。align: left/center/right；box_width 给 center/right 用。

    fallbacks 里的字体只用来补主字体缺的字形（例如 DIN 没有 “·”），
    所以中英文混排、特殊标点都不会再出现方框。
    """
    if not text:
        return 0.0
    total = _measure(draw, text, font, tracking, fallbacks)
    if align == "right":
        x = x - total
    elif align == "center":
        x = x - total / 2.0
    cur = float(x)
    for ch, use in _runs(text, font, fallbacks):
        try:
            draw.text((cur, baseline_y), ch, font=use, fill=fill, anchor="ls")
        except Exception:
            try:
                asc = use.getmetrics()[0]
            except Exception:
                asc = use.size if hasattr(use, "size") else 10
            draw.text((cur, baseline_y - asc), ch, font=use, fill=fill)
        try:
            cw = draw.textlength(ch, font=use)
        except Exception:
            cw = 0
        cur += cw + tracking
    return total


# ---------------------------------------------------------------- 尺寸推导

def base_font_size(cfg: WatermarkConfig, short_edge: int) -> int:
    if cfg.font_size_px and cfg.font_size_px > 0:
        return int(cfg.font_size_px)
    return max(11, int(round(short_edge * 0.016)))


def border_size(cfg: WatermarkConfig, short_edge: int) -> int:
    if cfg.border_px and cfg.border_px > 0:
        return int(cfg.border_px)
    return max(8, int(round(short_edge * 0.035)))


def scale_config(cfg: WatermarkConfig, k: float) -> WatermarkConfig:
    """等比缩放配置（用于生成缩略预览，保证与全尺寸输出视觉一致）。"""
    import copy

    c = copy.deepcopy(cfg)
    if c.border_px:
        c.border_px = max(1, int(round(c.border_px * k)))
    if c.border_bottom_extra_px:
        c.border_bottom_extra_px = max(1, int(round(c.border_bottom_extra_px * k)))
    if c.font_size_px:
        c.font_size_px = max(6, int(round(c.font_size_px * k)))
    c.inner_line_width = max(1, int(round(c.inner_line_width * k))) if c.inner_line_width else 1
    c.rounded = int(round(c.rounded * k)) if c.rounded else 0
    return c


def frame_content_offset(cfg: WatermarkConfig, src_size: Tuple[int, int],
                         k: float = 1.0) -> Tuple[int, int]:
    """成片画布内原图内容左上角坐标（预览对齐用）；overlay 模式为 (0,0)。

    frame 模式下照片贴在 (border, border)（见 ``_render_frame`` 的 ``canvas.paste``），
    因此偏移就是左上边框宽度。``cfg`` 通常已由 :func:`scale_config` 缩放，此时 ``k=1``；
    若直接传原始配置，可再用 ``k`` 乘一次。``border_px=0`` 的自动边框按 ``src_size``
    短边 3.5% 计算，与渲染保持一致。REQ-016。
    """
    if cfg.mode != "frame":
        return (0, 0)
    if cfg.border_px and cfg.border_px > 0:
        b = int(round(cfg.border_px * k))
    else:
        short = min(src_size) if src_size else 0
        b = int(round(border_size(cfg, short) * k))
    return (b, b)


# ---------------------------------------------------------------- 版式计算

class _Line:
    __slots__ = ("left", "right", "is_title", "font", "fallbacks", "tracking", "height", "ascent")

    def __init__(self, left: str, right: str, is_title: bool):
        self.left = left
        self.right = right
        self.is_title = is_title
        self.font = None
        self.fallbacks = ()
        self.tracking = 0.0
        self.height = 0
        self.ascent = 0


def _build_lines(draw: ImageDraw.ImageDraw, cfg: WatermarkConfig, fields: Dict[str, str],
                 short_edge: int, title_lines: int = 1, font_scale: float = 1.0) -> List[_Line]:
    rows = render_template(cfg.template, fields, cfg.segment_sep, cfg.hide_empty_lines)
    fs = base_font_size(cfg, short_edge) * font_scale
    out: List[_Line] = []
    for idx, (left, right) in enumerate(rows):
        is_title = idx < title_lines
        ln = _Line(left, right, is_title)
        size = fs * (cfg.title_scale if is_title else 1.0)
        sample = (left or "") + (right or "")
        bold = bool(cfg.title_bold and is_title)
        ln.font = _font_for(cfg, cfg.title_font_family if is_title else cfg.font_family,
                            sample, size, bold)
        ln.fallbacks = tuple(_fallback_fonts(ln.font, size, bold))
        ln.tracking = (cfg.tracking_title if is_title else cfg.tracking_body) * size
        asc, desc = ln.font.getmetrics()
        ln.ascent = asc
        ln.height = int((asc + desc) * cfg.line_spacing)
        out.append(ln)
    return out


def _fit_lines(draw: ImageDraw.ImageDraw, cfg: WatermarkConfig, fields: Dict[str, str],
               short_edge: int, avail_w: float, title_lines: int = 1) -> List[_Line]:
    """文字超宽时整体缩小字号，最多缩到 0.5 倍。"""
    k = 1.0
    for _ in range(16):
        lines = _build_lines(draw, cfg, fields, short_edge, title_lines, font_scale=k)
        if not lines:
            return lines
        worst = 0.0
        for ln in lines:
            if ln.right:
                gap = max(ln.height * 0.55, 10 * k)
                need = (_measure(draw, ln.left, ln.font, ln.tracking, ln.fallbacks) + gap
                        + _measure(draw, ln.right, ln.font, ln.tracking, ln.fallbacks))
            else:
                need = _measure(draw, ln.left, ln.font, ln.tracking, ln.fallbacks)
            worst = max(worst, need)
        if worst <= avail_w or k <= 0.5:
            return lines
        k = max(0.5, k * min(0.96, float(avail_w) / worst))
    return _build_lines(draw, cfg, fields, short_edge, title_lines, font_scale=0.5)


def _block_height(lines: List[_Line]) -> int:
    return int(sum(ln.height for ln in lines))


def _line_y(lines: List[_Line], top: float) -> List[float]:
    ys, y = [], float(top)
    for ln in lines:
        ys.append(y)
        y += ln.height
    return ys


# ---------------------------------------------------------------- 主渲染

def render(info: ExifInfo, cfg: WatermarkConfig, img: Optional[Image.Image] = None,
           title_lines: int = 1) -> Tuple[Optional[Image.Image], str]:
    """渲染一张图，返回 (PIL.Image, 错误说明)。"""
    if img is None:
        img, err = load_render_image(info.path)
        if img is None:
            return None, err
    if info.location == "" and cfg.location_override:
        info.location = cfg.location_override

    fields = build_fields(info)
    if cfg.datetime_format:
        fields["{datetime}"] = info.dt.strftime(cfg.datetime_format) if info.dt else ""
    if cfg.location_override:
        fields["{location}"] = cfg.location_override
    if cfg.stack:
        fields["{stack}"] = cfg.stack

    # 整张照片没有任何可用 EXIF 时，退化为显示文件名，避免只剩一个空框
    if cfg.fallback_filename:
        from .config import render_template as _rt

        if not _rt(cfg.template, fields, cfg.segment_sep, cfg.hide_empty_lines):
            import copy as _copy

            cfg = _copy.deepcopy(cfg)
            cfg.template = "{filename}"

    try:
        if cfg.mode == "overlay":
            return _render_overlay(img, cfg, fields, title_lines), ""
        return _render_frame(img, cfg, fields, title_lines), ""
    except Exception as e:  # 兜底，避免单张失败中断批量
        import traceback

        return None, f"渲染失败：{e}\n{traceback.format_exc(limit=3)}"


def _render_frame(img: Image.Image, cfg: WatermarkConfig, fields: Dict[str, str], title_lines: int) -> Image.Image:
    base = img.convert("RGB")
    w, h = base.size
    short = min(w, h)

    border = border_size(cfg, short)
    probe = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    avail = max(40, w)  # 画布宽 - 左右边框 = 照片宽
    lines = _fit_lines(probe, cfg, fields, short, avail, title_lines)

    text_h = _block_height(lines)
    pad = int(border * max(0.35, cfg.text_padding_ratio))
    if cfg.border_bottom_extra_px and cfg.border_bottom_extra_px > 0:
        bottom = cfg.border_bottom_extra_px
    else:
        bottom = max(border, text_h + int(border * 0.85)) if text_h else border
    top = border
    bg = hex_to_rgb(cfg.border_color, (255, 255, 255))

    W, H = w + 2 * border, h + top + bottom
    canvas = Image.new("RGB", (W, H), bg)
    canvas.paste(base, (border, top))

    # 照片与留白之间的细线
    if cfg.inner_line:
        d = ImageDraw.Draw(canvas)
        lc = hex_to_rgb(cfg.inner_line_color, (216, 216, 216))
        lw = max(1, cfg.inner_line_width)
        d.rectangle([border - lw, top - lw, border + w + lw - 1, top + h + lw - 1], outline=lc, width=lw)

    # 文字层（支持整体透明度）
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    color = hex_to_rgb(cfg.text_color, (26, 26, 26)) + (max(0, min(255, cfg.text_opacity)),)

    if lines:
        block_top = top + h + max(0, (bottom - text_h) // 2)
        ys = _line_y(lines, block_top)
        left_x = border
        right_x = W - border
        for ln, y in zip(lines, ys):
            baseline = y + ln.ascent
            if ln.right and cfg.two_col_align:
                _draw_tracked(d, left_x, baseline, ln.left, ln.font, color, ln.tracking, "left", fallbacks=ln.fallbacks)
                _draw_tracked(d, right_x, baseline, ln.right, ln.font, color, ln.tracking, "right", fallbacks=ln.fallbacks)
            elif ln.right:  # 关闭分栏时拼成一行
                joined = f"{ln.left} {cfg.segment_sep} {ln.right}".strip()
                _draw_aligned(d, cfg, left_x, right_x, baseline, joined, ln, color)
            else:
                _draw_aligned(d, cfg, left_x, right_x, baseline, ln.left, ln, color)
    canvas = Image.alpha_composite(canvas.convert("RGBA"), layer).convert("RGB")

    if cfg.outer_line:
        d = ImageDraw.Draw(canvas)
        oc = hex_to_rgb(cfg.outer_line_color, (230, 230, 230))
        d.rectangle([0, 0, W - 1, H - 1], outline=oc, width=1)
    return canvas


def _draw_aligned(d: ImageDraw.ImageDraw, cfg: WatermarkConfig, left_x: float, right_x: float,
                  baseline: float, text: str, ln: _Line, color) -> None:
    if not text:
        return
    a = cfg.text_align
    if a == "center":
        _draw_tracked(d, (left_x + right_x) / 2, baseline, text, ln.font, color, ln.tracking, "center", fallbacks=ln.fallbacks)
    elif a == "right":
        _draw_tracked(d, right_x, baseline, text, ln.font, color, ln.tracking, "right", fallbacks=ln.fallbacks)
    else:
        _draw_tracked(d, left_x, baseline, text, ln.font, color, ln.tracking, "left", fallbacks=ln.fallbacks)


def _render_overlay(img: Image.Image, cfg: WatermarkConfig, fields: Dict[str, str], title_lines: int) -> Image.Image:
    base = img.convert("RGB")
    w, h = base.size
    short = min(w, h)
    margin_ratio = max(0.0, cfg.overlay_margin_ratio)
    text_margin = int(short * margin_ratio)
    shadow_pad = int(short * 0.018) if cfg.shadow else 0

    probe = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    avail = max(40, w - 2 * text_margin - 2 * shadow_pad)
    lines = _fit_lines(probe, cfg, fields, short, avail, title_lines)
    text_h = _block_height(lines)

    # 需要加投影时先扩画布
    if shadow_pad:
        W, H = w + shadow_pad * 2, h + shadow_pad * 2
        canvas = Image.new("RGB", (W, H), _sample_border_color(cfg))
        mask = _rounded_mask(w, h, cfg.rounded)
        shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sh = Image.new("RGBA", (w, h), (0, 0, 0, 110))
        sh.putalpha(mask.point(lambda v: 110 if v else 0))
        shadow.paste(sh, (shadow_pad, shadow_pad), sh)
        shadow = shadow.filter(ImageFilter.GaussianBlur(max(2, shadow_pad * 0.45)))
        canvas = Image.alpha_composite(canvas.convert("RGBA"), shadow)
        photo_rgba = base.convert("RGBA")
        photo_rgba.putalpha(mask)
        canvas.paste(photo_rgba, (shadow_pad, shadow_pad), photo_rgba)
        out = canvas.convert("RGB")
        off_x = off_y = float(shadow_pad)
    else:
        W, H = w, h
        out = base.copy()
        off_x = off_y = 0.0

    if not lines:
        return out

    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)

    # ---- 文字块位置
    pos = cfg.overlay_pos if cfg.overlay_pos in ("bl", "br", "bc", "tl", "tr", "tc") else "bl"
    inner_w = max(40.0, W - 2 * (text_margin + off_x))
    bx = text_margin + off_x
    align = "center" if pos[1] == "c" else ("right" if pos[1] == "r" else "left")
    if pos[0] == "t":
        block_top = text_margin + off_y
    else:
        block_top = off_y + h - text_margin - text_h

    # ---- 内容宽度：含右栏的行按整行铺开，否则贴合最宽的一行
    has_two_col = any(ln.right and cfg.two_col_align for ln in lines)
    content_w = 0.0
    for ln in lines:
        if ln.right and cfg.two_col_align:
            content_w = max(content_w, inner_w)
        else:
            txt = ln.left if not ln.right else f"{ln.left} {cfg.segment_sep} {ln.right}"
            content_w = max(content_w, _measure(d, txt, ln.font, ln.tracking, ln.fallbacks))
    content_w = float(min(inner_w, max(content_w, 1.0)))

    # ---- 半透明底衬
    if cfg.overlay_bg:
        pad_x = int(text_margin * 0.62)
        pad_y = int(text_margin * 0.40)
        bgc = hex_to_rgb(cfg.overlay_bg_color, (0, 0, 0)) + (max(0, min(255, cfg.overlay_bg_alpha)),)
        bw = content_w + pad_x * 2
        bh = text_h + pad_y * 2
        if align == "center":
            b_x = bx + inner_w / 2 - bw / 2
        elif align == "right":
            b_x = bx + inner_w - bw + pad_x
        else:
            b_x = bx - pad_x
        b_y = block_top - pad_y
        d.rounded_rectangle([b_x, b_y, b_x + bw, b_y + bh], radius=int(bh * 0.16), fill=bgc)

    # ---- 绘制文字
    color = hex_to_rgb(cfg.text_color, (26, 26, 26)) + (max(0, min(255, cfg.text_opacity)),)
    ys = _line_y(lines, block_top)
    for ln, y in zip(lines, ys):
        baseline = y + ln.ascent
        if ln.right and cfg.two_col_align:
            # 两栏布局本质是整行铺开：左栏贴左、右栏贴右
            _draw_tracked(d, bx, baseline, ln.left, ln.font, color, ln.tracking, "left", fallbacks=ln.fallbacks)
            _draw_tracked(d, bx + inner_w, baseline, ln.right, ln.font, color, ln.tracking, "right", fallbacks=ln.fallbacks)
            continue
        text = ln.left if not ln.right else f"{ln.left} {cfg.segment_sep} {ln.right}"
        if align == "right":
            ax = bx + inner_w
        elif align == "center":
            ax = bx + inner_w / 2
        else:
            ax = bx
        _draw_tracked(d, ax, baseline, text, ln.font, color, ln.tracking, align, fallbacks=ln.fallbacks)

    return Image.alpha_composite(out.convert("RGBA"), layer).convert("RGB")


def _sample_border_color(cfg: WatermarkConfig):
    return hex_to_rgb(cfg.border_color, (255, 255, 255))


def _rounded_mask(w: int, h: int, radius: int) -> Image.Image:
    m = Image.new("L", (w, h), 0)
    if radius and radius > 0:
        ImageDraw.Draw(m).rounded_rectangle([0, 0, w - 1, h - 1], radius=radius, fill=255)
    else:
        ImageDraw.Draw(m).rectangle([0, 0, w - 1, h - 1], fill=255)
    return m


# ---------------------------------------------------------------- 尺寸 / 输出

def resize_for_output(img: Image.Image, max_long_edge: int) -> Image.Image:
    if not max_long_edge or max_long_edge <= 0:
        return img
    w, h = img.size
    long_edge = max(w, h)
    if long_edge <= max_long_edge:
        return img
    k = max_long_edge / float(long_edge)
    return img.resize((max(1, int(round(w * k))), max(1, int(round(h * k)))), Image.LANCZOS)


def render_preview(info: ExifInfo, cfg: WatermarkConfig, max_edge: int = 1600,
                   title_lines: int = 1) -> Tuple[Optional[Image.Image], str]:
    """快速预览：先降采样再按比例缩放配置，结果与全尺寸输出构图一致。"""
    small, k, err = prepare_preview_source(info.path, max_edge)
    if small is None:
        return None, err
    return render(info, scale_config(cfg, k), small, title_lines)


def normalize_path(path: str) -> str:
    """把路径规范化到「同一文件」的比较基准：绝对化 + 解析符号链接 + 统一大小写。

    用于判断目标路径是否就是源文件（P0-1 源图保护）。路径还不存在时
    ``realpath`` 仍会规范化已存在的父目录，所以规划阶段就能安全比较。
    """
    try:
        return os.path.normcase(os.path.realpath(os.path.abspath(path)))
    except OSError:  # 极端情况下 realpath 失败：退回纯绝对路径比较
        return os.path.normcase(os.path.abspath(path))


def same_path(a: str, b: str) -> bool:
    """两个路径是否指向同一个文件（符号链接/相对路径都算同一个）。"""
    return normalize_path(a) == normalize_path(b)


def output_path_for(src_path: str, cfg: WatermarkConfig) -> str:
    base = os.path.splitext(os.path.basename(src_path))[0]
    ext_map = {"jpeg": ".jpg", "png": ".png", "webp": ".webp"}
    if cfg.out_format == "keep":
        ext = os.path.splitext(src_path)[1].lower()
        if ext in (".tif", ".tiff", ".heic", ".heif", ".bmp", ".arw", ".cr2", ".nef", ".dng"):
            ext = ".jpg"
    else:
        ext = ext_map.get(cfg.out_format, ".jpg")
    if cfg.out_dir:
        folder = cfg.out_dir
    else:
        folder = os.path.join(os.path.dirname(src_path), "_watermarked")
    return os.path.join(folder, f"{base}{cfg.suffix}{ext}")


def save_image(img: Image.Image, dst: str, cfg: WatermarkConfig,
               src_exif: bytes = b"", src_icc: bytes = b"") -> None:
    """写文件。

    两个容易忽略但很关键的点：
    - **ICC 色彩配置要原样带过去**。源图若是 AdobeRGB / Display P3（iPhone 常见），
      丢掉 profile 后会被当成 sRGB 解读，颜色会明显变淡偏移。
    - **不做额外压缩**：JPEG 固定 `subsampling=0`（4:4:4，不做色度抽样），
      这对水印小字和彩色边缘的锐度影响很大；`optimize` 只优化霍夫曼表，是无损的。
    """
    parent = os.path.dirname(dst)
    if parent:
        os.makedirs(parent, exist_ok=True)
    ext = os.path.splitext(dst)[1].lower()
    fmt = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP"}.get(ext)

    exif_kw: Dict[str, object] = {"exif": src_exif} if (cfg.keep_exif and src_exif) else {}
    icc_kw: Dict[str, object] = {"icc_profile": src_icc} if src_icc else {}
    meta = {**exif_kw, **icc_kw}

    # 先写同目录临时文件再 os.replace：取消/崩溃不会留下半张图（架构 §11）。
    tmp = dst + f".tmp-{os.getpid()}-{threading.get_ident()}{ext}"
    try:
        if fmt == "JPEG":
            img.convert("RGB").save(tmp, format="JPEG", quality=max(1, min(100, cfg.jpeg_quality)),
                                    subsampling=0, optimize=True, **meta)
        elif fmt == "PNG":
            img.save(tmp, format="PNG", optimize=True, **meta)
        elif fmt == "WEBP":
            img.save(tmp, format="WEBP", quality=max(1, min(100, cfg.jpeg_quality)), method=5, **meta)
        else:
            img.save(tmp, **meta)
        os.replace(tmp, dst)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def read_source_meta(src_path: str) -> Tuple[bytes, bytes]:
    """读取源文件的 (EXIF, ICC色彩配置) 原始字节，用于原样写到输出。"""
    try:
        with Image.open(src_path) as im:
            exif = im.info.get("exif", b"") or b""
            icc = im.info.get("icc_profile", b"") or b""
            return bytes(exif), bytes(icc)
    except Exception:
        return b"", b""


def read_source_exif_bytes(src_path: str) -> bytes:
    """只取 EXIF（保留旧接口）。"""
    return read_source_meta(src_path)[0]
