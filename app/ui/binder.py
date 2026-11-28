"""控件 ↔ WatermarkConfig 双向绑定。"""
from __future__ import annotations

from typing import List, Tuple

from ..config import WatermarkConfig


# ---------------------------------------------------------------- 配置绑定

class Binder:
    """把控件与 WatermarkConfig 字段双向绑定，避免到处手写同步代码。"""

    def __init__(self, cfg: WatermarkConfig):
        self.cfg = cfg
        self.items: List[Tuple[object, str, str]] = []

    def add(self, widget, attr: str, kind: str):
        self.items.append((widget, attr, kind))
        return widget

    def push(self) -> None:  # config -> widgets
        for w, attr, kind in self.items:
            v = getattr(self.cfg, attr)
            w.blockSignals(True)
            try:
                if kind == "bool":
                    w.setChecked(bool(v))
                elif kind == "int":
                    w.setValue(int(v))
                elif kind == "float":
                    w.setValue(float(v))
                elif kind in ("str", "combo"):
                    w.setText(str(v))
                elif kind == "text":
                    w.setPlainText(str(v))
                elif kind == "combo_data":
                    i = w.findData(v)
                    w.setCurrentIndex(i if i >= 0 else 0)
                elif kind == "color":
                    w.set_color(str(v))
            finally:
                w.blockSignals(False)

    def pull(self) -> None:  # widgets -> config
        for w, attr, kind in self.items:
            try:
                if kind == "bool":
                    v = w.isChecked()
                elif kind == "int":
                    v = int(w.value())
                elif kind == "float":
                    v = float(w.value())
                elif kind in ("str", "combo"):
                    v = w.text()
                elif kind == "text":
                    v = w.toPlainText()
                elif kind == "combo_data":
                    v = w.currentData()
                elif kind == "color":
                    v = w.color()
                else:
                    continue
                setattr(self.cfg, attr, v)
            except Exception:
                pass

    def connect_all(self, slot) -> None:
        for w, _attr, kind in self.items:
            try:
                if kind == "bool":
                    w.toggled.connect(lambda *_: slot())
                elif kind in ("int", "float"):
                    w.valueChanged.connect(lambda *_: slot())
                elif kind == "str":
                    w.textChanged.connect(lambda *_: slot())
                elif kind == "text":
                    w.textChanged.connect(lambda *_: slot())
                elif kind in ("combo", "combo_data"):
                    w.currentIndexChanged.connect(lambda *_: slot())
                elif kind == "color":
                    w.colorChanged.connect(lambda *_: slot())
            except Exception:
                pass
