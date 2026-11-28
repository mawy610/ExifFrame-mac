"""EXIF 读取与归一化。

把各家相机千奇百怪的 EXIF 字段整理成统一的 ExifInfo，供水印模板使用。
优先 Pillow，Pillow 打不开（RAW 等）时回退 exifread。
"""
from __future__ import annotations

import datetime as _dt
import os
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from PIL import ExifTags, Image

try:  # Pillow >= 9
    from PIL import TiffImagePlugin
except Exception:  # pragma: no cover
    TiffImagePlugin = None  # type: ignore

try:
    import exifread  # type: ignore
except Exception:  # pragma: no cover
    exifread = None  # type: ignore

# 解码相关（HEIF/RAW 可选依赖、RAW 扩展名、像素加载）统一放在 image_loader；
# 这里导入即 re-export，保持 `from app.exif_reader import load_render_image /
# RAWPY_OK / RAW_EXT` 等旧导入路径继续可用（§4.3 兼容硬规则）。
from .image_loader import (  # noqa: F401
    HEIF_OK,
    RAWPY_OK,
    RAW_EXT,
    _deep_to_8bit,
    load_render_image,
    prepare_preview_source,
    rawpy,
)


# ---------------------------------------------------------------- 常量

# Pillow 可解码的常规格式
NORMAL_EXT = {".jpg", ".jpeg", ".jpe", ".png", ".tif", ".tiff", ".webp", ".bmp", ".heic", ".heif", ".avif"}
# 需要 rawpy 才能解码的 RAW —— 集合定义在 image_loader.RAW_EXT

SUPPORTED_EXT = NORMAL_EXT | RAW_EXT

# 厂商名规范化（EXIF 里常是 "SONY" / "NIKON CORPORATION" 这类）
MAKE_ALIAS = {
    "NIKON CORPORATION": "NIKON",
    "NIKON": "NIKON",
    "CANON": "Canon",
    "SONY": "SONY",
    "FUJIFILM": "FUJIFILM",
    "PANASONIC": "Panasonic",
    "OLYMPUS CORPORATION": "OM System",
    "OLYMPUS IMAGING CORP.": "OLYMPUS",
    "OLYMPUS": "OLYMPUS",
    "OM DIGITAL SOLUTIONS": "OM System",
    "LEICA CAMERA AG": "Leica",
    "LEICA": "Leica",
    "HASSELBLAD": "Hasselblad",
    "PENTAX": "PENTAX",
    "PENTAX RICOH IMAGING": "PENTAX",
    "RICOH IMAGING COMPANY, LTD.": "RICOH",
    "SIGMA": "SIGMA",
    "APPLE": "Apple",
    "GOOGLE": "Google",
    "DJI": "DJI",
    "XIAOMI": "Xiaomi",
    "HUAWEI": "HUAWEI",
    "HONOR": "HONOR",
    "OPPO": "OPPO",
    "VIVO": "vivo",
    "ONEPLUS": "OnePlus",
    "MEIZU": "MEIZU",
    "SAMSUNG": "SAMSUNG",
    "NINTENDO": "Nintendo",
}

# 快门档位吸附用的"标准分母"。相机常把 1/200 存成 1/197 这类值，
# 落在容差内就归到标准档；但 1/120 这种真实存在的档位要原样保留，
# 所以容差取 2.5%（125/120 差 4.2%，不会被误吸附）。
NICE_DENOMS = [8000, 6400, 5000, 4000, 3200, 2500, 2000, 1600, 1250, 1000,
               800, 640, 500, 400, 320, 250, 200, 160, 125, 100, 80, 60,
               50, 40, 30, 25, 20, 15, 13, 10, 8, 6, 5, 4, 3, 2]
_SNAP_TOL = 0.025


# ---------------------------------------------------------------- 数据结构

