"""输出格式与画质诊断：逐项检验导出过程中的每一步到底动了什么。

用法: python tools/check_output_quality.py
"""
from __future__ import annotations

import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PIL import Image, ImageCms, ImageDraw  # noqa: E402

from app.batch import export_one  # noqa: E402
from app.config import WatermarkConfig  # noqa: E402
from app.exif_reader import read_exif  # noqa: E402

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = os.path.join(HERE, "testoutput", "_quality")


def jpeg_sampling_factors(path: str):
    """解析 JPEG SOF0，返回 (采样因子列表, 压缩类型)。4:4:4 => 全部 (2,2)/(1,1) 且 Y:H=V。"""
    with open(path, "rb") as f:
        data = f.read()
    i = 2
    n = len(data)
    while i < n - 1:
        if data[i] != 0xFF:
            i += 1
            continue
        marker = data[i + 1]
        if marker in (0xD8, 0xD9, 0x01) or 0xD0 <= marker <= 0xD7:
            i += 2
            continue
        seg_len = struct.unpack(">H", data[i + 2:i + 4])[0]
        if marker in (0xC0, 0xC1, 0xC2):  # SOF0/1/2
            prec = data[i + 4]
            h = struct.unpack(">H", data[i + 5:i + 7])[0]
            w = struct.unpack(">H", data[i + 7:i + 9])[0]
            ncomp = data[i + 9]
            comps = []
            for c in range(ncomp):
                o = i + 10 + c * 3
                cid = data[o]
                hv = data[o + 1]
                tq = data[o + 2]
                comps.append((cid, hv >> 4, hv & 0xF, tq))
            kind = {0xC0: "基线", 0xC1: "扩展顺序", 0xC2: "渐进式"}.get(marker, hex(marker))
            return comps, f"{kind} / {prec}bit / {w}x{h} / {ncomp}分量"
        i += 2 + seg_len
    return [], "未找到 SOF"


def describe_image(path: str, label: str) -> None:
    with Image.open(path) as im:
        icc = im.info.get("icc_profile")
        exif = im.info.get("exif")
        print(f"  {label}")
        print(f"    尺寸/模式 : {im.size[0]}x{im.size[1]} {im.mode}  位深 {im.bits if hasattr(im,'bits') else '?'}")
        print(f"    ICC profile: {'有，' + str(len(icc)) + ' 字节' if icc else '【无】'}")
        print(f"    EXIF      : {'有，' + str(len(exif)) + ' 字节' if exif else '【无】'}")
        if im.format == "JPEG":
            comps, info = jpeg_sampling_factors(path)
            # 只比较 Y/Cb/Cr 的水平与垂直采样因子（量化表 ID 不参与）
            same = len(comps) >= 3 and all(c[1:3] == comps[0][1:3] for c in comps)
            if same and comps[0][1] == 1 and comps[0][2] == 1:
                chroma = "4:4:4（无色彩抽样，最佳）"
            elif same:
                chroma = f"4:{comps[0][1]}{comps[0][2]}:{comps[0][1]}{comps[0][2]}"
            else:
                chroma = f"Y {comps[0][1]}x{comps[0][2]} / C {comps[1][1]}x{comps[1][2]}（有色度抽样）"
            print(f"    JPEG      : {info}")
            print(f"    Y/C 采样  : {[(c[1], c[2]) for c in comps]}  -> {chroma}")
        print(f"    文件大小  : {os.path.getsize(path) // 1024} KB")


