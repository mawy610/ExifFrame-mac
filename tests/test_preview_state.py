"""B4 预览状态与视图的单元测试（REQ-014/015/016）。"""
from __future__ import annotations

import os
import tempfile
import unittest

from PIL import Image
from PySide6.QtCore import QPoint
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import QApplication

from app.config import WatermarkConfig
from app.renderer import frame_content_offset
from app.ui.preview import LruCache, PreviewMixin, PreviewView
from app.ui.preview_state import MAX_ZOOM, MIN_ZOOM, PreviewState


class PreviewStateTest(unittest.TestCase):
    def test_default_zoom(self) -> None:
        st = PreviewState()
        self.assertEqual(st.zoom, 1.0)
        self.assertEqual(st.compare, 0.0)
        self.assertTrue(st.fit)

    def test_set_zoom_clamps_and_leaves_fit(self) -> None:
        st = PreviewState()
        st.fit = True
        self.assertEqual(st.set_zoom(0.01), MIN_ZOOM)
        self.assertEqual(st.zoom, MIN_ZOOM)
        self.assertFalse(st.fit)

        self.assertEqual(st.set_zoom(9), MAX_ZOOM)
        self.assertEqual(st.zoom, MAX_ZOOM)

    def test_zoom_by_clamps(self) -> None:
        st = PreviewState()
        for _ in range(30):
            st.zoom_by(1.25)
        self.assertEqual(st.zoom, MAX_ZOOM)
        for _ in range(30):
            st.zoom_by(0.8)
        self.assertEqual(st.zoom, MIN_ZOOM)

    def test_compare_clamps(self) -> None:
        st = PreviewState()
        st.set_compare(-1)
        self.assertEqual(st.compare, 0.0)
        st.set_compare(2)
        self.assertEqual(st.compare, 1.0)
        st.set_compare(0.375)
        self.assertAlmostEqual(st.compare, 0.375)

    def test_fit_to_window(self) -> None:
        st = PreviewState()
        st.set_zoom(3.0)
        st.fit_to_window()
        self.assertTrue(st.fit)


class FrameContentOffsetTest(unittest.TestCase):
    def test_frame_with_explicit_border(self) -> None:
        cfg = WatermarkConfig(mode="frame", border_px=40)
        self.assertEqual(frame_content_offset(cfg, (1000, 800), 1), (40, 40))
        self.assertEqual(frame_content_offset(cfg, (1000, 800), 0.5), (20, 20))

    def test_overlay_has_no_offset(self) -> None:
        cfg = WatermarkConfig(mode="overlay", border_px=40)
        self.assertEqual(frame_content_offset(cfg, (1000, 800), 1), (0, 0))


class PreviewViewSmokeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.view = PreviewView()
        self.view.resize(400, 300)
        self.rendered = QPixmap(100, 80)
        self.rendered.fill(QColor("#ff0000"))
        self.original = QPixmap(100, 80)
        self.original.fill(QColor("#0000ff"))
        self.view.set_images(self.rendered, self.original, QPoint(5, 5))

    def tearDown(self) -> None:
        self.view.close()
        self.view.deleteLater()

    def test_compare_clip(self) -> None:
        self.view.set_compare(0.5)
        self.assertAlmostEqual(self.view.original_item.clipRect().width(), 45.0)
        self.view.set_compare(0)
        self.assertEqual(self.view.original_item.clipRect().width(), 0.0)
        self.view.set_compare(1)
        self.assertAlmostEqual(self.view.original_item.clipRect().width(), 95.0)

    def test_zoom_and_fit(self) -> None:
        self.view.set_zoom(0.01)
        self.assertAlmostEqual(self.view.transform().m11(), MIN_ZOOM)
        self.assertFalse(self.view.state.fit)
        self.view.set_zoom(9)
        self.assertAlmostEqual(self.view.transform().m11(), MAX_ZOOM)
        self.view.fit_to_window()
        self.assertTrue(self.view.state.fit)

    def test_show_message(self) -> None:
        self.view.show_message("暂无照片")
        self.assertFalse(self.view._has_images)
        self.assertIsNotNone(self.view._text_item)
        self.assertGreater(self.view._scene.sceneRect().width(), 0)


class PreviewScrollBoundaryTest(unittest.TestCase):
    """REQ-015：拖动平移的边界 clamp（真实 QScrollBar 范围，不靠模拟）。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.view = PreviewView()
        self.view.resize(320, 240)
        self.view.show()
        self.app.processEvents()
        rendered = QPixmap(1200, 900)
        rendered.fill(QColor("#ff0000"))
        original = QPixmap(1200, 900)
        original.fill(QColor("#0000ff"))
        self.view.set_images(rendered, original, QPoint(0, 0))
        self.view.set_zoom(8.0)
        self.app.processEvents()

    def tearDown(self) -> None:
        self.view.close()
        self.view.deleteLater()
        self.app.processEvents()

    def _assert_scroll_bounds(self, bar) -> None:
        self.assertGreater(bar.maximum(), 0)
        bar.setValue(bar.maximum())
        self.assertEqual(bar.value(), bar.maximum())
        # 超出上限的赋值必须被 Qt 钳制在 maximum，而不是滚出场景
        bar.setValue(bar.maximum() + 100)
        self.assertEqual(bar.value(), bar.maximum())

        bar.setValue(0)
        self.assertEqual(bar.value(), 0)
        bar.setValue(-100)
        self.assertEqual(bar.value(), 0)

    def test_horizontal_scroll_clamps_to_bounds(self) -> None:
        self._assert_scroll_bounds(self.view.horizontalScrollBar())

    def test_vertical_scroll_clamps_to_bounds(self) -> None:
        self._assert_scroll_bounds(self.view.verticalScrollBar())


class PreviewCacheTest(unittest.TestCase):
    """REQ-018：LRU 逐出与 mtime 失效。"""

    def test_lru_evicts_oldest_when_over_capacity(self) -> None:
        cache = LruCache(maxsize=2)
        cache.put("a", 1)
        cache.put("b", 2)
        cache.put("c", 3)

        self.assertNotIn("a", cache)
        self.assertIn("b", cache)
        self.assertIn("c", cache)
        self.assertEqual(cache.get("b"), 2)
        self.assertEqual(cache.get("c"), 3)

    def test_mtime_change_invalidates_source_key(self) -> None:
        class _Stub(PreviewMixin):
            def __init__(self) -> None:
                self._preview_cache = LruCache(2)

        stub = _Stub()
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "photo.png")
            Image.new("RGB", (12, 8), (255, 0, 0)).save(path)

            key1 = stub._source_key(path)
            st = os.stat(path)
            os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))
            key2 = stub._source_key(path)

            self.assertNotEqual(key1, key2)
            stub._preview_cache.put(key1, ("旧图", 1.0))
            self.assertIsNone(stub._preview_cache.get(key2))


if __name__ == "__main__":
    unittest.main()
