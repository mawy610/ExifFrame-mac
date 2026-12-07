"""P0-1 源图保护回归：目标路径等于源文件时绝不静默覆盖（迭代 1 · 数据安全）。

覆盖四种组合：
  ① 输出=源目录 + 空后缀 + keep + 不允许覆盖 -> 失败，源文件 sha256 不变
  ② 输出=源目录 + 非空后缀 -> 正常产出，源文件不变
  ③ 允许覆盖 + 目标等于源 -> 原地重写且给出“再次有损”警告
  ④ 不同源文件同名输出到同一目录 -> 自动去重命名、计数正确、两张源图都不变
"""
from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
import unittest

from app.batch import export_many, plan_exports
from app.config import WatermarkConfig
from app.exif_reader import read_exif

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTDATA = os.path.join(ROOT, "testdata")
SAMPLE_A = os.path.join(TESTDATA, "01_sony_landscape.jpg")
SAMPLE_B = os.path.join(TESTDATA, "02_nikon_portrait.jpg")


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


class SourceProtectionTest(unittest.TestCase):
    def setUp(self) -> None:
        for path in (SAMPLE_A, SAMPLE_B):
            if not os.path.isfile(path):
                self.skipTest(f"缺少 testdata 样片：{path}")
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = self._tmp.name

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _copy(self, src: str, dst_dir: str, name: str = "") -> str:
        os.makedirs(dst_dir, exist_ok=True)
        dst = os.path.join(dst_dir, name or os.path.basename(src))
        shutil.copyfile(src, dst)
        return dst

    # -------------------------------------------------- ① 空后缀 + keep + 不允许覆盖

    def test_same_dir_empty_suffix_blocks_and_keeps_bytes(self) -> None:
        src = self._copy(SAMPLE_A, os.path.join(self.tmp, "src"))
        before = sha256(src)
        src_dir = os.path.dirname(src)
        cfg = WatermarkConfig(out_dir=src_dir, suffix="", out_format="keep")

        plan = plan_exports([read_exif(src)], cfg)
        self.assertTrue(plan.jobs[0].blocked, "规划阶段就应判定为源图冲突")

        res = export_many([read_exif(src)], cfg, jobs=1)

        self.assertEqual(res["ok"], 0)
        self.assertEqual(len(res["conflicts"]), 1)
        conflict_src, conflict_dst, reason = res["conflicts"][0]
        self.assertEqual(conflict_src, src)
        self.assertEqual(conflict_dst, src)
        self.assertIn("源文件", reason)
        self.assertEqual(len(res["failed"]), 1)
        self.assertEqual(res["failed"][0][0], src)
        self.assertEqual(sha256(src), before, "源文件字节必须保持不变")
        self.assertEqual(sorted(os.listdir(src_dir)), [os.path.basename(src)],
                         "不允许靠 _1 后缀偷偷产出近似副本")

    # -------------------------------------------------- ② 非空后缀

    def test_same_dir_non_empty_suffix_keeps_source(self) -> None:
        src = self._copy(SAMPLE_A, os.path.join(self.tmp, "src"))
        before = sha256(src)
        src_dir = os.path.dirname(src)
        cfg = WatermarkConfig(out_dir=src_dir, suffix="_wm", out_format="keep")

        res = export_many([read_exif(src)], cfg, jobs=1)

        self.assertEqual(res["ok"], 1, res["failed"])
        self.assertEqual(res["conflicts"], [])
        self.assertEqual(sha256(src), before, "源文件字节必须保持不变")
        base, ext = os.path.splitext(os.path.basename(src))
        produced = os.path.join(src_dir, f"{base}_wm{ext}")
        self.assertTrue(os.path.isfile(produced))
        self.assertIn(produced, res["outputs"])

    # -------------------------------------------------- ③ 允许覆盖 + 目标等于源

    def test_overwrite_in_place_runs_with_lossy_warning(self) -> None:
        src = self._copy(SAMPLE_A, os.path.join(self.tmp, "src"))
        before = sha256(src)
        src_dir = os.path.dirname(src)
        cfg = WatermarkConfig(out_dir=src_dir, suffix="", out_format="keep", overwrite=True)

        plan = plan_exports([read_exif(src)], cfg)
        self.assertTrue(plan.jobs[0].in_place)
        self.assertFalse(plan.jobs[0].blocked)

        res = export_many([read_exif(src)], cfg, jobs=1)

        self.assertEqual(res["ok"], 1, res["failed"])
        self.assertEqual(res["conflicts"], [])
        self.assertEqual(len(res["warnings"]), 1)
        warn_src, warn_text = res["warnings"][0]
        self.assertEqual(warn_src, src)
        self.assertIn("原地", warn_text)
        self.assertIn("有损", warn_text)
        self.assertNotEqual(sha256(src), before, "允许覆盖时应确实原地重写")

    # -------------------------------------------------- ④ 不同源文件同名

    def test_same_basename_from_different_dirs_dedup(self) -> None:
        p1 = self._copy(SAMPLE_A, os.path.join(self.tmp, "a"), "same.jpg")
        p2 = self._copy(SAMPLE_B, os.path.join(self.tmp, "b"), "same.jpg")
        out_dir = os.path.join(self.tmp, "out")
        cfg = WatermarkConfig(out_dir=out_dir, suffix="", out_format="keep")
        before = (sha256(p1), sha256(p2))

        res = export_many([read_exif(p1), read_exif(p2)], cfg, jobs=2)

        self.assertEqual(res["ok"], 2, res["failed"])
        names = sorted(os.path.basename(p) for p in res["outputs"])
        self.assertEqual(names, ["same.jpg", "same_1.jpg"])
        self.assertEqual(len(set(res["outputs"])), 2)
        self.assertEqual(res["renamed"], 1)
        self.assertEqual(res["conflicts"], [])
        self.assertEqual((sha256(p1), sha256(p2)), before, "两张源图都必须保持不变")

    # -------------------------------------------------- 额外：允许覆盖也不许毁掉同批别的输入

    def test_overwrite_never_clobbers_another_source(self) -> None:
        p1 = self._copy(SAMPLE_A, os.path.join(self.tmp, "a"), "same.jpg")
        p2 = self._copy(SAMPLE_B, os.path.join(self.tmp, "b"), "same.jpg")
        out_dir = os.path.dirname(p1)
        cfg = WatermarkConfig(out_dir=out_dir, suffix="", out_format="keep", overwrite=True)
        second_before = sha256(p2)

        res = export_many([read_exif(p1), read_exif(p2)], cfg, jobs=1)

        self.assertEqual(res["ok"], 2, res["failed"])
        self.assertEqual(sha256(p2), second_before, "第二个任务的源图不能被前一个输出覆盖")
        self.assertTrue(os.path.isfile(os.path.join(out_dir, "same_1.jpg")))
        self.assertEqual(len(res["warnings"]), 1, "只有真正原地覆盖自己的那条要报警")


if __name__ == "__main__":
    unittest.main()
