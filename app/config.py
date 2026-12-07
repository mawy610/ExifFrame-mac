"""水印配置模型 + 应用配置 + 布局预设 + 持久化。

本模块仍是 `from app.config import ...` 的兼容入口：原属这里的运行时目录
（paths）、字体发现（fonts）、预设管理（presets）、schema 迁移（schema）
已经拆到独立模块，这里只做 re-export 与转发，保持旧导入路径不破。
"""
from __future__ import annotations

import os
import re
import shutil
import time
from dataclasses import asdict, dataclass, field, fields
from typing import Any, Dict, List, Optional, Tuple

from . import schema
from .errors import ConfigError, ErrorCode, MigrationError
from .fonts import (  # noqa: F401  —— 兼容旧导入：from app.config import FONT_FAMILIES
    FONT_DIRS,
    FONT_FAMILIES,
    find_font_file,
    has_cjk,
    resolve_family_for_text,
)
from .paths import (  # noqa: F401  —— 兼容旧导入（tools/self_test.py 用到 PORTABLE/_base_dir）
    APP_DIR,
    CACHE_DIR,
    CONFIG_PATH,
    PORTABLE,
    PRESET_DIR,
    _app_dir,
    _base_dir,
    _fallback_dir,
    _writable,
)

# 布局预设：名称 -> 模板
LAYOUT_PRESETS: List[Tuple[str, str]] = [
    ("经典双栏（机型 / 参数）", "{camera} | {lens}\n{datetime} | {aperture} {shutter} {iso}"),
    ("经典三行（器材 + 参数 + 时间）", "{camera} · {lens}\n{aperture} · {shutter} · {iso} · {focal}\n{datetime}"),
    ("左机型右参数（两栏）", "{camera} | {aperture} · {shutter}\n{lens} | {iso} · {focal}"),
    ("极简机型", "{camera}\n{focal} · {aperture} · {shutter} · {iso}"),
    ("时间地点优先", "{camera}\n{datetime} · {location}"),
    ("完整档案", "{camera} | {lens}\n{aperture} · {shutter} · {iso} · {focal} | {datetime}\n{location} | {artist}"),
    ("仅曝光参数", "{aperture} · {shutter} · {iso}"),
    ("仅时间地点", "{datetime}\n{location}"),
]

DEFAULT_TEMPLATE = "{camera} | {lens}\n{aperture} · {shutter} · {iso} · {focal} | {datetime}\n{location}"


# ---------------------------------------------------------------- 配置

@dataclass
class WatermarkConfig:
    # ---- 内容
    template: str = DEFAULT_TEMPLATE
    segment_sep: str = "·"          # 字段间分隔符，空字段会连同分隔符一起吞掉
    datetime_format: str = "%Y.%m.%d %H:%M"
    location_override: str = ""      # 非空则覆盖所有照片的地点
    stack: str = ""                  # 堆栈/叠加信息，如 "15s×30"（EXIF 里没有，需手填）
    hide_empty_lines: bool = True
    fallback_filename: bool = True    # 完全没有 EXIF 时退化为显示文件名
    title_lines: int = 1             # 前几行用标题样式（大字号/加粗）

    # ---- 画框
    mode: str = "frame"              # frame=留白画框 / overlay=直接叠在图上
    border_px: int = 0               # 0 = 自动（按短边 3.5%）
    border_bottom_extra_px: int = 0  # 0 = 自动（按文字块高度）
    border_color: str = "#FFFFFF"
    inner_line: bool = False         # 照片与留白之间画一条细线
    inner_line_color: str = "#D8D8D8"
    inner_line_width: int = 1
    outer_line: bool = False         # 画框外沿细线
    outer_line_color: str = "#E6E6E6"

    # ---- 文字
    text_color: str = "#1A1A1A"
    font_family: str = "condensed"   # 正文（参数行）
    title_font_family: str = "condensed"  # 标题（机型行）
    font_size_px: int = 0            # 0 = 自动（按短边 1.6%）
    title_scale: float = 1.28        # 标题字号倍率
    title_bold: bool = True
    tracking_title: float = 0.08     # 标题字间距（em）
    tracking_body: float = 0.02
    line_spacing: float = 1.62
    text_align: str = "left"         # left / center / right —— 不带 “|” 的行
    two_col_align: bool = True       # 带 “|” 的行左栏靠左、右栏靠右
    text_opacity: int = 255          # 0-255
    text_padding_ratio: float = 0.42  # 文字块到照片边的距离 = 边框宽 × 该值... 用于底部内边距

    # ---- overlay 专属
    overlay_pos: str = "bl"          # bl / br / bc / tl / tr / tc
    overlay_margin_ratio: float = 0.045
    overlay_bg: bool = True
    overlay_bg_color: str = "#000000"
    overlay_bg_alpha: int = 96
    rounded: int = 0                 # 图上叠加时照片自身圆角（px）
    shadow: bool = False

    # ---- 输出
    out_dir: str = ""                # 空 = 源目录下的 _watermarked
    suffix: str = "_wm"
    out_format: str = "jpeg"         # jpeg / png / webp / keep
    jpeg_quality: int = 94
    max_long_edge: int = 0           # 0 = 保持原图尺寸
    keep_exif: bool = True
    overwrite: bool = False

    # ---- 其他
    parse_location_online: bool = False  # 联网把 GPS 解析成地名


