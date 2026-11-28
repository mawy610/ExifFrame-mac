"""预览交互状态（纯数据，不 import Qt，便于 headless 单测）。

对应 REQ-014（缩放 10%–800%）、REQ-015（适应窗口/平移）、REQ-016（对比滑块）。
"""
from __future__ import annotations

from dataclasses import dataclass

MIN_ZOOM = 0.1
MAX_ZOOM = 8.0


def clamp(v: float, lo: float, hi: float) -> float:
    """把 ``v`` 限制到闭区间 [lo, hi]。"""
    return max(lo, min(hi, float(v)))


@dataclass
class PreviewState:
    """预览的「用户意图」状态：缩放倍率、对比分割、是否适应窗口。"""

    zoom: float = 1.0          # 1.0 = 100%，范围 [MIN_ZOOM, MAX_ZOOM]
    compare: float = 0.0       # 0 = 只看成片，1 = 内容区全显示原图
    fit: bool = True           # True = 跟随窗口大小自动贴合

    def set_zoom(self, v: float) -> float:
        """设置缩放倍率（clamp 到 10%–800%），并退出「适应窗口」。"""
        self.zoom = clamp(v, MIN_ZOOM, MAX_ZOOM)
        self.fit = False
        return self.zoom

    def zoom_by(self, f: float) -> float:
        """按倍率步进缩放（如 1.25 / 0.8），结果 clamp 到 10%–800%。"""
        self.zoom = clamp(self.zoom * f, MIN_ZOOM, MAX_ZOOM)
        self.fit = False
        return self.zoom

    def set_compare(self, v: float) -> float:
        """设置对比分割位置，clamp 到 [0, 1]。"""
        self.compare = clamp(v, 0.0, 1.0)
        return self.compare

    def fit_to_window(self) -> None:
        """进入「适应窗口」模式。"""
        self.fit = True
