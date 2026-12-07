"""内置成片模板测试（12 套只读模板 / REQ-025）。

覆盖三层：
1. 数据层：12 套、id 唯一、每个 override 键都是 ``WatermarkConfig`` 的已知字段、
   占位符都在 ``app.exif_reader.PLACEHOLDERS`` 里、mode/配色的分布符合设计；
2. API 层：``builtin_config()`` 只读（不写 PRESET_DIR、不建 config.json）、
   未知 id 抛 ``KeyError``、``list_builtins()`` 返回的是拷贝；
3. 交互层：下拉框分组结构、套用后状态栏提示、内置项不能删。

真实 ``presets/`` 与 ``config.json`` 一律不碰：每个用例都把
``app.paths.PRESET_DIR`` / ``app.config.CONFIG_PATH`` 指向临时目录并在结束时恢复。
"""
from __future__ import annotations

import dataclasses
import os
import tempfile
import unittest
from unittest import mock

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox

import app.config as config_mod
import app.paths as paths
from app.config import WatermarkConfig
from app.exif_reader import PLACEHOLDERS
from app.presets import builtin_config, list_builtins, save_preset


class BuiltinDataTest(unittest.TestCase):
    """模板库本身的数据约束（不依赖 GUI、不写盘）。"""

    def test_twelve_templates_with_unique_ids(self):
        templates = list_builtins()
        self.assertEqual(len(templates), 12)
        ids = [t["id"] for t in templates]
        self.assertEqual(len(set(ids)), 12)
        for t in templates:
            with self.subTest(id=t["id"]):
                self.assertTrue(t["name"])
                self.assertTrue(t["category"])
                self.assertTrue(t["desc"])

    def test_override_keys_are_known_config_fields(self):
        known = {f.name for f in dataclasses.fields(WatermarkConfig)}
        for t in list_builtins():
            with self.subTest(id=t["id"]):
                self.assertTrue(t["overrides"])
                unknown = set(t["overrides"]) - known
                self.assertFalse(unknown, f"{t['id']} 含未知字段：{sorted(unknown)}")

    def test_template_placeholders_are_supported(self):
        valid = {name for name, _desc, _fn in PLACEHOLDERS}
        for t in list_builtins():
            with self.subTest(id=t["id"]):
                used = {tok for tok in t["overrides"].get("template", "").split()
                        if tok.startswith("{")}
                used = {tok.strip("\n|") for tok in used}
                bad = used - valid
                self.assertFalse(bad, f"{t['id']} 用了不存在的占位符：{sorted(bad)}")

    def test_mode_and_color_distribution(self):
        cfgs = [builtin_config(t["id"]) for t in list_builtins()]
        modes = [c.mode for c in cfgs]
        self.assertEqual(modes.count("frame"), 9)
        self.assertEqual(modes.count("overlay"), 3)
        self.assertGreaterEqual(len({c.border_color for c in cfgs}), 6)
        self.assertGreaterEqual(len({c.font_family for c in cfgs}), 4)

    def test_pixel_sizes_stay_automatic(self):
        """模板不写死像素：边框/字号/底部高度仍由短边自动换算。"""
        for c in (builtin_config(t["id"]) for t in list_builtins()):
            with self.subTest(id=c.template[:20]):
                self.assertEqual(c.border_px, 0)
                self.assertEqual(c.border_bottom_extra_px, 0)
                self.assertEqual(c.font_size_px, 0)


