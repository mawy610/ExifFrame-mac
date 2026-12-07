"""预设管理：名称消毒、v1 校验、增删改查、导入导出。

预设永远是 `PRESET_DIR/<名称>.json`（名称必须先消毒，防路径穿越）；
导入/导出的**文件路径**由用户指定，允许预设目录之外的任意位置。
所有写盘走 schema.atomic_write_json（临时文件 + os.replace），失败不留半个文件。
"""
from __future__ import annotations

import os
import unicodedata
from typing import Any, Dict, List, Optional

from . import paths, schema
from .config import WatermarkConfig, from_dict, to_dict
from .errors import ConfigError, ErrorCode, ExifFrameError, MigrationError, PresetError

__all__ = ["builtin_config", "delete_preset", "export_preset_file", "import_preset_file",
           "list_builtins", "list_presets", "load_preset", "rename_preset",
           "sanitize_name", "save_preset", "validate_preset_data"]


def sanitize_name(name: str) -> str:
    """校验并归一化预设名（NFC）；非法名称一律抛 PresetError。"""
    if not isinstance(name, str):
        raise PresetError(ErrorCode.NAME_INVALID, "预设名必须是文本", field="name")
    safe = unicodedata.normalize("NFC", name).strip()
    if not safe:
        raise PresetError(ErrorCode.NAME_INVALID, "预设名不能为空", field="name")
    if os.path.isabs(safe) or (len(safe) > 1 and safe[1] == ":"):
        raise PresetError(ErrorCode.PATH_ESCAPE, "预设名不能是绝对路径", field="name")
    if "/" in safe or "\\" in safe:
        raise PresetError(ErrorCode.PATH_ESCAPE, "预设名不能包含路径分隔符", field="name")
    if ".." in safe:
        raise PresetError(ErrorCode.PATH_ESCAPE, "预设名不能包含 '..'", field="name")
    if any(ord(ch) < 32 for ch in safe):
        raise PresetError(ErrorCode.NAME_INVALID, "预设名不能包含控制字符", field="name")
    return safe


def _preset_path(name: str) -> str:
    return os.path.join(paths.PRESET_DIR, sanitize_name(name) + ".json")


def _rethrow_preset(exc: ExifFrameError, path: str) -> None:
    raise PresetError(exc.code, exc.message, path=path, field=exc.field) from exc


def list_presets() -> List[str]:
    folder = paths.PRESET_DIR
    if not os.path.isdir(folder):
        return []
    return sorted(unicodedata.normalize("NFC", os.path.splitext(f)[0])
                  for f in os.listdir(folder)
                  if not f.startswith(".") and f.endswith(".json")
                  and os.path.isfile(os.path.join(folder, f)))


def load_preset(name: str) -> WatermarkConfig:
    safe = sanitize_name(name)
    path = _preset_path(safe)
    if not os.path.isfile(path):
        raise PresetError(ErrorCode.IO_ERROR, f"预设「{safe}」不存在", path=path)
    data = schema.load_json_migrating(path, "preset")
    raw = data.get("watermark")
    if not isinstance(raw, dict):
        raise ConfigError(ErrorCode.BAD_TYPE, "预设缺少 watermark 对象", path=path)
    try:
        known, _unknown = schema.split_watermark_fields(raw, path)
    except ConfigError as e:
        _rethrow_preset(e, path)
        raise
    return from_dict(known)


