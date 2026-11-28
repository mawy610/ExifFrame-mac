"""配置页签：输出。"""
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
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)


class OutputTabMixin:
    # -------------------------------------------------- 配置页：输出

    def _tab_output(self) -> QWidget:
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

        g1 = QGroupBox("输出位置与命名")
        g = QVBoxLayout(g1)
        row = QHBoxLayout()
        self.ed_outdir = QLineEdit()
        self.ed_outdir.setPlaceholderText("留空 = 每张照片所在目录下的 _watermarked 子目录")
        row.addWidget(self.ed_outdir, 1)
        b = QPushButton("选择目录")
        b.clicked.connect(self._pick_outdir)
        row.addWidget(b)
        b = QPushButton("清除")
        b.clicked.connect(lambda: self.ed_outdir.setText(""))
        row.addWidget(b)
        g.addLayout(row)
        self.bind.add(self.ed_outdir, "out_dir", "str")
        row = QHBoxLayout()
        row.addWidget(QLabel("文件名后缀"))
        w = QLineEdit()
        w.setFixedWidth(120)
        g.addWidget(QLabel("  例：IMG_0001  ->  IMG_0001_wm.jpg"))
        row.addWidget(w)
        self.bind.add(w, "suffix", "str")
        row.addStretch(1)
        w = QCheckBox("允许覆盖同名文件")
        w.setToolTip("不勾选时同名会自动加 _1、_2 序号")
        row.addWidget(w)
        self.bind.add(w, "overwrite", "bool")
        g.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(QLabel("并行线程"))
        self.sb_jobs = QSpinBox()
        self.sb_jobs.setRange(1, 64)
        self.sb_jobs.setToolTip("默认=CPU 核数；机器核数少时提高收益有限")
        self.sb_jobs.valueChanged.connect(self._on_jobs_changed)
        row.addWidget(self.sb_jobs)
        hint = QLabel("1 = 串行；默认跟随 CPU 核数")
        hint.setObjectName("hint")
        row.addWidget(hint)
        row.addStretch(1)
        g.addLayout(row)
        v.addWidget(g1)

        g2 = QGroupBox("格式与质量")
        g = QGridLayout(g2)
        g.setHorizontalSpacing(10)
        g.setVerticalSpacing(8)
        g.addWidget(QLabel("输出格式"), 0, 0)
        self.cb_fmt = QComboBox()
        for label, val in [("JPEG（推荐）", "jpeg"), ("PNG", "png"), ("WebP", "webp"),
                           ("跟源文件一致", "keep")]:
            self.cb_fmt.addItem(label, val)
        g.addWidget(self.cb_fmt, 0, 1)
        self.bind.add(self.cb_fmt, "out_format", "combo_data")
        g.addWidget(QLabel("画质"), 0, 2)
        w = QSpinBox()
        w.setRange(1, 100)
        g.addWidget(w, 0, 3)
        self.bind.add(w, "jpeg_quality", "int")
        g.addWidget(QLabel("长边限制"), 1, 0)
        w = QSpinBox()
        w.setRange(0, 20000)
        w.setSuffix(" px")
        w.setSpecialValueText("保持原图")
        w.setToolTip("输出前先等比缩放，0 = 不缩放。缩小后再排版，效果与缩图一致")
        g.addWidget(w, 1, 1)
        self.bind.add(w, "max_long_edge", "int")
        w = QCheckBox("保留原始 EXIF")
        w.setToolTip("把源照片的 EXIF 原样写到输出文件里")
        g.addWidget(w, 1, 2, 1, 2)
        self.bind.add(w, "keep_exif", "bool")
        hint = QLabel("· JPEG 画质建议 92–96；输出固定 4:4:4（不做色度抽样），水印小字更锐。\n"
                      "· ICC 色彩配置（AdobeRGB / Display P3）始终保留，不会褪色。\n"
                      "· PNG 无损但体积大，WebP 体积约为 JPEG 的 1/5；后两者同样保留 EXIF。")
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        g.addWidget(hint, 2, 0, 1, 4)
        v.addWidget(g2)
        v.addStretch(1)
        scroll.setWidget(inner)
        outer.addWidget(scroll)
        return page
