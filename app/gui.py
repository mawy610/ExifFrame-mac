"""ExifFrame 图形界面（PySide6）。

实现已拆分到 app/ui/ 包；本模块只做兼容 re-export，保持既有导入路径不变。
"""
from __future__ import annotations

from .ui.binder import Binder
from .ui.main_window import MainWindow, run
from .ui.theme import APP_TITLE, FILE_FILTER, QSS
from .ui.widgets import ColorButton, pil_to_qimage, pil_to_pixmap
from .ui.workers import ExportWorker, ScanWorker

__all__ = [
    "APP_TITLE",
    "FILE_FILTER",
    "QSS",
    "ColorButton",
    "pil_to_qimage",
    "pil_to_pixmap",
    "ScanWorker",
    "ExportWorker",
    "Binder",
    "MainWindow",
    "run",
]
