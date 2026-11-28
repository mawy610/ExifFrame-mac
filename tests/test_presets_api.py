"""预设管理 API 测试（REQ-023 / REQ-024）。

每个用例把 ``app.paths.PRESET_DIR`` 指向临时目录；``app.config.PRESET_DIR``
只是历史快照，也一并替换并恢复。绝不读写真实 ``presets/``。

注意：架构文档 §5.4 规定 ``delete_preset(name) -> None``，删除成功/缺失都
不抛异常也不返回布尔值；本测试按架构断言，而不是按旧任务描述断言 True/False。
"""
from __future__ import annotations

import json
import os
import tempfile
import unittest

import app.config as config_mod
import app.paths as paths
from app.config import WatermarkConfig, to_dict
from app.errors import ErrorCode, PresetError
from app.presets import (
    delete_preset,
    export_preset_file,
    import_preset_file,
    list_presets,
    load_preset,
    rename_preset,
    sanitize_name,
    save_preset,
    validate_preset_data,
)


class PresetNameTest(unittest.TestCase):
    """名称消毒：拒绝路径穿越/控制字符，保留中文与常见符号。"""

    def test_rejects_empty_and_path_like_names(self):
        cases = [
            ("", ErrorCode.NAME_INVALID),
            ("a/b", ErrorCode.PATH_ESCAPE),
            ("../x", ErrorCode.PATH_ESCAPE),
            ("C:\\x", ErrorCode.PATH_ESCAPE),
            ("a\x00b", ErrorCode.NAME_INVALID),
        ]
        for name, code in cases:
            with self.subTest(name=name):
                with self.assertRaises(PresetError) as ctx:
                    sanitize_name(name)
                self.assertEqual(ctx.exception.code, code)

    def test_accepts_chinese_spaces_and_symbols(self):
        for name in ("银河 暗框", "旧 预设-1.2_test", "A B-C_D.1"):
            with self.subTest(name=name):
                self.assertEqual(sanitize_name(name), name)

    def test_rejects_non_text(self):
        with self.assertRaises(PresetError) as ctx:
            sanitize_name(123)  # type: ignore[arg-type]

        self.assertEqual(ctx.exception.code, ErrorCode.NAME_INVALID)


