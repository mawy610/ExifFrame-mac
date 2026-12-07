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


def _cancelled(should_cancel) -> bool:
    """统一取消信令：``threading.Event``（有 is_set）或无参 callable。"""
    if should_cancel is None:
        return False
    try:
        is_set = getattr(should_cancel, "is_set", None)
        if callable(is_set):
            return bool(is_set())
        if callable(should_cancel):
            return bool(should_cancel())
    except Exception:
        return False
    return False


def _sleep_or_cancel(should_cancel, seconds: float) -> bool:
    """等 seconds 秒，期间取消立即返回 True。

    分片轮询（50ms）而不是一次 time.sleep：Event 和 callable 两种信令都能在
    一个短周期内被看见，取消延迟稳定在几十毫秒，不会卡满 1.1 秒的限速间隔。
    """
    if seconds <= 0:
        return _cancelled(should_cancel)
    deadline = time.time() + seconds
    while True:
        if _cancelled(should_cancel):
            return True
        remaining = deadline - time.time()
        if remaining <= 0:
            return False
        time.sleep(min(remaining, 0.05))


def reverse(lat: float, lon: float, timeout: float = 8.0, respect_ratelimit: bool = True,
            should_cancel=None) -> str:
    """坐标 -> "省 市 区" 之类的中文地名。失败返回空串。

    ``should_cancel`` 命中时：限速等待立刻放弃、不再发起请求，返回空串
    （调用方据此判断是否继续下一张，P0-3）。
    """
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
            if wait > 0 and _sleep_or_cancel(should_cancel, wait):
                return ""          # 取消：连限速等待都不必等满
        if _cancelled(should_cancel):
            return ""              # 取消：不再发起新的 HTTP 请求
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


class GeocodeResult(dict):
    """{(lat, lon): 地名} 加取消状态。

    继承 dict 是为了不破坏 ``resolved.get(coord)`` 这类既有调用；调用方再用
    ``cancelled`` / ``complete`` / ``done`` / ``total`` 区分「跑完了」和
    「被取消（只含已完成部分）」（P0-3）。
    """

    def __init__(self, *args, cancelled: bool = False, total: int = 0, done: int = 0, **kw):
        super().__init__(*args, **kw)
        self.cancelled = bool(cancelled)
        self.total = int(total)
        self.done = int(done)

    @property
    def complete(self) -> bool:
        """没有被取消且每个唯一坐标都有结论（失败也记为空串）。"""
        return not self.cancelled and self.done >= self.total

    def __repr__(self) -> str:  # pragma: no cover - 调试用
        return (f"GeocodeResult({dict.__repr__(self)}, cancelled={self.cancelled}, "
                f"done={self.done}/{self.total})")


def resolve_many(coords, on_progress=None, should_cancel=None) -> GeocodeResult:
    """批量解析，返回 {(lat,lon): 地名}；同一坐标只解析一次，结束时统一落盘。

    ``should_cancel``（``threading.Event`` 或返回 bool 的 callable）在每张之间
    检查：命中就停止发起新请求并提前返回，已解析到的部分照常返回并落盘。
    已缓存的坐标不请求网络，也不受限速影响。异常不外抛（P0-3）。
    """
    unique = []
    seen = set()
    for lat, lon in coords:
        k = (lat, lon)
        if k in seen:
            continue
        seen.add(k)
        unique.append(k)
    out: dict = {}
    total = len(unique)
    cancelled = False
    for done, (lat, lon) in enumerate(unique, 1):
        if _cancelled(should_cancel):
            cancelled = True
            break
        cached = cache_lookup(lat, lon)
        if cached is not None:
            out[(lat, lon)] = cached
        else:
            name = reverse(lat, lon, should_cancel=should_cancel)
            # 请求刚结束就被取消：不再进入下一张（也就不会再发下一个请求）；
            # 这次可能因为取消而没发出请求，空结果不写进返回值，免得冒充「查无此地」。
            if _cancelled(should_cancel):
                cancelled = True
                if name:
                    out[(lat, lon)] = name
                if on_progress:
                    on_progress(done, total)
                break
            out[(lat, lon)] = name
        if on_progress:
            on_progress(done, total)
    flush()
    return GeocodeResult(out, cancelled=cancelled, total=total, done=len(out))


atexit.register(flush)
