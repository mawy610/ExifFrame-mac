"""启动耗时基准（架构 §10.3）。

用 5 个独立子进程测量 ``QApplication + MainWindow()`` 的毫秒数（离屏），
取中位数；若已有上次结果且回归 > 10%，打印警告。结果写回 JSON。
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import platform
import statistics
import subprocess
import sys
from typing import List, Sequence

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_OUT = os.path.join(HERE, "testoutput", "bench_startup.json")

_CHILD = r"""
import os, sys, time
t0 = time.perf_counter()
root = sys.argv[1]
sys.path.insert(0, root)
import tempfile
import app.config as config_mod
config_mod.CONFIG_PATH = os.path.join(
    tempfile.mkdtemp(prefix="exifframe_startup_"), "config.json")
from PySide6.QtWidgets import QApplication
app = QApplication.instance() or QApplication([])
from app.ui.main_window import MainWindow
win = MainWindow()
ms = (time.perf_counter() - t0) * 1000.0
print(f"__MS__={ms:.3f}", flush=True)
win.close()
"""


def _measure_once() -> float:
    env = dict(os.environ)
    env["QT_QPA_PLATFORM"] = "offscreen"
    env["PYTHONPATH"] = HERE + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    proc = subprocess.run([sys.executable, "-c", _CHILD, HERE], cwd=HERE, env=env,
                          capture_output=True, text=True, timeout=180)
    if proc.returncode != 0:
        raise RuntimeError(f"子进程退出码 {proc.returncode}\n{proc.stderr[-800:]}")
    for line in proc.stdout.splitlines():
        if line.startswith("__MS__="):
            return float(line.split("=", 1)[1])
    raise RuntimeError(f"子进程未输出计时：{proc.stdout[-400:]}\n{proc.stderr[-400:]}")


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="ExifFrame 启动耗时基准")
    ap.add_argument("--runs", type=int, default=5, help="子进程次数（默认 5）")
    ap.add_argument("--out", default=DEFAULT_OUT, help="结果 JSON 路径")
    args = ap.parse_args(argv)

    runs = max(1, int(args.runs))
    out = args.out if os.path.isabs(args.out) else os.path.join(HERE, args.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)

    previous = None
    if os.path.isfile(out):
        try:
            with open(out, encoding="utf-8") as f:
                previous = json.load(f).get("median_ms")
        except Exception:
            previous = None

    times: List[float] = []
    print(f"启动耗时（离屏 QApplication + MainWindow，{runs} 次）")
    for i in range(1, runs + 1):
        ms = _measure_once()
        times.append(ms)
        print(f"  {i}/{runs}: {ms:.1f} ms")

    median = statistics.median(times)
    print(f"\n中位启动耗时：{median:.1f} ms  （min {min(times):.1f} / max {max(times):.1f}）")

    regressed = False
    if previous:
        delta = (median - float(previous)) / float(previous) * 100.0
        print(f"上次中位 {float(previous):.1f} ms，本次变化 {delta:+.1f}%")
        if delta > 10.0:
            regressed = True
            print(f"⚠ 启动耗时回归超过 10%（{delta:+.1f}%），请检查新增的导入/初始化工作。")

    report = {
        "generated_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "median_ms": median,
        "runs_ms": times,
        "runs": runs,
        "previous_median_ms": previous,
        "regressed_over_10pct": regressed,
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "cpu_count": os.cpu_count(),
    }
    with open(out, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(f"已写入 {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
