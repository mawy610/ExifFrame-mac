"""GUI 预设收口测试：保存冲突确认、重命名与错误提示（REQ-023 / REQ-024）。"""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from unittest import mock

from PySide6.QtWidgets import QApplication, QMessageBox

import app.config as config_mod
import app.paths as paths
from app.config import WatermarkConfig, to_dict
from app.presets import list_presets, load_preset, save_preset


class PresetGuiTest(unittest.TestCase):
    """离屏 MainWindow；预设目录与配置文件都指向临时目录。"""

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

    def _select(self, name):
        i = self.win.preset_combo.findData(name)
        self.assertGreaterEqual(i, 0)
        self.win.preset_combo.setCurrentIndex(i)

    def test_save_existing_asks_before_overwriting(self):
        save_preset("同名", WatermarkConfig(template="旧模板"))
        self.win._refresh_preset_combo()
        self.win.te_template.setPlainText("覆盖后模板")

        with mock.patch("PySide6.QtWidgets.QInputDialog.getText",
                        return_value=("同名", True)), \
             mock.patch("PySide6.QtWidgets.QMessageBox.question",
                        return_value=QMessageBox.StandardButton.No):
            self.win._save_preset_dialog()

        self.assertEqual(load_preset("同名").template, "旧模板")

        with mock.patch("PySide6.QtWidgets.QInputDialog.getText",
                        return_value=("同名", True)), \
             mock.patch("PySide6.QtWidgets.QMessageBox.question",
                        return_value=QMessageBox.StandardButton.Yes):
            self.win._save_preset_dialog()

        self.assertEqual(load_preset("同名").template, "覆盖后模板")
        self.assertEqual(self.win.preset_combo.currentData(), "同名")
        self.assertIn("同名", self.win.status_label.text())

    def test_rename_preset_updates_files_and_selection(self):
        save_preset("旧 名", WatermarkConfig(border_px=12))
        self.win._refresh_preset_combo()
        self._select("旧 名")

        with mock.patch("PySide6.QtWidgets.QInputDialog.getText",
                        return_value=("新 名", True)):
            self.win._rename_preset()

        self.assertFalse(os.path.exists(os.path.join(self.dir, "旧 名.json")))
        self.assertTrue(os.path.isfile(os.path.join(self.dir, "新 名.json")))
        self.assertEqual(self.win.preset_combo.currentData(), "新 名")
        self.assertIn("新 名", self.win.status_label.text())

    def test_rename_conflict_warns_without_changing_selection(self):
        save_preset("甲", WatermarkConfig())
        save_preset("乙", WatermarkConfig())
        self.win._refresh_preset_combo()
        self._select("甲")

        with mock.patch("PySide6.QtWidgets.QInputDialog.getText",
                        return_value=("乙", True)), \
             mock.patch("PySide6.QtWidgets.QMessageBox.warning") as warning:
            self.win._rename_preset()

        self.assertTrue(warning.called)
        self.assertEqual(self.win.preset_combo.currentData(), "甲")
        self.assertEqual(set(list_presets()), {"甲", "乙"})

    def test_rename_path_like_name_warns(self):
        save_preset("甲", WatermarkConfig())
        self.win._refresh_preset_combo()
        self._select("甲")

        with mock.patch("PySide6.QtWidgets.QInputDialog.getText",
                        return_value=("a/b", True)), \
             mock.patch("PySide6.QtWidgets.QMessageBox.warning") as warning:
            self.win._rename_preset()

        self.assertTrue(warning.called)
        self.assertEqual(set(list_presets()), {"甲"})

    def test_rename_without_selection_informs(self):
        self.win.preset_combo.setCurrentIndex(0)

        with mock.patch("PySide6.QtWidgets.QMessageBox.information") as info:
            self.win._rename_preset()

        self.assertTrue(info.called)

    # -------------------------------------------------- 导入 / 导出

    def _external_preset(self, filename: str, name: str = "",
                         template: str = "外部模板") -> str:
        """在预设目录之外写一份 v1 预设，模拟用户从别处拿到的 JSON。"""
        payload = {
            "schema_version": 1,
            "name": name,
            "watermark": to_dict(WatermarkConfig(template=template)),
        }
        path = os.path.join(self.base, filename)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False)
        return path

    def test_import_preset_adds_to_list_and_selects(self):
        src = self._external_preset("外部导入.json", name="文件内名")

        with mock.patch("PySide6.QtWidgets.QFileDialog.getOpenFileName",
                        return_value=(src, "预设 JSON (*.json)")), \
             mock.patch("PySide6.QtWidgets.QInputDialog.getText",
                        return_value=("导入名", True)):
            self.win._import_preset_dialog()

        self.assertIn("导入名", list_presets())
        self.assertEqual(self.win.preset_combo.currentData(), "导入名")
        self.assertIn("导入名", self.win.status_label.text())
        self.assertEqual(load_preset("导入名").template, "外部模板")

    def test_import_preset_blank_name_uses_json_name(self):
        src = self._external_preset("文件名预设.json", name="JSON 内名")

        with mock.patch("PySide6.QtWidgets.QFileDialog.getOpenFileName",
                        return_value=(src, "预设 JSON (*.json)")), \
             mock.patch("PySide6.QtWidgets.QInputDialog.getText",
                        return_value=("   ", True)):
            self.win._import_preset_dialog()

        self.assertIn("JSON 内名", list_presets())
        self.assertNotIn("文件名预设", list_presets())
        self.assertEqual(self.win.preset_combo.currentData(), "JSON 内名")

    def test_import_cancel_does_nothing(self):
        src = self._external_preset("取消.json", name="不该导入")

        with mock.patch("PySide6.QtWidgets.QFileDialog.getOpenFileName",
                        return_value=(src, "预设 JSON (*.json)")), \
             mock.patch("PySide6.QtWidgets.QInputDialog.getText",
                        return_value=("", False)):
            self.win._import_preset_dialog()

        self.assertEqual(list_presets(), [])

    def test_import_bad_json_warns_and_keeps_list(self):
        before = list_presets()
        bad = os.path.join(self.base, "坏预设.json")
        with open(bad, "w", encoding="utf-8") as f:
            f.write("{ 这不是合法 JSON")

        with mock.patch("PySide6.QtWidgets.QFileDialog.getOpenFileName",
                        return_value=(bad, "预设 JSON (*.json)")), \
             mock.patch("PySide6.QtWidgets.QInputDialog.getText",
                        return_value=("坏预设", True)), \
             mock.patch("PySide6.QtWidgets.QMessageBox.warning") as warning:
            self.win._import_preset_dialog()

        self.assertTrue(warning.called)
        self.assertEqual(list_presets(), before)
        self.assertEqual(self.win.preset_combo.currentData(), "")

    def test_import_name_conflict_warns_and_keeps_existing(self):
        save_preset("已存在", WatermarkConfig(template="原内容"))
        src = self._external_preset("冲突.json", name="已存在", template="新内容")

        with mock.patch("PySide6.QtWidgets.QFileDialog.getOpenFileName",
                        return_value=(src, "预设 JSON (*.json)")), \
             mock.patch("PySide6.QtWidgets.QInputDialog.getText",
                        return_value=("", True)), \
             mock.patch("PySide6.QtWidgets.QMessageBox.warning") as warning:
            self.win._import_preset_dialog()

        self.assertTrue(warning.called)
        self.assertEqual(load_preset("已存在").template, "原内容")
        self.assertEqual(set(list_presets()), {"已存在"})

    def test_export_preset_writes_schema_v1_json(self):
        save_preset("导出源", WatermarkConfig(template="{camera}"))
        self.win._refresh_preset_combo()
        self._select("导出源")
        out = os.path.join(self.base, "导出文件.json")

        with mock.patch("PySide6.QtWidgets.QFileDialog.getSaveFileName",
                        return_value=(out, "预设 JSON (*.json)")):
            self.win._export_preset_dialog()

        self.assertTrue(os.path.isfile(out))
        with open(out, encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data["schema_version"], 1)
        self.assertEqual(data["name"], "导出源")
        self.assertIn("watermark", data)
        self.assertNotIn("ui", data)
        self.assertIn("已导出", self.win.status_label.text())

    def test_export_without_selection_informs(self):
        self.win.preset_combo.setCurrentIndex(0)

        with mock.patch("PySide6.QtWidgets.QFileDialog.getSaveFileName") as dialog, \
             mock.patch("PySide6.QtWidgets.QMessageBox.information") as info:
            self.win._export_preset_dialog()

        self.assertTrue(info.called)
        dialog.assert_not_called()

    def test_export_write_failure_warns(self):
        save_preset("导出源", WatermarkConfig())
        self.win._refresh_preset_combo()
        self._select("导出源")
        # 目标是已存在的目录：原子写替换失败，应走 PresetError -> warning，而不是崩溃
        out = os.path.join(self.base, "目录")
        os.makedirs(out)

        with mock.patch("PySide6.QtWidgets.QFileDialog.getSaveFileName",
                        return_value=(out, "预设 JSON (*.json)")), \
             mock.patch("PySide6.QtWidgets.QMessageBox.warning") as warning:
            self.win._export_preset_dialog()

        self.assertTrue(warning.called)
        self.assertIn("导出源", list_presets())


if __name__ == "__main__":
    unittest.main()