@dataclass
class ExifInfo:
    path: str = ""
    filename: str = ""
    ok: bool = False
    error: str = ""

    width: int = 0
    height: int = 0
    orientation: int = 1
    megapixels: float = 0.0

    make: str = ""          # 规范化后的厂商，如 SONY
    model: str = ""         # 机型，如 ILCE-7M4
    lens: str = ""          # 镜头型号名（LensModel），常被微信/QQ 剥掉
    lens_spec: str = ""     # 镜头规格（LensSpecification），如 "200-600mm f/5.6-6.3"
    lens_make: str = ""

    focal: Optional[float] = None        # 实际焦距 mm
    focal_35: Optional[float] = None     # 等效 35mm
    aperture: Optional[float] = None     # f 值
    shutter: Optional[float] = None      # 快门秒数
    iso: Optional[int] = None
    ev: Optional[float] = None           # 曝光补偿
    metering: str = ""
    flash: str = ""
    white_balance: str = ""
    focus_mode: str = ""
    exposure_program: str = ""

    dt: Optional[_dt.datetime] = None     # 拍摄时间
    artist: str = ""
    copyright_: str = ""
    software: str = ""

    gps: Optional[Tuple[float, float]] = None  # (纬度, 经度)
    gps_alt: Optional[float] = None
    gps_time: Optional[_dt.datetime] = None
    location: str = ""       # 由 geocode 回填

    tags: Dict[str, Any] = field(default_factory=dict)  # 原始标签（展示用）

    # -------------------------------------------------- 展示用格式化

    @property
    def camera(self) -> str:
        """厂商 + 机型，自动去重（如 NIKON Z 6_2 不重复 NIKON）。"""
        mk, md = self.make.strip(), self.model.strip()
        if not mk:
            return _clean_model(md)
        if not md:
            return mk
        if md.upper().startswith(mk.upper()):
            return _clean_model(md)
        return f"{mk} {_clean_model(md)}"

    @property
    def lens_text(self) -> str:
        """镜头那一行：优先型号名；型号缺失时退化为规格。
        转发过的照片常常只剩 LensSpecification，显示 "200-600mm f/5.6-6.3"
        总比空白或 "[200, 600, 28/5, 63/10]" 强。"""
        return self.lens or self.lens_spec

    @property
    def iso_text(self) -> str:
        return f"ISO {self.iso}" if self.iso else ""

    @property
    def iso_short(self) -> str:
        return str(self.iso) if self.iso else ""

    @property
    def aperture_text(self) -> str:
        if not self.aperture:
            return ""
        v = self.aperture
        s = f"{v:.1f}" if abs(v - round(v)) > 0.05 else f"{v:.0f}"
        return f"f/{s}"

    @property
    def shutter_text(self) -> str:
        return _fmt_shutter(self.shutter)

    @property
    def shutter_nounit(self) -> str:
        return _fmt_shutter(self.shutter, unit=False)

    @property
    def focal_text(self) -> str:
        if not self.focal:
            return ""
        v = self.focal
        s = f"{v:.1f}" if abs(v - round(v)) > 0.05 else f"{v:.0f}"
        return f"{s}mm"

    @property
    def focal35_text(self) -> str:
        if not self.focal_35:
            return ""
        return f"{self.focal_35:.0f}mm"

    @property
    def ev_text(self) -> str:
        if self.ev is None:
            return ""
        return f"{self.ev:+.1f}EV" if abs(self.ev) > 0.01 else "0EV"

    @property
    def gps_text(self) -> str:
        if not self.gps:
            return ""
        lat, lon = self.gps
        return f"{_fmt_dms(lat, 'NS')} {_fmt_dms(lon, 'EW')}"

    @property
    def gps_short(self) -> str:
        if not self.gps:
            return ""
        return f"{self.gps[0]:.5f}, {self.gps[1]:.5f}"

    @property
    def datetime_text(self) -> str:
        return self.dt.strftime("%Y-%m-%d %H:%M:%S") if self.dt else ""

    @property
    def date_text(self) -> str:
        return self.dt.strftime("%Y-%m-%d") if self.dt else ""

    @property
    def time_text(self) -> str:
        return self.dt.strftime("%H:%M:%S") if self.dt else ""

    @property
    def exposure_triangle(self) -> str:
        """曝光三要素：f/2.8 · 1/250s · ISO 400"""
        parts = [self.aperture_text, self.shutter_text, self.iso_text]
        return " · ".join(p for p in parts if p)

    def as_dict(self) -> Dict[str, Any]:
        return {
            "path": self.path,
            "camera": self.camera,
            "make": self.make,
            "model": self.model,
            "lens": self.lens_text,
            "lens_model": self.lens,
            "lens_spec": self.lens_spec,
            "focal": self.focal_text,
            "focal35": self.focal35_text,
            "aperture": self.aperture_text,
            "shutter": self.shutter_text,
            "iso": self.iso_text,
            "ev": self.ev_text,
            "datetime": self.datetime_text,
            "date": self.date_text,
            "time": self.time_text,
            "gps": self.gps_short,
            "gps_dms": self.gps_text,
            "location": self.location,
            "artist": self.artist,
            "copyright": self.copyright_,
            "resolution": f"{self.width}×{self.height}" if self.width else "",
            "megapixels": f"{self.megapixels:.1f}MP" if self.megapixels else "",
            "filename": self.filename,
        }


