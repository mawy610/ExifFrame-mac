"""ExifFrame · 照片 EXIF 图框水印工具。

用法：
    python main.py                          启动图形界面
    python main.py ~/Pictures --out ~/Pictures/out    命令行批量处理（不开界面）
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app import batch, presets  # noqa: E402
from app.config import LAYOUT_PRESETS, WatermarkConfig, list_presets, load_preset  # noqa: E402
from app.errors import ExifFrameError  # noqa: E402
from app.exif_reader import PLACEHOLDERS, SUPPORTED_EXT, read_exif, scan_folder  # noqa: E402


def _collect_inputs(inputs, recursive: bool = True):
    out = []
    for p in inputs:
        if os.path.isdir(p):
            out.extend(scan_folder(p, recursive))
        elif os.path.isfile(p):
            out.append(p)
        else:
            print(f"  ! 跳过不存在的路径：{p}")
    # 去重保序
    seen, uniq = set(), []
    for p in out:
        rp = os.path.abspath(p)
        if rp not in seen:
            seen.add(rp)
            uniq.append(rp)
    return uniq


def _positive_int(text: str) -> int:
    """--jobs 取值：必须是 ≥1 的整数（argparse 以退出码 2 报错）。"""
    try:
        value = int(text)
    except (TypeError, ValueError):
        raise argparse.ArgumentTypeError("必须是 ≥1 的整数") from None
    if value < 1:
        raise argparse.ArgumentTypeError("必须是 ≥1 的整数")
    return value


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="ExifFrame",
        description="批量读取照片 EXIF 并生成图框水印",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""示例：
  python main.py                                            启动界面
  python main.py ~/Pictures --out ~/Pictures/out --jobs 4   批量处理（4 线程；省略 --jobs 为自动并发）
  python main.py a.jpg b.jpg --template "{camera}\\n{triangle}" --mode overlay --geo
  python main.py --preset-import preset.json --name 我的预设  导入预设
  python main.py --preset-export 我的预设 --file ~/Desktop/p.json
  python main.py --presets                                  列出已保存的预设
  python main.py --placeholders                             列出模板可用字段
""",
    )
    p.add_argument("inputs", nargs="*", help="照片文件或文件夹")
    p.add_argument("--out", default="", help="输出目录（默认：源目录下的 _watermarked）")
    p.add_argument("--preset", default="", help="使用已保存的预设配置")
    p.add_argument("--template", default="", help="水印模板，一行一条，| 分左右两栏")
    p.add_argument("--mode", choices=["frame", "overlay"], help="留白画框 / 图上叠加")
    p.add_argument("--format", dest="fmt", choices=["jpeg", "png", "webp", "keep"], help="输出格式")
    p.add_argument("--quality", type=int, help="画质 1-100")
    p.add_argument("--max-edge", type=int, help="长边限制，0=保持原图")
    p.add_argument("--suffix", help="文件名后缀")
    p.add_argument("--border-color", help="边框颜色，如 #FFFFFF")
    p.add_argument("--text-color", help="文字颜色，如 #1A1A1A")
    p.add_argument("--overlay-pos", choices=["bl", "br", "bc", "tl", "tr", "tc"], help="叠加位置")
    p.add_argument("--location", help='地点覆盖，如 "玉龙拉措 · 雀儿山"（填了就不再联网解析 GPS）')
    p.add_argument("--stack", help='堆栈信息，如 "15s×30"，供模板里的 {stack} 使用')
    p.add_argument("--geo", action="store_true", help="联网把 GPS 解析成地名")
    p.add_argument("--no-keep-exif", action="store_true", help="输出文件不保留原始 EXIF")
    p.add_argument("--overwrite", action="store_true", help="覆盖同名输出文件")
    p.add_argument("--no-recursive", action="store_true", help="文件夹只扫一层")
    p.add_argument("--dry-run", action="store_true", help="只列出会处理的照片，不写文件")
    p.add_argument("--jobs", type=_positive_int, default=None, help="并行导出的线程数（默认=CPU 核数）")
    p.add_argument("--preset-import", metavar="FILE", default="", help="从 JSON 文件导入预设后退出")
    p.add_argument("--name", default="", help="导入预设时使用的新名字（仅配合 --preset-import）")
    p.add_argument("--preset-export", metavar="NAME", default="", help="导出预设到 --file 指定文件后退出")
    p.add_argument("--file", default="", help="导出预设的目标文件路径（配合 --preset-export）")
    p.add_argument("--preset-rename", nargs=2, metavar=("OLD", "NEW"), default=None, help="重命名预设后退出")
    p.add_argument("--preset-save", metavar="NAME", default="", help="把当前配置保存为预设后退出")
    p.add_argument("--force", action="store_true", help="覆盖已存在的预设（配合导入/保存）")
    p.add_argument("--placeholders", action="store_true", help="列出模板可用字段后退出")
    p.add_argument("--presets", action="store_true", help="列出已保存的预设后退出")
    p.add_argument("--selftest", action="store_true",
                   help="环境自检（依赖/字体/渲染/界面/读写），结果写入 selftest.txt")
    return p


