"""预览：QGraphicsView 缩放/平移/对比滑块 + 两级 LRU 缓存。

对应 REQ-014（10%–800% 缩放/适应窗口）、REQ-015（拖动平移与边界）、
REQ-016（原图↔成片对比、留白对齐）、REQ-018（源图/成片缓存与失效）。
"""
from __future__ import annotations

import hashlib
import json
import os
from collections import OrderedDict
from typing import Any, Optional, Tuple

from PySide6.QtCore import QPoint, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import (
    QGraphicsPixmapItem,
    QGraphicsScene,
    QGraphicsTextItem,
    QGraphicsView,
)

from ..config import WatermarkConfig, to_dict
from ..image_loader import PREVIEW_MAX_EDGE, PREVIEW_QUALITY, load_preview_source
from ..renderer import frame_content_offset, render, scale_config
from .preview_state import PreviewState, clamp
from .theme import THEME_NAMES, theme_tokens
from .widgets import pil_to_pixmap


# ---------------------------------------------------------------- 缓存键 / LRU


def cfg_fingerprint(cfg: WatermarkConfig) -> str:
    """水印配置指纹；只含 watermark 字段，主题/并发度不影响成片像素。"""
    raw = json.dumps(to_dict(cfg), sort_keys=True, ensure_ascii=False).encode()
    return hashlib.sha1(raw).hexdigest()


def source_cache_key(path: str, quality: str) -> Tuple[str, int, int, str]:
    """源图缓存键：路径 + mtime_ns + 文件大小 + 解码质量档位。

    ``quality`` 必须显式传（``PREVIEW_QUALITY`` / ``EXPORT_QUALITY``）：
    预览走低清解码（长边 1800），导出要全清像素，两者绝不能共用缓存项，
    否则会出现「导出直接复用 1800px 的预览图」这种降质事故（P1-2）。
    文件被替换（mtime/大小变化）时键自动失效（REQ-018）。
    """
    try:
        st = os.stat(path)
    except OSError:
        return (path, 0, 0, quality)
    return (path, st.st_mtime_ns, st.st_size, quality)


def rendered_cache_key(source_key: Tuple[str, int, int, str], cfg_fp: str):
    """成片缓存键：源图键（已含质量档位）+ 水印配置指纹。"""
    return (source_key, cfg_fp)


class LruCache:
    """容量固定的 LRU 字典（尾部为最近使用）。"""

    def __init__(self, maxsize: int = 4) -> None:
        self.maxsize = max(1, int(maxsize))
        self._data: "OrderedDict[Any, Any]" = OrderedDict()

    def __len__(self) -> int:
        return len(self._data)

    def __contains__(self, key: Any) -> bool:
        return key in self._data

    def __iter__(self):
        return iter(self._data)

    def __getitem__(self, key: Any) -> Any:
        value = self._data[key]
        self._data.move_to_end(key)
        return value

    def __setitem__(self, key: Any, value: Any) -> None:
        self._data[key] = value
        self._data.move_to_end(key)
        while len(self._data) > self.maxsize:
            self._data.popitem(last=False)

    def get(self, key: Any, default: Any = None) -> Any:
        try:
            return self[key]
        except KeyError:
            return default

    def put(self, key: Any, value: Any) -> None:
        self[key] = value

    def pop(self, key: Any, default: Any = None) -> Any:
        return self._data.pop(key, default)

    def keys(self):
        return self._data.keys()

    def items(self):
        return self._data.items()

    def clear(self) -> None:
        self._data.clear()


# ---------------------------------------------------------------- 视图


class _ClippedPixmapItem(QGraphicsPixmapItem):
    """支持矩形裁剪的 pixmap item（Qt 的 QGraphicsItem 没有公开的 setClipRect）。

    对比滑块只改变裁剪区：裁剪宽度为 0 时整项不绘制，宽度到原图宽度时完整绘制。
    """

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._clip = QRectF()

    def setClipRect(self, rect: QRectF) -> None:
        self._clip = QRectF(rect)
        self.update()

    def clipRect(self) -> QRectF:
        return QRectF(self._clip)

    def paint(self, painter, option, widget=None) -> None:  # noqa: N802
        if self._clip.isEmpty():
            return
        painter.save()
        painter.setClipRect(self._clip)
        super().paint(painter, option, widget)
        painter.restore()


