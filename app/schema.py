"""配置/预设 JSON 的 schema 版本、校验与迁移。

当前版本 SCHEMA_VERSION = 1：

  v0（历史格式）            v1（当前格式）
  ----------------------    ----------------------------------------------
  根层平铺 45 个字段    ->   {"schema_version": 1,
                              "watermark": {45 个字段},
                              "ui": {"theme", "export_jobs"},
                              "x_legacy": {旧版本里不认识的字段}}
  预设根层平铺 45 字段  ->  {"schema_version": 1, "name": ..., "watermark": {...},
                              "x_legacy": {...}}

迁移原则：只补默认值、不重置已有值；未知字段原样收进 x_legacy；迁移前先备份
（`<path>.pre-v1.bak`，仅首次）；写回一律原子替换（临时文件 + os.replace），
失败时源文件保持原字节。

注意：本模块**不在顶层 import app.config**（config 要 import 本模块）。
需要 WatermarkConfig 字段表或 UiSettings 默认值时在函数内延迟导入。
"""
from __future__ import annotations

import dataclasses
import json
import os
import shutil
from typing import Any, Dict, Optional, Tuple

from .errors import ConfigError, ErrorCode, ExifFrameError, MigrationError

SCHEMA_VERSION = 1
BACKUP_SUFFIX = ".pre-v1.bak"

# 配置载入状态（P0-2）：只有 ok / missing 允许自动写回。
CONFIG_STATE_OK = "ok"
CONFIG_STATE_MISSING = "missing"
CONFIG_STATE_INVALID = "invalid"
CONFIG_STATE_FUTURE_SCHEMA = "future_schema"
CONFIG_STATE_IO_ERROR = "io_error"

_STATE_BY_CODE = {
    ErrorCode.FUTURE_SCHEMA: CONFIG_STATE_FUTURE_SCHEMA,
    ErrorCode.IO_ERROR: CONFIG_STATE_IO_ERROR,
    ErrorCode.WRITE_FAILED: CONFIG_STATE_IO_ERROR,
}

_STATE_TEXT = {
    CONFIG_STATE_OK: "配置正常",
    CONFIG_STATE_MISSING: "尚无配置文件，正在使用默认设置",
    CONFIG_STATE_INVALID: "配置文件内容损坏，已使用默认设置",
    CONFIG_STATE_FUTURE_SCHEMA: "配置文件版本高于当前程序，已使用默认设置",
    CONFIG_STATE_IO_ERROR: "配置文件无法读取，已使用默认设置",
}

__all__ = [
    "AppConfigState", "BACKUP_SUFFIX", "CONFIG_STATE_FUTURE_SCHEMA",
    "CONFIG_STATE_INVALID", "CONFIG_STATE_IO_ERROR", "CONFIG_STATE_MISSING",
    "CONFIG_STATE_OK", "SCHEMA_VERSION", "atomic_write_json", "backup_file",
    "load_config_state", "load_json_migrating", "migrate_config_dict",
    "migrate_preset_dict", "normalize_ui_dict", "normalize_watermark",
    "read_json_file", "split_watermark_fields", "state_for_error", "ui_defaults",
]


@dataclasses.dataclass(frozen=True)
class AppConfigState:
    """配置文件载入状态：界面据此决定关闭时是否允许自动写回。

    - ``ok`` / ``missing``：可以自动写回（missing 表示首次运行）
    - ``invalid`` / ``future_schema`` / ``io_error``：**禁止**自动写回，
      原文件必须保持原字节，只有用户显式选择（备份并重置/另存）才写盘。
    """

    state: str
    path: str
    error: Optional[ExifFrameError] = None

    @property
    def writable(self) -> bool:
        """是否允许无人值守地写回配置。"""
        return self.state in (CONFIG_STATE_OK, CONFIG_STATE_MISSING)

    @property
    def message(self) -> str:
        """给用户看的一句话说明（含原始错误原因）。"""
        if self.error is not None:
            return self.error.message
        return _STATE_TEXT.get(self.state, self.state)


def state_for_error(err: ExifFrameError) -> str:
    """把 ConfigError/MigrationError 的错误码映射成载入状态。"""
    return _STATE_BY_CODE.get(getattr(err, "code", ""), CONFIG_STATE_INVALID)


def _watermark_fields() -> Dict[str, Any]:
    """字段名 -> 默认值（按 dataclass 声明顺序）。延迟导入以避免循环依赖。"""
    from .config import WatermarkConfig

    return {f.name: f.default for f in dataclasses.fields(WatermarkConfig)}


def _type_ok(value: Any, default: Any) -> bool:
    if isinstance(default, bool):
        return isinstance(value, bool)
    if isinstance(default, int):
        return isinstance(value, int) and not isinstance(value, bool)
    if isinstance(default, float):
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if isinstance(default, str):
        return isinstance(value, str)
    return True


