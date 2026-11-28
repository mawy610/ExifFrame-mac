"""环境自检：确认依赖、字体、渲染、界面在当前环境（含打包后的 exe）里都正常。

    python main.py --selftest
结果同时打印并写入 selftest.txt（打包成 windowed exe 后没有控制台，
只能靠这个文件看结果）。
"""
from __future__ import annotations

import os
import sys
import tempfile
import traceback
from typing import List, Tuple

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)


def _report_path() -> str:
    from app.config import APP_DIR

    return os.path.join(APP_DIR, "selftest.txt")


def run_self_test(verbose: bool = True) -> int:
    lines: List[str] = []
    fails: List[str] = []

    def ok(label: str, extra: str = "") -> None:
        lines.append(f"  [通过] {label}" + (f"  {extra}" if extra else ""))

    def bad(label: str, err: str = "") -> None:
        lines.append(f"  [失败] {label}" + (f"  {err}" if err else ""))
        fails.append(label)

    lines.append("ExifFrame 环境自检")
    lines.append("=" * 60)
    lines.append(f"Python      : {sys.version.split()[0]}  ({sys.executable})")
    lines.append(f"打包运行    : {'是' if getattr(sys, 'frozen', False) else '否'}")
    lines.append(f"平台        : {sys.platform}")
    lines.append("")

    # ---- 1. 依赖
    lines.append("1. 依赖模块")
    mods: List[Tuple[str, str]] = [
        ("PIL", "Pillow"), ("exifread", "exifread"), ("piexif", "piexif"),
        ("requests", "requests"), ("PySide6", "PySide6"),
    ]
    optional = [("pillow_heif", "HEIC 支持"), ("rawpy", "RAW 解码")]
    for mod, name in mods:
        try:
            m = __import__(mod)
            ok(f"{name}", f"版本 {getattr(m, '__version__', '未知')}")
        except Exception as e:
            bad(f"{name}", str(e))
    for mod, name in optional:
        try:
            __import__(mod)
            ok(f"{name}（可选）", "已安装")
        except Exception:
            lines.append(f"  [可跳过] {name}（可选）未安装")

    # ---- 2. 字体
    lines.append("")
    lines.append("2. 字体")
    from app.config import FONT_FAMILIES, find_font_file

    for key, meta in FONT_FAMILIES.items():
        p = find_font_file(key, bold=False)
        if p:
            ok(f"{meta['label']}", os.path.basename(p))
        else:
            bad(f"{meta['label']}", "找不到字体文件")

    try:
        from PIL import ImageFont

        p = find_font_file("sans")
        f = ImageFont.truetype(p, 40)
        asc, desc = f.getmetrics()
        ok("字体可加载并取到度量", f"ascent={asc} descent={desc}")
    except Exception as e:
        bad("字体加载", str(e))

    # 分隔符字形：DIN Alternate 没有 U+00B7，靠渲染器的逐字回退补上，
    # 这里确认常用标点在每个字体族下都有字体可画（否则输出里会出现方框）。
    try:
        from PIL import ImageFont

        from app.renderer import _fallback_fonts, _has_glyph

        probe_chars = "·•—–×|/"
        missing = []
        for key in FONT_FAMILIES:
            path = find_font_file(key, bold=False)
            if not path:
                continue
            font = ImageFont.truetype(path, 40)
            covers = [getattr(x, "path", "") for x in _fallback_fonts(font, 40)]
            for ch in probe_chars:
                if not _has_glyph(path, ch) and not any(_has_glyph(c, ch) for c in covers):
                    missing.append(f"{key}:{ch}")
        if missing:
            bad("分隔符字形回退", "无字体可画 " + "、".join(missing))
        else:
            ok("分隔符字形回退", f"{probe_chars} 每个字体族都有字形")
    except Exception as e:
        bad("分隔符字形回退", str(e))

    # ---- 3. 渲染
    lines.append("")
    lines.append("3. 渲染与 EXIF（造一张带完整 EXIF 的临时照片跑全流程）")
    tmp = tempfile.mkdtemp(prefix="exifframe_selftest_")
    try:
        from PIL import Image, ImageDraw

        import piexif

        from app.exif_reader import read_exif
        from app.renderer import render

        src = os.path.join(tmp, "selftest.jpg")
        base = Image.new("RGB", (3200, 2133), (28, 44, 66))
        ImageDraw.Draw(base).rectangle([200, 200, 3000, 1933], outline=(220, 220, 220), width=8)
        exif = piexif.dump({
            "0th": {piexif.ImageIFD.Make: b"SONY", piexif.ImageIFD.Model: b"ILCE-7M4",
                    piexif.ImageIFD.Artist: "自检".encode()},
            "Exif": {piexif.ExifIFD.DateTimeOriginal: b"2026:09:28 10:00:00",
                     piexif.ExifIFD.FNumber: (28, 10), piexif.ExifIFD.ExposureTime: (1, 250),
                     piexif.ExifIFD.ISOSpeedRatings: 400, piexif.ExifIFD.FocalLength: (35, 1),
                     piexif.ExifIFD.LensModel: b"FE 24-70mm F2.8 GM II"},
            "GPS": {}, "1st": {}, "thumbnail": None,
        })
        base.save(src, "JPEG", quality=80, exif=exif)
        info = read_exif(src)
        if info.camera == "SONY ILCE-7M4" and info.lens and info.iso == 400 and info.artist == "自检":
            ok("EXIF 解析", f"{info.camera} / {info.lens} / {info.exposure_triangle} / {info.artist}")
        else:
            bad("EXIF 解析", f"camera={info.camera!r} lens={info.lens!r} iso={info.iso} artist={info.artist!r}")

        from app.config import WatermarkConfig

        out, err = render(info, WatermarkConfig())
        if out is not None and out.size[0] > 3200 and out.size[1] > 2133:
            ok("图框水印渲染", f"输出 {out.size[0]}x{out.size[1]}")
            dst = os.path.join(tmp, "out.jpg")
            from app.batch import export_one

            good, path, e2 = export_one(info, WatermarkConfig(out_dir=tmp, suffix="_t"))
            if good and os.path.isfile(path) and os.path.getsize(path) > 10000:
                r2 = read_exif(path)
                ok("批量导出并保留 EXIF", f"{os.path.getsize(path) // 1024}KB，读回 {r2.camera}")
            else:
                bad("批量导出", e2 or "输出文件缺失")
        else:
            bad("图框水印渲染", err)
    except Exception:
        bad("渲染流程", traceback.format_exc(limit=3).replace("\n", " | ")[:300])

    # ---- 3b. RAW 链路（造一张合法 DNG 真跑一遍，不再只检查"装没装"）
    lines.append("")
    lines.append("3b. RAW 链路（Pillow 解不了的格式）")
    try:
        import rawpy  # noqa: F401

        hase_rawpy = True
    except Exception:
        hase_rawpy = False
    if not hase_rawpy:
        lines.append("  [可跳过] 未装 rawpy，RAW 原图将只能读元数据、无法出水印")
    else:
        try:
            build_dng = None
            try:
                from tools.make_test_raw import build_dng  # type: ignore
            except Exception:
                try:
                    sys.path.insert(0, os.path.join(HERE, "tools"))
                    from make_test_raw import build_dng  # type: ignore
                except Exception:
                    build_dng = None
            if build_dng is None:
                lines.append("  [提示] 找不到 DNG 生成器，跳过 RAW 像素实测")
            else:
                dng = os.path.join(tmp, "selftest.dng")
                build_dng(dng, width=256, height=171)
                ri = read_exif(dng)
                if not ri.ok:
                    bad("RAW 元数据解析", ri.error or "ok=False")
                elif not (ri.make and ri.lens and ri.aperture and ri.dt and ri.gps):
                    bad("RAW 元数据解析", f"缺字段 make={ri.make!r} lens={ri.lens!r} "
                                          f"dt={ri.datetime_text!r} gps={ri.gps}")
                else:
                    ok("RAW 元数据解析", f"{ri.camera} / {ri.lens} / {ri.exposure_triangle}")
                ro, rerr = render(ri, WatermarkConfig())
                if ro is None:
                    bad("RAW 像素解码并出水印", rerr)
                else:
                    ok("RAW 像素解码并出水印", f"输出 {ro.size[0]}x{ro.size[1]}")
        except Exception:
            bad("RAW 链路", traceback.format_exc(limit=3).replace("\n", " | ")[:300])

    # ---- 4. 界面
    lines.append("")
    lines.append("4. 图形界面")
    try:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance() or QApplication([])
        from app.gui import MainWindow

        win = MainWindow()
        ok("主窗口构造")
        win.bind.push()
        win.bind.pull()
        ok("配置绑定往返")
        if win.te_template.toPlainText() == win.cfg.template:
            ok("模板编辑框同步")
        else:
            bad("模板编辑框同步", repr(win.te_template.toPlainText()[:40]))
        # 造一张图塞进列表并真渲染一次预览
        from app.exif_reader import read_exif as _re

        p = os.path.join(tmp, "selftest.jpg") if os.path.exists(os.path.join(tmp, "selftest.jpg")) else None
        if p:
            win._add_paths([p])
            win.infos[p] = _re(p)
            win.paths.append(p)
            win.listw.setCurrentRow(0)
            win.refresh_preview()
            if win._preview_pix is not None and not win._preview_pix.isNull():
                ok("预览渲染", f"{win._preview_pix.width()}x{win._preview_pix.height()}")
            else:
                bad("预览渲染", "未生成预览图")
        from PySide6.QtGui import QFontDatabase

        fams = QFontDatabase.families()
        if fams:
            ok("Qt 字体库", f"{len(fams)} 个字族")
        else:
            lines.append("  [提示] Qt 报告 0 个字族（离屏后端常见现象，真实桌面不受影响）")
        win.close()
    except Exception:
        bad("图形界面", traceback.format_exc(limit=3).replace("\n", " | ")[:300])

    # ---- 5. 读写权限
    lines.append("")
    lines.append("5. 目录读写")
    from app.config import APP_DIR, CACHE_DIR, PORTABLE, PRESET_DIR, _base_dir

    lines.append(f"  程序目录    : {_base_dir()}")
    lines.append(f"  数据目录    : {APP_DIR}"
                 + ("  （便携模式：配置跟着程序走）" if PORTABLE
                    else "  （程序目录不可写，已自动退到用户目录）"))
    for label, d in (("数据目录", APP_DIR), ("预设目录", PRESET_DIR), ("缓存目录", CACHE_DIR)):
        try:
            os.makedirs(d, exist_ok=True)
            probe = os.path.join(d, ".write_probe")
            with open(probe, "w", encoding="utf-8") as f:
                f.write("ok")
            os.remove(probe)
            ok(f"{label}可写", d)
        except Exception as e:
            bad(f"{label}可写", f"{d} -> {e}")

    # ---- 收尾
    try:
        import shutil

        shutil.rmtree(tmp, ignore_errors=True)
    except Exception:
        pass

    lines.append("")
    lines.append("=" * 60)
    lines.append("全部通过，环境正常。" if not fails else f"有 {len(fails)} 项失败：" + "；".join(fails))
    text = "\n".join(lines)

    if verbose:
        try:
            print(text)
        except Exception:
            pass
    try:
        with open(_report_path(), "w", encoding="utf-8") as f:
            f.write(text + "\n")
    except Exception:
        pass
    return 1 if fails else 0