class PreviewView(QGraphicsView):
    """成片/原图双图层预览：共享视图变换，对比滑块只裁剪原图层。"""

    zoomChanged = Signal(float)   # 当前倍率；0 表示「适应窗口」

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.state = PreviewState()
        self._has_images = False
        self._drag_pos: Optional[QPoint] = None
        self._theme = "light"
        self._bg = QColor(theme_tokens("light")["preview_bg"])

        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self.rendered_item: QGraphicsPixmapItem
        self.original_item: _ClippedPixmapItem
        self._text_item: Optional[QGraphicsTextItem] = None
        self._make_items()

        self.setObjectName("previewView")
        self.setFrameShape(QGraphicsView.Shape.NoFrame)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumHeight(260)
        self.setRenderHints(QPainter.RenderHint.SmoothPixmapTransform
                            | QPainter.RenderHint.Antialiasing)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.apply_theme("light")

    # -------------------------------------------------- 主题

    def apply_theme(self, name: str) -> None:
        """跟随主窗口主题：只换预览区底色，不碰图像/缓存。"""
        self._theme = name if name in THEME_NAMES else "light"
        self._bg = QColor(theme_tokens(self._theme)["preview_bg"])
        self.setBackgroundBrush(self._bg)
        self.viewport().update()

    def drawBackground(self, painter: QPainter, rect: QRectF) -> None:  # noqa: N802
        """始终用当前主题底色铺满视口，避免 QSS 未生效时露出深色默认底。"""
        painter.fillRect(rect, self._bg)

    # -------------------------------------------------- 场景内容

    def _make_items(self) -> None:
        self.rendered_item = QGraphicsPixmapItem()
        self.original_item = _ClippedPixmapItem()
        self.rendered_item.setZValue(0)
        self.original_item.setZValue(1)
        for item in (self.rendered_item, self.original_item):
            item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
            item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
            self._scene.addItem(item)

    def _remove_text(self) -> None:
        if self._text_item is not None:
            self._scene.removeItem(self._text_item)
            self._text_item = None

    def set_images(self, rendered: QPixmap, original: QPixmap, offset: QPoint) -> None:
        """设置成片/原图与内容偏移；共享当前缩放/对比状态。"""
        if rendered.isNull() or original.isNull():
            self.clear_images()
            return
        self._remove_text()
        self.rendered_item.setPixmap(rendered)
        self.original_item.setPixmap(original)
        self.original_item.setPos(float(offset.x()), float(offset.y()))
        rect = self.rendered_item.sceneBoundingRect().united(
            self.original_item.sceneBoundingRect())
        self._scene.setSceneRect(rect)
        self._has_images = True
        self.set_compare(self.state.compare)
        if self.state.fit:
            self.fit_to_window()
        else:
            self._apply_zoom(self.state.zoom)

    def set_rendered(self, pm: QPixmap) -> None:
        """只显示成片（兼容旧的 _show_pixmap 调用）。"""
        self._remove_text()
        self.original_item.setPixmap(QPixmap())
        self.original_item.setClipRect(QRectF())
        self.rendered_item.setPixmap(pm)
        self._has_images = not pm.isNull()
        self._scene.setSceneRect(QRectF(pm.rect()))
        if self.state.fit:
            self.fit_to_window()
        else:
            self._apply_zoom(self.state.zoom)

    def clear_images(self) -> None:
        self._remove_text()
        self.rendered_item.setPixmap(QPixmap())
        self.original_item.setPixmap(QPixmap())
        self.original_item.setClipRect(QRectF())
        self._has_images = False
        self._scene.setSceneRect(QRectF())
        # 清空后回到「适应」；对比度保留，滑块位置仍然有效
        self.state.zoom = 1.0
        self.state.fit = True
        self.resetTransform()
        self.zoomChanged.emit(0.0)

    def show_message(self, text: str) -> None:
        """清空场景并居中显示一条提示。"""
        self._scene.clear()
        self._text_item = None
        self._make_items()
        self._has_images = False
        item = QGraphicsTextItem(text)
        item.setDefaultTextColor(QColor(theme_tokens(self._theme)["muted"]))
        self._scene.addItem(item)
        br = item.boundingRect()
        item.setPos(-br.width() / 2.0, -br.height() / 2.0)
        pad = 16.0
        self._scene.setSceneRect(QRectF(-br.width() / 2.0 - pad, -br.height() / 2.0 - pad,
                                        br.width() + 2 * pad, br.height() + 2 * pad))
        self._text_item = item
        self.resetTransform()
        self.fitInView(self._scene.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    # -------------------------------------------------- 对比

    def set_compare(self, frac: float) -> None:
        """frac=0 只看成片；frac=1 内容区全为原图，边框仍来自成片。"""
        frac = self.state.set_compare(frac)
        if not self._has_images:
            return
        rendered = self.rendered_item.pixmap()
        original = self.original_item.pixmap()
        if rendered.isNull() or original.isNull():
            return
        off_x = self.original_item.pos().x()
        width = clamp(frac * rendered.width() - off_x, 0.0, float(original.width()))
        self.original_item.setClipRect(QRectF(0.0, 0.0, width, float(original.height())))

    # -------------------------------------------------- 缩放 / 适应

    def set_zoom(self, z: float) -> None:
        z = self.state.set_zoom(z)
        self._apply_zoom(z)
        self.zoomChanged.emit(z)

    def _apply_zoom(self, z: float) -> None:
        center = self.mapToScene(self.viewport().rect().center())
        self.resetTransform()
        self.scale(z, z)
        self.centerOn(center)

    def zoom_in(self) -> None:
        self.set_zoom(self.transform().m11() * 1.25)

    def zoom_out(self) -> None:
        self.set_zoom(self.transform().m11() * 0.8)

    def fit_to_window(self) -> None:
        self.state.fit_to_window()
        rect = self._scene.sceneRect()
        if rect.isEmpty() or self.viewport().width() < 2 or self.viewport().height() < 2:
            self.zoomChanged.emit(0.0)
            return
        self.fitInView(rect, Qt.AspectRatioMode.KeepAspectRatio)
        self.zoomChanged.emit(0.0)

    # -------------------------------------------------- 事件

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self.state.fit and not self._scene.sceneRect().isEmpty():
            self.fitInView(self._scene.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def wheelEvent(self, event) -> None:  # noqa: N802
        if not self._has_images:
            super().wheelEvent(event)
            return
        dy = event.angleDelta().y()
        if not dy:
            super().wheelEvent(event)
            return
        factor = 1.25 if dy > 0 else 0.8
        self.set_zoom(self.transform().m11() * factor)
        event.accept()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._has_images:
            self._drag_pos = event.position().toPoint()
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag_pos is not None:
            pos = event.position().toPoint()
            delta = pos - self._drag_pos
            self._drag_pos = pos
            # scrollbar 的 value 范围由 sceneRect 决定：拖到边界自动停住
            hbar = self.horizontalScrollBar()
            vbar = self.verticalScrollBar()
            hbar.setValue(hbar.value() - delta.x())
            vbar.setValue(vbar.value() - delta.y())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._drag_pos is not None and event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = None
            self.viewport().unsetCursor()
            event.accept()
            return
        super().mouseReleaseEvent(event)


# ---------------------------------------------------------------- MainWindow 兼容层


class PreviewMixin:
    # -------------------------------------------------- 预览

    def _source_key(self, path: str) -> Tuple[str, int, int, str]:
        return source_cache_key(path, PREVIEW_QUALITY)

    def _get_source(self, path: str):
        """带 LRU 的预览源图（最多 4 张）。返回 (img, 缩放系数, 错误)。

        走低清解码（JPEG draft / RAW half_size / HEIC 缩略图），只进预览缓存，
        不会污染导出所用的全清解码（P1-2）。
        """
        key = self._source_key(path)
        hit = self._preview_cache.get(key)
        if hit is not None:
            return hit[0], hit[1], ""
        img, k, err = load_preview_source(path, PREVIEW_MAX_EDGE)
        if img is None:
            return None, 1.0, err
        self._preview_cache.put(key, (img, k))
        return img, k, ""

    def refresh_preview(self) -> None:
        p = self.current_path()
        if not p:
            self._preview_pix = None
            self.preview_info.setText("预览区")
            self.preview.show_message("在左侧添加照片后，这里显示水印效果预览")
            return
        info = self.infos.get(p)
        if info is None:
            self._preview_pix = None
            self.preview_info.setText(os.path.basename(p))
            self.preview.show_message("正在读取照片信息…")
            return
        src, k, err = self._get_source(p)
        if src is None:
            self._preview_pix = None
            self.preview.show_message(f"无法预览：\n{err}")
            self.preview_info.setText(os.path.basename(p))
            return

        scaled = scale_config(self.cfg, k)
        src_key = self._source_key(p)
        rkey = rendered_cache_key(src_key, cfg_fingerprint(self.cfg))
        hit = self._rendered_cache.get(rkey)
        if hit is not None:
            out, offset = hit
        else:
            try:
                out, rerr = render(info, scaled, src)
            except Exception as e:  # 兜底：保持 GUI 不崩
                out, rerr = None, f"渲染出错：{e}"
            if out is None:
                self._preview_pix = None
                self.preview.show_message(f"渲染失败：\n{rerr}")
                self.preview_info.setText(os.path.basename(p))
                return
            offset = frame_content_offset(scaled, src.size)
            self._rendered_cache.put(rkey, (out, offset))

        rendered_pm = pil_to_pixmap(out)
        self._preview_pix = rendered_pm
        self.preview.set_images(rendered_pm, pil_to_pixmap(src),
                                QPoint(int(offset[0]), int(offset[1])))
        t = info.exposure_triangle or "无曝光信息"
        self.preview_info.setText(f"{os.path.basename(p)}   ·   {t}")

    def _show_pixmap(self, pm: QPixmap) -> None:
        self._preview_pix = pm
        self.preview.set_rendered(pm)

    def _fit_preview(self) -> None:
        self.preview.fit_to_window()

    def forget_source(self, path: str) -> None:
        """文件被移出列表时清掉它的源图/成片缓存。"""
        for key in list(self._preview_cache.keys()):
            if key[0] == path:
                self._preview_cache.pop(key, None)
        for key in list(self._rendered_cache.keys()):
            if key[0][0] == path:
                self._rendered_cache.pop(key, None)