def split_watermark_fields(raw: Any, source: str) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """把水印配置拆成 (已知字段, 未知字段)；类型不符抛 ConfigError(BAD_TYPE)。

    已知字段只包含文件里实际出现的键（缺失的由 dataclass 默认值补齐），
    未知字段交给调用方收进 x_legacy（不丢数据）。
    """
    if not isinstance(raw, dict):
        raise ConfigError(ErrorCode.BAD_TYPE, "watermark 必须是 JSON 对象",
                          path=source, field="watermark")
    defaults = _watermark_fields()
    known: Dict[str, Any] = {}
    unknown: Dict[str, Any] = {}
    for key, value in raw.items():
        if key not in defaults:
            unknown[key] = value
            continue
        if value is None:
            continue  # 历史数据里的 null 视为「未设置」
        if not _type_ok(value, defaults[key]):
            want = type(defaults[key]).__name__
            raise ConfigError(ErrorCode.BAD_TYPE,
                              f"字段 {key} 的类型不正确（期望 {want}，实际 {type(value).__name__}）",
                              path=source, field=f"watermark.{key}")
        known[key] = value
    return known, unknown


def normalize_watermark(raw: Any, source: str) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """返回 (45 个字段齐全的配置, 未知字段)，顺序与 dataclass 声明一致。"""
    known, unknown = split_watermark_fields(raw, source)
    defaults = _watermark_fields()
    complete = {name: known.get(name, default) for name, default in defaults.items()}
    return complete, unknown


def ui_defaults() -> Dict[str, Any]:
    from .config import UiSettings

    return dataclasses.asdict(UiSettings())


def normalize_ui_dict(raw: Any, source: str) -> Dict[str, Any]:
    """校验 ui 节点；取值非法时退回默认值（不因此让整份配置加载失败）。"""
    out = ui_defaults()
    if raw is None:
        return out
    if not isinstance(raw, dict):
        raise ConfigError(ErrorCode.BAD_TYPE, "ui 必须是 JSON 对象", path=source, field="ui")
    theme = raw.get("theme", out["theme"])
    if isinstance(theme, str) and theme.strip().lower() in ("light", "dark"):
        out["theme"] = theme.strip().lower()
    jobs = raw.get("export_jobs", out["export_jobs"])
    if isinstance(jobs, int) and not isinstance(jobs, bool) and jobs >= 1:
        out["export_jobs"] = jobs
    return out


def _legacy_of(data: Dict[str, Any], source: str) -> Dict[str, Any]:
    legacy = data.get("x_legacy")
    if legacy is None:
        return {}
    if not isinstance(legacy, dict):
        raise ConfigError(ErrorCode.BAD_TYPE, "x_legacy 必须是 JSON 对象",
                          path=source, field="x_legacy")
    return dict(legacy)


def migrate_config_dict(data: Dict[str, Any], source: str) -> Dict[str, Any]:
    """v0 平铺配置 -> v1 结构化配置（纯函数，不写盘）。"""
    if not isinstance(data, dict):
        raise ConfigError(ErrorCode.BAD_TYPE, "配置根节点必须是 JSON 对象", path=source)
    if isinstance(data.get("watermark"), dict):
        # 已经是结构化格式，只做归一化（幂等路径）
        watermark, unknown = normalize_watermark(data["watermark"], source)
        legacy = _legacy_of(data, source)
        legacy.update(unknown)
        return {
            "schema_version": SCHEMA_VERSION,
            "watermark": watermark,
            "ui": normalize_ui_dict(data.get("ui"), source),
            "x_legacy": legacy,
        }
    defaults = _watermark_fields()
    flat: Dict[str, Any] = {}
    legacy: Dict[str, Any] = {}
    for key, value in data.items():
        if key == "schema_version":
            continue
        if key in defaults:
            flat[key] = value
        else:
            legacy[key] = value
    watermark, unknown = normalize_watermark(flat, source)
    legacy.update(unknown)
    return {
        "schema_version": SCHEMA_VERSION,
        "watermark": watermark,
        "ui": ui_defaults(),
        "x_legacy": legacy,
    }


def migrate_preset_dict(data: Dict[str, Any], source: str,
                        fallback_name: str = "") -> Dict[str, Any]:
    """v0 平铺预设 -> v1 结构化预设（纯函数，不写盘）。"""
    if not isinstance(data, dict):
        raise ConfigError(ErrorCode.BAD_TYPE, "预设根节点必须是 JSON 对象", path=source)
    name = data.get("name")
    if not isinstance(name, str) or not name.strip():
        stem = os.path.splitext(os.path.basename(fallback_name or ""))[0]
        name = stem or "preset"
    name = name.strip()

    if isinstance(data.get("watermark"), dict):
        watermark, unknown = normalize_watermark(data["watermark"], source)
        legacy = _legacy_of(data, source)
        legacy.update(unknown)
    else:
        defaults = _watermark_fields()
        flat: Dict[str, Any] = {}
        legacy = {}
        for key, value in data.items():
            if key in ("schema_version", "name"):
                continue
            if key in defaults:
                flat[key] = value
            else:
                legacy[key] = value
        watermark, unknown = normalize_watermark(flat, source)
        legacy.update(unknown)
    return {
        "schema_version": SCHEMA_VERSION,
        "name": name,
        "watermark": watermark,
        "x_legacy": legacy,
    }


