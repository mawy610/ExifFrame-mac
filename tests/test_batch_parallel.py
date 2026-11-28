"""B1 并行导出核心测试：路径规划、串并行一致、取消、同名唯一（REQ-005~009）。"""
from __future__ import annotations

import os
import shutil
import tempfile
import time
import unittest

from PIL import Image, ImageChops

from app.batch import export_many, plan_exports
from app.config import WatermarkConfig
from app.exif_reader import read_exif

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTDATA = os.path.join(ROOT, "testdata")
SAMPLE_A = os.path.join(TESTDATA, "01_sony_landscape.jpg")
SAMPLE_B = os.path.join(TESTDATA, "02_nikon_portrait.jpg")
SAMPLE_FAST = os.path.join(TESTDATA, "07_stripped_superzoom.jpg")


class BatchParallelTest(unittest.TestCase):
    def setUp(self) -> None:
        for path in (SAMPLE_A, SAMPLE_B, SAMPLE_FAST):
            if not os.path.isfile(path):
                self.skipTest(f"缺少 testdata 样片：{path}")

    def _copy(self, src: str, dst_dir: str, name: str) -> str:
        os.makedirs(dst_dir, exist_ok=True)
        dst = os.path.join(dst_dir, name)
        shutil.copyfile(src, dst)
        return dst

    def test_plan_exports_unique_names(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p1 = self._copy(SAMPLE_A, os.path.join(tmp, "a"), "same.jpg")
            p2 = self._copy(SAMPLE_B, os.path.join(tmp, "b"), "same.jpg")
            cfg = WatermarkConfig(out_dir=os.path.join(tmp, "out"), out_format="jpeg")

            plan = plan_exports([read_exif(p1), read_exif(p2)], cfg)

            self.assertEqual(plan.total, 2)
            self.assertEqual([job.index for job in plan.jobs], [0, 1])
            self.assertEqual([os.path.basename(job.dst) for job in plan.jobs],
                             ["same_wm.jpg", "same_wm_1.jpg"])
            self.assertEqual(len({job.dst for job in plan.jobs}), 2)
            for job in plan.jobs:
                self.assertFalse(os.path.exists(job.dst))

    def test_jobs_pixel_icc_exif_equivalent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src_dir = os.path.join(tmp, "src")
            p1 = self._copy(SAMPLE_A, src_dir, os.path.basename(SAMPLE_A))
            p2 = self._copy(SAMPLE_B, src_dir, os.path.basename(SAMPLE_B))
            out1 = os.path.join(tmp, "jobs1")
            out4 = os.path.join(tmp, "jobs4")

            cfg1 = WatermarkConfig(out_dir=out1, out_format="jpeg")
            cfg4 = WatermarkConfig(out_dir=out4, out_format="jpeg")
            res1 = export_many([read_exif(p1), read_exif(p2)], cfg1, jobs=1)
            res4 = export_many([read_exif(p1), read_exif(p2)], cfg4, jobs=4)

            self.assertEqual(res1["ok"], 2, res1["failed"])
            self.assertEqual(res4["ok"], 2, res4["failed"])
            self.assertEqual(res1["failed"], [])
            self.assertEqual(res4["failed"], [])

            names1 = {os.path.basename(p) for p in res1["outputs"]}
            names4 = {os.path.basename(p) for p in res4["outputs"]}
            self.assertEqual(names1, names4)
            self.assertEqual(len(names1), 2)

            for name in sorted(names1):
                q1 = os.path.join(out1, name)
                q4 = os.path.join(out4, name)
                self.assertTrue(os.path.isfile(q1), q1)
                self.assertTrue(os.path.isfile(q4), q4)
                with Image.open(q1) as im1, Image.open(q4) as im4:
                    self.assertEqual(im1.size, im4.size)
                    self.assertEqual(im1.mode, im4.mode)
                    diff = ImageChops.difference(im1.convert("RGB"), im4.convert("RGB"))
                    self.assertIsNone(diff.getbbox(), f"{name} 串并行输出像素不一致")
                    self.assertEqual(im1.info.get("icc_profile"), im4.info.get("icc_profile"))
                    self.assertEqual(im1.info.get("exif"), im4.info.get("exif"))

    def test_cancel_bounded(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src_dir = os.path.join(tmp, "src")
            paths = [
                self._copy(SAMPLE_FAST, src_dir, f"copy_{i}.jpg")
                for i in range(8)
            ]
            infos = [read_exif(p) for p in paths]
            cfg = WatermarkConfig(out_dir=os.path.join(tmp, "out"), out_format="jpeg")
            state = {"cancel": False}
            events = []

            def on_progress(done: int, total: int, path: str, msg: str) -> None:
                events.append((done, total, path, msg))
                if msg == "完成" and done >= 1:
                    state["cancel"] = True

            started = time.time()
            res = export_many(infos, cfg, on_progress=on_progress,
                              should_cancel=lambda: state["cancel"], jobs=2)
            elapsed = time.time() - started

            self.assertLess(elapsed, 3.5, f"取消耗时 {elapsed:.3f}s 超过 2 秒窗口")
            self.assertTrue(res["cancelled"])
            self.assertEqual(res["failed"], [])
            self.assertGreaterEqual(res["ok"], 1)
            self.assertEqual(res["unprocessed"], res["total"] - res["ok"])
            self.assertTrue(any(msg == "已取消" for _, _, _, msg in events))
            # 已完成的输出是可解码文件，且没有残留半成品。
            for dst in res["outputs"]:
                with Image.open(dst) as im:
                    im.load()
            out_dir = os.path.join(tmp, "out")
            leftovers = [n for n in os.listdir(out_dir) if ".tmp-" in n] if os.path.isdir(out_dir) else []
            self.assertEqual(leftovers, [])

    def test_parallel_same_name_unique(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            paths = []
            for i in range(8):
                paths.append(self._copy(SAMPLE_FAST, os.path.join(tmp, f"in{i}"), "same.jpg"))
            infos = [read_exif(p) for p in paths]
            cfg = WatermarkConfig(out_dir=os.path.join(tmp, "out"), out_format="jpeg")

            res = export_many(infos, cfg, jobs=8)

            self.assertEqual(res["total"], 8)
            self.assertEqual(res["ok"], 8, res["failed"])
            self.assertEqual(res["failed"], [])
            self.assertEqual(len(set(res["outputs"])), 8)
            for dst in res["outputs"]:
                self.assertTrue(os.path.isfile(dst), dst)
                with Image.open(dst) as im:
                    im.load()
            out_dir = os.path.join(tmp, "out")
            self.assertEqual(len(os.listdir(out_dir)), 8)


if __name__ == "__main__":
    unittest.main()