def validate_preset_data(data: Any, source: str) -> Dict[str, Any]:
    """校验任意来源的预设 JSON，返回归一化后的 v1 dict（不写盘）。"""
    if not isinstance(data, dict):
        raise PresetError(ErrorCode.BAD_TYPE, "预设根节点必须是 JSON 对象", path=source)
    version = data.get("schema_version", 0)
    if isinstance(version, bool) or not isinstance(version, int) or version < 0:
        raise PresetError(ErrorCode.BAD_TYPE, "schema_version 必须是非负整数",
                          path=source, field="schema_version")
    if version > schema.SCHEMA_VERSION:
        raise PresetError(ErrorCode.FUTURE_SCHEMA,
                          f"预设版本 {version} 高于当前支持的 {schema.SCHEMA_VERSION}，请升级 ExifFrame",
                          path=source, field="schema_version")
    if "watermark" in data and not isinstance(data.get("watermark"), dict):
        raise PresetError(ErrorCode.BAD_TYPE, "watermark 必须是 JSON 对象",
                          path=source, field="watermark")
    legacy = data.get("x_legacy")
    if legacy is not None and not isinstance(legacy, dict):
        raise PresetError(ErrorCode.BAD_TYPE, "x_legacy 必须是 JSON 对象",
                          path=source, field="x_legacy")
    try:
        stem = os.path.splitext(os.path.basename(source or ""))[0]
        if version == schema.SCHEMA_VERSION and isinstance(data.get("watermark"), dict):
            name = data.get("name")
            if name is None:
                name = ""
            if not isinstance(name, str):
                raise PresetError(ErrorCode.BAD_TYPE, "name 必须是文本",
                                  path=source, field="name")
            name = name.strip() or stem or "preset"
            watermark, unknown = schema.normalize_watermark(data["watermark"], source)
            merged = dict(legacy or {})
            merged.update(unknown)
            return {"schema_version": schema.SCHEMA_VERSION, "name": name,
                    "watermark": watermark, "x_legacy": merged}
        return schema.migrate_preset_dict(data, source, stem)
    except PresetError:
        raise
    except (ConfigError, MigrationError) as e:
        raise PresetError(e.code, e.message, path=source, field=e.field) from e


def _write_preset(name: str, watermark: Dict[str, Any], legacy: Dict[str, Any],
                  overwrite: bool) -> str:
    path = os.path.join(paths.PRESET_DIR, name + ".json")
    if not overwrite and os.path.exists(path):
        raise PresetError(ErrorCode.NAME_CONFLICT, f"预设「{name}」已存在", path=path, field="name")
    payload: Dict[str, Any] = {"schema_version": schema.SCHEMA_VERSION, "name": name,
                               "watermark": watermark}
    if legacy:
        payload["x_legacy"] = legacy
    try:
        schema.atomic_write_json(path, payload)
    except Exception as e:
        raise PresetError(ErrorCode.WRITE_FAILED, f"写入预设失败：{e}", path=path) from e
    return path


def save_preset(name: str, cfg: WatermarkConfig, overwrite: bool = False) -> str:
    if not isinstance(cfg, WatermarkConfig):
        raise PresetError(ErrorCode.BAD_TYPE, "cfg 必须是 WatermarkConfig 实例")
    safe = sanitize_name(name)
    return _write_preset(safe, to_dict(cfg), {}, overwrite)


def rename_preset(old_name: str, new_name: str) -> str:
    old, new = sanitize_name(old_name), sanitize_name(new_name)
    src = os.path.join(paths.PRESET_DIR, old + ".json")
    dst = os.path.join(paths.PRESET_DIR, new + ".json")
    if not os.path.isfile(src):
        raise PresetError(ErrorCode.IO_ERROR, f"预设「{old}」不存在", path=src)
    if old == new:
        return src
    if os.path.exists(dst):
        raise PresetError(ErrorCode.NAME_CONFLICT, f"预设「{new}」已存在", path=dst, field="name")
    try:
        data = schema.load_json_migrating(src, "preset")
    except ExifFrameError as e:
        _rethrow_preset(e, src)
        raise
    raw = data.get("watermark")
    if not isinstance(raw, dict):
        raise PresetError(ErrorCode.BAD_TYPE, "预设缺少 watermark 对象", path=src)
    try:
        watermark, unknown = schema.normalize_watermark(raw, src)
    except ConfigError as e:
        _rethrow_preset(e, src)
        raise
    legacy = dict(data.get("x_legacy") or {})
    legacy.update(unknown)
    _write_preset(new, watermark, legacy, overwrite=False)
    try:
        os.remove(src)
    except OSError as e:
        raise PresetError(ErrorCode.IO_ERROR, f"新预设已写入，但删除旧文件失败：{e}", path=src) from e
    return dst


