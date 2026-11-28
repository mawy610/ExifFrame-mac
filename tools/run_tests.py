"""一键自检：顺序跑完全部测试/校验脚本并汇总（REQ-020，架构 §9.4）。

顺序：
1. 单元测试（优先 pytest；未安装则 unittest discover，二者测试集相同）
2. main.py --selftest（会写 selftest.txt）
3. tools/verify_render.py
4. tools/smoke_gui.py（离屏，≥26 项）
5. tools/check_output_quality.py

全部退出码为 0 才返回 0，否则返回 1 并打印失败步骤名。
用法:
    python tools/run_tests.py
    python tools/run_tests.py --fast   # 只跑单元测试
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from typing import List, Sequence, Tuple

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable


def _unit_step() -> Tuple[str, Sequence[str]]:
    """优先 pytest；未安装时退回 unittest（架构 §9.4）。"""
    try:
        import pytest  # noqa: F401
    except Exception:
        return ("unittest", [PY, "-m", "unittest", "discover", "-s", "tests", "-v"])
    return ("pytest", [PY, "-m", "pytest", "tests", "-v"])


STEPS: List[Tuple[str, Sequence[str]]] = [
    _unit_step(),
    ("selftest", [PY, os.path.join(HERE, "main.py"), "--selftest"]),
    ("verify_render", [PY, os.path.join(HERE, "tools", "verify_render.py")]),
    ("smoke_gui", [PY, os.path.join(HERE, "tools", "smoke_gui.py")]),
    ("check_output_quality", [PY, os.path.join(HERE, "tools", "check_output_quality.py")]),
]


def _env() -> dict:
    env = dict(os.environ)
    env["QT_QPA_PLATFORM"] = "offscreen"
    old = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = HERE + (os.pathsep + old if old else "")
    env.setdefault("PYTHONUNBUFFERED", "1")
    return env


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="ExifFrame 一键自检")
    ap.add_argument("--fast", action="store_true", help="只跑单元测试，跳过 2–5 步")
    args = ap.parse_args(argv)

    steps = STEPS[:1] if args.fast else STEPS
    env = _env()
    failures: List[str] = []
    total_start = time.time()

    for i, (name, cmd) in enumerate(steps, 1):
        print("\n" + "=" * 72)
        print(f"[{i}/{len(steps)}] {name}")
        print("=" * 72, flush=True)
        start = time.time()
        try:
            code = subprocess.run(cmd, cwd=HERE, env=env).returncode
        except Exception as e:  # 命令不存在/无法启动也算失败
            print(f"无法执行：{e}")
            code = 127
        elapsed = time.time() - start
        print(f"\n[{i}/{len(steps)}] {name} -> 退出码 {code}，耗时 {elapsed:.1f}s", flush=True)
        if code != 0:
            failures.append(f"{name}（退出码 {code}）")

    total = time.time() - total_start
    print("\n" + "=" * 72)
    if failures:
        print(f"自检失败 {len(failures)}/{len(steps)} 项："
              + "；".join(failures) + f"  总耗时 {total:.1f}s")
        return 1
    print(f"全部 {len(steps)} 步通过 ✓  总耗时 {total:.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
