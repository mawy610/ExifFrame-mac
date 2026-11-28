"""配置页签：EXIF 详情。"""
from __future__ import annotations

from PySide6.QtWidgets import QTableWidget, QVBoxLayout, QWidget


class ExifTabMixin:
    # -------------------------------------------------- 配置页：EXIF

    def _tab_exif(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(12, 12, 12, 12)
        self.exif_table = QTableWidget(0, 2)
        self.exif_table.setHorizontalHeaderLabels(["字段", "值"])
        self.exif_table.horizontalHeader().setStretchLastSection(True)
        self.exif_table.setColumnWidth(0, 220)
        self.exif_table.setAlternatingRowColors(True)
        self.exif_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        v.addWidget(self.exif_table)
        return page
