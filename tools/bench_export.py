"""批量导出并行基准（REQ-022，架构 §10.1）。

固定取 8 张可解码样片（优先 JPEG/PNG，避开 HEIC/RAW 解码开销），
每个 jobs 值重复若干轮，每轮独立输出目录 + 预热 1 张，取中位数。
同时输出 JSON 与 Markdown 报告。

用法:
    python tools/bench_export.py --jobs 1 4 --repeat 2
    python tools/bench_export.py --samples testdata --repeat 3
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import platform
import resource
import shutil
import statistics
import sys
import tempfile
import time
from typing import Dict, List, Sequence

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from PIL import Image  # noqa: E402

from app.batch import export_many  # noqa: E402
from app.config import WatermarkConfig  # noqa: E402
from app.exif_reader import read_exif  # noqa: E402

TARGET_RATIO = 0.70
LOCAL_EXTS = {".jpg", ".jpeg", ".png", ".webp"}


def _resolve_samples(spec: str, out_dir: str) -> List[str]:
    """``--samples`` 既可是数量（8）也可以是样片目录（testdata）。"""
    if str(spec).isdigit():
        count = int(spec)
        src_dir = os.path.join(HERE, "testdata")
    else:
        count = 8
        src_dir = spec if os.path.isabs(spec) else os.path.join(HERE, spec)
    if not os.path.isdir(src_dir):
        raise SystemExit(f"样片目录不存在：{src_dir}")

    candidates = []
    for name in sorted(os.listdir(src_dir)):
        path = os.path.join(src_dir, name)
        if not os.path.isfile(path) or os.path.splitext(name)[1].lower() not in LOCAL_EXTS:
            continue
        try:
            with Image.open(path) as im:  # 只验证头部可解码，不读全图
                if im.width < 2 or im.height < 2:
                    continue
        except Exception:
            continue
        candidates.append(path)

    selected = candidates[:count]
    if len(selected) < count:
        # 样片不够时复制 JPEG 到临时目录，文件名唯一，避免输出路径冲突
        copy_dir = tempfile.mkdtemp(prefix="bench_samples_", dir=out_dir)
        pool = [p for p in (selected or candidates) if os.path.splitext(p)[1].lower() != ".png"] \
            or (selected or candidates)
        i = 0
        while len(selected) < count and pool:
            src = pool[i % len(pool)]
            i += 1
            dst = os.path.join(copy_dir, f"dup{i:02d}_{os.path.basename(src)}")
            shutil.copy2(src, dst)
            selected.append(dst)
    if not selected:
        raise SystemExit(f"{src_dir} 下没有可用 JPEG/PNG 样片")
    return selected


def _run_round(infos, jobs: int, out_dir: str, tag: str) -> tuple[float, dict]:
    """预热 1 张后计时整批；返回 (墙钟秒, export_many 结果)。"""
    warm_cfg = WatermarkConfig(out_dir=os.path.join(out_dir, "warm"),
                               suffix=f"{tag}_warm", jpeg_quality=92,
                               overwrite=True, parse_location_online=False)
    export_many(infos[:1], warm_cfg, jobs=jobs)

    cfg = WatermarkConfig(out_dir=out_dir, suffix=tag, jpeg_quality=92,
                          overwrite=True, parse_location_online=False)
    t0 = time.perf_counter()
    res = export_many(infos, cfg, jobs=jobs)
    return time.perf_counter() - t0, res


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="ExifFrame 批量导出并行基准")
    ap.add_argument("--jobs", nargs="+", type=int, default=[1, 4], help="并发度列表")
    ap.add_argument("--repeat", type=int, default=3, help="每个并发度重复轮数")
    ap.add_argument("--out", default=os.path.join(HERE, "testoutput", "bench"),
                    help="报告与输出目录")
    ap.add_argument("--samples", default="8",
                    help="样片数量（默认 8）或样片目录（如 testdata）")
    args = ap.parse_args(argv)

    jobs_list = sorted({max(1, int(j)) for j in args.jobs})
    repeat = max(1, int(args.repeat))
    out_dir = args.out if os.path.isabs(args.out) else os.path.join(HERE, args.out)
    os.makedirs(out_dir, exist_ok=True)

    sample_paths = _resolve_samples(str(args.samples), out_dir)
    infos = [read_exif(p) for p in sample_paths]
    sample_desc = []
    for p, info in zip(sample_paths, infos):
        with Image.open(p) as im:
            fmt, size = im.format, im.size
        sample_desc.append({"name": os.path.basename(p), "format": fmt,
                            "width": size[0], "height": size[1]})

    cpu = os.cpu_count() or 1
    print(f"CPU 核数 {cpu}｜样本 {len(infos)} 张｜重复 {repeat} 轮｜输出 {out_dir}\n")

    results: Dict[int, List[float]] = {}
    failures = 0
    for jobs in jobs_list:
        times: List[float] = []
        for i in range(1, repeat + 1):
            run_dir = os.path.join(out_dir, f"run_j{jobs}_r{i}")
            print(f"  jobs={jobs} 第 {i}/{repeat} 轮 …", end="", flush=True)
            elapsed, res = _run_round(infos, jobs, run_dir, tag=f"_b{jobs}_{i}")
            ok = int(res.get("ok") or 0)
            print(f" {elapsed:.2f}s  ok={ok}/{len(infos)}")
            if ok != len(infos):
                failures += 1
                for item in (res.get("failed") or [])[:3]:
                    print(f"    ✗ {item}")
            times.append(elapsed)
        results[jobs] = times

    print("\n" + "=" * 62)
    print(f"{'jobs':>5}  {'每轮秒':<28} {'中位':>8}")
    print("-" * 62)
    medians: Dict[int, float] = {}
    for jobs in jobs_list:
        med = statistics.median(results[jobs])
        medians[jobs] = med
        runs = "  ".join(f"{t:.2f}" for t in results[jobs])
        print(f"{jobs:>5}  {runs:<28} {med:>8.2f}")

    ratio = None
    meets = None
    if 1 in medians and 4 in medians and medians[1] > 0:
        ratio = medians[4] / medians[1]
        print(f"\nratio = median(4) / median(1) = {medians[4]:.2f} / {medians[1]:.2f} = {ratio:.3f}")
        if cpu >= 4:
            meets = ratio <= TARGET_RATIO
            if meets:
                print(f"达标：jobs=4 中位 ≤ jobs=1 的 70%（REQ-022）")
            else:
                print(f"未达 REQ-022 目标：ratio {ratio:.3f} > 0.70")
        else:
            print(f"CPU 核数 {cpu} < 4，仅记录数据，不判定 REQ-022")
    else:
        print("\n未同时测 jobs=1 与 jobs=4，跳过 ratio 判定。")

    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    rss_unit = "bytes" if sys.platform == "darwin" else "KiB"
    generated = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    report = {
        "generated_at": generated,
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "cpu_count": cpu,
        "repeat": repeat,
        "samples": sample_desc,
        "jobs": jobs_list,
        "runs_seconds": {str(k): v for k, v in results.items()},
        "medians_seconds": {str(k): v for k, v in medians.items()},
        "ratio_4_over_1": ratio,
        "target_ratio": TARGET_RATIO,
        "meets_req022": meets,
        "ru_maxrss": rss,
        "ru_maxrss_unit": rss_unit,
        "failures": failures,
    }
    json_path = os.path.join(out_dir, "bench_export.json")
    md_path = os.path.join(out_dir, "bench_export.md")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    lines = [
        "# 批量导出并行基准（REQ-022）",
        "",
        f"- 时间：{generated}",
        f"- Python：{sys.version.split()[0]}｜平台：{platform.platform()}",
        f"- CPU 核数：{cpu}｜样本：{len(infos)} 张｜重复：{repeat} 轮",
        f"- RSS（ru_maxrss）：{rss} {rss_unit}",
        "",
        "| jobs | 每轮秒 | 中位秒 |",
        "|---:|---|---:|",
    ]
    for jobs in jobs_list:
        runs = " / ".join(f"{t:.2f}" for t in results[jobs])
        lines.append(f"| {jobs} | {runs} | {medians[jobs]:.2f} |")
    lines += ["", "## 样本", "", "| 文件 | 格式 | 尺寸 |", "|---|---|---:|"]
    for s in sample_desc:
        lines.append(f"| {s['name']} | {s['format']} | {s['width']}×{s['height']} |")
    lines += ["", "## 结论", ""]
    if ratio is None:
        lines.append("未同时测 jobs=1 与 jobs=4，未计算 ratio。")
    else:
        lines.append(f"- ratio = median(4)/median(1) = **{ratio:.3f}**（目标 ≤ {TARGET_RATIO:.2f}）")
        if meets is None:
            lines.append(f"- CPU 核数 {cpu} < 4，仅记录不判定。")
        elif meets:
            lines.append("- **达标**：jobs=4 中位 ≤ jobs=1 的 70%。")
        else:
            lines.append("- **未达 REQ-022 目标**：建议分解 decode/render/save 耗时。")
    lines += ["", f"失败轮次：{failures}", ""]
    with open(md_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    print(f"\nJSON: {json_path}")
    print(f"Markdown: {md_path}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