def main() -> None:
    os.makedirs(TMP, exist_ok=True)
    print("=" * 74)
    print("导出管线画质诊断")
    print("=" * 74)

    # ---- 造素材
    base = Image.new("RGB", (2400, 1600))
    px = base.load()
    for y in range(1600):
        for x in range(0, 2400, 4):   # 造细密彩色条纹，压缩损失一眼可见
            c = (255 if (x // 4 + y // 4) % 2 else 0, x * 255 // 2400, y * 255 // 1600)
            for dx in range(4):
                px[x + dx, y] = c
    ImageDraw.Draw(base).rectangle([100, 100, 2300, 1500], outline=(255, 255, 255), width=6)

    srgb_icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()

    # 素材1：带 ICC 的 JPEG（模拟 AdobeRGB / Display P3 这类广色域源）
    p_icc = os.path.join(TMP, "src_with_icc.jpg")
    base.save(p_icc, "JPEG", quality=98, icc_profile=srgb_icc, subsampling=0)

    # 素材2：16 位 PNG（Pillow 不支持 RGB;16，用 16 位灰度代表高比特深度源）
    p_16 = os.path.join(TMP, "src_16bit.png")
    g = base.convert("L")
    img16 = Image.new("I;16", g.size)
    img16.putdata([v * 257 for v in g.getdata()])
    img16.save(p_16)

    # 素材3：带透明通道的 RGBA PNG
    p_rgba = os.path.join(TMP, "src_rgba.png")
    rgba = base.convert("RGBA")
    alpha = Image.new("L", base.size, 255)
    ImageDraw.Draw(alpha).ellipse([0, 0, 1200, 1600], fill=0)   # 左侧挖空
    rgba.putalpha(alpha)
    rgba.save(p_rgba)

    print("\n[1] 源文件")
    describe_image(p_icc, "带 ICC 的 JPEG 源")
    with Image.open(p_16) as im:
        print(f"  16 位素材：模式 {im.mode}  位深 {im.bits if hasattr(im,'bits') else '?'}  {im.size}")
    with Image.open(p_rgba) as im:
        print(f"  RGBA 素材：模式 {im.mode}  含透明通道")

    # ---- 默认 JPEG 输出
    print("\n[2] 默认输出（JPEG，画质 94）")
    info = read_exif(p_icc)
    cfg = WatermarkConfig(out_dir=TMP, suffix="_def", jpeg_quality=94)
    ok, dst, err = export_one(info, cfg)
    if ok:
        describe_image(dst, "输出")
    else:
        print("   失败:", err)

    # ---- 画质 92 vs 94 vs 98 体积/一致性
    print("\n[3] 不同画质下的体积（同一张图）")
    for q in (80, 90, 94, 98, 100):
        c = WatermarkConfig(out_dir=TMP, suffix=f"_q{q}", jpeg_quality=q)
        ok, d, err = export_one(info, c)
        if ok:
            print(f"    画质 {q:3d} -> {os.path.getsize(d) // 1024:6d} KB")

    # ---- PNG / WebP
    print("\n[4] 其他格式")
    for fmt, suf in (("png", "_png"), ("webp", "_webp")):
        c = WatermarkConfig(out_dir=TMP, suffix=suf, out_format=fmt, jpeg_quality=94)
        ok, d, err = export_one(info, c)
        if ok:
            describe_image(d, f"{fmt.upper()} 输出")
        else:
            print(f"    {fmt} 失败:", err)

    # ---- 原图 EXIF 是否保留
    print("\n[5] EXIF 与地点信息是否随输出带走（用带完整 EXIF 的真实样片）")
    src_path = os.path.join(HERE, "testdata", "01_sony_landscape.jpg")
    src_info = read_exif(src_path)
    for fmt, suf in (("jpeg", "_exif_jpg"), ("png", "_exif_png"), ("webp", "_exif_webp")):
        c = WatermarkConfig(out_dir=TMP, suffix=suf, out_format=fmt, jpeg_quality=94)
        ok, d, err = export_one(src_info, c)
        if not ok:
            print(f"    {fmt}: 失败 {err[:60]}")
            continue
        out_info = read_exif(d)
        with Image.open(d) as im:
            has = bool(im.info.get("exif"))
        hit = (out_info.camera == src_info.camera and out_info.lens == src_info.lens
               and out_info.iso == src_info.iso and out_info.gps == src_info.gps)
        print(f"    {fmt.upper():5s} EXIF={'有' if has else '【无】'}  "
              f"字段还原={'完整' if hit else '不完整'}  "
              f"{out_info.camera} / {out_info.lens} / {out_info.exposure_triangle}")

    # ---- 16 位 / RGBA 源
    print("\n[6] 高位深与透明通道源（16 位曾被 convert() 截断成纯白，属重点回归项）")
    for p, lbl in ((p_16, "16 位 PNG"), (p_rgba, "RGBA PNG")):
        i16 = read_exif(p)
        c = WatermarkConfig(out_dir=TMP, suffix="_bits", out_format="png")
        ok, d, err = export_one(i16, c)
        if not ok:
            print(f"    {lbl}: 失败 {err[:70]}")
            continue
        from PIL import ImageStat

        with Image.open(p) as s_im:
            src_mode, src_st = s_im.mode, ImageStat.Stat(s_im.convert("L"))
        with Image.open(d) as o_im:
            out_mode, out_st = o_im.mode, ImageStat.Stat(o_im.convert("L"))
        good = out_st.mean[0] > 20
        print(f"    {lbl:10s} 源模式 {src_mode:6s} -> 输出 {out_mode:5s}  "
              f"亮度均值 {src_st.mean[0]:6.1f} -> {out_st.mean[0]:6.1f}  "
              f"{'正常' if good else '【异常：全白/全黑】'}")

    # ---- 分辨率变化
    print("\n[7] 尺寸变化（画框会加边框，属于预期）")
    print(f"    源 4000x2667 -> 输出见上")


if __name__ == "__main__":
    main()