class PresetCrudTest(unittest.TestCase):
    """save/list/load/delete/rename 的往返与冲突处理。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = self._tmp.name
        self.dir = os.path.join(self.base, "presets")
        os.makedirs(self.dir)
        self._old_paths_dir = paths.PRESET_DIR
        self._old_config_dir = config_mod.PRESET_DIR
        paths.PRESET_DIR = self.dir
        config_mod.PRESET_DIR = self.dir

    def tearDown(self):
        paths.PRESET_DIR = self._old_paths_dir
        config_mod.PRESET_DIR = self._old_config_dir
        self._tmp.cleanup()

    def _cfg(self):
        return WatermarkConfig(template="模板 {camera}", border_px=17,
                               mode="overlay")

    def test_save_list_load_roundtrip(self):
        cfg = self._cfg()

        path = save_preset("往返 测试", cfg)

        self.assertEqual(path, os.path.join(self.dir, "往返 测试.json"))
        self.assertIn("往返 测试", list_presets())
        loaded = load_preset("往返 测试")
        self.assertEqual(loaded.template, cfg.template)
        self.assertEqual(loaded.border_px, cfg.border_px)
        self.assertEqual(loaded.mode, cfg.mode)
        self.assertEqual(to_dict(loaded), to_dict(cfg))
        self.assertEqual(len(to_dict(loaded)), 45)

        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
        self.assertEqual(raw["schema_version"], 1)
        self.assertEqual(raw["name"], "往返 测试")
        self.assertEqual(len(raw["watermark"]), 45)

    def test_save_name_conflict_keeps_original(self):
        save_preset("冲突", self._cfg())
        path = os.path.join(self.dir, "冲突.json")
        with open(path, "rb") as f:
            before = f.read()
        changed = WatermarkConfig(border_px=88)

        with self.assertRaises(PresetError) as ctx:
            save_preset("冲突", changed, overwrite=False)

        self.assertEqual(ctx.exception.code, ErrorCode.NAME_CONFLICT)
        with open(path, "rb") as f:
            self.assertEqual(f.read(), before)
        self.assertEqual(load_preset("冲突").border_px, 17)

        save_preset("冲突", changed, overwrite=True)
        self.assertEqual(load_preset("冲突").border_px, 88)

    def test_delete_returns_none_and_is_idempotent(self):
        save_preset("待删", self._cfg())
        path = os.path.join(self.dir, "待删.json")
        self.assertTrue(os.path.isfile(path))

        self.assertIsNone(delete_preset("待删"))

        self.assertFalse(os.path.exists(path))
        self.assertNotIn("待删", list_presets())
        # 架构 §5.4：不存在时静默返回，不抛异常。
        self.assertIsNone(delete_preset("待删"))

    def test_rename_moves_file(self):
        save_preset("旧 名", self._cfg())

        new_path = rename_preset("旧 名", "新 名")

        self.assertEqual(new_path, os.path.join(self.dir, "新 名.json"))
        self.assertFalse(os.path.exists(os.path.join(self.dir, "旧 名.json")))
        self.assertTrue(os.path.isfile(new_path))
        self.assertIn("新 名", list_presets())
        self.assertNotIn("旧 名", list_presets())
        self.assertEqual(load_preset("新 名").border_px, 17)

    def test_rename_to_existing_name_conflicts(self):
        save_preset("甲", self._cfg())
        save_preset("乙", self._cfg())
        before = set(os.listdir(self.dir))

        with self.assertRaises(PresetError) as ctx:
            rename_preset("甲", "乙")

        self.assertEqual(ctx.exception.code, ErrorCode.NAME_CONFLICT)
        self.assertEqual(set(os.listdir(self.dir)), before)

    def test_rename_to_path_like_name_escapes(self):
        save_preset("甲", self._cfg())

        with self.assertRaises(PresetError) as ctx:
            rename_preset("甲", "a/b")

        self.assertEqual(ctx.exception.code, ErrorCode.PATH_ESCAPE)
        self.assertTrue(os.path.isfile(os.path.join(self.dir, "甲.json")))

    def test_rename_missing_source(self):
        with self.assertRaises(PresetError) as ctx:
            rename_preset("不存在", "新名")

        self.assertEqual(ctx.exception.code, ErrorCode.IO_ERROR)


class PresetImportExportTest(unittest.TestCase):
    """导入/导出是用户指定路径，不受 PRESET_DIR 限制，且失败无副作用。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = self._tmp.name
        self.dir = os.path.join(self.base, "presets")
        os.makedirs(self.dir)
        self._old_paths_dir = paths.PRESET_DIR
        self._old_config_dir = config_mod.PRESET_DIR
        paths.PRESET_DIR = self.dir
        config_mod.PRESET_DIR = self.dir

    def tearDown(self):
        paths.PRESET_DIR = self._old_paths_dir
        config_mod.PRESET_DIR = self._old_config_dir
        self._tmp.cleanup()

    def _cfg(self):
        return WatermarkConfig(template="外部模板", border_px=9)

    def _write_json(self, name, data):
        path = os.path.join(self.base, name)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        return path

    def test_import_then_export_roundtrip(self):
        external = self._write_json("external.json", {
            "schema_version": 1,
            "name": "外部 预设",
            "watermark": to_dict(self._cfg()),
        })

        imported = import_preset_file(external)

        self.assertEqual(imported, os.path.join(self.dir, "外部 预设.json"))
        self.assertIn("外部 预设", list_presets())
        self.assertEqual(load_preset("外部 预设").border_px, 9)

        out = os.path.join(self.base, "exported.json")
        exported = export_preset_file("外部 预设", out)
        self.assertEqual(exported, os.path.abspath(out))
        with open(out, encoding="utf-8") as f:
            payload = json.load(f)
        self.assertEqual(payload["schema_version"], 1)
        self.assertEqual(payload["name"], "外部 预设")
        self.assertEqual(len(payload["watermark"]), 45)
        self.assertNotIn("ui", payload)

    def test_import_bad_json_has_no_side_effect(self):
        bad = os.path.join(self.base, "bad.json")
        with open(bad, "w", encoding="utf-8") as f:
            f.write("{bad")
        before = set(os.listdir(self.dir))

        with self.assertRaises(PresetError) as ctx:
            import_preset_file(bad)

        self.assertEqual(ctx.exception.code, ErrorCode.BAD_JSON)
        self.assertEqual(set(os.listdir(self.dir)), before)
        self.assertEqual(list_presets(), [])


class PresetValidationTest(unittest.TestCase):
    """validate_preset_data 的根节点/watermark 类型检查。"""

    def test_non_dict_root_is_bad_type(self):
        with self.assertRaises(PresetError) as ctx:
            validate_preset_data([], "x.json")

        self.assertEqual(ctx.exception.code, ErrorCode.BAD_TYPE)

    def test_non_dict_watermark_is_bad_type(self):
        with self.assertRaises(PresetError) as ctx:
            validate_preset_data(
                {"schema_version": 1, "watermark": [1, 2]}, "x.json")

        self.assertEqual(ctx.exception.code, ErrorCode.BAD_TYPE)


if __name__ == "__main__":
    unittest.main()
