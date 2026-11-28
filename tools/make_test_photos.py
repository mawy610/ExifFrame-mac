"""生成带完整 EXIF 的测试样片，用于验证水印渲染。

用法: python tools/make_test_photos.py [输出目录]
"""
from __future__ import annotations

import os
import sys

import piexif
from PIL import Image, ImageDraw, ImageFilter

OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "testdata")


def _gradient(w: int, h: int, c1, c2, angle: str = "diag") -> Image.Image:
    """先画 48x48 的小渐变再放大，避免逐像素绘制上千万像素。"""
    n = 48
    small = Image.new("RGB", (n, n))
    px = small.load()
    for y in range(n):
        for x in range(n):
            if angle == "diag":
                t = (x / n + y / n) / 2
            elif angle == "v":
                t = y / n
            else:
                t = x / n
            px[x, y] = (int(c1[0] + (c2[0] - c1[0]) * t),
                        int(c1[1] + (c2[1] - c1[1]) * t),
                        int(c1[2] + (c2[2] - c1[2]) * t))
    return small.resize((w, h), Image.BICUBIC)


def _scene(kind: str, w: int, h: int) -> Image.Image:
    palettes = {
        "portrait": ((38, 26, 32), (196, 148, 120), "diag"),
        "landscape": ((18, 42, 66), (232, 168, 96), "diag"),
        "street": ((20, 22, 28), (140, 150, 165), "v"),
        "macro": ((24, 48, 32), (168, 208, 120), "diag"),
        "night": ((6, 6, 10), (26, 26, 34), "v"),
    }
    c1, c2, ang = palettes.get(kind, palettes["landscape"])
    img = _gradient(w, h, c1, c2, ang).filter(ImageFilter.GaussianBlur(12))
    d = ImageDraw.Draw(img, "RGBA")
    # 画点几何形体，方便肉眼判断构图与边框
    for i in range(7):
        x = int(w * (0.1 + 0.12 * i))
        y = int(h * (0.25 + 0.08 * (i % 4)))
        r = int(min(w, h) * (0.05 + 0.03 * (i % 3)))
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, 28 + 14 * i))
    d.rectangle([int(w * 0.06), int(h * 0.06), int(w * 0.94), int(h * 0.94)],
                outline=(255, 255, 255, 90), width=max(2, min(w, h) // 300))
    d.text((int(w * 0.08), int(h * 0.5)), f"{kind}  {w}x{h}", fill=(255, 255, 255, 200))
    return img


def _dms(v: float) -> tuple:
    d = int(abs(v))
    m = int((abs(v) - d) * 60)
    s = int(round((abs(v) - d - m / 60) * 3600 * 100))
    return ((d, 1), (m, 1), (s, 100))


def build_exif(make: str, model: str, lens: str, fnum: float, shutter, iso: int,
               focal: float, focal35: int, dt: str, gps=None, artist: str = "",
               ev: float = 0.0, flash: int = 16, software: str = "ExifFrame Test Rig") -> bytes:
    zeroth = {
        piexif.ImageIFD.Make: make.encode(),
        piexif.ImageIFD.Model: model.encode(),
        piexif.ImageIFD.Software: software.encode(),
        piexif.ImageIFD.Orientation: 1,
    }
    if artist:
        zeroth[piexif.ImageIFD.Artist] = artist.encode()
        zeroth[piexif.ImageIFD.Copyright] = f"© {artist}".encode()
    exif = {
        piexif.ExifIFD.DateTimeOriginal: dt.encode(),
        piexif.ExifIFD.DateTimeDigitized: dt.encode(),
        piexif.ExifIFD.FNumber: (int(round(fnum * 10)), 10),
        piexif.ExifIFD.ExposureTime: shutter,
        piexif.ExifIFD.ISOSpeedRatings: int(iso),
        piexif.ExifIFD.FocalLength: (int(round(focal * 10)), 10),
        piexif.ExifIFD.FocalLengthIn35mmFilm: int(focal35),
        piexif.ExifIFD.LensModel: lens.encode(),
        piexif.ExifIFD.LensMake: make.encode(),
        piexif.ExifIFD.ExposureBiasValue: (int(round(ev * 10)), 10),
        piexif.ExifIFD.Flash: int(flash),
        piexif.ExifIFD.MeteringMode: 5,
        piexif.ExifIFD.ExposureProgram: 3,
        piexif.ExifIFD.WhiteBalance: 0,
    }
    gps_ifd = {}
    if gps:
        lat, lon, alt = gps
        gps_ifd = {
            piexif.GPSIFD.GPSLatitudeRef: b"N" if lat >= 0 else b"S",
            piexif.GPSIFD.GPSLatitude: _dms(lat),
            piexif.GPSIFD.GPSLongitudeRef: b"E" if lon >= 0 else b"W",
            piexif.GPSIFD.GPSLongitude: _dms(lon),
            piexif.GPSIFD.GPSAltitudeRef: 0,
            piexif.GPSIFD.GPSAltitude: (int(alt * 10), 10),
        }
    return piexif.dump({"0th": zeroth, "Exif": exif, "GPS": gps_ifd, "1st": {}, "thumbnail": None})


def build_exif_stripped(lens_spec=(200, 600, 5.6, 6.3), fnum=6.3, shutter=(1, 800),
                        iso=160, focal=600, focal35=600, subsec="309") -> bytes:
    """模拟"经微信/QQ 转发压缩后"的 EXIF：厂商、机型、镜头型号、拍摄时间、GPS 全被抹掉，
    只剩曝光参数和 LensSpecification，还留着 OffsetTime / SubSecTime 这些卫星标签。

    这是最容易被误判成"工具坏了"的情况，专门固化成一个样片做回归。
    """
    def _rat(x: float):
        return (int(round(x * 100)), 100)

    exif = {
        piexif.ExifIFD.FNumber: _rat(fnum),
        piexif.ExifIFD.ExposureTime: shutter,
        piexif.ExifIFD.ISOSpeedRatings: int(iso),
        piexif.ExifIFD.FocalLength: (int(focal), 1),
        piexif.ExifIFD.FocalLengthIn35mmFilm: int(focal35),
        piexif.ExifIFD.LensSpecification: tuple(_rat(v) for v in lens_spec),
        piexif.ExifIFD.ExposureBiasValue: (0, 1),
        piexif.ExifIFD.ExposureMode: 1,
        piexif.ExifIFD.ExposureProgram: 1,
        piexif.ExifIFD.MeteringMode: 5,
        piexif.ExifIFD.WhiteBalance: 0,
        piexif.ExifIFD.OffsetTimeOriginal: b"+08:00",
        piexif.ExifIFD.SubSecTimeOriginal: subsec.encode(),
    }
    # 0th IFD 只留尺寸相关，身份信息全部不写
    zeroth = {
        piexif.ImageIFD.XResolution: (240, 1),
        piexif.ImageIFD.YResolution: (240, 1),
        piexif.ImageIFD.ResolutionUnit: 2,
    }
    return piexif.dump({"0th": zeroth, "Exif": exif, "GPS": {}, "1st": {}, "thumbnail": None})


CASES = [
    dict(name="01_sony_landscape.jpg", kind="landscape", size=(4000, 2667),
         make="SONY", model="ILCE-7M4", lens="FE 24-70mm F2.8 GM II",
         fnum=8.0, shutter=(1, 500), iso=100, focal=35, focal35=35,
         dt="2026:09:21 07:12:44", gps=(31.2304, 121.4737, 12.0), artist="陈默"),
    dict(name="02_nikon_portrait.jpg", kind="portrait", size=(3000, 4500),
         make="NIKON CORPORATION", model="NIKON Z 6_2", lens="NIKKOR Z 85mm f/1.8 S",
         fnum=1.8, shutter=(1, 200), iso=640, focal=85, focal35=85,
         dt="2026:08:03 19:48:02", gps=(39.9042, 116.4074, 44.0), artist="陈默", ev=0.3),
    dict(name="03_fuji_street.jpg", kind="street", size=(6000, 4000),
         make="FUJIFILM", model="X-T5", lens="XF35mmF1.4 R",
         fnum=4.0, shutter=(1, 60), iso=800, focal=35, focal35=53,
         dt="2026:05:17 22:31:09", gps=None, artist="Chen Mo"),
    dict(name="04_canon_macro.jpg", kind="macro", size=(2400, 1600),
         make="Canon", model="Canon EOS R5", lens="RF100mm F2.8 L MACRO IS USM",
         fnum=11.0, shutter=(1, 160), iso=200, focal=100, focal35=100,
         dt="2026:07:02 15:20:37", gps=(-33.8688, 151.2093, 58.0), artist="CM"),
    dict(name="05_phone_noexif.jpg", kind="street", size=(4032, 3024),
         make="", model="", lens="", fnum=0, shutter=(0, 1), iso=0, focal=0, focal35=0,
         dt="", gps=None),
]


def _make_heic() -> None:
    """额外造一张 HEIC（模拟 iPhone 照片）。需要 pillow-heif，没有就跳过。"""
    try:
        import pillow_heif

        pillow_heif.register_heif_opener()
    except Exception:
        print("  · 跳过 HEIC 样片（未安装 pillow-heif）")
        return
    img = _scene("landscape", 4032, 3024)
    path = os.path.join(OUT, "06_apple_heic.heic")
    ex = build_exif(
        "Apple", "iPhone 16 Pro",
        "iPhone 16 Pro back triple camera 6.86mm f/1.78",
        1.78, (1, 120), 64, 6.86, 24, "2026:09:28 09:15:33",
        (22.5431, 114.0579, 8.0), "陈默",
    )
    img.save(path, exif=ex)
    print(f"  ✓ {'06_apple_heic.heic':26s} 4032x3024  Apple iPhone 16 Pro")


def main() -> None:
    os.makedirs(OUT, exist_ok=True)
    for c in CASES:
        img = _scene(c["kind"], *c["size"])
        path = os.path.join(OUT, c["name"])
        if c["make"]:
            ex = build_exif(c["make"], c["model"], c["lens"], c["fnum"], c["shutter"], c["iso"],
                            c["focal"], c["focal35"], c["dt"], c.get("gps"), c.get("artist", ""),
                            c.get("ev", 0.0))
            img.save(path, "JPEG", quality=88, exif=ex)
        else:
            img.save(path, "JPEG", quality=88)  # 无 EXIF，测试降级表现
        print(f"  ✓ {c['name']:26s} {c['size'][0]}x{c['size'][1]}  {c['make']} {c['model']}")
    _make_heic()

    # 转发压缩后的样本：无厂商/机型/时间，只剩曝光参数 + 镜头规格
    img = _scene("night", 1681, 1279)
    path = os.path.join(OUT, "07_stripped_superzoom.jpg")
    img.save(path, "JPEG", quality=90, exif=build_exif_stripped())
    print(f"  ✓ {'07_stripped_superzoom.jpg':26s} 1681x1279  （无厂商/机型/时间，仅镜头规格）")

    # RAW：手工构造的合法 DNG，用来覆盖 RAW 解码 + EXIF 读取整条链路
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from make_test_raw import build_dng

        build_dng(os.path.join(OUT, "08_synthetic_sony.dng"))
    except Exception as e:
        print(f"  · 跳过 DNG 样片：{e}")

    # 16 位灰度 PNG：曾经被 convert("RGB") 截断成纯白，固化成回归样片
    g = _scene("landscape", 1600, 1067).convert("L")
    img16 = Image.new("I;16", g.size)
    img16.putdata([v * 257 for v in g.getdata()])
    p16 = os.path.join(OUT, "09_16bit_grayscale.png")
    img16.save(p16)
    print(f"  ✓ {'09_16bit_grayscale.png':26s} 1600x1067  （16 位，验证不被截断成白）")

    print(f"\n样片已生成到: {OUT}")


if __name__ == "__main__":
    main()
