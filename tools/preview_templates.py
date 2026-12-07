"""内置模板样片预览：testdata 前 3 张 × 12 套内置模板 → testoutput/templates/。

用途：
- 数文件（3 × 12 = 36），并校验尺寸规则
    frame   : 输出宽 = 源宽 + 2 × 边框
    overlay : 输出 = 源尺寸（开了投影再加 2 × pad）
- 像素抽样（白框亮 / 黑框暗 / 底衬）直接看这里的产物

模板数据与只读叠加逻辑走 `app.presets`（`list_builtins()` / `builtin_config()`），
不读写 `presets/` 与 `config.json`。

用法: python3 tools/preview_templates.py
"""
from __future__ import annotations

import os
import sys
from typing import Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.exif_reader import SUPPORTED_EXT, read_exif  # noqa: E402
from app.presets import builtin_config, list_builtins  # noqa: E402
from app.renderer import border_size, render  # noqa: E402

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(HERE, "testdata")
OUT = os.path.join(HERE, "testoutput", "templates")
SAMPLE_COUNT = 3


def expected_size(tpl: dict, src_w: int, src_h: int) -> Tuple[int, Optional[int]]:
    """按渲染引擎的规则算一张图的理论输出尺寸，用于核对。"""
    cfg = builtin_config(tpl["id"])
    short = min(src_w, src_h)
    if cfg.mode == "overlay":
        pad = int(short * 0.018) if cfg.shadow else 0
        return src_w + 2 * pad, src_h + 2 * pad
    border = border_size(cfg, short)
    # 底部高度由文字块决定，这里只核宽度（高度随文字变化，逐张打印即可）
    return src_w + 2 * border, None


def main() -> int:
    files = sorted(
        f for f in os.listdir(SRC) if os.path.splitext(f)[1].lower() in SUPPORTED_EXT
    )[:SAMPLE_COUNT]
    if not files:
        print(f"✗ testdata 里没有可渲染的样片：{SRC}")
        return 1

    templates = list_builtins()
    os.makedirs(OUT, exist_ok=True)

    count = 0
    bad = 0
    for f in files:
        info = read_exif(os.path.join(SRC, f))
        if not info.ok:
            print(f"· {f} 没有可用 EXIF（{info.error[:40]}），仍按模板渲染文件名兜底")
        print(f"\n[{f}] 源尺寸 {info.width}×{info.height}")
        for tpl in templates:
            cfg = builtin_config(tpl["id"])
            img, err = render(info, cfg)
            if img is None:
                print(f"  ✗ {tpl['name']}: {(err or '渲染失败').splitlines()[0]}")
                bad += 1
                continue
            name = f"{os.path.splitext(f)[0]}__{tpl['id']}.png"
            img.save(os.path.join(OUT, name), "PNG")
            count += 1

            exp_w, exp_h = expected_size(tpl, info.width, info.height)
            ok = img.size[0] == exp_w and (exp_h is None or img.size[1] == exp_h)
            if cfg.mode == "frame":
                rule = f"宽 {img.size[0]} = {info.width} + 2×边框"
            elif cfg.shadow:
                rule = f"宽 {img.size[0]} = 源 {info.width} + 2×投影 pad"
            else:
                rule = f"{img.size[0]}×{img.size[1]} = 源尺寸"
            if not ok:
                bad += 1
            print(f"  {'✓' if ok else '✗'} {name:52s} {img.size[0]}×{img.size[1]}"
                  f"  {cfg.mode}  {rule}")

    print(f"\n输出目录：{OUT}")
    print(f"模板 {len(templates)} 套 × 样片 {len(files)} 张 → 成功 {count} 张，异常 {bad} 张")
    return 0 if bad == 0 and count == len(templates) * len(files) else 1


if __name__ == "__main__":
    raise SystemExit(main())
