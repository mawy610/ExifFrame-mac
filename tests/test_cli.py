"""B2 CLI 测试：--jobs、预设管理命令与退出码（REQ-006/013）。"""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import tempfile
import unittest

import app.paths
import main as cli

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTDATA = os.path.join(ROOT, "testdata")
SAMPLE_A = os.path.join(TESTDATA, "07_stripped_superzoom.jpg")
SAMPLE_B = os.path.join(TESTDATA, "04_canon_macro.jpg")


class CliTest(unittest.TestCase):
    def setUp(self) -> None:
        self._old_preset_dir = app.paths.PRESET_DIR
        self.tmp = tempfile.mkdtemp(prefix="exifframe-cli-")
        app.paths.PRESET_DIR = os.path.join(self.tmp, "presets")
        os.makedirs(app.paths.PRESET_DIR, exist_ok=True)

    def tearDown(self) -> None:
        app.paths.PRESET_DIR = self._old_preset_dir
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _run(self, argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = cli.main(argv)
        return code, buf.getvalue()

    def test_help_exit_zero(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            with self.assertRaises(SystemExit) as cm:
                cli.main(["--help"])
        self.assertEqual(cm.exception.code, 0)
        text = buf.getvalue()
        self.assertIn("--jobs", text)
        self.assertIn("--preset-import", text)

    def test_jobs_invalid(self) -> None:
        for bad in ("0", "abc"):
            with self.subTest(jobs=bad):
                with contextlib.redirect_stdout(io.StringIO()), \
                        contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit) as cm:
                        cli.main(["--jobs", bad])
                self.assertEqual(cm.exception.code, 2)

    def test_import_export_rename_roundtrip(self) -> None:
        src = os.path.join(self.tmp, "v0_flat.json")
        with open(src, "w", encoding="utf-8") as f:
            json.dump({"template": "{camera} | {lens}", "mode": "overlay",
                       "border_px": 12}, f, ensure_ascii=False)

        code, out = self._run(["--preset-import", src, "--name", "导入测试"])
        self.assertEqual(code, 0, out)
        self.assertIn("导入测试", out)

        exported = os.path.join(self.tmp, "exported.json")
        code, out = self._run(["--preset-export", "导入测试", "--file", exported])
        self.assertEqual(code, 0, out)
        with open(exported, encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data["schema_version"], 1)
        self.assertEqual(len(data["watermark"]), 45)
        self.assertEqual(data["watermark"]["template"], "{camera} | {lens}")
        self.assertEqual(data["watermark"]["mode"], "overlay")
        self.assertEqual(data["watermark"]["border_px"], 12)

        code, out = self._run(["--preset-rename", "导入测试", "新名字"])
        self.assertEqual(code, 0, out)
        code, out = self._run(["--presets"])
        self.assertEqual(code, 0)
        self.assertIn("新名字", out)
        self.assertNotIn("导入测试", out)

    def test_preset_save_applies_overrides_and_force(self) -> None:
        code, out = self._run(["--preset-save", "保存测试", "--template", "{camera}",
                               "--mode", "overlay", "--quality", "80", "--no-keep-exif"])
        self.assertEqual(code, 0, out)
        exported = os.path.join(self.tmp, "saved.json")
        code, out = self._run(["--preset-export", "保存测试", "--file", exported])
        self.assertEqual(code, 0, out)
        with open(exported, encoding="utf-8") as f:
            wm = json.load(f)["watermark"]
        self.assertEqual(wm["template"], "{camera}")
        self.assertEqual(wm["mode"], "overlay")
        self.assertEqual(wm["jpeg_quality"], 80)
        self.assertFalse(wm["keep_exif"])

        code, out = self._run(["--preset-save", "保存测试", "--template", "{lens}"])
        self.assertEqual(code, 1)
        self.assertIn("错误：", out)
        code, out = self._run(["--preset-save", "保存测试", "--template", "{lens}", "--force"])
        self.assertEqual(code, 0, out)
        code, out = self._run(["--preset-export", "保存测试", "--file", exported])
        self.assertEqual(code, 0, out)
        with open(exported, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["watermark"]["template"], "{lens}")

    def test_preset_option_validation(self) -> None:
        for argv in (["--preset-export", "任意"], ["--preset-save", "任意", "--name", "多余"]):
            with self.subTest(argv=argv):
                with contextlib.redirect_stdout(io.StringIO()), \
                        contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit) as cm:
                        cli.main(argv)
                self.assertEqual(cm.exception.code, 2)

    def test_import_bad_json_no_side_effect(self) -> None:
        bad = os.path.join(self.tmp, "bad.json")
        with open(bad, "w", encoding="utf-8") as f:
            f.write("{ 这不是 JSON")
        before = sorted(os.listdir(app.paths.PRESET_DIR))
        code, out = self._run(["--preset-import", bad])
        self.assertEqual(code, 1)
        self.assertIn("错误：", out)
        self.assertEqual(sorted(os.listdir(app.paths.PRESET_DIR)), before)

    def test_export_jobs(self) -> None:
        for path in (SAMPLE_A, SAMPLE_B):
            if not os.path.isfile(path):
                self.skipTest(f"缺少 testdata 样片：{path}")
        out_dir = os.path.join(self.tmp, "out")
        code, out = self._run([SAMPLE_A, SAMPLE_B, "--out", out_dir,
                               "--jobs", "2", "--format", "jpeg"])
        self.assertEqual(code, 0, out)
        self.assertIn("并发：2", out)
        files = [f for f in os.listdir(out_dir) if f.lower().endswith(".jpg")]
        self.assertEqual(len(files), 2, files)

    def test_dry_run(self) -> None:
        img = os.path.join(self.tmp, "one.jpg")
        shutil.copyfile(SAMPLE_A, img)
        out_dir = os.path.join(self.tmp, "dry_out")
        code, out = self._run([img, "--dry-run", "--out", out_dir])
        self.assertEqual(code, 0, out)
        self.assertIn("one.jpg", out)
        self.assertFalse(os.path.isdir(out_dir) and os.listdir(out_dir))


if __name__ == "__main__":
    unittest.main()
