"""P0-2 配置安全模式回归：坏配置绝不被静默重写（迭代 1 · 数据安全）。

覆盖：坏 JSON / 无效 UTF-8 / schema 高于当前 / 文件不可读 四种情况下，
加载后原文件字节不变；GUI 关窗不写回；显式“备份并重置”能留下 .bak-<时间戳>
并写入可用的新配置。
"""
from __future__ import annotations

import json
import os
import tempfile
import unittest

from PySide6.QtWidgets import QApplication, QMessageBox

import app.config as config_mod
from app import schema


def snapshot(path: str) -> bytes:
    with open(path, "rb") as f:
        return f.read()


class ConfigStateTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._old_config_path = config_mod.CONFIG_PATH
        config_mod.CONFIG_PATH = os.path.join(self._tmp.name, "config.json")

    def tearDown(self) -> None:
        config_mod.CONFIG_PATH = self._old_config_path
        self._tmp.cleanup()

    def _write(self, data: bytes) -> str:
        path = config_mod.CONFIG_PATH
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
        return path

    # -------------------------------------------------- 四种坏配置：字节不动

    def test_bad_json_keeps_file_and_uses_defaults(self) -> None:
        path = self._write(b'{"watermark": {broken json')
        cfg, st = config_mod.load_app_config_state()

        self.assertEqual(st.state, schema.CONFIG_STATE_INVALID)
        self.assertFalse(st.writable)
        self.assertIn("JSON", st.message)
        self.assertEqual(st.path, path)
        self.assertEqual(cfg.watermark.suffix, "_wm", "坏配置时退回默认设置")
        self.assertNotIn(b"\x00", snapshot(path))

    def test_bad_json_bytes_unchanged(self) -> None:
        raw = b'{"watermark": {"suffix": "\xe4\xb8\xad" '  # 截断的 JSON
        path = self._write(raw)
        config_mod.load_app_config_state()
        self.assertEqual(snapshot(path), raw)

    def test_invalid_utf8_keeps_file(self) -> None:
        raw = b'{"watermark": {"template": "\xff\xfe\x80"}}'
        path = self._write(raw)
        _cfg, st = config_mod.load_app_config_state()

        self.assertEqual(st.state, schema.CONFIG_STATE_INVALID)
        self.assertFalse(st.writable)
        self.assertEqual(snapshot(path), raw)

    def test_future_schema_keeps_file(self) -> None:
        raw = json.dumps({"schema_version": schema.SCHEMA_VERSION + 1,
                          "watermark": {"suffix": "_new"}}).encode("utf-8")
        path = self._write(raw)
        _cfg, st = config_mod.load_app_config_state()

        self.assertEqual(st.state, schema.CONFIG_STATE_FUTURE_SCHEMA)
        self.assertFalse(st.writable)
        self.assertIn("版本", st.message)
        self.assertEqual(snapshot(path), raw)

    def test_unreadable_file_keeps_file(self) -> None:
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            self.skipTest("root 身份下 chmod 拦不住读取")
        raw = json.dumps({"schema_version": schema.SCHEMA_VERSION}).encode("utf-8")
        path = self._write(raw)
        os.chmod(path, 0o000)
        try:
            _cfg, st = config_mod.load_app_config_state()
            self.assertEqual(st.state, schema.CONFIG_STATE_IO_ERROR)
            self.assertFalse(st.writable)
        finally:
            os.chmod(path, 0o644)
        self.assertEqual(snapshot(path), raw)

    def test_missing_file_is_writable(self) -> None:
        _cfg, st = config_mod.load_app_config_state()
        self.assertEqual(st.state, schema.CONFIG_STATE_MISSING)
        self.assertTrue(st.writable)

    # -------------------------------------------------- 显式重置：先备份再写默认

    def test_backup_and_reset_writes_backup_then_defaults(self) -> None:
        raw = b"{not json at all"
        path = self._write(raw)

        bak = config_mod.backup_and_reset_config()

        self.assertTrue(os.path.isfile(bak))
        self.assertTrue(os.path.basename(bak).startswith("config.json.bak-"))
        self.assertEqual(snapshot(bak), raw, "备份必须是原文件字节")
        _cfg, st = config_mod.load_app_config_state()
        self.assertEqual(st.state, schema.CONFIG_STATE_OK)
        self.assertTrue(st.writable)

    def test_save_app_config_writes_structured_v1(self) -> None:
        # 显式写盘仍然可用（GUI 只在状态可写时才调用它），且写出的是结构化 v1。
        path = config_mod.CONFIG_PATH
        ac = config_mod.AppConfig()
        config_mod.save_app_config(ac, path)
        data = json.loads(snapshot(path).decode("utf-8"))
        self.assertEqual(data["schema_version"], schema.SCHEMA_VERSION)
        self.assertIn("watermark", data)


class ConfigSafeModeGuiTest(unittest.TestCase):
    """坏配置下启动不阻塞、不写回；显式重置走通。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._old_config_path = config_mod.CONFIG_PATH
        self.raw = b'{"watermark": {"suffix": "_broken"'
        self.path = os.path.join(self._tmp.name, "config.json")
        with open(self.path, "wb") as f:
            f.write(self.raw)
        config_mod.CONFIG_PATH = self.path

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

    def test_bad_config_shows_notice_and_blocks_autosave(self) -> None:
        self.assertEqual(self.win.config_state.state, schema.CONFIG_STATE_INVALID)
        self.assertFalse(self.win.btn_config_reset.isHidden())
        self.assertFalse(self.win.btn_config_save_as.isHidden())
        self.assertIn("config.json", self.win.config_notice.text())

        self.win.close()
        self.app.processEvents()
        self.assertEqual(snapshot(self.path), self.raw, "关窗不能覆盖坏配置")

    def test_explicit_reset_from_gui(self) -> None:
        orig = QMessageBox.question
        QMessageBox.question = staticmethod(
            lambda *a, **k: QMessageBox.StandardButton.Yes)
        try:
            self.win._config_backup_reset()
        finally:
            QMessageBox.question = orig

        baks = [n for n in os.listdir(self._tmp.name) if ".bak-" in n]
        self.assertEqual(len(baks), 1, baks)
        self.assertEqual(snapshot(os.path.join(self._tmp.name, baks[0])), self.raw)
        self.assertEqual(self.win.config_state.state, schema.CONFIG_STATE_OK)
        self.assertTrue(self.win.config_state.writable)
        self.assertTrue(self.win.btn_config_reset.isHidden())


if __name__ == "__main__":
    unittest.main()
