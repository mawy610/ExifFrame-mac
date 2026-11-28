"""配置页签：画框 / 叠加。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..widgets import ColorButton


class FrameTabMixin:
    # -------------------------------------------------- 配置页：画框

    def _tab_frame(self) -> QWidget:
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

        g1 = QGroupBox("模式")
        g = QHBoxLayout(g1)
        self.cb_mode = QComboBox()
        self.cb_mode.addItem("留白画框（照片外扩一圈留白放文字）", "frame")
        self.cb_mode.addItem("图上叠加（文字直接压在照片上）", "overlay")
        self.cb_mode.currentIndexChanged.connect(self._update_mode_visibility)
        self.cb_mode.currentIndexChanged.connect(self._on_mode_changed)
        g.addWidget(self.cb_mode, 1)
        self.bind.add(self.cb_mode, "mode", "combo_data")
        v.addWidget(g1)

        # ---- 画框
        self.gb_frame = QGroupBox("画框")
        g = QGridLayout(self.gb_frame)
        g.setHorizontalSpacing(10)
        g.setVerticalSpacing(8)
        g.addWidget(QLabel("边框宽度"), 0, 0)
        w = QSpinBox()
        w.setRange(0, 4000)
        w.setSuffix(" px")
        w.setSpecialValueText("自动")
        w.setToolTip("0 = 自动（照片短边的 3.5%）")
        g.addWidget(w, 0, 1)
        self.bind.add(w, "border_px", "int")
        g.addWidget(QLabel("边框颜色"), 0, 2)
        w = ColorButton()
        g.addWidget(w, 0, 3)
        self.bind.add(w, "border_color", "color")

        g.addWidget(QLabel("底部附加高度"), 1, 0)
        w = QSpinBox()
        w.setRange(0, 4000)
        w.setSuffix(" px")
        w.setSpecialValueText("自动")
        w.setToolTip("0 = 自动（按文字高度撑开）")
        g.addWidget(w, 1, 1)
        self.bind.add(w, "border_bottom_extra_px", "int")
        g.addWidget(QLabel("文字内边距系数"), 1, 2)
        w = QDoubleSpinBox()
        w.setRange(0.0, 2.0)
        w.setSingleStep(0.05)
        w.setDecimals(2)
        g.addWidget(w, 1, 3)
        self.bind.add(w, "text_padding_ratio", "float")

        w = QCheckBox("照片与留白之间画细线")
        g.addWidget(w, 2, 0, 1, 2)
        self.bind.add(w, "inner_line", "bool")
        w = ColorButton("#D8D8D8")
        g.addWidget(w, 2, 2)
        self.bind.add(w, "inner_line_color", "color")
        w = QSpinBox()
        w.setRange(1, 20)
        g.addWidget(w, 2, 3)
        self.bind.add(w, "inner_line_width", "int")

        w = QCheckBox("画框外沿画细线")
        g.addWidget(w, 3, 0, 1, 2)
        self.bind.add(w, "outer_line", "bool")
        w = ColorButton("#E6E6E6")
        g.addWidget(w, 3, 2)
        self.bind.add(w, "outer_line_color", "color")
        v.addWidget(self.gb_frame)

        # ---- 叠加
        self.gb_overlay = QGroupBox("图上叠加")
        g = QGridLayout(self.gb_overlay)
        g.setHorizontalSpacing(10)
        g.setVerticalSpacing(8)
        g.addWidget(QLabel("位置"), 0, 0)
        self.cb_opos = QComboBox()
        for label, val in [("左下", "bl"), ("右下", "br"), ("底部居中", "bc"),
                           ("左上", "tl"), ("右上", "tr"), ("顶部居中", "tc")]:
            self.cb_opos.addItem(label, val)
        g.addWidget(self.cb_opos, 0, 1)
        self.bind.add(self.cb_opos, "overlay_pos", "combo_data")
        g.addWidget(QLabel("边距"), 0, 2)
        w = QDoubleSpinBox()
        w.setRange(0.0, 0.3)
        w.setSingleStep(0.005)
        w.setDecimals(3)
        w.setToolTip("相对照片短边的比例，0.045 ≈ 4.5%")
        g.addWidget(w, 0, 3)
        self.bind.add(w, "overlay_margin_ratio", "float")

        w = QCheckBox("文字下方加半透明底衬")
        g.addWidget(w, 1, 0, 1, 2)
        self.bind.add(w, "overlay_bg", "bool")
        w = ColorButton("#000000")
        g.addWidget(w, 1, 2)
        self.bind.add(w, "overlay_bg_color", "color")
        self.sl_bg = QSlider(Qt.Orientation.Horizontal)
        self.sl_bg.setRange(0, 255)
        self.sl_bg.setToolTip("底衬不透明度")
        g.addWidget(self.sl_bg, 1, 3)
        self.bind.add(self.sl_bg, "overlay_bg_alpha", "int")

        g.addWidget(QLabel("照片圆角"), 2, 0)
        w = QSpinBox()
        w.setRange(0, 400)
        w.setSuffix(" px")
        w.setSpecialValueText("无")
        g.addWidget(w, 2, 1)
        self.bind.add(w, "rounded", "int")
        w = QCheckBox("照片投影")
        g.addWidget(w, 2, 2, 1, 2)
        self.bind.add(w, "shadow", "bool")
        hint = QLabel("圆角与投影会略微扩大画布，边距会自动补偿。")
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        g.addWidget(hint, 3, 0, 1, 4)
        v.addWidget(self.gb_overlay)

        g4 = QGroupBox("其他")
        g = QVBoxLayout(g4)
        w = QCheckBox("字段取不到值时隐藏整行（推荐）")
        g.addWidget(w)
        self.bind.add(w, "hide_empty_lines", "bool")
        w = QCheckBox("照片完全没有 EXIF 时显示文件名")
        g.addWidget(w)
        self.bind.add(w, "fallback_filename", "bool")
        v.addWidget(g4)

        v.addStretch(1)
        scroll.setWidget(inner)
        outer.addWidget(scroll)
        return page
