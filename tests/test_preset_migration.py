"""预设 schema 迁移测试（REQ-012 / REQ-023）。

纯函数覆盖 v0 平铺 -> v1；真实预设 fixture 复制到临时目录后再迁移，
不触碰仓库里的 ``presets/``。
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest

from app import schema
from app.config import WatermarkConfig, to_dict
from app.errors import ErrorCode, PresetError
from app.presets import validate_preset_data

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class PresetMigrationTest(unittest.TestCase):
    """v0 预设 -> v1 预设，以及未来版本校验。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = self._tmp.name

    def tearDown(self):
        self._tmp.cleanup()

    def _flat(self):
        cfg = WatermarkConfig()
        cfg.template = "预设模板 {camera}"
        cfg.border_px = 5
        return to_dict(cfg)

    # -------------------------------------------------- 纯函数迁移

    def test_migrate_flat_preset_uses_fallback_name(self):
        flat = self._flat()
        flat["future_key"] = {"a": 1}

        migrated = schema.migrate_preset_dict(
            flat, "x.json", fallback_name="旧预设")

        self.assertEqual(migrated["schema_version"], 1)
        self.assertEqual(migrated["name"], "旧预设")
        self.assertEqual(len(migrated["watermark"]), 45)
        self.assertEqual(migrated["watermark"]["template"], "预设模板 {camera}")
        self.assertEqual(migrated["watermark"]["border_px"], 5)
        self.assertEqual(migrated["x_legacy"]["future_key"], {"a": 1})
        self.assertNotIn("future_key", migrated["watermark"])

    def test_migrate_flat_preset_prefers_embedded_name(self):
        flat = self._flat()
        flat["name"] = "数据内名称"

        migrated = schema.migrate_preset_dict(
            flat, "x.json", fallback_name="旧预设")

        self.assertEqual(migrated["name"], "数据内名称")
        self.assertEqual(len(migrated["watermark"]), 45)

    def test_v1_preset_is_returned_unchanged(self):
        v1 = {
            "schema_version": 1,
            "name": "直出预设",
            "watermark": self._flat(),
            "x_legacy": {"old": "keep"},
        }

        self.assertEqual(schema.migrate_preset_dict(v1, "x.json"), v1)

    def test_future_preset_version_rejected(self):
        with self.assertRaises(PresetError) as ctx:
            validate_preset_data(
                {"schema_version": 99, "watermark": {}}, "future.json")

        self.assertEqual(ctx.exception.code, ErrorCode.FUTURE_SCHEMA)

    # -------------------------------------------------- 真实 v0 fixture

    def test_real_preset_copy_is_migrated_and_backed_up(self):
        source = os.path.join(ROOT, "presets", "银河暗框.json")
        if not os.path.isfile(source):
            self.skipTest("仓库里没有 presets/银河暗框.json")

        path = os.path.join(self.tmp, "银河暗框.json")
        shutil.copy2(source, path)
        backup = path + schema.BACKUP_SUFFIX

        migrated = schema.load_json_migrating(path, "preset")

        self.assertEqual(migrated["schema_version"], 1)
        self.assertEqual(migrated["name"], "银河暗框")
        self.assertEqual(len(migrated["watermark"]), 45)
        self.assertTrue(os.path.isfile(backup))

        with open(backup, "rb") as f:
            backup_bytes = f.read()
        again = schema.load_json_migrating(path, "preset")

        self.assertEqual(again, migrated)
        with open(backup, "rb") as f:
            self.assertEqual(f.read(), backup_bytes)
        with open(path, encoding="utf-8") as f:
            stored = json.load(f)
        self.assertEqual(stored["schema_version"], 1)
        self.assertEqual(stored["name"], "银河暗框")
        self.assertEqual(len(stored["watermark"]), 45)


if __name__ == "__main__":
    unittest.main()