# ---------------------------------------------------------------- 工具函数

def _clean_model(md: str) -> str:
    """机型名做最小清理：只去空白与结尾的连字符。品牌前缀保持原样，
    因为有些机型名本身就带品牌（如 "NIKON Z 6_2"），剥掉反而失真。"""
    if not md:
        return ""
    return re.sub(r"\s+", " ", md).strip(" -")


_MOJI_RE = re.compile(r"^[\x00-\xff]*$")


def _fix_mojibake(s: str) -> str:
    """EXIF 文本字段常把 UTF-8 字节按 latin-1 解出来，这里还原成中文。
    典型症状：'陈默' 变成 'é\x99\x88é»\x98'。"""
    if not s or not _MOJI_RE.match(s):
        return s
    try:
        raw = s.encode("latin-1")
    except Exception:
        return s
    for enc in ("utf-8", "gbk"):
        try:
            dec = raw.decode(enc)
            if dec and not _MOJI_RE.match(dec):
                return dec
        except Exception:
            continue
    return s


def _num1(x: float) -> str:
    return f"{x:.1f}" if abs(x - round(x)) > 0.05 else f"{x:.0f}"


def _fmt_lens_spec(v: Any) -> str:
    """LensSpecification(0xA432) = [最短焦距, 最长焦距, 最大光圈, 最小光圈]
    -> "200-600mm f/5.6-6.3"。这是镜头的**规格**，不是型号名。"""
    if v is None or isinstance(v, (str, bytes)):
        return ""
    try:
        vals = [_ratio_to_float(x) for x in v]
    except Exception:
        return ""
    if len(vals) < 4 or any(x is None for x in vals):
        return ""
    f1, f2, a1, a2 = vals[0], vals[1], vals[2], vals[3]
    if not f1 or not f2:
        return ""
    foc = f"{_num1(f1)}mm" if abs(f1 - f2) < 0.05 else f"{_num1(f1)}-{_num1(f2)}mm"
    if a1 and a2:
        ap = f"f/{_num1(a1)}" if abs(a1 - a2) < 0.05 else f"f/{_num1(a1)}-{_num1(a2)}"
        return f"{foc} {ap}"
    return foc


def _plausible_lens_name(s: str) -> bool:
    """排除伪装成镜头型号的数值数组。exifread 对数值型字段会给出
    "[200, 600, 28/5, 63/10]" 这种字符串，它不是镜头型号名。"""
    if not s or len(s.strip()) < 2:
        return False
    s = s.strip()
    if s[0] in "[({":
        return False
    # 必须含至少一个字母或汉字，且不能是纯数字/斜杠/逗号/空格组合
    if not re.search(r"[A-Za-z\u4e00-\u9fff]", s):
        return False
    return True


def _fmt_shutter(sec: Optional[float], unit: bool = True) -> str:
    """秒数 -> 摄影习惯写法。>= 0.45s 用小数字符串，更短用 1/x。"""
    if not sec or sec <= 0:
        return ""
    if sec >= 0.45:
        s = f"{sec:.0f}" if abs(sec - round(sec)) < 0.08 else f"{sec:.1f}"
        return f"{s}s" if unit else s
    inv = 1.0 / sec
    nice = None
    for d in NICE_DENOMS:
        if abs(inv - d) / d <= _SNAP_TOL:
            nice = d
            break
    denom = nice if nice else int(round(inv))
    if denom < 1:
        denom = 1
    return f"1/{denom}s" if unit else f"1/{denom}"


