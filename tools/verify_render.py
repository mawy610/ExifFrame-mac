"""渲染引擎自检：解析 EXIF + 输出多套排版预览图。"""
from __future__ import annotations

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PIL import Image  # noqa: E402

from app.config import WatermarkConfig, render_template, resolve_template_line
from app.exif_reader import SUPPORTED_EXT, read_exif
from app.renderer import render_preview

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(HERE, "testdata")
OUT = os.path.join(HERE, "testoutput")


def main() -> None:
    os.makedirs(OUT, exist_ok=True)
    files = sorted(f for f in os.listdir(SRC) if os.path.splitext(f)[1].lower() in SUPPORTED_EXT)

    print("=" * 78)
    print("EXIF 解析结果")
    print("=" * 78)
    for f in files:
        info = read_exif(os.path.join(SRC, f))
        print(f"\n[{f}]  ok={info.ok} err={info.error[:60]}")
        print(f"  camera={info.camera!r}  lens={info.lens!r}")
        print(f"  aperture={info.aperture_text!r} shutter={info.shutter_text!r} "
              f"iso={info.iso_text!r} focal={info.focal_text!r}/{info.focal35_text!r} ev={info.ev_text!r}")
        print(f"  datetime={info.datetime_text!r} gps={info.gps!r} gps_dms={info.gps_text!r}")
        print(f"  artist={info.artist!r}  size={info.width}x{info.height}")
        if not info.ok:
            print(f"  !! tags={list(info.tags)[:8]}")

    print("\n" + "=" * 78)
    print("镜头字段回归守卫（LensSpecification 不是型号名，绝不能进 lens）")
    print("=" * 78)
    bad_lens = []
    for f in files:
        info = read_exif(os.path.join(SRC, f))
        if info.lens.startswith("[") or info.lens.startswith("("):
            bad_lens.append((f, info.lens))
        print(f"  {f:26s} lens={info.lens!r:46s}\n"
              f"  {'':26s} spec={info.lens_spec!r:26s} 展示用={info.lens_text!r}")
    print(f"  {'✓ 干净' if not bad_lens else '✗ 被污染: ' + str(bad_lens)}")

    # 高位深回归守卫
    print("\n" + "=" * 78)
    print("高位深回归守卫（16 位源曾被 convert() 截断成纯白）")
    print("=" * 78)
    p16 = os.path.join(SRC, "09_16bit_grayscale.png")
    if not os.path.isfile(p16):
        print("  · 找不到 16 位样片，跳过（先跑 tools/make_test_photos.py）")
    else:
        from PIL import ImageStat

        from app.renderer import render

        i16 = read_exif(p16)
        out, err = render(i16, WatermarkConfig())
        if out is None:
            print(f"  ✗ 渲染失败：{err[:100]}")
        else:
            mean = ImageStat.Stat(out.convert("L")).mean[0]
            good = 20 < mean < 250
            print(f"  源模式 {Image.open(p16).mode} -> 输出亮度均值 {mean:.1f}"
                  f"  -> {'✓ 正常' if good else '✗ 疑似全白/全黑，标签：'}")
            edges = ImageStat.Stat(out.convert("L")).stddev[0]
            print(f"  亮度标准差 {edges:.1f}（过低说明画面是一片死白）")

    print("\n" + "=" * 78)
    print("模板空值清理自检")
    print("=" * 78)
    f = {"{camera}": "SONY ILCE-7M4", "{lens}": "", "{aperture}": "f/2.8",
         "{shutter}": "1/250s", "{iso}": "ISO 400", "{focal}": "", "{datetime}": "2026.09.21 07:12",
         "{location}": "", "{artist}": ""}
    for t in ["{camera} · {lens}", "{aperture} · {shutter} · {iso} · {focal}",
              "{datetime} · {location}", "{camera} | {lens}", "{location} | {artist}",
              "{camera} {lens} {aperture}"]:
        print(f"  {t:45s} -> {resolve_template_line(t, f)!r}")

    print("\n" + "=" * 78)
    print("排版渲染")
    print("=" * 78)
    configs = [
        ("A_经典白框双栏", WatermarkConfig()),
        ("B_黑框居中", WatermarkConfig(border_color="#111111", text_color="#F2F2F2",
                                        text_align="center", two_col_align=False,
                                        template="{camera}\n{aperture} · {shutter} · {iso}\n{datetime}")),
        ("C_米色三行左对齐", WatermarkConfig(border_color="#F5F1E8", text_color="#2B2B2B",
                                              mode="frame", template="{camera} · {lens}\n{aperture} · {shutter} · {iso} · {focal}\n{datetime} · {location}")),
        ("D_图上叠加右下", WatermarkConfig(mode="overlay", overlay_pos="br", text_color="#FFFFFF",
                                            overlay_bg=True, overlay_bg_alpha=110,
                                            template="{camera} | {lens}\n{aperture} · {shutter} · {iso} | {datetime}")),
        ("E_图上叠加圆角投影", WatermarkConfig(mode="overlay", overlay_pos="bl", text_color="#FFFFFF",
                                                overlay_bg=False, rounded=48, shadow=True,
                                                template="{camera}\n{aperture} · {shutter} · {iso} · {focal}")),
        ("F_大字号窄框", WatermarkConfig(border_px=0, font_size_px=0, title_scale=1.5,
                                          border_color="#FAFAFA")),
    ]
    for name, cfg in configs:
        t0 = time.time()
        n = 0
        for f in files:
            info = read_exif(os.path.join(SRC, f))
            img, err = render_preview(info, cfg, max_edge=1100)
            if img is None:
                print(f"  ✗ {name} / {f}: {err[:120]}")
                continue
            dst = os.path.join(OUT, f"{name}__{os.path.splitext(f)[0]}.jpg")
            img.save(dst, "JPEG", quality=86)
            n += 1
        print(f"  ✓ {name:20s} {n} 张  用时 {time.time() - t0:.2f}s")

    # 极长镜头名 + 全空 EXIF 的极限情况
    print("\n" + "=" * 78)
    print("极限情况")
    print("=" * 78)
    info = read_exif(os.path.join(SRC, files[0]))
    info.lens = "TAMRON 150-600mm F/5-6.3 Di VC USD G2 A022 超长镜头型号测试" * 2
    for name, cfg in [("G_超长文本", WatermarkConfig()), ("H_超长文本_叠加", WatermarkConfig(mode="overlay", text_color="#FFFFFF"))]:
        img, err = render_preview(info, cfg, max_edge=1100)
        print(f"  {name}: {'ok ' + str(img.size) if img else 'FAIL ' + err[:100]}")
        if img:
            img.save(os.path.join(OUT, f"{name}.jpg"), "JPEG", quality=86)

    bare = read_exif(os.path.join(SRC, "05_phone_noexif.jpg"))
    img, err = render_preview(bare, WatermarkConfig(), max_edge=1100)
    print(f"  I_无EXIF照片: {'ok ' + str(img.size) if img else 'FAIL ' + err[:100]}")
    if img:
        img.save(os.path.join(OUT, "I_无EXIF.jpg"), "JPEG", quality=86)

    print(f"\n预览输出目录: {OUT}")


if __name__ == "__main__":
    main()