def _build_cfg(args) -> WatermarkConfig:
    """预设（可选）+ 全部 CLI 覆盖项；导出与 --preset-save 共用。"""
    cfg = load_preset(args.preset) if args.preset else WatermarkConfig()
    if args.template:
        cfg.template = args.template.replace("\\n", "\n")
    if args.mode:
        cfg.mode = args.mode
    if args.fmt:
        cfg.out_format = args.fmt
    if args.quality:
        cfg.jpeg_quality = args.quality
    if args.max_edge is not None:
        cfg.max_long_edge = args.max_edge
    if args.suffix is not None:
        cfg.suffix = args.suffix
    if args.border_color:
        cfg.border_color = args.border_color
    if args.text_color:
        cfg.text_color = args.text_color
    if args.overlay_pos:
        cfg.overlay_pos = args.overlay_pos
    if args.location is not None:
        cfg.location_override = args.location
    if args.stack is not None:
        cfg.stack = args.stack
    if args.geo:
        cfg.parse_location_online = True
    if args.no_keep_exif:
        cfg.keep_exif = False
    return cfg


def _run_preset_action(args, parser: argparse.ArgumentParser):
    """执行预设管理命令；没有此类命令时返回 None。成功 0 / 失败 1。"""
    if args.name and not args.preset_import:
        parser.error("--name 只能与 --preset-import 一起使用")
    if args.preset_export and not args.file:
        parser.error("--preset-export 需要 --file 指定导出路径")
    if not (args.preset_import or args.preset_export or args.preset_rename or args.preset_save):
        return None
    try:
        if args.preset_import:
            path = presets.import_preset_file(args.preset_import, args.name or None,
                                              overwrite=args.force)
            verb = "导入"
        elif args.preset_export:
            path, verb = presets.export_preset_file(args.preset_export, args.file), "导出"
        elif args.preset_rename:
            path, verb = presets.rename_preset(*args.preset_rename), "重命名"
        else:
            path = presets.save_preset(args.preset_save, _build_cfg(args), overwrite=args.force)
            verb = "保存"
        print(f"已{verb}预设：{path}")
    except (ExifFrameError, OSError) as e:
        print(f"错误：{e}")
        return 1
    return 0


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.selftest:
        from app.config import APP_DIR
        from tools.self_test import run_self_test

        code = run_self_test()
        print(f"\n自检报告已写入：{os.path.join(APP_DIR, 'selftest.txt')}")
        return code

    if args.placeholders:
        print("模板可用字段（大小写敏感，用花括号包住）：\n")
        for name, desc, _fn in PLACEHOLDERS:
            print(f"  {name:18s} {desc}")
        print("\n提示：字段取不到值时，会连同它前后的分隔符一起省略；整行都空则隐藏该行。")
        print("      用 | 分隔的一行会排成左右两栏（左贴左、右贴右）。")
        print("      需要不带单位的数字用 {iso_short} / {shutter_no_unit}。")
        return 0

    if args.presets:
        names = list_presets()
        if not names:
            print("还没有保存过预设。在图形界面里配好样式后点「保存预设」即可。")
        for n in names:
            print(" ", n)
        return 0

    # 预设管理命令优先于 GUI 启动，且都不要求输入照片。
    preset_code = _run_preset_action(args, parser)
    if preset_code is not None:
        return preset_code

    # 无输入参数 -> 启动图形界面
    if not args.inputs:
        if args.preset or args.template:
            print("没有指定要处理的照片。用 --help 查看用法。")
            return 2
        try:
            from app.gui import run
        except Exception as e:
            print(f"界面启动失败：{e}\n（如果缺少依赖，请执行：pip install PySide6-Essentials pillow exifread requests）")
            return 1
        return run()

    try:
        cfg = _build_cfg(args)
    except (ExifFrameError, OSError) as e:
        print(f"错误：{e}")
        return 1
    cfg.overwrite = args.overwrite or cfg.overwrite
    cfg.out_dir = args.out or cfg.out_dir

    files = _collect_inputs(args.inputs, recursive=not args.no_recursive)
    if not files:
        print("没有找到可处理的照片。")
        return 2

    print(f"共 {len(files)} 张待处理\n模式：{'图上叠加' if cfg.mode == 'overlay' else '留白画框'}   "
          f"格式：{cfg.out_format}   并发：{args.jobs or '自动'}   "
          f"输出：{cfg.out_dir or '源目录/_watermarked'}")
    if args.dry_run:
        for f in files:
            print("  ", f)
        return 0

    print("正在读取 EXIF…")
    infos = [read_exif(f) for f in files]
    bad = [i for i in infos if not i.ok]
    if bad:
        for i in bad[:10]:
            print(f"  ! {i.filename}: {i.error[:90]}")
    print("开始渲染…")

    last = [-1]
    def on_prog(done: int, total: int, path: str, msg: str) -> None:
        if total and (done != last[0]):
            last[0] = done
            pct = int(done * 100 / total)
            bar = "#" * (pct // 3)
            print(f"\r  [{bar:<33}] {pct:3d}%  {msg}   ", end="", flush=True)

    stats = batch.export_many(infos, cfg, on_progress=on_prog, jobs=args.jobs)
    print()
    ok, fails = stats["ok"], stats["failed"]
    print(f"完成：成功 {ok} 张，失败 {len(fails)} 张，用时 {stats['seconds']:.1f} 秒")
    if fails:
        print("\n失败明细：")
        for p, e in fails:
            print(f"  ! {os.path.basename(p)}：{e[:120]}")
        return 1
    if stats["outputs"]:
        print(f"输出目录示例：{os.path.dirname(stats['outputs'][0])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
