"""配置页签：内容。"""
from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ...config import LAYOUT_PRESETS
from ...exif_reader import PLACEHOLDERS


class ContentTabMixin:
    # -------------------------------------------------- 配置页：内容

    def _tab_content(self) -> QWidget:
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

        g1 = QGroupBox("排版模板")
        g = QVBoxLayout(g1)
        row = QHBoxLayout()
        row.addWidget(QLabel("预设布局"))
        self.cb_layout = QComboBox()
        self.cb_layout.addItem("— 选择后覆盖下方模板 —", "")
        for name, _tpl in LAYOUT_PRESETS:
            self.cb_layout.addItem(name, name)
        self.cb_layout.currentIndexChanged.connect(self._on_layout_preset)
        row.addWidget(self.cb_layout, 1)
        g.addLayout(row)

        self.te_template = QPlainTextEdit()
        self.te_template.setMinimumHeight(96)
        self.te_template.setPlaceholderText("{camera} | {lens}\n{aperture} · {shutter} · {iso}")
        g.addWidget(self.te_template)
        self.bind.add(self.te_template, "template", "text")
        hint = QLabel("一行一条；用  |  分隔即分成左右两栏（左贴左、右贴右）。"
                      "字段取不到值时会连同分隔符一起省略，整行都空则自动隐藏。")
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        g.addWidget(hint)

        g.addWidget(QLabel("点击插入字段："))
        flow = QGridLayout()
        flow.setSpacing(4)
        for i, (name, desc, _fn) in enumerate(PLACEHOLDERS):
            b = QPushButton(name)
            b.setToolTip(desc)
            b.setStyleSheet("padding:3px 6px;font-size:11px;")
            b.clicked.connect(lambda _c=False, n=name: self._insert_placeholder(n))
            flow.addWidget(b, i // 5, i % 5)
        g.addLayout(flow)
        v.addWidget(g1)

        g2 = QGroupBox("文本格式")
        g = QGridLayout(g2)
        g.setHorizontalSpacing(10)
        g.setVerticalSpacing(8)
        g.addWidget(QLabel("时间格式"), 0, 0)
        w = QLineEdit()
        w.setToolTip("Python 时间格式，如 %Y.%m.%d %H:%M")
        g.addWidget(w, 0, 1)
        g.addWidget(QLabel("日期对照：%Y 年 %m 月 %d 日 %H 时 %M 分 %S 秒"), 0, 2, 1, 2)
        self.bind.add(w, "datetime_format", "str")

        g.addWidget(QLabel("字段分隔符"), 1, 0)
        w = QLineEdit()
        w.setMaxLength(3)
        w.setFixedWidth(70)
        g.addWidget(w, 1, 1)
        self.bind.add(w, "segment_sep", "str")
        g.addWidget(QLabel("排版行数用标题样式"), 1, 2)
        w = QSpinBox()
        w.setRange(0, 8)
        w.setFixedWidth(70)
        w.setToolTip("前 N 行用更大的标题字号。0 = 全部当成正文")
        g.addWidget(w, 1, 3)
        self.bind.add(w, "title_lines", "int")

        g.addWidget(QLabel("堆栈信息"), 2, 0)
        w = QLineEdit()
        w.setPlaceholderText("例：15s×30 —— EXIF 里没有这些信息，填了才能在模板里用 {stack}")
        g.addWidget(w, 2, 1, 1, 3)
        self.bind.add(w, "stack", "str")
        v.addWidget(g2)

        g3 = QGroupBox("地点")
        g = QVBoxLayout(g3)
        g.addWidget(QLabel("地点覆盖（填写后所有照片都用它，留空则用照片 GPS）"))
        w = QLineEdit()
        w.setPlaceholderText("例：冰岛 · 雷克雅未克")
        g.addWidget(w)
        self.bind.add(w, "location_override", "str")
        w = QCheckBox("联网把 GPS 坐标解析成中文地名（每张约 1 秒，仅首次）")
        w.setToolTip("使用 OpenStreetMap 公共服务，解析结果会缓存到本地，之后不再联网")
        g.addWidget(w)
        self.bind.add(w, "parse_location_online", "bool")
        hint = QLabel("不联网时 {location} 为空，可改用 {gps} 或 {gps_dms} 显示坐标。")
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        g.addWidget(hint)
        v.addWidget(g3)

        v.addStretch(1)
        scroll.setWidget(inner)
        outer.addWidget(scroll)
        return page
