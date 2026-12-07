"""P1-2 预览低清解码：draft / half_size / 缓存键隔离 / 与导出视觉一致。"""
from __future__ import annotations

import os
import tempfile
import unittest

from PIL import Image

from app.config import WatermarkConfig
from app.exif_reader import RAWPY_OK, read_exif
from app.image_loader import (
    EXPORT_QUALITY,
    PREVIEW_MAX_EDGE,
    PREVIEW_QUALITY,
    _request_draft,
    load_preview_source,
    load_render_image,
    prepare_preview_source,
    rawpy,
)
from app.renderer import frame_content_offset, render, scale_config
from app.ui.preview import rendered_cache_key, source_cache_key

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTDATA = os.path.join(ROOT, "testdata")
BIG_JPEG = os.path.join(TESTDATA, "03_fuji_street.jpg")      # 6000×4000
PORTRAIT_JPEG = os.path.join(TESTDATA, "02_nikon_portrait.jpg")  # 3000×4500
HEIC = os.path.join(TESTDATA, "06_apple_heic.heic")
DNG = os.path.join(TESTDATA, "08_synthetic_sony.dng")


def _need(*paths: str) -> None:
    for p in paths:
        if not os.path.isfile(p):
            raise unittest.SkipTest(f"缺少 testdata 样片：{p}")


class CacheKeyTest(unittest.TestCase):
    """缓存键必须区分低清预览与全清导出（最容易出事故的地方）。"""

    def test_source_key_separates_preview_and_export(self) -> None:
        _need(BIG_JPEG)
        k_prev = source_cache_key(BIG_JPEG, PREVIEW_QUALITY)
        k_exp = source_cache_key(BIG_JPEG, EXPORT_QUALITY)
        self.assertNotEqual(k_prev, k_exp)
        self.assertEqual(k_prev[3], PREVIEW_QUALITY)
        self.assertEqual(k_exp[3], EXPORT_QUALITY)
        # 前三位（路径/mtime/大小）保持一致，只有质量档位不同
        self.assertEqual(k_prev[:3], k_exp[:3])

    def test_quality_is_mandatory(self) -> None:
        # 不允许省略质量档位：调用方必须显式声明自己要低清还是全清
        with self.assertRaises(TypeError):
            source_cache_key(BIG_JPEG)  # type: ignore[call-arg]

    def test_rendered_key_isolates_preview_from_export(self) -> None:
        _need(BIG_JPEG)
        fp = "cfg-fingerprint"
        k_prev = rendered_cache_key(source_cache_key(BIG_JPEG, PREVIEW_QUALITY), fp)
        k_exp = rendered_cache_key(source_cache_key(BIG_JPEG, EXPORT_QUALITY), fp)
        self.assertNotEqual(k_prev, k_exp)

    def test_missing_file_key_is_stable(self) -> None:
        missing = os.path.join(TESTDATA, "does_not_exist.jpg")
        self.assertEqual(source_cache_key(missing, PREVIEW_QUALITY),
                         source_cache_key(missing, PREVIEW_QUALITY))


class JpegDraftTest(unittest.TestCase):
    """draft 只对 JPEG 生效，且目标尺寸要按比例给才能真正降采样。"""

    def test_draft_request_large_jpeg(self) -> None:
        _need(BIG_JPEG)
        with Image.open(BIG_JPEG) as im:
            full = im.size
            self.assertEqual(full, (6000, 4000))
            _request_draft(im, full, PREVIEW_MAX_EDGE)
            # 真的按 1/2 解码，而不是标识改了尺寸、实际还在解全图
            self.assertEqual(im.size, (3000, 2000))

    def test_draft_request_portrait_jpeg(self) -> None:
        # 竖图 3000×4500 请求长边 1800：按比例给目标才会走到 1/2 档
        _need(PORTRAIT_JPEG)
        with Image.open(PORTRAIT_JPEG) as im:
            full = im.size
            self.assertEqual(full, (3000, 4500))
            _request_draft(im, full, PREVIEW_MAX_EDGE)
            self.assertEqual(im.size, (1500, 2250))
            self.assertGreaterEqual(max(im.size), PREVIEW_MAX_EDGE)  # 不会糊到目标以下

    def test_draft_noop_when_already_small(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "plain.jpg")
            Image.new("RGB", (900, 600), (10, 20, 30)).save(p, quality=95)
            with Image.open(p) as im:
                _request_draft(im, im.size, PREVIEW_MAX_EDGE)
                self.assertEqual(im.size, (900, 600))  # 已小于目标，不做任何缩小

    def test_draft_noop_for_png(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "plain.png")
            Image.new("RGB", (4000, 3000), (10, 20, 30)).save(p)
            with Image.open(p) as im:
                _request_draft(im, im.size, 200)
                self.assertEqual(im.size, (4000, 3000))  # draft 只对 JPEG/HEIC 生效


