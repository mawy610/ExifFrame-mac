"""批量导出（与界面无关，GUI 和命令行共用）。

调度模型（架构 §6）：
- 派发前由 ``plan_exports`` 单线程确定全部输出路径，保证 jobs=1 与 jobs=N 的
  输出归属一致（REQ-007/009）。
- ``ThreadPoolExecutor`` 有界派发：在飞任务数恒 ≤ jobs，完成一个补一个，
  不一次性解码整批图片（REQ-005/022）。
- ``on_progress`` 只在调度线程调用，``done`` 单调递增、``total`` 恒定（REQ-008）。
- 取消后停止派发、取消未启动任务、最多等 2 秒；``export_one`` 在写盘前再检查
  一次取消，命中则不落盘（REQ-008）。
"""
from __future__ import annotations

import copy
import os
import time
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from . import geocode
from .config import WatermarkConfig
from .exif_reader import ExifInfo
from .renderer import (
    output_path_for,
    prepare_preview_source,
    read_source_meta,
    render,
    save_image,
    scale_config,
)

# 长边限制关闭时用的哨兵值
_NO_LIMIT = 10 ** 7

ProgressCallback = Callable[[int, int, str, str], None]  # (done, total, path, msg)
CancelCallback = Callable[[], bool]
ErrorCallback = Callable[[str, str], None]


def default_jobs() -> int:
    """并发度默认值：运行时可用 CPU 核数，至少为 1。"""
    return max(1, os.cpu_count() or 1)


@dataclass(frozen=True)
class ExportJob:
    """派发前规划好的单个任务。frozen 保证并发下不可变。"""

    index: int
    src_path: str
    info: ExifInfo
    dst: str
    cfg: WatermarkConfig


@dataclass
class ExportPlan:
    jobs: List[ExportJob]
    total: int


class PathAllocator:
    """输出路径分配：内存保留集合 + 磁盘存在性检查，先占式避免并发覆盖。

    ``overwrite=True`` 时首个任务允许直接覆盖磁盘上已存在的文件（沿用旧语义），
    但同一批内绝不把同一路径分配给两个任务。
    """

    def __init__(self, overwrite: bool = False) -> None:
        self.overwrite = overwrite
        self._reserved: set = set()

    def allocate(self, dst: str) -> str:
        base, ext = os.path.splitext(dst)
        i = 0
        while True:
            candidate = dst if i == 0 else f"{base}_{i}{ext}"
            key = os.path.abspath(candidate)
            free = key not in self._reserved and (self.overwrite or not os.path.exists(candidate))
            if free:
                self._reserved.add(key)
                return candidate
            i += 1


def unique_path(path: str) -> str:
    """旧接口：路径已存在时追加 ``_1``、``_2``……（保持既有语义）。"""
    return PathAllocator(overwrite=False).allocate(path)


def plan_exports(infos: List[ExifInfo], cfg: WatermarkConfig) -> ExportPlan:
    """派发前按输入顺序一次性规划全部输出路径（只读磁盘，不写文件）。"""
    allocator = PathAllocator(overwrite=cfg.overwrite)
    jobs: List[ExportJob] = []
    for i, info in enumerate(infos):
        dst = allocator.allocate(output_path_for(info.path, cfg))
        # 每任务独立配置副本：即使调用方之后改写 cfg 也不影响已规划任务（架构 §6.2）。
        jobs.append(ExportJob(index=i, src_path=info.path, info=info, dst=dst, cfg=copy.copy(cfg)))
    return ExportPlan(jobs=jobs, total=len(infos))


def export_one(info: ExifInfo, cfg: WatermarkConfig, resolve_geo: bool = False, *,
               dst: Optional[str] = None,
               should_cancel: Optional[CancelCallback] = None) -> Tuple[bool, str, str]:
    """处理单张，返回 (是否成功, 输出路径, 错误说明)。"""
    if dst is None:
        dst = output_path_for(info.path, cfg)
        if not cfg.overwrite:
            dst = unique_path(dst)

    # 解码前取消检查：没有开始的任务不再付出解码成本。
    if should_cancel and should_cancel():
        return False, dst, "cancelled"

    if resolve_geo and cfg.parse_location_online and info.gps and not info.location:
        try:
            info.location = geocode.reverse(info.gps[0], info.gps[1]) or ""
        except Exception:
            pass

    limit = cfg.max_long_edge if cfg.max_long_edge and cfg.max_long_edge > 0 else _NO_LIMIT
    img, k, err = prepare_preview_source(info.path, limit)
    if img is None:
        return False, dst, err

    out, rerr = render(info, scale_config(cfg, k), img)
    if out is None:
        return False, dst, rerr

    # ICC 色彩配置**永远**要带过去（否则广色域源的颜色会变淡偏移）；
    # EXIF 由用户开关决定。
    src_exif, src_icc = read_source_meta(info.path)
    if not cfg.keep_exif:
        src_exif = b""

    # 写盘前取消检查：命中则不产生新文件（save_image 本身也是原子写）。
    if should_cancel and should_cancel():
        try:
            out.close()
        except Exception:
            pass
        return False, dst, "cancelled"

    try:
        save_image(out, dst, cfg, src_exif, src_icc)
    except Exception as e:
        return False, dst, f"写入失败：{e}"
    finally:
        try:
            out.close()
        except Exception:
            pass
    return True, dst, ""