def atomic_write_json(path: str, data: Any) -> None:
    """JSON 原子写：同目录 .tmp + fsync + os.replace；失败不破坏原文件。"""
    text = json.dumps(data, ensure_ascii=False, indent=2)
    target = os.path.abspath(path)
    os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
    tmp = target + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, target)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def backup_file(path: str) -> Optional[str]:
    """首次迁移前备份为 `<path>.pre-v1.bak`；已有备份绝不覆盖。"""
    if not os.path.isfile(path):
        return None
    bak = path + BACKUP_SUFFIX
    if os.path.exists(bak):
        return bak
    try:
        shutil.copy2(path, bak)
    except OSError as e:
        raise MigrationError(ErrorCode.WRITE_FAILED, f"创建迁移备份失败：{e}", path=bak) from e
    return bak


def read_json_file(path: str) -> Dict[str, Any]:
    """读取 UTF-8 JSON 对象；编码/语法/类型错误统一转成 ConfigError。"""
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError as e:
        raise ConfigError(ErrorCode.IO_ERROR, f"无法读取文件：{e}", path=path) from e
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as e:
        raise ConfigError(ErrorCode.BAD_ENCODING, f"文件不是 UTF-8 编码：{e.reason}", path=path) from e
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise ConfigError(ErrorCode.BAD_JSON,
                          f"JSON 解析失败（第 {e.lineno} 行第 {e.colno} 列）：{e.msg}", path=path) from e
    if not isinstance(data, dict):
        raise ConfigError(ErrorCode.BAD_TYPE, "JSON 根节点必须是对象", path=path)
    return data


def load_json_migrating(path: str, kind: str = "config") -> Dict[str, Any]:
    """读取并（必要时）迁移到当前 schema；返回 v1 dict。

    - 已是 v1：原样返回，**不重写**
    - 版本高于本程序：抛 ConfigError(FUTURE_SCHEMA)，**不改源文件**
    - v0：先备份，再原子写回迁移结果；任何失败抛 MigrationError 且源文件不变
    """
    if kind not in ("config", "preset"):
        raise ValueError(f"未知的迁移类型：{kind}")
    data = read_json_file(path)
    version = data.get("schema_version", 0)
    if isinstance(version, bool) or not isinstance(version, int) or version < 0:
        raise ConfigError(ErrorCode.BAD_TYPE, "schema_version 必须是非负整数",
                          path=path, field="schema_version")
    if version > SCHEMA_VERSION:
        raise ConfigError(ErrorCode.FUTURE_SCHEMA,
                          f"文件版本 {version} 高于当前支持的 {SCHEMA_VERSION}，请升级 ExifFrame 后再打开",
                          path=path, field="schema_version")
    if version == SCHEMA_VERSION:
        return data
    if kind == "config":
        migrated = migrate_config_dict(data, path)
    else:
        stem = os.path.splitext(os.path.basename(path))[0]
        migrated = migrate_preset_dict(data, path, stem)
    backup_file(path)
    try:
        atomic_write_json(path, migrated)
    except Exception as e:
        raise MigrationError(ErrorCode.WRITE_FAILED, f"写入迁移结果失败：{e}", path=path) from e
    return migrated


def load_config_state(path: str) -> Tuple[AppConfigState, Optional[Dict[str, Any]]]:
    """读取配置并**保留失败状态**（P0-2）；返回 (状态, v1 dict 或 None)。

    与 ``load_json_migrating`` 的区别：这里不抛异常，因为界面必须拿到
    「为什么失败」并据此禁止自动写回。无论哪种失败，源文件都保持原字节。
    """
    if not os.path.isfile(path):
        return AppConfigState(CONFIG_STATE_MISSING, path), None
    try:
        data = load_json_migrating(path, "config")
    except (ConfigError, MigrationError) as e:
        return AppConfigState(state_for_error(e), path, e), None
    except OSError as e:  # 兜底：迁移层之外的意外 IO 错误同样不许写回
        err = ConfigError(ErrorCode.IO_ERROR, f"无法读取配置文件：{e}", path=path)
        return AppConfigState(CONFIG_STATE_IO_ERROR, path, err), None
    return AppConfigState(CONFIG_STATE_OK, path), data