def _fmt_dms(v: float, ref: str) -> str:
    """十进制度 → 度分秒，如 31°14'12"N"""
    hemi = (ref[0] if v >= 0 else ref[1])
    v = abs(v)
    d = int(v)
    m = int((v - d) * 60)
    s = (v - d - m / 60) * 3600
    return f"{d}°{m:02d}'{s:04.1f}\"{hemi}"


def _ratio_to_float(v: Any) -> Optional[float]:
    if v is None:
        return None
    if isinstance(v, bool):
        return None
    if isinstance(v, str):
        # 兜底："28/5" 这类字符串分数（正常路径是 IFDRational/exifread Ratio）
        s = v.strip()
        try:
            if "/" in s:
                a, b = s.split("/", 1)
                b_f = float(b)
                return float(a) / b_f if b_f else None
            return float(s)
        except Exception:
            return None
    try:
        if hasattr(v, "numerator") and hasattr(v, "denominator"):
            if v.denominator == 0:
                return None
            return float(v.numerator) / float(v.denominator)
        if isinstance(v, (tuple, list)) and len(v) == 2:
            if v[1] == 0:
                return None
            return float(v[0]) / float(v[1])
        return float(v)
    except Exception:
        return None


def _gps_to_deg(coord: Any, ref: Any) -> Optional[float]:
    """GPS 坐标（度分秒 3 元组）→ 十进制度。"""
    try:
        vals = [_ratio_to_float(x) for x in coord]
        if not vals or any(x is None for x in vals):
            return None
        deg = float(vals[0]) + float(vals[1]) / 60.0 + float(vals[2]) / 3600.0
        r = str(ref).strip().upper()
        if r in ("S", "W"):
            deg = -deg
        return deg
    except Exception:
        return None


def _parse_dt(s: str) -> Optional[_dt.datetime]:
    if not s:
        return None
    s = str(s).strip().strip("\x00")
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y:%m:%d %H:%M",
                "%Y-%m-%dT%H:%M:%S", "%Y:%m:%d"):
        try:
            return _dt.datetime.strptime(s[:len(s)], fmt)
        except Exception:
            continue
    m = re.match(r"(\d{4})[:\-](\d{2})[:\-](\d{2})[ T](\d{2}):(\d{2}):(\d{2})", s)
    if m:
        try:
            return _dt.datetime(*[int(x) for x in m.groups()])
        except Exception:
            return None
    return None


def _norm_make(make: str) -> str:
    if not make:
        return ""
    return MAKE_ALIAS.get(make.strip().upper(), make.strip().title() if make.isupper() else make.strip())


def _friendly_tag_name(tag: str) -> str:
    return tag


# ---------------------------------------------------------------- 主读取入口

def read_exif(path: str) -> ExifInfo:
    """读取单张图片的 EXIF，返回归一化结果。失败也会返回带 error 的对象。"""
    info = ExifInfo(path=path, filename=os.path.basename(path))
    ext = os.path.splitext(path)[1].lower()

    # --- 1. 尺寸 + 常规 EXIF（Pillow 路径）
    pil_err = ""
    try:
        with Image.open(path) as im:
            info.width, info.height = im.size
            if info.width and info.height:
                info.megapixels = info.width * info.height / 1e6
            exif = im.getexif()
            if exif:
                _fill_from_pillow(info, exif)
    except Exception as e:
        pil_err = str(e)

    # --- 2. exifread 补漏（RAW / 厂商私有字段 / Pillow 缺的字段）
    need_more = not info.make or not info.lens or info.aperture is None or info.shutter is None or info.iso is None
    if exifread is not None and (ext in RAW_EXT or need_more or pil_err):
        try:
            with open(path, "rb") as f:
                tags = exifread.process_file(f, details=True, strict=False)
            _fill_from_exifread(info, tags)
        except Exception:
            pass

    # --- 3. RAW：Pillow 打不开，尺寸先用 EXIF 里的，再问 rawpy 要
    #        （rawpy.imread 只读结构不算像素，很快）
    if not info.width and ext in RAW_EXT:
        if RAWPY_OK:
            try:
                with rawpy.imread(path) as raw:  # type: ignore[union-attr]
                    sz = raw.sizes
                    w = getattr(sz, "iwidth", 0) or getattr(sz, "width", 0)
                    h = getattr(sz, "iheight", 0) or getattr(sz, "height", 0)
                    if w and h:
                        info.width, info.height = int(w), int(h)
                        info.megapixels = info.width * info.height / 1e6
            except Exception:
                pass

    # --- 4. 兜底结论
    if info.width and info.height:
        info.ok = True
        info.error = ""
    elif ext in RAW_EXT and not RAWPY_OK:
        info.error = "RAW 需要 rawpy 解码（pip install rawpy），可先导出为 JPEG 再处理"
    elif pil_err:
        info.error = pil_err
    else:
        info.error = "无法读取该文件"

    if not info.filename:
        info.filename = os.path.basename(path)
    return info


