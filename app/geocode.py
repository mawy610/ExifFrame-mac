"""GPS 坐标 -> 地名（可选，联网时走 OpenStreetMap Nominatim，带本地缓存）。"""
from __future__ import annotations

import atexit
import json
import os
import threading
import time
from typing import Optional

from .config import CACHE_DIR

CACHE_PATH = os.path.join(CACHE_DIR, "gps_cache.json")
_lock = threading.RLock()
_mem: Optional[dict] = None
_last_request = 0.0
_dirty = False
UA = "ExifFrame/1.0 (local photo watermark tool)"


def _load() -> dict:
    global _mem
    with _lock:
        if _mem is not None:
            return _mem
        try:
            if os.path.isfile(CACHE_PATH):
                with open(CACHE_PATH, "r", encoding="utf-8") as f:
                    _mem = json.load(f)
            else:
                _mem = {}
        except Exception:
            _mem = {}
        return _mem


def _save() -> None:
    """原子写缓存：同目录 .tmp + fsync + os.replace；失败吞掉并清理 tmp。"""
    tmp = CACHE_PATH + ".tmp"
    with _lock:
        try:
            os.makedirs(os.path.dirname(CACHE_PATH), exist_ok=True)
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(_load(), f, ensure_ascii=False, indent=1)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, CACHE_PATH)
        except Exception:
            try:
                os.remove(tmp)
            except OSError:
                pass


def flush() -> None:
    """把内存里未落盘的缓存原子写回；没有改动时直接返回。"""
    global _dirty
    with _lock:
        if not _dirty:
            return
        _save()
        _dirty = False


def _key(lat: float, lon: float) -> str:
    return f"{lat:.4f},{lon:.4f}"


def cache_lookup(lat: float, lon: float) -> Optional[str]:
    with _lock:
        return _load().get(_key(lat, lon))


def cache_put(lat: float, lon: float, name: str) -> None:
    global _dirty
    with _lock:
        _load()[_key(lat, lon)] = name
        _dirty = True


def reverse(lat: float, lon: float, timeout: float = 8.0, respect_ratelimit: bool = True) -> str:
    """坐标 -> "省 市 区" 之类的中文地名。失败返回空串。"""
    cached = cache_lookup(lat, lon)
    if cached is not None:
        return cached
    try:
        import requests
    except Exception:
        return ""
    global _last_request
    # 速率限制与时间戳更新在锁内完成：并发调用串行排队，HTTP 在锁外执行。
    with _lock:
        if respect_ratelimit:
            wait = 1.1 - (time.time() - _last_request)
            if wait > 0:
                time.sleep(wait)
        _last_request = time.time()
    try:
        r = requests.get(
            "https://nominatim.openstreetmap.org/reverse",
            params={"lat": f"{lat:.6f}", "lon": f"{lon:.6f}", "format": "jsonv2",
                    "accept-language": "zh-CN,zh,en"},
            headers={"User-Agent": UA},
            timeout=timeout,
        )
        if r.status_code != 200:
            return ""
        data = r.json()
        name = _format_address(data)
        if name:
            cache_put(lat, lon, name)
        return name
    except Exception:
        return ""


def _format_address(data: dict) -> str:
    a = data.get("address") or {}
    parts = []
    country = a.get("country") or ""
    for key in ("state", "province", "region", "city", "town", "county", "village",
                "suburb", "city_district", "district", "borough"):
        v = a.get(key)
        if v and v not in parts:
            parts.append(v)
    if not parts:
        return (data.get("display_name") or "").split(",")[0].strip()
    # 省/直辖市 中文简称处理
    out = parts[:3]
    name = " ".join(out)
    if country and country not in ("中国", "China") and country not in name:
        name = f"{country} · {name}"
    return name


def resolve_many(coords, on_progress=None) -> dict:
    """批量解析，返回 {(lat,lon): 地名}；同一坐标只解析一次，结束时统一落盘。"""
    unique = []
    seen = set()
    for lat, lon in coords:
        k = (lat, lon)
        if k in seen:
            continue
        seen.add(k)
        unique.append(k)
    out = {}
    total = len(unique)
    for done, (lat, lon) in enumerate(unique, 1):
        out[(lat, lon)] = cache_lookup(lat, lon) or reverse(lat, lon)
        if on_progress:
            on_progress(done, total)
    flush()
    return out


atexit.register(flush)