def delete_preset(name: str) -> None:
    path = _preset_path(name)
    try:
        os.remove(path)
    except FileNotFoundError:
        return  # 与旧行为一致：不存在时静默


def import_preset_file(path: str, name: Optional[str] = None,
                       overwrite: bool = False) -> str:
    """从任意用户指定路径导入预设；校验/写盘全部通过后才落盘，失败无副作用。"""
    try:
        data = schema.read_json_file(path)
    except ConfigError as e:
        raise PresetError(e.code, e.message, path=e.path or path, field=e.field) from e
    validated = validate_preset_data(data, path)
    target = name if name is not None else (validated.get("name") or "")
    if not str(target).strip():
        target = os.path.splitext(os.path.basename(path))[0]
    safe = sanitize_name(str(target))
    return _write_preset(safe, validated["watermark"], validated.get("x_legacy") or {},
                         overwrite=overwrite)


def export_preset_file(name: str, path: str) -> str:
    """导出为可移植的 v1 预设（只含 schema_version/name/watermark）。"""
    safe = sanitize_name(name)
    src = os.path.join(paths.PRESET_DIR, safe + ".json")
    if not os.path.isfile(src):
        raise PresetError(ErrorCode.IO_ERROR, f"预设「{safe}」不存在", path=src)
    try:
        data = schema.load_json_migrating(src, "preset")
    except ExifFrameError as e:
        _rethrow_preset(e, src)
        raise
    raw = data.get("watermark")
    if not isinstance(raw, dict):
        raise PresetError(ErrorCode.BAD_TYPE, "预设缺少 watermark 对象", path=src)
    try:
        watermark, _unknown = schema.normalize_watermark(raw, src)
    except ConfigError as e:
        _rethrow_preset(e, src)
        raise
    payload = {"schema_version": schema.SCHEMA_VERSION, "name": safe, "watermark": watermark}
    try:
        schema.atomic_write_json(path, payload)
    except Exception as e:
        raise PresetError(ErrorCode.WRITE_FAILED, f"导出预设失败：{e}", path=path) from e
    return os.path.abspath(path)


# ---------------------------------------------------------------- 内置模板（只读）
# 数据在 app/builtin_templates.py；这里只负责「读」和「叠加」，
# 与用户预设（PRESET_DIR）完全隔离：不写盘、不改 config.json。

def list_builtins() -> List[Dict[str, Any]]:
    """内置成片模板清单（只读，顺序即 GUI 下拉的展示顺序）。

    返回的是浅拷贝：调用方改 `name` / `overrides` 都不会污染模板库本身。
    """
    from .builtin_templates import BUILTIN_TEMPLATES

    return [
        {**t, "overrides": dict(t.get("overrides") or {})}
        for t in BUILTIN_TEMPLATES
    ]


def builtin_config(template_id: str) -> WatermarkConfig:
    """把某个内置模板叠加在 `WatermarkConfig()` 默认值上，返回全新配置。

    走 `schema.split_watermark_fields` 的类型校验（与读取预设同一条路径），
    缺省字段由 dataclass 默认值补齐；未知 id 抛 `KeyError`。
    只读：绝不写 PRESET_DIR，也不碰 config.json。
    """
    from .builtin_templates import BUILTIN_TEMPLATES

    for t in BUILTIN_TEMPLATES:
        if t.get("id") != template_id:
            continue
        source = "builtin:" + str(template_id)
        raw = dict(t.get("overrides") or {})
        known, unknown = schema.split_watermark_fields(raw, source)
        if unknown:
            raise ConfigError(
                ErrorCode.BAD_TYPE,
                f"内置模板「{template_id}」含未知字段：{', '.join(sorted(unknown))}",
                path=source, field="watermark")
        return from_dict(known)
    raise KeyError(f"没有这个内置模板：{template_id}")