def _s(v: Any) -> str:
    """任意 EXIF 值 -> 干净字符串。"""
    if v is None:
        return ""
    if isinstance(v, bytes):
        try:
            return v.decode("utf-8", "replace").strip("\x00 \t").strip()
        except Exception:
            return ""
    if isinstance(v, (list, tuple)):
        return " ".join(_s(x) for x in v).strip()
    return str(v).strip("\x00 \t").strip()


def _to_int(v: Any) -> Optional[int]:
    if isinstance(v, (tuple, list)):
        v = v[0] if v else None
    try:
        return int(v) if v is not None else None
    except Exception:
        return None


def _fill_from_pillow(info: ExifInfo, exif: "Image.Exif") -> None:
    """从 Pillow 的 Exif 对象抽取字段。

    这里一律用**数字标签号**而不是 ExifTags.Base 的名字：不同 Pillow 版本里
    Base 的名字会缺（例如 Pillow 12 就没有 PhotographicSensitivity）。
    每个小节再各自 try，任何一个标签出问题都不能把后面的解析一起带走
    —— 曾经因为这一个 AttributeError 被外层吞掉，导致 HEIC 的镜头/曝光/
    时间/地点全部为空（JPEG 只是碰巧被 `or` 短路救了下来）。
    """

    def g(tag: int, default=None):
        try:
            return exif.get(tag, default)
        except Exception:
            return default

    def first(*tags: int):
        for t in tags:
            v = g(t, None)
            if v not in (None, "", b"", 0):
                return v
        return None

    # ---- 基础信息
    info.orientation = _to_int(g(0x0112, 1)) or 1
    info.make = _norm_make(_fix_mojibake(_s(g(0x010F))))
    info.model = _fix_mojibake(_s(g(0x0110)))
    info.software = _fix_mojibake(_s(g(0x0131)))
    info.artist = _fix_mojibake(_s(g(0x013B)))
    info.copyright_ = _fix_mojibake(_s(g(0x8298)))

    # ---- 曝光参数（可能落在主 IFD，也可能落在 Exif 子 IFD，两边都试）
    try:
        sub = exif.get_ifd(0x8769) or {}
    except Exception:
        sub = {}

    def sg(tag: int, default=None):
        try:
            return sub.get(tag, default) if hasattr(sub, "get") else default
        except Exception:
            return default

    def sfirst(*tags: int):
        for t in tags:
            v = sg(t, None)
            if v not in (None, "", b"", 0):
                return v
        return None

    try:
        info.aperture = _ratio_to_float(first(0x829D)) or _ratio_to_float(sfirst(0x829D))  # FNumber
        if info.aperture is None:
            apex = _ratio_to_float(first(0x9202)) or _ratio_to_float(sfirst(0x9202))  # APEX: f = 2^(AV/2)
            if apex:
                info.aperture = round(2 ** (apex / 2), 1)
    except Exception:
        pass

    try:
        info.shutter = _ratio_to_float(first(0x829A)) or _ratio_to_float(sfirst(0x829A))
        if info.shutter is None:
            tv = _ratio_to_float(first(0x9201)) or _ratio_to_float(sfirst(0x9201))
            if tv is not None:
                info.shutter = 2 ** (-tv)
    except Exception:
        pass

    try:
        info.focal = (_ratio_to_float(first(0x920A)) or _ratio_to_float(sfirst(0x920A)))
        f35 = _to_int(first(0xA405)) or _to_int(sfirst(0xA405))
        if f35:
            info.focal_35 = float(f35)
    except Exception:
        pass

    try:
        info.ev = _ratio_to_float(first(0x9204)) or _ratio_to_float(sfirst(0x9204))
    except Exception:
        pass

    try:
        # 0x8827 ISOSpeedRatings / 0x8831 PhotographicSensitivity / 0x8833 ISOSpeed
        info.iso = _to_int(first(0x8827, 0x8831, 0x8833)) or _to_int(sfirst(0x8827, 0x8831, 0x8833))
    except Exception:
        pass

    try:
        dtv = first(0x9003, 0x0132) or sfirst(0x9003)   # DateTimeOriginal / DateTime
        info.dt = _parse_dt(_s(dtv)) if dtv else None
    except Exception:
        pass

    # ---- 镜头
    try:
        name = _fix_mojibake(_s(first(0xA434))).strip()          # LensModel 偶尔出现在主 IFD
        if _plausible_lens_name(name):
            info.lens = name
    except Exception:
        pass
    try:
        spec = _fmt_lens_spec(first(0xA432))
        if not spec:
            spec = _fmt_lens_spec(sfirst(0xA432))
        if spec:
            info.lens_spec = spec
    except Exception:
        pass

    # ---- Exif 子 IFD 里的镜头等信息
    if sub:
        try:
            name = _fix_mojibake(_s(sfirst(0xA434))).strip()   # LensModel
            if _plausible_lens_name(name):
                info.lens = name
            info.lens_make = _fix_mojibake(_s(sfirst(0xA433))).strip()
            if info.focal is None:
                info.focal = _ratio_to_float(sfirst(0x920A))
            if info.focal_35 is None:
                info.focal_35 = _ratio_to_float(sfirst(0xA405))
            if info.dt is None:
                info.dt = _parse_dt(_s(sfirst(0x9003)))
            if info.iso is None:
                info.iso = _to_int(sfirst(0x8827, 0x8831, 0x8833))
            if info.aperture is None:
                av = _ratio_to_float(sfirst(0x829D))
                if av:
                    info.aperture = av
                else:
                    apex = _ratio_to_float(sfirst(0x9202))
                    if apex:
                        info.aperture = round(2 ** (apex / 2), 1)
        except Exception:
            pass
        try:
            info.flash = _flash_text(sfirst(0x9209))
            info.metering = _metering_text(sfirst(0x9207))
            info.exposure_program = _program_text(sfirst(0x8822))
            info.white_balance = _wb_text(sfirst(0xA403))
        except Exception:
            pass

    # 主 IFD 兜底：等效焦距
    if info.focal_35 is None:
        try:
            v = _ratio_to_float(g(0xA405))
            if v:
                info.focal_35 = v
        except Exception:
            pass

    # ---- GPS
    try:
        gps = exif.get_ifd(0x8825) or {}
    except Exception:
        gps = {}
    if gps:
        try:
            lat = _gps_to_deg(gps.get(2), gps.get(1))
            lon = _gps_to_deg(gps.get(4), gps.get(3))
            if lat is not None and lon is not None and not (lat == 0 and lon == 0):
                info.gps = (lat, lon)
            alt = _ratio_to_float(gps.get(6))
            if alt is not None:
                if _ratio_to_float(gps.get(5)) == 1:
                    alt = -alt
                info.gps_alt = alt
        except Exception:
            pass

    # ---- 原始标签（界面展示用）
    try:
        for k, v in exif.items():
            name = ExifTags.TAGS.get(k, f"0x{k:04X}")
            info.tags[name] = _stringify(v)
    except Exception:
        pass
    try:
        for k, v in (sub or {}).items():
            name = ExifTags.TAGS.get(k, f"0x{k:04X}")
            info.tags.setdefault(name, _stringify(v))
    except Exception:
        pass
    try:
        for k, v in (gps or {}).items():
            name = "GPS" + str(ExifTags.GPSTAGS.get(k, f"0x{k:04X}"))
            info.tags.setdefault(name, _stringify(v))
    except Exception:
        pass