class BuiltinApiTest(unittest.TestCase):
    """``builtin_config()`` / ``list_builtins()`` 的只读与拷贝语义。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = self._tmp.name
        self.dir = os.path.join(self.base, "presets")
        os.makedirs(self.dir)
        self._old_config_path = config_mod.CONFIG_PATH
        self._old_paths_dir = paths.PRESET_DIR
        self._old_config_dir = config_mod.PRESET_DIR
        config_mod.CONFIG_PATH = os.path.join(self.base, "config.json")
        paths.PRESET_DIR = self.dir
        config_mod.PRESET_DIR = self.dir

    def tearDown(self):
        config_mod.CONFIG_PATH = self._old_config_path
        paths.PRESET_DIR = self._old_paths_dir
        config_mod.PRESET_DIR = self._old_config_dir
        self._tmp.cleanup()

    def _snapshot(self):
        files = sorted(os.listdir(self.dir))
        stamps = {f: os.stat(os.path.join(self.dir, f)).st_mtime_ns for f in files}
        return files, stamps

    def test_builtin_config_is_read_only(self):
        save_preset("已有预设", WatermarkConfig(template="{camera}"))
        before = self._snapshot()
        for t in list_builtins():
            self.assertIsInstance(builtin_config(t["id"]), WatermarkConfig)
        self.assertEqual(self._snapshot(), before)
        self.assertFalse(os.path.exists(config_mod.CONFIG_PATH))

    def test_unknown_id_raises_key_error(self):
        for bad in ("nope", "", "builtin:gallery_white"):
            with self.subTest(id=bad):
                with self.assertRaises(KeyError):
                    builtin_config(bad)
        self.assertEqual(os.listdir(self.dir), [])

    def test_list_builtins_returns_copies(self):
        first = list_builtins()
        first[0]["name"] = "被改掉的名字"
        first[0]["overrides"]["mode"] = "overlay"
        first[0]["overrides"]["border_color"] = "#000000"

        again = list_builtins()
        self.assertNotEqual(again[0]["name"], "被改掉的名字")
        self.assertNotEqual(again[0]["overrides"]["mode"], "overlay")
        self.assertNotEqual(again[0]["overrides"]["border_color"], "#000000")
        self.assertEqual(builtin_config(again[0]["id"]).border_color,
                         builtin_config("gallery_white").border_color)

    def test_builtin_config_instances_are_independent(self):
        a = builtin_config("gallery_white")
        b = builtin_config("gallery_white")
        a.template = "改过的"
        self.assertNotEqual(a.template, b.template)
        self.assertIsNot(a, b)


class BuiltinComboTest(unittest.TestCase):
    """离屏 MainWindow：分组结构、套用提示、内置项不可删。"""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = self._tmp.name
        self.dir = os.path.join(self.base, "presets")
        os.makedirs(self.dir)
        self._old_config_path = config_mod.CONFIG_PATH
        self._old_paths_dir = paths.PRESET_DIR
        self._old_config_dir = config_mod.PRESET_DIR
        config_mod.CONFIG_PATH = os.path.join(self.base, "config.json")
        paths.PRESET_DIR = self.dir
        config_mod.PRESET_DIR = self.dir

        from app.ui.main_window import MainWindow

        self.win = MainWindow()

    def tearDown(self):
        try:
            self.win.close()
        finally:
            self.win.deleteLater()
            self.app.processEvents()
            config_mod.CONFIG_PATH = self._old_config_path
            paths.PRESET_DIR = self._old_paths_dir
            config_mod.PRESET_DIR = self._old_config_dir
            self._tmp.cleanup()

    def _builtin_index(self, template_id):
        i = self.win.preset_combo.findData("builtin:" + template_id)
        self.assertGreaterEqual(i, 0)
        return i

    def test_combo_groups_builtins_before_user_presets(self):
        save_preset("我的一个", WatermarkConfig())
        self.win._refresh_preset_combo()
        combo = self.win.preset_combo

        datas = [combo.itemData(i) for i in range(combo.count())]
        builtin_datas = [d for d in datas if d and str(d).startswith("builtin:")]
        self.assertEqual(len(builtin_datas), 12)
        self.assertEqual(combo.itemText(0), "（当前配置）")
        self.assertIsNone(datas[1])                        # 分组前的分隔线
        self.assertIn("我的一个", datas)
        self.assertLess(datas.index(builtin_datas[-1]), datas.index("我的一个"))
        i = combo.findData("builtin:gallery_white")
        self.assertEqual(combo.itemText(i), "纯白画廊")
        self.assertTrue(combo.itemData(i, Qt.ItemDataRole.ToolTipRole))

    def test_group_headers_are_disabled(self):
        combo = self.win.preset_combo
        headers = [i for i in range(combo.count()) if combo.itemText(i) in ("内置模板", "我的预设")]
        self.assertEqual(len(headers), 2)
        for i in headers:
            self.assertFalse(combo.model().item(i).isEnabled())

    def test_selecting_builtin_applies_without_writing(self):
        before = sorted(os.listdir(self.dir))
        i = self._builtin_index("minimal_black")
        self.win.preset_combo.setCurrentIndex(i)

        self.assertEqual(self.win.cfg.mode, "frame")
        self.assertEqual(self.win.cfg.border_color, "#0E0E10")
        self.assertIn("已套用内置模板", self.win.status_label.text())
        self.assertIn("只读", self.win.status_label.text())
        self.assertEqual(sorted(os.listdir(self.dir)), before)
        self.assertFalse(os.path.exists(config_mod.CONFIG_PATH))

    def test_delete_on_builtin_only_warns_in_statusbar(self):
        save_preset("留着", WatermarkConfig())
        self.win._refresh_preset_combo()
        self.win.preset_combo.setCurrentIndex(self._builtin_index("overlay_white"))

        # 不该弹任何框：万一弹了就按「取消」处理，并断言根本没走到删除流程
        with mock.patch.object(QMessageBox, "question",
                               return_value=QMessageBox.StandardButton.No) as q:
            self.win._delete_preset()

        self.assertFalse(q.called)
        self.assertIn("只读", self.win.status_label.text())
        self.assertEqual(sorted(os.listdir(self.dir)), ["留着.json"])

    def test_rename_on_builtin_only_warns_in_statusbar(self):
        save_preset("留着", WatermarkConfig())
        self.win._refresh_preset_combo()
        index = self._builtin_index("overlay_white")
        self.win.preset_combo.setCurrentIndex(index)

        # 内置项只读：不该弹输入框，也不该报「预设不存在」
        with mock.patch.object(QInputDialog, "getText", return_value=("新名", True)) as g, \
             mock.patch.object(QMessageBox, "warning") as w:
            before_cfg = dataclasses.replace(self.win.cfg)
            self.win._rename_preset()

        self.assertFalse(g.called)
        self.assertFalse(w.called)
        self.assertIn("只读", self.win.status_label.text())
        self.assertEqual(self.win.preset_combo.currentIndex(), index)
        self.assertEqual(self.win.cfg, before_cfg)
        self.assertEqual(sorted(os.listdir(self.dir)), ["留着.json"])

    def test_switching_back_to_user_preset_still_loads(self):
        save_preset("我的模板", WatermarkConfig(template="{model}", border_color="#123456"))
        self.win._refresh_preset_combo()
        self.win.preset_combo.setCurrentIndex(self._builtin_index("gallery_white"))
        self.win.preset_combo.setCurrentIndex(self.win.preset_combo.findData("我的模板"))

        self.assertEqual(self.win.cfg.template, "{model}")
        self.assertEqual(self.win.cfg.border_color, "#123456")
        self.assertEqual(self.win.status_label.text(), "已载入预设「我的模板」")


if __name__ == "__main__":
    unittest.main()
