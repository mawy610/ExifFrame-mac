"""离屏 GUI 冒烟单测（REQ-001 / REQ-020，架构 §9.1）。

不启动事件循环、不读真实照片：只验证主题往返、下拉同步、缩放钳制、
对比滑块裁剪与缓存跨主题保留。Qt 离屏由 ``tests/__init__.py`` 统一设置。
"""
from __future__ import annotations

import os
import tempfile
import unittest

from PySide6.QtCore import QPoint, QRectF
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import QApplication

import app.config as config_mod
from app.ui.theme import build_qss, theme_tokens


class GuiSmokeTest(unittest.TestCase):
    """MainWindow 的无照片冒烟测试。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._old_config_path = config_mod.CONFIG_PATH
        config_mod.CONFIG_PATH = os.path.join(self._tmp.name, "config.json")

        from app.ui.main_window import MainWindow

        self.win = MainWindow()

    def tearDown(self) -> None:
        try:
            self.win.close()
        finally:
            self.win.deleteLater()
            self.app.processEvents()
            config_mod.CONFIG_PATH = self._old_config_path
            self._tmp.cleanup()

    # -------------------------------------------------- 主题

    def test_theme_roundtrip(self) -> None:
        self.win._apply_theme("dark")
        self.assertEqual(self.win.styleSheet(), build_qss("dark"))
        self.assertEqual(self.win.ui.theme, "dark")
        self.assertEqual(self.win.preview._theme, "dark")
        self.assertEqual(self.win.preview._bg.name(),
                         theme_tokens("dark")["preview_bg"].lower())

        self.win._apply_theme("light")
        self.assertEqual(self.win.styleSheet(), build_qss("light"))
        self.assertEqual(self.win.ui.theme, "light")
        self.assertEqual(self.win.preview._theme, "light")
        self.assertEqual(self.win.preview._bg.name(),
                         theme_tokens("light")["preview_bg"].lower())

    def test_theme_combo_stays_in_sync(self) -> None:
        self.win._apply_theme("dark")
        self.assertEqual(self.win.cb_theme.currentData(), "dark")
        self.win._apply_theme("light")
        self.assertEqual(self.win.cb_theme.currentData(), "light")

        # 再走一遍下拉框信号路径
        i = self.win.cb_theme.findData("dark")
        self.assertGreaterEqual(i, 0)
        self.win.cb_theme.setCurrentIndex(i)
        self.assertEqual(self.win.ui.theme, "dark")
        self.assertEqual(self.win.styleSheet(), build_qss("dark"))

    def test_draw_background_uses_theme_color(self) -> None:
        for theme in ("light", "dark"):
            self.win._apply_theme(theme)
            pix = QPixmap(24, 24)
            pix.fill()
            painter = QPainter(pix)
            try:
                self.win.preview.drawBackground(painter, QRectF(0, 0, 24, 24))
            finally:
                painter.end()
            got = pix.toImage().pixelColor(12, 12).name()
            self.assertEqual(got, theme_tokens(theme)["preview_bg"].lower(), theme)

    # -------------------------------------------------- 缩放 / 对比

    def test_zoom_clamped_to_10_800_percent(self) -> None:
        self.win.preview.set_zoom(0.001)
        self.assertAlmostEqual(self.win.preview.transform().m11(), 0.1, places=3)
        self.win.preview.set_zoom(99)
        self.assertAlmostEqual(self.win.preview.transform().m11(), 8.0, places=3)
        # 退出「适应窗口」后状态也应是钳制值
        self.assertAlmostEqual(self.win.preview.state.zoom, 8.0, places=3)
        self.assertFalse(self.win.preview.state.fit)

    def test_compare_slider_drives_original_clip(self) -> None:
        rendered, original = QPixmap(500, 320), QPixmap(400, 280)
        rendered.fill()
        original.fill()
        self.win.preview.set_images(rendered, original, QPoint(20, 0))

        self.win.slider_compare.setValue(1000)
        # 1.0 * 500 - 20 = 480，但原图只有 400 宽，裁剪上限是原图宽度
        self.assertAlmostEqual(self.win.preview.original_item.clipRect().width(), 400.0, places=1)
        self.win.slider_compare.setValue(0)
        self.assertEqual(self.win.preview.original_item.clipRect().width(), 0.0)

    def test_theme_switch_keeps_preview_cache(self) -> None:
        key = ("__gui_smoke__", 0, 0)
        self.win._preview_cache.put(key, (None, 1.0))
        self.win._apply_theme("dark")
        self.assertIn(key, self.win._preview_cache)
        self.win._apply_theme("light")
        self.assertIn(key, self.win._preview_cache)

    # -------------------------------------------------- 关闭

    def test_window_closes(self) -> None:
        self.win.show()
        self.assertTrue(self.win.isVisible())
        self.win.close()
        self.assertFalse(self.win.isVisible())


if __name__ == "__main__":
    unittest.main()