def _stringify(v: Any) -> str:
    if isinstance(v, bytes):
        try:
            return v.decode("utf-8", "replace").strip("\x00")
        except Exception:
            return repr(v)
    if isinstance(v, (list, tuple)):
        return ", ".join(_stringify(x) for x in v)
    s = str(v).strip("\x00").strip()
    return s


def _fill_from_exifread(info: ExifInfo, tags: Dict[str, Any]) -> None:
    """exifread 兜底：只补空字段。"""
    def g(*keys: str) -> str:
        for k in keys:
            if k in tags:
                return str(tags[k]).strip()
        return ""

    def num(*keys: str) -> Optional[float]:
        for k in keys:
            if k in tags:
                f = _ratio_to_float(tags[k].values[0] if hasattr(tags[k], "values") else tags[k])
                if f is not None:
                    return f
        return None

    if not info.make:
        info.make = _norm_make(_fix_mojibake(g("Image Make")))
    if not info.model:
        info.model = _fix_mojibake(g("Image Model"))
    if not info.lens:
        cand = _fix_mojibake(g("EXIF LensModel", "MakerNote LensType", "EXIF LensType"))
        if _plausible_lens_name(cand):
            info.lens = cand.strip()
    if not info.lens_spec:
        for key in ("EXIF LensSpecification", "LensSpecification"):
            if key in tags:
                spec = _fmt_lens_spec(getattr(tags[key], "values", None))
                if spec:
                    info.lens_spec = spec
                    break
    if not info.software:
        info.software = _fix_mojibake(g("Image Software"))
    if not info.artist:
        info.artist = _fix_mojibake(g("Image Artist"))
    if not info.copyright_:
        info.copyright_ = _fix_mojibake(g("Image Copyright"))
    if info.aperture is None:
        info.aperture = num("EXIF FNumber", "EXIF ApertureValue")
        if info.aperture and info.aperture > 20:  # APEX 值误取
            info.aperture = round(2 ** (info.aperture / 2), 1)
    if info.shutter is None:
        info.shutter = num("EXIF ExposureTime", "EXIF ShutterSpeedValue")
    if info.focal is None:
        info.focal = num("EXIF FocalLength")
    if info.focal_35 is None:
        info.focal_35 = num("EXIF FocalLengthIn35mmFilm")
    if info.iso is None:
        v = g("EXIF ISOSpeedRatings", "EXIF PhotographicSensitivity", "MakerNote ISOSetting")
        m = re.search(r"\d+", v)
        if m:
            info.iso = int(m.group())
    if info.ev is None:
        info.ev = num("EXIF ExposureBiasValue")
    if not info.dt:
        info.dt = _parse_dt(g("EXIF DateTimeOriginal", "Image DateTime"))
    # RAW 的尺寸：Pillow 打不开，这里先记下（拿不到还有 rawpy 兜底）
    if not info.width:
        for kw, kh in (("EXIF ExifImageWidth", "EXIF ExifImageLength"),
                       ("Image ImageWidth", "Image ImageLength")):
            w = _to_int(getattr(tags.get(kw), "values", None))
            h = _to_int(getattr(tags.get(kh), "values", None))
            if w and h:
                info.width, info.height = int(w), int(h)
                info.megapixels = info.width * info.height / 1e6
                break
    if info.gps is None:
        lat = num("GPS GPSLatitude")
        lon = num("GPS GPSLongitude")
        # exifread 给的是比值列表，这里用度分秒重算
        try:
            def _dms(key: str) -> Optional[float]:
                if key not in tags:
                    return None
                vals = tags[key].values
                d = _ratio_to_float(vals[0]) or 0
                m = _ratio_to_float(vals[1]) or 0
                s = _ratio_to_float(vals[2]) or 0
                return d + m / 60 + s / 3600
            la, lo = _dms("GPS GPSLatitude"), _dms("GPS GPSLongitude")
            if la is not None and lo is not None and (la or lo):
                if g("GPS GPSLatitudeRef").upper().startswith("S"):
                    la = -la
                if g("GPS GPSLongitudeRef").upper().startswith("W"):
                    lo = -lo
                info.gps = (la, lo)
        except Exception:
            pass
    for k, v in tags.items():
        if k not in info.tags:
            info.tags[k] = _stringify(v)


