"""配置 schema 迁移测试（REQ-010 / REQ-012）。

只用临时目录与 ``app.schema`` 的纯函数/``load_json_migrating``；真实配置仅以
只读方式复制到临时目录，绝不改写仓库里的 ``config.json``。
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest

from app import schema
from app.config import WatermarkConfig, to_dict
from app.errors import ConfigError, ErrorCode

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class ConfigMigrationTest(unittest.TestCase):
    """v0 平铺配置 -> v1 结构化配置。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = self._tmp.name

    def tearDown(self):
        self._tmp.cleanup()

    def _flat(self):
        cfg = WatermarkConfig()
        cfg.template = "自定义模板 {camera}"
        cfg.border_px = 7
        cfg.mode = "overlay"
        return to_dict(cfg)

    # -------------------------------------------------- 纯函数迁移

    def test_migrate_flat_v0_to_v1(self):
        flat = self._flat()
        flat["future_key"] = {"nested": [1, 2]}

        migrated = schema.migrate_config_dict(flat, "<test>")

        self.assertEqual(migrated["schema_version"], 1)
        self.assertEqual(len(migrated["watermark"]), 45)
        self.assertEqual(set(migrated["watermark"]), set(flat) - {"future_key"})
        self.assertEqual(migrated["watermark"]["template"], "自定义模板 {camera}")
        self.assertEqual(migrated["watermark"]["border_px"], 7)
        self.assertEqual(migrated["watermark"]["mode"], "overlay")
        self.assertEqual(migrated["ui"]["theme"], "light")
        self.assertGreaterEqual(migrated["ui"]["export_jobs"], 1)
        self.assertEqual(migrated["x_legacy"]["future_key"], {"nested": [1, 2]})
        self.assertNotIn("future_key", migrated["watermark"])

    def test_migrate_fills_missing_fields_with_defaults(self):
        migrated = schema.migrate_config_dict({"template": "只有模板"}, "<test>")

        self.assertEqual(len(migrated["watermark"]), 45)
        self.assertEqual(migrated["watermark"]["template"], "只有模板")
        self.assertEqual(migrated["watermark"]["border_px"],
                         WatermarkConfig().border_px)
        self.assertEqual(migrated["watermark"]["text_color"],
                         WatermarkConfig().text_color)

    def test_migrate_is_idempotent(self):
        migrated = schema.migrate_config_dict(self._flat(), "<test>")
        again = schema.migrate_config_dict(migrated, "<test>")

        self.assertEqual(again, migrated)

    def test_migrate_non_dict_rejected(self):
        with self.assertRaises(ConfigError) as ctx:
            schema.migrate_config_dict([], "<test>")  # type: ignore[arg-type]

        self.assertEqual(ctx.exception.code, ErrorCode.BAD_TYPE)

    # -------------------------------------------------- 真实 v0 fixture

    def _real_v0_config(self):
        # 仓库内固定的 v0 fixture：保证干净 clone 也能跑，不依赖本机 .bak
        fixture = os.path.join(ROOT, "tests", "fixtures", "config_v0.json")
        if os.path.isfile(fixture):
            return fixture
        bak = os.path.join(ROOT, "config.json.pre-v1.bak")
        if os.path.isfile(bak):
            return bak
        current = os.path.join(ROOT, "config.json")
        if os.path.isfile(current):
            try:
                with open(current, encoding="utf-8") as f:
                    data = json.load(f)
            except (OSError, ValueError):
                return None
            if isinstance(data, dict) and data.get("schema_version", 0) == 0:
                return current
        return None

    def test_real_v0_config_copy_is_migrated_and_backed_up(self):
        source = self._real_v0_config()
        if not source:
            self.skipTest("仓库里没有可用的 v0 配置 fixture")

        path = os.path.join(self.tmp, "config.json")
        shutil.copy2(source, path)
        backup = path + schema.BACKUP_SUFFIX

        migrated = schema.load_json_migrating(path, "config")

        self.assertEqual(migrated["schema_version"], 1)
        self.assertEqual(len(migrated["watermark"]), 45)
        self.assertEqual(migrated["ui"]["theme"], "light")
        self.assertGreaterEqual(migrated["ui"]["export_jobs"], 1)
        self.assertTrue(os.path.isfile(backup))

        with open(backup, "rb") as f:
            backup_bytes = f.read()
        backup_mtime = os.stat(backup).st_mtime_ns

        again = schema.load_json_migrating(path, "config")

        self.assertEqual(again, migrated)
        with open(backup, "rb") as f:
            self.assertEqual(f.read(), backup_bytes)
        self.assertEqual(os.stat(backup).st_mtime_ns, backup_mtime)
        with open(path, encoding="utf-8") as f:
            stored = json.load(f)
        self.assertEqual(stored["schema_version"], 1)
        self.assertEqual(len(stored["watermark"]), 45)

    # -------------------------------------------------- 错误路径

    def test_bad_json_keeps_source_bytes(self):
        path = os.path.join(self.tmp, "bad.json")
        with open(path, "wb") as f:
            f.write(b"{bad")
        with open(path, "rb") as f:
            before = f.read()

        with self.assertRaises(ConfigError) as ctx:
            schema.load_json_migrating(path, "config")

        self.assertEqual(ctx.exception.code, ErrorCode.BAD_JSON)
        with open(path, "rb") as f:
            self.assertEqual(f.read(), before)

    def test_future_schema_rejected_without_touching_source(self):
        path = os.path.join(self.tmp, "future.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"schema_version": 99, "watermark": {}}, f)
        with open(path, "rb") as f:
            before = f.read()

        with self.assertRaises(ConfigError) as ctx:
            schema.load_json_migrating(path, "config")

        self.assertEqual(ctx.exception.code, ErrorCode.FUTURE_SCHEMA)
        with open(path, "rb") as f:
            self.assertEqual(f.read(), before)

    def test_bad_encoding_rejected_without_touching_source(self):
        path = os.path.join(self.tmp, "encoding.json")
        with open(path, "wb") as f:
            f.write(b"\xff\xfe{\x00")
        with open(path, "rb") as f:
            before = f.read()

        with self.assertRaises(ConfigError) as ctx:
            schema.load_json_migrating(path, "config")

        self.assertEqual(ctx.exception.code, ErrorCode.BAD_ENCODING)
        with open(path, "rb") as f:
            self.assertEqual(f.read(), before)

    # -------------------------------------------------- 原子写

    def test_atomic_write_json_creates_parents_and_is_readable(self):
        path = os.path.join(self.tmp, "a", "b", "config.json")

        schema.atomic_write_json(path, {"schema_version": 1, "中文": "值"})

        self.assertTrue(os.path.isfile(path))
        self.assertFalse(os.path.exists(path + ".tmp"))
        with open(path, encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"schema_version": 1, "中文": "值"})


if __name__ == "__main__":
    unittest.main()