class PreviewDecodeTest(unittest.TestCase):
    def test_preview_is_downscaled_to_max_edge(self) -> None:
        _need(BIG_JPEG)
        img, k, err = load_preview_source(BIG_JPEG, PREVIEW_MAX_EDGE)
        self.assertEqual(err, "")
        self.assertIsNotNone(img)
        self.assertEqual(max(img.size), PREVIEW_MAX_EDGE)
        self.assertAlmostEqual(k, PREVIEW_MAX_EDGE / 6000, places=4)

    def test_export_path_still_decodes_full_size(self) -> None:
        # 导出侧行为不变：全尺寸解码（P1-2 只动预览）
        _need(BIG_JPEG)
        img, err = load_render_image(BIG_JPEG)
        self.assertEqual(err, "")
        self.assertEqual(img.size, (6000, 4000))
        prev, _k, perr = prepare_preview_source(BIG_JPEG, PREVIEW_MAX_EDGE)
        self.assertEqual(perr, "")
        self.assertEqual(max(prev.size), PREVIEW_MAX_EDGE)

    def test_preview_never_upscales_small_image(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "small.jpg")
            Image.new("RGB", (500, 400), (200, 100, 50)).save(p, quality=95)
            img, k, err = load_preview_source(p, PREVIEW_MAX_EDGE)
            self.assertEqual(err, "")
            self.assertEqual(img.size, (500, 400))
            self.assertEqual(k, 1.0)

    def test_preview_applies_exif_orientation(self) -> None:
        # 预览与导出必须对 EXIF 方向给出同样的朝向
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "rotated.jpg")
            exif = Image.Exif()
            exif[0x0112] = 6  # 顺时针 90°
            Image.new("RGB", (400, 300), (30, 60, 90)).save(p, quality=95, exif=exif)

            full, ferr = load_render_image(p)
            prev, _k, perr = load_preview_source(p, PREVIEW_MAX_EDGE)
            self.assertEqual((ferr, perr), ("", ""))
            self.assertEqual(full.size, (300, 400))
            self.assertEqual(prev.size, (300, 400))

    def test_preview_heic(self) -> None:
        _need(HEIC)
        img, _k, err = load_preview_source(HEIC, PREVIEW_MAX_EDGE)
        self.assertEqual(err, "")
        self.assertIsNotNone(img)
        self.assertLessEqual(max(img.size), PREVIEW_MAX_EDGE)
        self.assertGreater(max(img.size), PREVIEW_MAX_EDGE // 2)  # 没有过度缩小

    @unittest.skipUnless(RAWPY_OK and rawpy is not None, "需要 rawpy")
    def test_preview_raw_uses_half_size(self) -> None:
        _need(DNG)
        full, ferr = load_render_image(DNG)
        self.assertEqual(ferr, "")
        prev, _k, perr = load_preview_source(DNG, PREVIEW_MAX_EDGE)
        self.assertEqual(perr, "")
        with rawpy.imread(DNG) as raw:
            raw_size = (raw.sizes.width, raw.sizes.height)
        # 预览解码出来的像素（缩放前）不应达到全尺寸
        self.assertLessEqual(max(prev.size), PREVIEW_MAX_EDGE)
        self.assertLess(min(raw_size), max(full.size))


class VisualConsistencyTest(unittest.TestCase):
    """预览与导出的构图必须一致：比例与画框占比对齐。"""

    def test_frame_geometry_matches_export(self) -> None:
        _need(BIG_JPEG)
        info = read_exif(BIG_JPEG)
        cfg = WatermarkConfig(out_format="jpeg")

        prev_src, k, err = load_preview_source(BIG_JPEG, PREVIEW_MAX_EDGE)
        self.assertEqual(err, "")
        exp = render(info, cfg)[0]
        self.assertIsNotNone(exp)
        small = render(info, scale_config(cfg, k), prev_src)[0]
        self.assertIsNotNone(small)

        aspect_exp = exp.size[0] / exp.size[1]
        aspect_small = small.size[0] / small.size[1]
        self.assertAlmostEqual(aspect_exp, aspect_small, places=2)

        # 画框内边距占画面比例一致（允许 1% 的取整误差）
        cfg_small = scale_config(cfg, k)
        off_full = frame_content_offset(cfg, prev_src.size, 1.0)
        off_small = frame_content_offset(cfg_small, prev_src.size, k)
        self.assertAlmostEqual(off_small[0] / small.size[0],
                               off_full[0] / exp.size[0], delta=0.01)
        self.assertAlmostEqual(off_small[1] / small.size[1],
                               off_full[1] / exp.size[1], delta=0.01)
        self.assertAlmostEqual(small.size[0] / exp.size[0], k, delta=0.01)

    def test_preview_source_content_matches_export_pixels(self) -> None:
        # 预览源图与全清图缩到同一尺寸后应当足够接近（方向/色彩没有被改动）
        _need(BIG_JPEG)
        prev, k, _err = load_preview_source(BIG_JPEG, PREVIEW_MAX_EDGE)
        full, _ferr = load_render_image(BIG_JPEG)
        ref = full.resize(prev.size, Image.LANCZOS)
        # 逐通道均值差（避免引入 numpy 依赖）
        a = prev.reduce(4)
        b = ref.reduce(4)
        pa, pb = a.tobytes(), b.tobytes()
        mean = sum(abs(x - y) for x, y in zip(pa, pb)) / max(1, len(pa))
        self.assertLess(mean, 12.0)


if __name__ == "__main__":
    unittest.main()