@dataclass
class UiSettings:
    """仅属于界面的设置（不参与渲染，不随预设导出）。"""

    theme: str = "light"             # light / dark
    export_jobs: int = field(default_factory=lambda: max(1, os.cpu_count() or 1))


@dataclass
class AppConfig:
    """config.json 的完整内容（v1）。"""

    schema_version: int = schema.SCHEMA_VERSION
    watermark: WatermarkConfig = field(default_factory=WatermarkConfig)
    ui: UiSettings = field(default_factory=UiSettings)
    x_legacy: Dict[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------- 工具

def hex_to_rgb(s: str, default=(0, 0, 0)) -> Tuple[int, int, int]:
    s = (s or "").strip()
    if not s:
        return default
    if not s.startswith("#"):
        s = "#" + s
    m = re.fullmatch(r"#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})", s)
    if not m:
        return default
    h = m.group(1)
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


# ---------------------------------------------------------------- 模板渲染

_PH_RE = re.compile(r"\{[a-zA-Z0-9_]+\}")


def resolve_template_line(line: str, fields: Dict[str, str], sep: str = "·") -> str:
    """把一行模板里的占位符换成真实值；字段为空时连同相邻分隔符一起删掉。"""
    if not line:
        return ""
    seps = re.escape(sep.strip() or "·") + r"•/,、"
    for ph in set(_PH_RE.findall(line)):
        val = fields.get(ph, "")
        if val:
            line = line.replace(ph, val)
            continue
        pat_r = re.compile(r"\s*[" + seps + r"]\s*" + re.escape(ph))
        pat_l = re.compile(re.escape(ph) + r"\s*[" + seps + r"]\s*")
        if pat_r.search(line):
            line = pat_r.sub("", line, count=1)
        elif pat_l.search(line):
            line = pat_l.sub("", line, count=1)
        else:
            line = line.replace(ph, "")
    # 收尾：清理重复/悬挂分隔符与多余空白
    s = re.sub(r"\s+", " ", line).strip()
    s = re.sub(r"^(?:[" + seps + r"]\s*)+", "", s)
    s = re.sub(r"(?:\s*[" + seps + r"])+$", "", s)
    s = re.sub(r"(\s*[" + seps + r"]\s*){2,}", lambda m: f" {sep} ", s)
    return s.strip()


def render_template(template: str, fields: Dict[str, str], sep: str = "·",
                    hide_empty_lines: bool = True) -> List[Tuple[str, str]]:
    """渲染多行模板 -> [(左栏文本, 右栏文本)]；无 “|” 时右栏为空串。"""
    out: List[Tuple[str, str]] = []
    for raw in (template or "").splitlines():
        if "|" in raw:
            left_raw, _, right_raw = raw.partition("|")
            left = resolve_template_line(left_raw, fields, sep)
            right = resolve_template_line(right_raw, fields, sep)
        else:
            left, right = resolve_template_line(raw, fields, sep), ""
        if hide_empty_lines and not left and not right:
            continue
        out.append((left, right))
    return out


# ---------------------------------------------------------------- 持久化

def to_dict(cfg: WatermarkConfig) -> Dict[str, Any]:
    return asdict(cfg)


def from_dict(d: Dict[str, Any]) -> WatermarkConfig:
    valid = {f.name: f for f in fields(WatermarkConfig)}
    kw = {}
    for k, v in (d or {}).items():
        if k in valid and v is not None:
            kw[k] = v
    cfg = WatermarkConfig(**kw)
    return cfg


def apply_preset(cfg: WatermarkConfig, name: str) -> WatermarkConfig:
    for n, tpl in LAYOUT_PRESETS:
        if n == name:
            cfg.template = tpl
            break
    return cfg


def _app_config_from_v1(data: Dict[str, Any]) -> AppConfig:
    """把已迁移的 v1 dict 转成 AppConfig；字段类型不对抛 ConfigError。"""
    raw = data.get("watermark")
    if not isinstance(raw, dict):
        raise ConfigError(ErrorCode.BAD_TYPE, "配置缺少 watermark 对象", path=CONFIG_PATH)
    known, _unknown = schema.split_watermark_fields(raw, CONFIG_PATH)
    ui = schema.normalize_ui_dict(data.get("ui"), CONFIG_PATH)
    legacy = data.get("x_legacy") or {}
    if not isinstance(legacy, dict):
        raise ConfigError(ErrorCode.BAD_TYPE, "x_legacy 必须是 JSON 对象",
                          path=CONFIG_PATH, field="x_legacy")
    version = data.get("schema_version", schema.SCHEMA_VERSION)
    return AppConfig(
        schema_version=int(version),
        watermark=from_dict(known),
        ui=UiSettings(theme=ui["theme"], export_jobs=int(ui["export_jobs"])),
        x_legacy=dict(legacy),
    )


def load_app_config() -> AppConfig:
    """读取 config.json（自动迁移到 v1）并校验；文件不存在时返回默认配置。"""
    if not os.path.isfile(CONFIG_PATH):
        return AppConfig()
    data = schema.load_json_migrating(CONFIG_PATH, "config")
    return _app_config_from_v1(data)


def load_app_config_state() -> Tuple[AppConfig, schema.AppConfigState]:
    """读取配置并带回载入状态（P0-2）；失败时返回默认配置且**不写盘**。

    界面按返回的状态决定关闭窗口时是否允许自动写回：只有 ok / missing 可以。
    """
    state, data = schema.load_config_state(CONFIG_PATH)
    if data is None:
        return AppConfig(), state
    try:
        return _app_config_from_v1(data), state
    except ConfigError as e:
        return AppConfig(), schema.AppConfigState(schema.state_for_error(e), CONFIG_PATH, e)


def save_app_config(ac: AppConfig, path: Optional[str] = None) -> None:
    """原子写入 v1 配置；失败抛 ConfigError，不破坏旧文件。

    ``path`` 省略时写 ``CONFIG_PATH``；显式给路径用于「另存配置」。
    """
    target = path or CONFIG_PATH
    payload = {
        "schema_version": schema.SCHEMA_VERSION,
        "watermark": to_dict(ac.watermark),
        "ui": {"theme": ac.ui.theme, "export_jobs": int(ac.ui.export_jobs)},
        "x_legacy": dict(ac.x_legacy or {}),
    }
    try:
        schema.atomic_write_json(target, payload)
    except Exception as e:
        raise ConfigError(ErrorCode.WRITE_FAILED, f"写入配置失败：{e}", path=target) from e


def backup_and_reset_config(path: Optional[str] = None) -> str:
    """把现有配置复制成 `<path>.bak-<时间戳>`，再写入默认配置；返回备份路径。

    这是坏配置唯一被允许的覆盖路径（必须由用户显式选择）：原文件只会被
    **复制**，绝不删除、不改名。备份失败则直接抛错，源文件保持原样。
    """
    target = path or CONFIG_PATH
    stamp = time.strftime("%Y%m%d-%H%M%S")
    bak = f"{target}.bak-{stamp}"
    if os.path.isfile(target):
        try:
            shutil.copy2(target, bak)
        except OSError as e:
            raise ConfigError(ErrorCode.WRITE_FAILED, f"备份配置失败：{e}", path=bak) from e
    save_app_config(AppConfig(), target)
    return bak


def load_last_config() -> WatermarkConfig:
    """GUI 启动用：任何读取/迁移失败都退回默认配置，绝不阻塞启动。"""
    try:
        return load_app_config().watermark
    except (ConfigError, MigrationError, OSError):
        return WatermarkConfig()


def save_last_config(cfg: WatermarkConfig) -> None:
    """GUI 关闭时只保存水印设置；失败静默（与历史行为一致）。"""
    try:
        try:
            ac = load_app_config()
        except (ConfigError, MigrationError, OSError):
            ac = AppConfig()
        ac.watermark = cfg
        save_app_config(ac)
    except Exception:
        pass


# ---------------------------------------------------------------- 预设（兼容转发）
# 实现在 app.presets；这里用函数内延迟 import，避免 config <-> presets 循环导入。

def list_presets() -> List[str]:
    from .presets import list_presets as _list
    return _list()


def save_preset(name: str, cfg: WatermarkConfig, overwrite: bool = True) -> str:
    """兼容别名：历史调用点默认静默覆盖（需要冲突保护请直接用 app.presets）。"""
    from .presets import save_preset as _save
    return _save(name, cfg, overwrite=overwrite)


def load_preset(name: str) -> WatermarkConfig:
    from .presets import load_preset as _load
    return _load(name)


def delete_preset(name: str) -> None:
    from .presets import delete_preset as _delete
    _delete(name)