def export_many(
    infos: Sequence[ExifInfo],
    cfg: WatermarkConfig,
    on_progress: Optional[ProgressCallback] = None,
    should_cancel: Optional[CancelCallback] = None,
    on_error: Optional[ErrorCallback] = None,
    *,
    jobs: Optional[int] = None,
    resolve_geo: Optional[bool] = None,
) -> Dict[str, object]:
    """批量处理。on_progress(已完成数, 总数, 当前文件, 状态文字)。"""
    total = len(infos)
    t0 = time.time()
    if total == 0:
        return {"total": 0, "ok": 0, "failed": [], "outputs": [],
                "seconds": time.time() - t0, "cancelled": False, "unprocessed": 0}

    plan = plan_exports(list(infos), cfg)

    if resolve_geo is None:
        resolve_geo = cfg.parse_location_online
    # geocode 只在派发前单线程预解析，避免并发写 ExifInfo（架构 §6.5）。
    if resolve_geo and cfg.parse_location_online:
        coords: List[Tuple[float, float]] = []
        seen = set()
        for job in plan.jobs:
            info = job.info
            if info.gps and not info.location:
                key = (info.gps[0], info.gps[1])
                if key not in seen:
                    seen.add(key)
                    coords.append(key)
        if coords:
            try:
                resolved = geocode.resolve_many(coords)
                for job in plan.jobs:
                    info = job.info
                    if info.gps and not info.location:
                        info.location = resolved.get((info.gps[0], info.gps[1]), "") or ""
            except Exception:
                pass

    jobs_n = max(1, min(jobs or default_jobs(), total))
    executor = ThreadPoolExecutor(max_workers=jobs_n, thread_name_prefix="exifframe")
    pending: Dict[Future, ExportJob] = {}
    next_index = 0
    done = 0
    ok = 0
    failed: List[Tuple[int, str, str]] = []
    succeeded: List[Tuple[int, str]] = []
    cancelled = False

    def _submit_next() -> bool:
        nonlocal next_index
        if next_index >= len(plan.jobs):
            return False
        job = plan.jobs[next_index]
        next_index += 1
        if on_progress:
            on_progress(done, total, job.src_path, "处理中…")
        future = executor.submit(
            export_one, job.info, job.cfg, False,
            dst=job.dst, should_cancel=should_cancel,
        )
        pending[future] = job
        return True

    def _record(job: ExportJob, good: bool, d: str, err: str) -> None:
        """记录一个已结束任务；done 由调用方维护。"""
        nonlocal ok
        if good:
            ok += 1
            succeeded.append((job.index, d))
            msg = "完成"
        else:
            failed.append((job.index, job.src_path, err))
            if on_error:
                on_error(job.src_path, err)
            msg = "失败"
        if on_progress:
            on_progress(done, total, job.src_path, msg)

    try:
        # 初始装满不超过 jobs 个任务。
        while len(pending) < jobs_n and _submit_next():
            if should_cancel and should_cancel():
                cancelled = True
                break

        while not cancelled and done < total:
            if should_cancel and should_cancel():
                cancelled = True
                break
            if not pending:
                break
            # 有超时才能在大图解码期间及时响应取消（REQ-008）。
            finished, _ = wait(pending, timeout=0.2, return_when=FIRST_COMPLETED)
            for future in finished:
                job = pending.pop(future)
                try:
                    good, d, err = future.result()
                except Exception as e:  # 单张未预期异常不中断整批
                    good, d, err = False, "", f"未预期错误：{e}"
                if not good and err == "cancelled":
                    # 写前取消：未产生文件，归入 unprocessed；不计 done/失败（REQ-008）。
                    continue
                done += 1
                _record(job, good, d, err)
            # 每次 wait 后检查取消；命中后不再补派新任务。
            if should_cancel and should_cancel():
                cancelled = True
                break
            while len(pending) < jobs_n and _submit_next():
                if should_cancel and should_cancel():
                    cancelled = True
                    break
    finally:
        if cancelled:
            for future in list(pending):
                future.cancel()
            # 未启动项立即取消；在飞任务最多再等 2 秒（配合 export_one 写前检查）。
            executor.shutdown(wait=False, cancel_futures=True)
            try:
                wait(pending, timeout=2.0)
            except Exception:
                pass
            # 收编取消窗口内真正完成的在飞任务：成功文件保留并计入 ok/outputs，
            # 写前取消或尚未启动的任务归入 unprocessed。
            for future, job in list(pending.items()):
                if future.cancelled():
                    continue
                try:
                    good, d, err = future.result(timeout=0)
                except Exception:
                    continue
                if good:
                    ok += 1
                    succeeded.append((job.index, d))
                elif err != "cancelled":
                    failed.append((job.index, job.src_path, err))
                    if on_error:
                        on_error(job.src_path, err)
            pending.clear()
            if on_progress:
                on_progress(done, total, "", "已取消")
        else:
            executor.shutdown(wait=True)

    succeeded.sort(key=lambda item: item[0])
    failed.sort(key=lambda item: item[0])
    return {
        "total": total,
        "ok": ok,
        "failed": [(src, err) for _, src, err in failed],
        "outputs": [dst for _, dst in succeeded],
        "seconds": time.time() - t0,
        "cancelled": cancelled,
        "unprocessed": total - ok - len(failed),
    }
