"""界面冒烟测试（离屏运行，不需要人盯着）。

覆盖：窗口构造 / 配置双向绑定全字段往返 / 预设读写 / 文件扫描 / 缩略图 /
     全部排版组合预览渲染 / 极端参数 / 后台导出线程。
用法: python tools/smoke_gui.py    （自动设置离屏后端）
"""
from __future__ import annotations

import dataclasses
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.config import LAYOUT_PRESETS, WatermarkConfig, list_presets, load_preset  # noqa: E402
from app.exif_reader import SUPPORTED_EXT, read_exif  # noqa: E402

FAIL = 0

# 每个字段都给一个与默认值不同的取值，用于校验绑定是否真的接通
DISTINCT = dict(
    template="{make} {model}\n{lens} | {focal35}",
    segment_sep="▪",
    datetime_format="%Y/%m/%d %H:%M",
    location_override="测试地点 · 北纬路 1 号",
    stack="15s×30",
    hide_empty_lines=False,
    fallback_filename=False,
    title_lines=2,
    mode="overlay",
    border_px=77,
    border_bottom_extra_px=66,
    border_color="#123456",
    inner_line=True,
    inner_line_color="#223344",
    inner_line_width=3,
    outer_line=True,
    outer_line_color="#334455",
    text_color="#445566",
    font_family="serif",
    title_font_family="sans",
    font_size_px=57,
    title_scale=1.75,
    title_bold=False,
    tracking_title=0.31,
    tracking_body=0.12,
    line_spacing=2.2,
    text_align="center",
    two_col_align=False,
    text_opacity=180,
    text_padding_ratio=0.9,
    overlay_pos="tc",
    overlay_margin_ratio=0.09,
    overlay_bg=False,
    overlay_bg_color="#556677",
    overlay_bg_alpha=60,
    rounded=24,
    shadow=True,
    out_dir=os.path.join(HERE, "testoutput", "smoke"),
    suffix="_smoke",
    out_format="png",
    jpeg_quality=71,
    max_long_edge=1600,
    keep_exif=False,
    overwrite=True,
    parse_location_online=False,
)


def check(cond: bool, label: str) -> bool:
    global FAIL
    print(f"  {'✓' if cond else '✗'} {label}")
    if not cond:
        FAIL += 1
    return bool(cond)


