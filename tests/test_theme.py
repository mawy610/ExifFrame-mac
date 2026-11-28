"""主题与界面设置持久化测试（REQ-017 / REQ-005）。

离屏 Qt 由 ``tests/__init__.py`` 统一设置；构造 MainWindow 前先把
``app.config.CONFIG_PATH`` 指向临时目录，确保绝不读写真实配置文件。
"""
from __future__ import annotations

import os
import tempfile
import unittest

from PySide6.QtWidgets import QApplication

import app.config as config_mod
from app.config import UiSettings
from app.ui.preview import LruCache
from app.ui.theme import THEME_NAMES, TOKENS, build_qss

REQUIRED_KEYS = {
    "bg", "panel", "text", "muted", "accent", "accent_hover", "border",
    "selection", "hover", "input_bg", "toolbar_bg", "tab_bg", "danger",
    "danger_hover", "disabled_text", "disabled_bg", "preview_bg", "scrollbar",
}


class ThemeQssTest(unittest.TestCase):
    """不依赖窗口的纯 QSS/令牌测试。"""

    def test_build_qss_light_and_dark(self):
        light, dark = build_qss("light"), build_qss("dark")
        self.assertTrue(light.strip())
        self.assertTrue(dark.strip())
        self.assertNotEqual(light, dark)
        for qss in (light, dark):
            self.assertIn("QWidget", qss)
            self.assertIn("QGraphicsView#previewView", qss)

    def test_unknown_theme_falls_back_to_light(self):
        self.assertEqual(build_qss("nope"), build_qss("light"))
        self.assertEqual(build_qss(), build_qss("light"))

    def test_token_key_sets_match(self):
        self.assertEqual(set(THEME_NAMES), {"light", "dark"})
        self.assertEqual(set(TOKENS["light"]), set(TOKENS["dark"]))
        for name in THEME_NAMES:
            self.assertTrue(REQUIRED_KEYS <= set(TOKENS[name]), name)

    def test_tokens_are_used_in_qss(self):
        for name in THEME_NAMES:
            qss = build_qss(name)
            self.assertIn(TOKENS[name]["preview_bg"], qss)
            self.assertIn(TOKENS[name]["accent"], qss)


class MainWindowThemeTest(unittest.TestCase):
    """离屏 MainWindow：主题切换、缓存不变、设置持久化。"""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old_config_path = config_mod.CONFIG_PATH
        config_mod.CONFIG_PATH = os.path.join(self._tmp.name, "config.json")

        from app.ui.main_window import MainWindow

        self.win = MainWindow()

    def tearDown(self):
        try:
            self.win.close()
        finally:
            self.win.deleteLater()
            self.app.processEvents()
            config_mod.CONFIG_PATH = self._old_config_path
            self._tmp.cleanup()

    # -------------------------------------------------- 主题

    def test_apply_theme_dark_then_light(self):
        self.win._apply_theme("dark")
        self.assertEqual(self.win.styleSheet(), build_qss("dark"))
        self.assertEqual(self.win.ui.theme, "dark")
        self.assertEqual(self.win.cb_theme.currentData(), "dark")
        self.assertEqual(self.win.preview._theme, "dark")

        self.win._apply_theme("light")
        self.assertEqual(self.win.styleSheet(), build_qss("light"))
        self.assertEqual(self.win.ui.theme, "light")
        self.assertEqual(self.win.cb_theme.currentData(), "light")
        self.assertEqual(self.win.preview._theme, "light")

    def test_combo_switch_applies_theme(self):
        i = self.win.cb_theme.findData("dark")
        self.assertGreaterEqual(i, 0)
        self.win.cb_theme.setCurrentIndex(i)
        self.assertEqual(self.win.ui.theme, "dark")
        self.assertEqual(self.win.styleSheet(), build_qss("dark"))

    def test_theme_switch_keeps_preview_cache(self):
        key = ("x", 0, 0)
        self.assertIsInstance(self.win._preview_cache, LruCache)
        self.win._preview_cache.put(key, (None, 1.0))
        self.win._apply_theme("dark")
        self.assertIn(key, self.win._preview_cache)
        self.win._apply_theme("light")
        self.assertIn(key, self.win._preview_cache)

    # -------------------------------------------------- 并发设置持久化

    def test_jobs_and_theme_persist_to_config(self):
        before = config_mod.load_app_config()
        self.assertEqual(before.ui.theme, "light")

        self.win.sb_jobs.setValue(7)
        self.assertEqual(self.win.ui.export_jobs, 7)
        self.win._apply_theme("dark")
        self.win._persist_config()

        after = config_mod.load_app_config()
        self.assertEqual(after.ui.export_jobs, 7)
        self.assertEqual(after.ui.theme, "dark")
        self.assertIsInstance(after.ui, UiSettings)
        self.assertTrue(os.path.isfile(config_mod.CONFIG_PATH))

    def test_default_jobs_from_cpu_count(self):
        self.assertGreaterEqual(self.win.sb_jobs.value(), 1)
        self.assertLessEqual(self.win.sb_jobs.value(), 64)
        self.assertEqual(self.win.sb_jobs.value(), self.win.ui.export_jobs)


if __name__ == "__main__":
    unittest.main()
