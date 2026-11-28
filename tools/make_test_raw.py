"""手工构造一张**合法的 DNG**（Adobe 数字负片），用于验证 RAW 读取链路。

为什么要自己造：公网上能拿到的 RAW 样片（raw.pixls.us / libraw.org / GitHub）
在当前网络环境下都取不到，而 DNG 本质是 TIFF，可以由我们完全控制里面的
EXIF，正好把厂商、机型、镜头型号、拍摄时间、GPS 都写进去做端到端验证。

用法: python tools/make_test_raw.py [输出路径]
"""
from __future__ import annotations

import os
import struct
import sys

# TIFF 字段类型
BYTE, ASCII, SHORT, LONG, RATIONAL, SRATIONAL = 1, 2, 3, 4, 5, 10
TYPE_SIZE = {BYTE: 1, ASCII: 1, SHORT: 2, LONG: 4, RATIONAL: 8, SRATIONAL: 8}


class TiffBuilder:
    """极简 TIFF 写入器：够用就好，只支持我们需要的字段类型。"""

    def __init__(self) -> None:
        self.entries: list[tuple[int, int, int, bytes]] = []

    def add(self, tag: int, typ: int, values) -> "TiffBuilder":
        if typ == ASCII:
            if isinstance(values, str):
                values = values.encode("ascii", "replace")
            raw = bytes(values)
            if not raw.endswith(b"\x00"):
                raw += b"\x00"
            count = len(raw)
        else:
            data = []
            for v in values:
                if typ == SHORT:
                    data.append(struct.pack("<H", int(v)))
                elif typ == LONG:
                    data.append(struct.pack("<I", int(v)))
                elif typ == BYTE:
                    data.append(struct.pack("<B", int(v)))
                elif typ == RATIONAL:
                    num, den = v
                    data.append(struct.pack("<II", int(num), int(den)))
                elif typ == SRATIONAL:
                    num, den = v
                    data.append(struct.pack("<ii", int(num), int(den)))
                else:
                    raise ValueError(f"不支持的类型 {typ}")
            raw = b"".join(data)
            count = len(values)
        self.entries.append((tag, typ, count, raw))
        return self

    def build(self, base_offset: int, next_ifd: int = 0) -> bytes:
        """生成一个 IFD 块；返回的字节串需放在文件 base_offset 处。
        返回 (ifd_bytes, 需要回填的偏移表)。"""
        entries = sorted(self.entries, key=lambda e: e[0])
        n = len(entries)
        head_size = 2 + 12 * n + 4
        # 先算好外部数据的落点
        body = bytearray()
        blob_offsets = []
        for tag, typ, count, raw in entries:
            if len(raw) <= 4:
                blob_offsets.append(None)
            else:
                blob_offsets.append(base_offset + head_size + len(body))
                body += raw
                if len(body) % 2:
                    body += b"\x00"
        out = bytearray(struct.pack("<H", n))
        for (tag, typ, count, raw), off in zip(entries, blob_offsets):
            out += struct.pack("<HHI", tag, typ, count)
            if off is None:
                out += raw + b"\x00" * (4 - len(raw))
            else:
                out += struct.pack("<I", off)
        out += struct.pack("<I", next_ifd)
        return bytes(out + body)


