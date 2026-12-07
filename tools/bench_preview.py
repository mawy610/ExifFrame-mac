"""预览解码基准（P1-2）：低清解码 vs 全尺寸解码后缩放。

对 ``testdata/`` 里最大的 JPEG 与最大的 RAW 各跑 N 次，打印每次耗时、中位数
以及**解码后图像尺寸**，这样改造前后可以直接对量。

用法:
    python tools/bench_preview.py                 # 各 5 次，两条路径都跑
    python tools/bench_preview.py -n 10           # 各 10 次
    python tools/bench_preview.py --mode preview  # 只量新的低清路径
    python tools/bench_preview.py --mode legacy   # 只量旧的整图解码路径
    python tools/bench_preview.py --max-edge 1800 # 指定预览长边（默认 1800）
"""
from __future__ import annotations

import argparse
import os
import platform
import statistics
import sys
import time
from typing import Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from app.image_loader import (  # noqa: E402
    PREVIEW_MAX_EDGE,
    load_preview_source,
    load_render_image,
    prepare_preview_source,
)
from app.exif_reader import RAW_EXT  # noqa: E402

TESTDATA = os.path.join(HERE, "testdata")


def biggest_sample(exts: Tuple[str, ...]) -> Optional[str]:
    """按文件大小取最大的样片（同大小按长边再排一次）。"""
    best: Optional[Tuple[int, str]] = None
    if not os.path.isdir(TESTDATA):
        return None
    for name in sorted(os.listdir(TESTDATA)):
        path = os.path.join(TESTDATA, name)
        if not os.path.isfile(path) or os.path.splitext(name)[1].lower() not in exts:
            continue
        size = os.path.getsize(path)
        if best is None or size > best[0]:
            best = (size, path)
    return best[1] if best else None


def _run(path: str, mode: str, max_edge: int) -> Tuple[float, Tuple[int, int], str]:
    """跑一次，返回 (耗时秒, 解码后尺寸, 错误)。"""
    t0 = time.perf_counter()
    if mode == "preview":
        img, _k, err = load_preview_source(path, max_edge)
    else:
        img, _k, err = prepare_preview_source(path, max_edge)
    elapsed = time.perf_counter() - t0
    return elapsed, (img.size if img is not None else (0, 0)), err


def bench(path: str, mode: str, repeat: int, max_edge: int) -> Dict[str, object]:
    # 预热一次：把文件缓存、Pillow 插件都带进内存，避免首轮偏慢干扰中位数
    _elapsed, size, err = _run(path, mode, max_edge)
    if err:
        return {"path": path, "mode": mode, "error": err, "times": [], "size": size}
    times: List[float] = []
    sizes = [size]
    for _ in range(max(1, repeat)):
        elapsed, size, err = _run(path, mode, max_edge)
        if err:
            return {"path": path, "mode": mode, "error": err, "times": times, "size": size}
        times.append(elapsed)
        sizes.append(size)
    full_img, ferr = load_render_image(path)
    return {
        "path": path,
        "mode": mode,
        "error": "" if not ferr else ferr,
        "times": times,
        "size": sizes[-1],
        "sizes": sorted(set(sizes)),
        "full_size": full_img.size if full_img is not None else (0, 0),
    }


def _fmt_ms(seconds: float) -> str:
    return f"{seconds * 1000:8.1f} ms"


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="ExifFrame 预览解码基准（P1-2）")
    ap.add_argument("-n", "--repeat", type=int, default=5, help="每个样片跑几次（默认 5）")
    ap.add_argument("--mode", choices=("both", "preview", "legacy"), default="both",
                    help="preview=低清解码（新）；legacy=整图解码后缩放（旧）；both=对比")
    ap.add_argument("--max-edge", type=int, default=PREVIEW_MAX_EDGE,
                    help=f"预览长边（默认 {PREVIEW_MAX_EDGE}）")
    args = ap.parse_args(argv)

    jpeg = biggest_sample((".jpg", ".jpeg"))
    raw = biggest_sample(tuple(sorted(RAW_EXT)))
    targets = [p for p in (jpeg, raw) if p]
    if not targets:
        print(f"testdata 里没有可用的 JPEG/RAW 样片：{TESTDATA}")
        return 2

    modes = ["preview", "legacy"] if args.mode == "both" else [args.mode]
    print(f"ExifFrame 预览解码基准 · {platform.platform()} · python {platform.python_version()}")
    print(f"样片目录 {TESTDATA} · 每个样片 {args.repeat} 次（不含预热）· 预览长边 {args.max_edge}px\n")

    summary: List[Dict[str, object]] = []
    for path in targets:
        name = os.path.basename(path)
        print(f"== {name}  ({os.path.getsize(path) / 1024:.0f} KB)")
        row: Dict[str, object] = {"path": path}
        for mode in modes:
            res = bench(path, mode, args.repeat, args.max_edge)
            label = "低清解码 preview" if mode == "preview" else "整图解码 legacy "
            if res["error"]:
                print(f"  {label}: 失败 {res['error']}")
                continue
            times = res["times"]  # type: ignore[assignment]
            med = statistics.median(times) if times else 0.0
            print(f"  {label}  解码后尺寸 {res['size'][0]}×{res['size'][1]}"
                  f"  （全尺寸 {res['full_size'][0]}×{res['full_size'][1]}）")
            for i, t in enumerate(times, 1):
                print(f"      #{i} {_fmt_ms(t)}")
            print(f"      中位数 {_fmt_ms(med)}   最快 {_fmt_ms(min(times))}"
                  f"   最慢 {_fmt_ms(max(times))}")
            row[mode] = {"median": med, "min": min(times), "max": max(times),
                         "size": res["size"]}
        prev = row.get("preview")  # type: ignore[assignment]
        lega = row.get("legacy")   # type: ignore[assignment]
        if isinstance(prev, dict) and isinstance(lega, dict) and lega["median"] > 0:
            speedup = lega["median"] / prev["median"] if prev["median"] > 0 else float("inf")
            saved = (1 - prev["median"] / lega["median"]) * 100
            print(f"  → 提速 {speedup:.2f}×（省 {saved:.1f}% 解码时间）")
        summary.append(row)
        print()

    print("汇总（中位数）:")
    for row in summary:
        parts = [f"{os.path.basename(row['path'])}"]
        for mode in modes:
            data = row.get(mode)
            if isinstance(data, dict):
                parts.append(f"{mode}={data['median'] * 1000:.1f}ms "
                             f"{data['size'][0]}×{data['size'][1]}")
        print("  " + "  ".join(parts))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
