"""9 张样片的导出画质回归（REQ-004 / REQ-021，架构 §9.1）。

覆盖：
- JPEG 固定 4:4:4（无色度抽样），输出尺寸等于 render 尺寸；
- 源有 ICC 时输出保留 ICC，keep_exif=True 且源有 EXIF 时输出保留 EXIF；
- 16 位 PNG 不会被 ``convert()`` 截断成纯白/纯黑；
- overlay 模式输出尺寸等于缩放后的源尺寸。

HEIC / RAW 依赖缺失时用 ``skipTest`` 跳过并计数，不把「依赖不可用」误报成回归。
"""
from __future__ import annotations

import os
import tempfile
import time
import unittest

from PIL import Image, ImageCms, ImageDraw, ImageStat, JpegImagePlugin

from app.config import WatermarkConfig
from app.exif_reader import read_exif
from app.image_loader import load_render_image
from app.renderer import read_source_meta, render, resize_for_output, save_image

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLES_DIR = os.path.join(HERE, "testdata")
MAX_EDGE = 1600  # 统一缩到 1600 长边，构图不变而测试耗时可控

SAMPLE_NAMES = [
    "01_sony_landscape.jpg",
    "02_nikon_portrait.jpg",
    "03_fuji_street.jpg",
    "04_canon_macro.jpg",
    "05_phone_noexif.jpg",
    "06_apple_heic.heic",
    "07_stripped_superzoom.jpg",
    "08_synthetic_sony.dng",
    "09_16bit_grayscale.png",
]


class RenderQualityTest(unittest.TestCase):
    """逐张样片跑完整渲染 + 保存链路。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="exifframe_quality_")
        cls.out_dir = cls._tmp.name
        cls.skipped: list[str] = []
        cls.started = time.time()

    @classmethod
    def tearDownClass(cls) -> None:
        elapsed = time.time() - cls.started
        if cls.skipped:
            print(f"\n[render-quality] 跳过 {len(cls.skipped)} 项（解码依赖不可用）："
                  + "；".join(cls.skipped))
        else:
            print("\n[render-quality] 9 张样片全部可解码")
        print(f"[render-quality] 总耗时 {elapsed:.1f}s")
        cls._tmp.cleanup()

    # -------------------------------------------------- 工具

    def _load_scaled(self, name: str):
        """读 EXIF + 解码 + 缩放到 MAX_EDGE；依赖缺失时跳过当前子测试。"""
        path = os.path.join(SAMPLES_DIR, name)
        self.assertTrue(os.path.isfile(path), f"缺少样片 {path}")
        img, err = load_render_image(path)
        if img is None:
            self.skipped.append(f"{name}: {err[:80]}")
            self.skipTest(f"{name} 无法解码：{err[:80]}")
        return path, read_exif(path), resize_for_output(img, MAX_EDGE)

    # -------------------------------------------------- 1. JPEG 画质 / 元数据

    def test_samples_jpeg_quality_and_metadata(self) -> None:
        cfg = WatermarkConfig(out_format="jpeg", jpeg_quality=92)
        for name in SAMPLE_NAMES:
            with self.subTest(sample=name):
                path, info, src_img = self._load_scaled(name)
                rendered, err = render(info, cfg, img=src_img)
                self.assertIsNotNone(rendered, f"{name} 渲染失败：{err}")
                assert rendered is not None  # 让类型检查器安心

                dst = os.path.join(self.out_dir, os.path.splitext(name)[0] + "_q92.jpg")
                src_exif, src_icc = read_source_meta(path)
                save_image(rendered, dst, cfg, src_exif, src_icc)

                self.assertTrue(os.path.isfile(dst), f"{name} 输出不存在")
                with Image.open(dst) as out:
                    out.load()
                    self.assertEqual(out.size, rendered.size, f"{name} 输出尺寸与 render 不一致")
                    self.assertEqual(JpegImagePlugin.get_sampling(out), 0,
                                     f"{name} 不是 4:4:4（存在色度抽样）")

                    if src_icc:
                        self.assertTrue(out.info.get("icc_profile"),
                                        f"{name} 源有 ICC 但输出丢了")
                    if cfg.keep_exif and src_exif:
                        self.assertTrue(out.info.get("exif"),
                                        f"{name} 源有 EXIF 但输出丢了")

    # -------------------------------------------------- 2. 16 位亮度

    def test_16bit_png_is_not_crushed(self) -> None:
        name = "09_16bit_grayscale.png"
        path, info, src_img = self._load_scaled(name)
        cfg = WatermarkConfig(out_format="jpeg", jpeg_quality=92)
        rendered, err = render(info, cfg, img=src_img)
        self.assertIsNotNone(rendered, f"16 位样片渲染失败：{err}")
        assert rendered is not None

        mean = ImageStat.Stat(rendered.convert("L")).mean[0]
        self.assertTrue(20.0 <= mean <= 250.0,
                        f"16 位输出亮度均值 {mean:.1f} 越界（20–250），疑似被压黑/爆白")

        dst = os.path.join(self.out_dir, "09_16bit_q92.jpg")
        save_image(rendered, dst, cfg, *read_source_meta(path))
        with Image.open(dst) as out:
            out_mean = ImageStat.Stat(out.convert("L")).mean[0]
        self.assertTrue(20.0 <= out_mean <= 250.0,
                        f"落盘后的 16 位输出亮度均值 {out_mean:.1f} 越界")

    # -------------------------------------------------- 3. overlay 尺寸

    def test_overlay_output_matches_scaled_source(self) -> None:
        cfg = WatermarkConfig(mode="overlay", out_format="jpeg", jpeg_quality=92)
        for name in SAMPLE_NAMES:
            with self.subTest(sample=name):
                _path, info, src_img = self._load_scaled(name)
                rendered, err = render(info, cfg, img=src_img)
                self.assertIsNotNone(rendered, f"{name} overlay 渲染失败：{err}")
                assert rendered is not None
                self.assertEqual(rendered.size, src_img.size,
                                 f"{name} overlay 输出 {rendered.size} != 源 {src_img.size}")

    # -------------------------------------------------- 4. ICC（样片无 ICC 时用合成源）

    def test_icc_profile_preserved_from_synthetic_source(self) -> None:
        """9 张样片都没带 ICC，用合成 sRGB 源保证这条分支真的被覆盖。"""
        src = os.path.join(self.out_dir, "icc_source.jpg")
        img = Image.new("RGB", (800, 600), (110, 90, 70))
        draw = ImageDraw.Draw(img)
        for i in range(0, 800, 80):
            draw.rectangle([i, 0, i + 40, 600], fill=(200, 160, 120))
        icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
        img.save(src, "JPEG", quality=95, icc_profile=icc)

        info = read_exif(src)
        loaded, err = load_render_image(src)
        self.assertIsNotNone(loaded, err)
        assert loaded is not None
        cfg = WatermarkConfig(out_format="jpeg", jpeg_quality=92)
        rendered, rerr = render(info, cfg, img=resize_for_output(loaded, MAX_EDGE))
        self.assertIsNotNone(rendered, rerr)
        assert rendered is not None

        dst = os.path.join(self.out_dir, "icc_source_out.jpg")
        src_exif, src_icc = read_source_meta(src)
        self.assertTrue(src_icc, "合成源应带 ICC")
        save_image(rendered, dst, cfg, src_exif, src_icc)
        with Image.open(dst) as out:
            self.assertEqual(out.info.get("icc_profile"), icc, "输出的 ICC 与源不一致")


if __name__ == "__main__":
    unittest.main()