# ---------------------------------------------------------------- 文本映射

def _flash_text(v: Any) -> str:
    try:
        n = int(v)
    except Exception:
        return ""
    return "闪光灯开启" if (n & 1) else "未使用闪光灯"


def _metering_text(v: Any) -> str:
    m = {0: "未知", 1: "平均测光", 2: "中央重点", 3: "点测光", 4: "多点测光", 5: "评价测光", 6: "局部测光"}
    try:
        return m.get(int(v), "")
    except Exception:
        return ""


def _program_text(v: Any) -> str:
    m = {0: "未定义", 1: "手动", 2: "程序自动", 3: "光圈优先", 4: "快门优先", 5: "创意程序", 6: "运动", 7: "人像", 8: "风景"}
    try:
        return m.get(int(v), "")
    except Exception:
        return ""


def _wb_text(v: Any) -> str:
    try:
        return "手动白平衡" if int(v) == 1 else "自动白平衡"
    except Exception:
        return ""


# ---------------------------------------------------------------- 模板占位符

PLACEHOLDERS = [
    ("{camera}", "相机（厂商+机型）", lambda i: i.camera),
    ("{make}", "相机厂商", lambda i: i.make),
    ("{model}", "相机型号", lambda i: i.model),
    ("{lens}", "镜头（缺失型号时退化为规格）", lambda i: i.lens_text),
    ("{lens_model}", "镜头型号名（严格，可能为空）", lambda i: i.lens),
    ("{lens_spec}", "镜头规格 200-600mm f/5.6-6.3", lambda i: i.lens_spec),
    ("{focal}", "焦距 24mm", lambda i: i.focal_text),
    ("{focal35}", "等效焦距 36mm", lambda i: i.focal35_text),
    ("{aperture}", "光圈 f/2.8", lambda i: i.aperture_text),
    ("{shutter}", "快门 1/250s", lambda i: i.shutter_text),
    ("{shutter_no_unit}", "快门 1/250", lambda i: i.shutter_nounit),
    ("{iso}", "感光度 ISO 400", lambda i: i.iso_text),
    ("{iso_short}", "感光度 400", lambda i: i.iso_short),
    ("{stack}", "堆栈信息 15s×30（EXIF 没有，需手动填写）", lambda i: ""),
    ("{ev}", "曝光补偿 +0.3EV", lambda i: i.ev_text),
    ("{triangle}", "曝光三要素", lambda i: i.exposure_triangle),
    ("{datetime}", "拍摄时间", lambda i: i.datetime_text),
    ("{date}", "拍摄日期", lambda i: i.date_text),
    ("{time}", "拍摄时刻", lambda i: i.time_text),
    ("{location}", "地名（需联网解析）", lambda i: i.location),
    ("{gps}", "GPS 十进制度", lambda i: i.gps_short),
    ("{gps_dms}", "GPS 度分秒", lambda i: i.gps_text),
    ("{artist}", "作者", lambda i: i.artist),
    ("{copyright}", "版权", lambda i: i.copyright_),
    ("{resolution}", "分辨率", lambda i: f"{i.width}×{i.height}" if i.width else ""),
    ("{megapixels}", "像素数", lambda i: f"{i.megapixels:.1f}MP" if i.megapixels else ""),
    ("{filename}", "文件名", lambda i: i.filename),
    ("{software}", "处理软件", lambda i: i.software),
]


def build_fields(info: ExifInfo) -> Dict[str, str]:
    d = {name: fn(info) for name, _desc, fn in PLACEHOLDERS}
    d["{camera}"] = info.camera
    return d


def scan_folder(folder: str, recursive: bool = True) -> List[str]:
    out: List[str] = []
    if recursive:
        for root, _dirs, files in os.walk(folder):
            for f in files:
                if os.path.splitext(f)[1].lower() in SUPPORTED_EXT:
                    out.append(os.path.join(root, f))
    else:
        try:
            for f in os.listdir(folder):
                p = os.path.join(folder, f)
                if os.path.isfile(p) and os.path.splitext(f)[1].lower() in SUPPORTED_EXT:
                    out.append(p)
        except OSError:
            pass
    return sorted(out)


