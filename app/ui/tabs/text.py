"""配置页签：文字。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
    QGroupBox,
    QLabel,
    QScrollArea,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ...config import FONT_FAMILIES
from ..widgets import ColorButton


class TextTabMixin:
    # -------------------------------------------------- 配置页：文字

    def _tab_text(self) -> QWidget:
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(12, 12, 12, 12)
        v.setSpacing(10)

        g1 = QGroupBox("字体")
        g = QGridLayout(g1)
        g.setHorizontalSpacing(10)
        g.setVerticalSpacing(8)
        g.addWidget(QLabel("标题字体"), 0, 0)
        c1 = QComboBox()
        for k, meta in FONT_FAMILIES.items():
            c1.addItem(meta["label"], k)
        g.addWidget(c1, 0, 1)
        self.bind.add(c1, "title_font_family", "combo_data")
        g.addWidget(QLabel("正文字体"), 0, 2)
        c2 = QComboBox()
        for k, meta in FONT_FAMILIES.items():
            c2.addItem(meta["label"], k)
        g.addWidget(c2, 0, 3)
        self.bind.add(c2, "font_family", "combo_data")

        g.addWidget(QLabel("字号"), 1, 0)
        w = QSpinBox()
        w.setRange(0, 800)
        w.setSuffix(" px")
        w.setSpecialValueText("自动")
        w.setToolTip("0 = 自动（照片短边的 1.6%）")
        g.addWidget(w, 1, 1)
        self.bind.add(w, "font_size_px", "int")
        g.addWidget(QLabel("标题字号倍率"), 1, 2)
        w = QDoubleSpinBox()
        w.setRange(0.6, 3.0)
        w.setSingleStep(0.02)
        w.setDecimals(2)
        g.addWidget(w, 1, 3)
        self.bind.add(w, "title_scale", "float")

        w = QCheckBox("标题加粗")
        g.addWidget(w, 2, 0)
        self.bind.add(w, "title_bold", "bool")
        g.addWidget(QLabel("标题字间距"), 2, 2)
        w = QDoubleSpinBox()
        w.setRange(0.0, 1.0)
        w.setSingleStep(0.01)
        w.setDecimals(2)
        w.setToolTip("单位 em，相对字号")
        g.addWidget(w, 2, 3)
        self.bind.add(w, "tracking_title", "float")
        g.addWidget(QLabel("正文字间距"), 3, 2)
        w = QDoubleSpinBox()
        w.setRange(0.0, 1.0)
        w.setSingleStep(0.01)
        w.setDecimals(2)
        g.addWidget(w, 3, 3)
        self.bind.add(w, "tracking_body", "float")
        v.addWidget(g1)

        g2 = QGroupBox("排版与颜色")
        g = QGridLayout(g2)
        g.setHorizontalSpacing(10)
        g.setVerticalSpacing(8)
        g.addWidget(QLabel("行距倍率"), 0, 0)
        w = QDoubleSpinBox()
        w.setRange(1.0, 3.0)
        w.setSingleStep(0.02)
        w.setDecimals(2)
        g.addWidget(w, 0, 1)
        self.bind.add(w, "line_spacing", "float")
        g.addWidget(QLabel("文字颜色"), 0, 2)
        w = ColorButton("#1A1A1A")
        self._btn_text_color = w
        g.addWidget(w, 0, 3)
        self.bind.add(w, "text_color", "color")

        g.addWidget(QLabel("对齐方式"), 1, 0)
        self.cb_align = QComboBox()
        for label, val in [("左对齐", "left"), ("居中", "center"), ("右对齐", "right")]:
            self.cb_align.addItem(label, val)
        self.cb_align.setToolTip("只影响不含 | 的行；含 | 的行恒为左右分栏")
        g.addWidget(self.cb_align, 1, 1)
        self.bind.add(self.cb_align, "text_align", "combo_data")
        g.addWidget(QLabel("文字不透明度"), 1, 2)
        self.sl_text = QSlider(Qt.Orientation.Horizontal)
        self.sl_text.setRange(0, 255)
        g.addWidget(self.sl_text, 1, 3)
        self.bind.add(self.sl_text, "text_opacity", "int")

        w = QCheckBox("含 | 的行按左右分栏排（关闭则拼成一行）")
        g.addWidget(w, 2, 0, 1, 4)
        self.bind.add(w, "two_col_align", "bool")
        v.addWidget(g2)

        v.addStretch(1)
        scroll.setWidget(inner)
        outer.addWidget(scroll)
        return page
