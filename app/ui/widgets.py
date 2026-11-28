"""PIL → Qt 图像转换与颜色按钮控件。"""
from __future__ import annotations

from PIL import Image
from PySide6.QtCore import Signal
from PySide6.QtGui import QColor, QImage, QPixmap
from PySide6.QtWidgets import QColorDialog, QPushButton


# ---------------------------------------------------------------- 转换工具

def pil_to_qimage(im: Image.Image) -> QImage:
    im2 = im.convert("RGBA")
    data = im2.tobytes("raw", "RGBA")
    qimg = QImage(data, im2.width, im2.height, im2.width * 4, QImage.Format.Format_RGBA8888)
    return qimg.copy()  # 脱离 data 缓冲，避免悬垂


def pil_to_pixmap(im: Image.Image) -> QPixmap:
    return QPixmap.fromImage(pil_to_qimage(im))


class ColorButton(QPushButton):
    """显示当前颜色的按钮，点击打开取色器。"""

    def __init__(self, color: str = "#FFFFFF", parent=None):
        super().__init__(parent)
        self._color = color
        self.setFixedWidth(64)
        self.clicked.connect(self._pick)
        self._refresh()

    def _refresh(self) -> None:
        self.setText(self._color.upper())
        c = QColor(self._color)
        fg = "#000" if c.lightness() > 140 else "#fff"
        self.setStyleSheet(
            f"QPushButton{{background:{self._color};color:{fg};border:1px solid #55555F;"
            f"border-radius:4px;padding:4px 6px;}}"
        )

    def color(self) -> str:
        return self._color

    def set_color(self, c: str) -> None:
        self._color = c or "#FFFFFF"
        self._refresh()

    def _pick(self) -> None:
        c = QColorDialog.getColor(QColor(self._color), self, "选择颜色")
        if c.isValid():
            self._color = c.name()
            self._refresh()
            self.colorChanged.emit(self._color)

    colorChanged = Signal(str)