def main() -> int:
    src = os.path.join(HERE, "testdata")
    files = sorted(os.path.join(src, f) for f in os.listdir(src)
                   if os.path.splitext(f)[1].lower() in SUPPORTED_EXT)
    print(f"样片 {len(files)} 张\n")

    app = QApplication.instance() or QApplication([])
    from app.gui import QSS, ExportWorker, MainWindow

    app.setStyleSheet(QSS)

    # ---------------- 1. 构造 & 绑定
    print("[1] 窗口构造与配置绑定")
    win = MainWindow()
    win.show()
    # 用一份每个字段都非默认的配置做全字段往返校验，能一次性揪出漏绑/类型不符
    cfg2 = WatermarkConfig(**DISTINCT)
    win.cfg = cfg2
    win.bind.cfg = cfg2
    win.bind.push()
    win.bind.pull()
    bad = [f.name for f in dataclasses.fields(WatermarkConfig)
           if getattr(cfg2, f.name) != DISTINCT[f.name]]
    check(not bad, f"全字段绑定往返一致（{len(dataclasses.fields(WatermarkConfig))} 个字段）"
                   + (f"  不一致: {bad}" if bad else ""))
    check(win.te_template.toPlainText() == DISTINCT["template"], "模板编辑框已接通")
    check(win.cb_mode.currentData() == "overlay", "模式下拉已接通")

    win.cb_mode.setCurrentIndex(0)
    app.processEvents()
    check(win.cfg.mode == "frame", "下拉改动回写配置")
    win.cb_mode.setCurrentIndex(1)
    app.processEvents()
    check(win.cfg.mode == "overlay" and not win.gb_overlay.isHidden(), "切到叠加模式面板显示")
    win.cb_mode.setCurrentIndex(0)
    app.processEvents()
    check(not win.gb_frame.isHidden() and win.gb_overlay.isHidden(), "切回画框模式面板正确")

    # ---------------- 2. 预设
    print("\n[2] 预设保存 / 读取 / 删除")
    from app.config import delete_preset, save_preset

    win.cfg = WatermarkConfig()
    win.bind.cfg = win.cfg
    win.bind.push()
    win.cfg.template = "{camera} | {lens}\n{aperture} · {shutter}"
    win.cfg.border_color = "#101010"
    save_preset("冒烟测试预设", win.cfg)
    check("冒烟测试预设" in list_presets(), "预设已写入磁盘")
    got = load_preset("冒烟测试预设")
    check(got.border_color == "#101010" and got.template == win.cfg.template, "预设内容一致")
    win._refresh_preset_combo()
    i = win.preset_combo.findData("冒烟测试预设")
    check(i >= 0, "预设出现在下拉框")
    win.preset_combo.setCurrentIndex(i)
    app.processEvents()
    check(win.cfg.border_color == "#101010", "选中预设后配置已生效")
    check(win.te_template.toPlainText().startswith("{camera}"), "选中预设后界面已同步")
    win.preset_combo.setCurrentIndex(0)

    # ---------------- 3. 文件载入
    print("\n[3] 文件载入 / EXIF 扫描 / 缩略图")
    win._add_paths(files)
    loop = QEventLoop()
    if win.scan_worker:
        win.scan_worker.scanDone.connect(lambda *_: loop.quit())
        QTimer.singleShot(30000, loop.quit)
        loop.exec()
    check(win.listw.count() == len(files), f"列表项 {win.listw.count()}/{len(files)}")
    check(len(win.infos) == len(files), f"EXIF 已解析 {len(win.infos)} 张")
    thumbs = sum(1 for i in range(win.listw.count())
                 if not win.listw.item(i).icon().isNull())
    check(thumbs >= len(files) - 1, f"缩略图生成 {thumbs}/{len(files)}")
    check(win.exif_table.rowCount() > 5, f"EXIF 详情表 {win.exif_table.rowCount()} 行")
    win.listw.setCurrentRow(1)
    app.processEvents()
    check(win.exif_table.rowCount() > 5 and "NIKON" in (win.exif_table.item(2, 1).text() or ""),
          "切换选中项后 EXIF 详情跟随更新")

    # ---------------- 4. 全组合预览渲染
    print("\n[4] 全部排版预设 × 两种模式 × 全部样片")
    errors: list = []
    rendered = 0
    for label, tpl in LAYOUT_PRESETS:
        for mode in ("frame", "overlay"):
            win.cfg = WatermarkConfig(template=tpl, mode=mode, out_dir=DISTINCT["out_dir"])
            win.bind.cfg = win.cfg
            win.bind.push()
            win._preview_cache.clear()
            for i in range(len(files)):
                win.listw.setCurrentRow(i)
                win._preview_pix = None
                try:
                    win.refresh_preview()  # 直接调用，异常会正常抛出而不被 Qt 吞掉
                except Exception as e:
                    errors.append(f"{label}/{mode}/{os.path.basename(files[i])}: {e}")
                    continue
                if win._preview_pix is None or win._preview_pix.isNull():
                    errors.append(f"{label}/{mode}/{os.path.basename(files[i])}: 无预览图")
                else:
                    rendered += 1
    check(not errors, f"渲染成功 {rendered}/{rendered + len(errors)}"
                      + (f"  首个错误: {errors[0]}" if errors else ""))

    # 缓存命中路径（同一张图连续重绘不会再解码）
    win.listw.setCurrentRow(0)
    win.cfg.border_color = "#ABCDEF"
    ok_cache = True
    for _ in range(3):
        win._preview_pix = None
        try:
            win.refresh_preview()
        except Exception as e:
            ok_cache = False
            errors.append(str(e))
        if win._preview_pix is None:
            ok_cache = False
    check(ok_cache, "缓存命中时重复预览正常")

    # ---------------- 5. 极端参数
    print("\n[5] 极端参数不崩")
    extremes = [
        dict(font_size_px=4, border_px=1, line_spacing=1.0, tracking_title=0.0, tracking_body=0.0),
        dict(font_size_px=400, border_px=2000, line_spacing=3.0, text_opacity=10),
        dict(template="", border_px=0, text_align="center"),
        dict(template="{|}", two_col_align=False),
        dict(location_override="南极洲 · 极点站", title_lines=8),
        dict(mode="overlay", overlay_bg=False, rounded=0, shadow=False, overlay_pos="tc"),
        dict(mode="overlay", overlay_bg=True, rounded=400, shadow=True, overlay_pos="br"),
        dict(template="{filename} " * 40, font_size_px=0),
    ]
    bad2 = []
    for e in extremes:
        win.cfg = WatermarkConfig(**e)
        win.bind.cfg = win.cfg
        win._preview_cache.clear()
        win._preview_pix = None
        try:
            win.refresh_preview()
        except Exception as ex:
            bad2.append(f"{e} -> {ex}")
            continue
        if win._preview_pix is None:
            bad2.append(f"{e} -> 无预览图")
    check(not bad2, f"{len(extremes)} 组极端参数均渲染成功"
                    + (f"  首个: {bad2[0]}" if bad2 else ""))

    # ---------------- 6. 后台导出
    print("\n[6] 后台导出线程")
    outdir = os.path.join(HERE, "testoutput", "smoke")
    win.cfg = WatermarkConfig(out_dir=outdir, suffix="_smoke", jpeg_quality=88)
    infos = [read_exif(f) for f in files]
    res: dict = {}
    w = ExportWorker(infos, win.cfg)
    loop2 = QEventLoop()
    w.done.connect(lambda s: (res.update(s), loop2.quit()))
    QTimer.singleShot(120000, loop2.quit)
    w.start()
    loop2.exec()
    w.wait(5000)
    check(res.get("ok") == len(files), f"导出成功 {res.get('ok')}/{len(files)}")
    outs = res.get("outputs") or []
    check(bool(outs) and all(os.path.isfile(p) for p in outs), f"输出文件均存在（{len(outs)} 个）")
    check(not win.btn_cancel.isVisible(), "导出结束后取消按钮已隐藏")

    # 取消能力
    w2 = ExportWorker(infos, WatermarkConfig(out_dir=outdir, suffix="_cancel"))
    w2.cancel()
    res2: dict = {}
    loop3 = QEventLoop()
    w2.done.connect(lambda s: (res2.update(s), loop3.quit()))
    QTimer.singleShot(60000, loop3.quit)
    w2.start()
    loop3.exec()
    check(res2.get("ok") == 0, "取消后不再继续处理")

    # ---------------- 7. 主题与预览交互
    print("\n[7] 主题与预览交互")
    from app.ui.theme import build_qss

    # 回到正常配置并确保预览层有图，对比滑块才有效果
    win.cfg = WatermarkConfig(out_dir=outdir)
    win.bind.cfg = win.cfg
    win.bind.push()
    win.listw.setCurrentRow(0)
    win._preview_pix = None
    win.refresh_preview()
    app.processEvents()

    win._apply_theme("dark")
    app.processEvents()
    check(win.styleSheet() == build_qss("dark") and win.ui.theme == "dark",
          "切到深色主题：QSS 与 ui.theme 同步")

    win._apply_theme("light")
    app.processEvents()
    check(win.ui.theme == "light" and win.cb_theme.currentData() == "light",
          "切回浅色主题：下拉框同步")

    win.preview.set_zoom(0.001)
    lo = win.preview.transform().m11()
    check(abs(lo - 0.1) < 0.01, f"缩放下限钳制到 10%（{lo:.3f}）")
    win.preview.set_zoom(99)
    hi = win.preview.transform().m11()
    check(abs(hi - 8.0) < 0.05, f"缩放上限钳制到 800%（{hi:.3f}）")

    win.slider_compare.setValue(1000)
    app.processEvents()
    wide = win.preview.original_item.clipRect().width()
    win.slider_compare.setValue(0)
    app.processEvents()
    narrow = win.preview.original_item.clipRect().width()
    check(wide > 0 and narrow == 0.0,
          f"对比滑块驱动原图层裁剪（{wide:.0f}px → {narrow:.0f}px）")

    win._preview_cache.put(("__t__", 0, 0), (None, 1.0))
    win._apply_theme("dark")
    win._apply_theme("light")
    check(("__t__", 0, 0) in win._preview_cache, "主题切换不清空预览缓存")

    delete_preset("冒烟测试预设")
    check("冒烟测试预设" not in list_presets(), "测试预设已清理")

    print("\n" + "=" * 46)
    print("全部通过 ✓" if FAIL == 0 else f"有 {FAIL} 项未通过 ✗")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
