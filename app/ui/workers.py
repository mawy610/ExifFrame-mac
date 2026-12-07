"""后台线程：EXIF 扫描与批量导出。"""
from __future__ import annotations

import os
from typing import List

from PIL import Image
from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtGui import QImage, QImageReader

from .. import batch
from ..config import WatermarkConfig
from ..exif_reader import RAW_EXT, RAWPY_OK, ExifInfo, read_exif
from .widgets import pil_to_qimage


# ---------------------------------------------------------------- 后台线程

class ScanWorker(QThread):
    """逐个解析 EXIF 并生成缩略图。"""

    itemReady = Signal(int, object, QImage)  # row, ExifInfo, thumb
    scanDone = Signal(int, int)              # 成功数, 总数

    def __init__(self, paths: List[str], parent=None):
        super().__init__(parent)
        self.paths = list(paths)
        self._cancel = False

    def cancel(self) -> None:
        self._cancel = True

    def run(self) -> None:
        ok = 0
        for i, p in enumerate(self.paths):
            if self._cancel:
                break
            info = read_exif(p)
            if info.ok:
                ok += 1
            self.itemReady.emit(i, info, self._thumb(p))
        self.scanDone.emit(ok, len(self.paths))

    @staticmethod
    def _thumb(path: str) -> QImage:
        # 优先用 Qt 的缩放解码，比整张解码快一个数量级
        try:
            r = QImageReader(path)
            r.setAutoTransform(True)
            sz = r.size()
            if sz.isValid() and sz.width() > 0:
                r.setScaledSize(sz.scaled(360, 360, Qt.AspectRatioMode.KeepAspectRatio))
                img = r.read()
                if not img.isNull():
                    return img
        except Exception:
            pass
        # RAW：Qt 和 Pillow 都解不了，用 rawpy 半尺寸解码（否则列表里全是空白缩略图）
        if os.path.splitext(path)[1].lower() in RAW_EXT and RAWPY_OK:
            try:
                import rawpy  # type: ignore

                with rawpy.imread(path) as raw:
                    rgb = raw.postprocess(half_size=True, use_camera_wb=True)
                im = Image.fromarray(rgb)
                im.thumbnail((360, 360))
                return pil_to_qimage(im)
            except Exception:
                return QImage()
        try:
            with Image.open(path) as im:
                im.draft("RGB", (512, 512))
                im = im.convert("RGB")
                im.thumbnail((360, 360))
                return pil_to_qimage(im)
        except Exception:
            return QImage()


class ExportWorker(QThread):
    progress = Signal(int, int, str, str)
    done = Signal(object)  # stats dict

    def __init__(self, infos: List[ExifInfo], cfg: WatermarkConfig, parent=None, jobs=None):
        super().__init__(parent)
        self.infos = list(infos)
        self.cfg = cfg
        self.jobs = jobs
        self._cancel = False

    def cancel(self) -> None:
        self._cancel = True

    def run(self) -> None:
        try:
            # 取消按钮也覆盖「导出前的地名预取」：这个 callable 会传到
            # geocode.resolve_many，命中后限速等待立刻放弃、不再发下一张（P0-3）。
            stats = batch.export_many(
                self.infos, self.cfg,
                on_progress=lambda d, t, p, m: self.progress.emit(d, t, p, m),
                should_cancel=lambda: self._cancel,
                jobs=self.jobs,
            )
        except Exception as e:
            # 批处理在派发前/派发中意外抛错时也要给界面一个完整的 stats，
            # 否则 done 永不发射，GUI 会一直停在「导出中」。REQ-003。
            first = self.infos[0].path if self.infos else ""
            stats = {
                "total": len(self.infos),
                "ok": 0,
                "failed": [(first, str(e))] if self.infos else [],
                "outputs": [],
                "seconds": 0.0,
                "cancelled": False,
                "unprocessed": len(self.infos),
            }
        self.done.emit(stats)
