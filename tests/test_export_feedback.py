"""导出反馈测试：取消/异常时界面文案与 stats 兜底（REQ-003 / REQ-008）。"""
from __future__ import annotations

import types
import unittest

from PySide6.QtWidgets import QApplication

import app.ui.workers as workers
from app.config import WatermarkConfig
from app.ui.main_window import MainWindow
from app.ui.workers import ExportWorker


class ExportSummaryTest(unittest.TestCase):
    """不构造窗口，只测纯文案逻辑。"""

    def test_normal_summary(self):
        title, text = MainWindow._export_summary(
            {"ok": 3, "failed": [("a.jpg", "x")], "seconds": 1.26,
             "cancelled": False, "unprocessed": 0})

        self.assertEqual(title, "导出完成")
        self.assertIn("成功 3 张", text)
        self.assertIn("失败 1 张", text)
        self.assertIn("用时 1.3 秒", text)

    def test_cancelled_summary(self):
        title, text = MainWindow._export_summary(
            {"ok": 2, "failed": [], "seconds": 0.4,
             "cancelled": True, "unprocessed": 5})

        self.assertEqual(title, "已取消")
        self.assertIn("成功 2 张", text)
        self.assertIn("未处理 5 张", text)
        self.assertNotIn("失败", text)


class ExportWorkerFallbackTest(unittest.TestCase):
    """export_many 抛异常时 done 仍须发射完整 stats，避免界面卡在导出中。"""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_worker_emits_fallback_stats(self):
        original = workers.batch.export_many

        def boom(*args, **kwargs):
            raise RuntimeError("boom")

        workers.batch.export_many = boom
        try:
            info = types.SimpleNamespace(path="/tmp/a.jpg")
            worker = ExportWorker([info], WatermarkConfig())
            got = []
            worker.done.connect(got.append)
            worker.run()
            self.app.processEvents()
        finally:
            workers.batch.export_many = original

        self.assertEqual(len(got), 1)
        stats = got[0]
        self.assertEqual(stats["total"], 1)
        self.assertEqual(stats["ok"], 0)
        self.assertEqual(stats["failed"], [("/tmp/a.jpg", "boom")])
        self.assertEqual(stats["outputs"], [])
        self.assertEqual(stats["seconds"], 0.0)
        self.assertFalse(stats["cancelled"])
        self.assertEqual(stats["unprocessed"], 1)


if __name__ == "__main__":
    unittest.main()