def build_dng(path: str, width: int = 512, height: int = 342) -> None:
    """造一张包含完整 EXIF 的小 DNG。"""
    # ---- CFA 像素数据：带一点渐变和圆形亮斑，方便看出确实解码出了图
    cx, cy = width * 0.5, height * 0.42
    r2 = (min(width, height) * 0.28) ** 2
    rows = []
    for y in range(height):
        row = bytearray()
        for x in range(width):
            dx, dy = x - cx, y - cy
            d2 = dx * dx + dy * dy
            base = 1200 + int(9000 * (y / height))          # 竖向渐变
            if d2 < r2:                                      # 中间亮斑
                base += int(30000 * (1 - d2 / r2))
            # RGGB：偶数行 (R,G)，奇数行 (G,B)
            if (y % 2) == 0:
                v = base if (x % 2) == 0 else int(base * 0.9)
            else:
                v = int(base * 0.85) if (x % 2) == 0 else int(base * 0.7)
            row += struct.pack("<H", max(0, min(65535, v)))
        rows.append(bytes(row))
    # 按条带存储：每条 64 行
    strip_rows = 64
    strips, counts = [], []
    for i in range(0, height, strip_rows):
        chunk = b"".join(rows[i:i + strip_rows])
        strips.append(chunk)
        counts.append(len(chunk))

    header_size = 8
    ifd0_size = 2 + 12 * 34 + 4 + 512          # 估个够大的空位，下面再精确对齐
    exif_offset = header_size + 4096           # IFD0 之后放 Exif IFD
    gps_offset = exif_offset + 1024
    data_offset = gps_offset + 512

    # ---- Exif 子 IFD
    exif = TiffBuilder()
    exif.add(0x829A, RATIONAL, [(1, 800)])                 # ExposureTime 1/800
    exif.add(0x829D, RATIONAL, [(63, 10)])                 # FNumber f/6.3
    exif.add(0x8822, SHORT, [1])                           # ExposureProgram 手动
    exif.add(0x8827, SHORT, [160])                         # ISOSpeedRatings 160
    exif.add(0x9003, ASCII, "2026:09:28 21:14:07")         # DateTimeOriginal
    exif.add(0x9201, SRATIONAL, [(98, 10)])                # ShutterSpeedValue(APEX)≈1/800
    exif.add(0x9202, RATIONAL, [(53, 10)])                 # ApertureValue(APEX)≈f/6.3
    exif.add(0x9204, SRATIONAL, [(0, 1)])                  # ExposureBiasValue
    exif.add(0x9207, SHORT, [5])                           # MeteringMode 评价测光
    exif.add(0x9209, SHORT, [16])                          # Flash 未使用
    exif.add(0x920A, RATIONAL, [(600, 1)])                 # FocalLength 600mm
    exif.add(0xA002, LONG, [width])
    exif.add(0xA003, LONG, [height])
    exif.add(0xA405, SHORT, [600])                         # FocalLengthIn35mmFilm
    exif.add(0xA432, RATIONAL, [(200, 1), (600, 1), (56, 10), (63, 10)])  # LensSpecification
    exif.add(0xA433, ASCII, "SONY")                        # LensMake
    exif.add(0xA434, ASCII, "FE 200-600mm F5.6-6.3 G OSS")  # LensModel ← 关键
    exif_bytes = exif.build(exif_offset)

    # ---- GPS 子 IFD（写上海坐标，用来验证 {location}/{gps}）
    gps = TiffBuilder()
    gps.add(0x0000, BYTE, [2, 3, 0, 0])                    # GPSVersionID
    gps.add(0x0001, ASCII, "N")
    gps.add(0x0002, RATIONAL, [(31, 1), (13, 1), (4940, 100)])
    gps.add(0x0003, ASCII, "E")
    gps.add(0x0004, RATIONAL, [(121, 1), (28, 1), (2532, 100)])
    gps.add(0x0005, BYTE, [0])
    gps.add(0x0006, RATIONAL, [(120, 10)])
    gps_bytes = gps.build(gps_offset)

    # ---- IFD0
    ifd0 = TiffBuilder()
    ifd0.add(0x0100, LONG, [width])                        # ImageWidth
    ifd0.add(0x0101, LONG, [height])                       # ImageLength
    ifd0.add(0x0102, SHORT, [16])                          # BitsPerSample
    ifd0.add(0x0103, SHORT, [1])                           # Compression 无压缩
    ifd0.add(0x0106, SHORT, [32803])                       # PhotometricInterpretation = CFA
    ifd0.add(0x010E, ASCII, "Synthetic DNG for ExifFrame test")  # ImageDescription
    ifd0.add(0x010F, ASCII, "SONY")                        # Make
    ifd0.add(0x0110, ASCII, "ILCE-7RM5")                   # Model
    ifd0.add(0x0111, LONG, [data_offset])                  # StripOffsets
    ifd0.add(0x0112, SHORT, [1])                           # Orientation
    ifd0.add(0x0115, SHORT, [1])                           # SamplesPerPixel
    ifd0.add(0x0116, LONG, [strip_rows])                   # RowsPerStrip
    ifd0.add(0x0117, LONG, counts)                         # StripByteCounts
    ifd0.add(0x011C, SHORT, [1])                           # PlanarConfiguration
    ifd0.add(0x0131, ASCII, "ExifFrame Test Rig")          # Software
    ifd0.add(0x0132, ASCII, "2026:09:28 21:14:07")         # DateTime
    ifd0.add(0x013B, ASCII, "Chen Mo")                     # Artist
    ifd0.add(0x8298, ASCII, "Copyright 2026 Chen Mo")      # Copyright
    ifd0.add(0x8769, LONG, [exif_offset])                  # ExifIFD 指针
    ifd0.add(0x8825, LONG, [gps_offset])                   # GPSIFD 指针
    ifd0.add(0xC612, BYTE, [1, 4, 0, 0])                   # DNGVersion 1.4
    ifd0.add(0xC613, BYTE, [1, 1, 0, 0])                   # DNGBackwardVersion
    ifd0.add(0xC614, ASCII, "Synthetic DNG Camera")        # UniqueCameraModel
    ifd0.add(0xC621, SRATIONAL, [(17100, 10000), (-4200, 10000), (-1300, 10000),
                                 (-5100, 10000), (12800, 10000), (2200, 10000),
                                 (-800, 10000), (1700, 10000), (7300, 10000)])  # ColorMatrix1
    ifd0.add(0xC628, RATIONAL, [(5, 10), (10, 10), (7, 10)])  # AsShotNeutral
    ifd0.add(0xC61A, RATIONAL, [(0, 1), (0, 1), (0, 1), (0, 1)])  # BlackLevel
    ifd0.add(0xC61D, LONG, [65535])                        # WhiteLevel
    ifd0.add(0xC61F, LONG, [0, 0])                         # DefaultCropOrigin
    ifd0.add(0xC620, LONG, [width, height])                # DefaultCropSize
    ifd0.add(0xC62A, SHORT, [1, 1])                        # BlackLevelRepeatDim
    ifd0.add(0xC640, SHORT, [2, 2])                        # CFAPlaneColor
    ifd0.add(0x828D, SHORT, [2, 2])                        # CFARepeatPatternDim
    ifd0.add(0x828E, BYTE, [0, 1, 1, 2])                   # CFAPattern RGGB
    ifd0.add(0xC61E, SHORT, [1])                           # CFALayout
    ifd0.add(0xC654, SHORT, [0])                           # ... 占位保持 34 项以内
    ifd0_bytes = ifd0.build(header_size, next_ifd=0)

    out = bytearray()
    out += b"II" + struct.pack("<HI", 42, header_size)
    # IFD0 必须紧跟在 header 后，其余块按预估偏移放置
    out += ifd0_bytes
    out += b"\x00" * (exif_offset - len(out))
    out += exif_bytes
    out += b"\x00" * (gps_offset - len(out))
    out += gps_bytes
    out += b"\x00" * (data_offset - len(out))
    for s in strips:
        out += s

    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "wb") as f:
        f.write(bytes(out))
    print(f"  已生成 {path}  ({len(out) // 1024} KB, {width}x{height})")


def main() -> None:
    dst = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "testdata", "raw", "08_synthetic_sony.dng")
    build_dng(dst)


if __name__ == "__main__":
    main()
