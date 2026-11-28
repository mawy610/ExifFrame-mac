"""图片列表、扫描与 EXIF 详情表。"""
from __future__ import annotations

import os
from typing import List, Optional, Tuple

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, QPixmap
from PySide6.QtWidgets import (
    QFileDialog,
    QListWidgetItem,
    QMessageBox,
    QStyle,
    QTableWidgetItem,
)

from ..exif_reader import ExifInfo, scan_folder
from .theme import FILE_FILTER
from .workers import ScanWorker


class LibraryMixin:
    # -------------------------------------------------- 文件管理

    def add_files(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(self, "选择照片", "", FILE_FILTER)
        if files:
            self._add_paths(files)

    def add_folder(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "选择文件夹（含子目录）")
        if d:
            found = scan_folder(d, recursive=True)
            if not found:
                QMessageBox.information(self, "没有找到照片", "该文件夹里没有支持的图片格式。")
                return
            self._add_paths(found)

    def _add_paths(self, paths: List[str]) -> None:
        new = [p for p in paths if os.path.isfile(p) and p not in self._row_by_path]
        if not new:
            self.status_label.setText("文件已在列表中")
            return
        start = len(self.paths)
        self.paths.extend(new)
        for i, p in enumerate(new):
            row = start + i
            it = QListWidgetItem(self._display_name(p))
            it.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_FileIcon))
            it.setToolTip(p)
            it.setData(Qt.ItemDataRole.UserRole, p)
            it.setTextAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
            self.listw.addItem(it)
            self._row_by_path[p] = row
        if self.listw.currentRow() < 0:
            self.listw.setCurrentRow(0)
        self._start_scan(new, start)

    @staticmethod
    def _display_name(path: str) -> str:
        n = os.path.basename(path)
        return n if len(n) <= 22 else n[:19] + "…"

    def _start_scan(self, paths: List[str], start_row: int) -> None:
        if self.scan_worker and self.scan_worker.isRunning():
            self.scan_worker.cancel()
            self.scan_worker.wait(3000)
        self.status_label.setText(f"正在读取 EXIF… 0/{len(paths)}")
        w = ScanWorker(paths, self)
        self._scan_offset = start_row
        self._scan_total = len(paths)

        def on_item(i: int, info: ExifInfo, thumb: QImage) -> None:
            row = start_row + i
            self.infos[info.path] = info
            it = self.listw.item(row)
            if it is None:
                return
            if not thumb.isNull():
                it.setIcon(QPixmap.fromImage(thumb.scaled(
                    150, 150, Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation)))
            bits = [info.camera or "无相机信息"]
            if info.lens:
                bits.append(info.lens)
            if info.exposure_triangle:
                bits.append(info.exposure_triangle)
            if info.datetime_text:
                bits.append(info.datetime_text)
            it.setToolTip(f"{info.path}\n" + "\n".join(bits))
            if info.error:
                it.setForeground(QColor("#E8A33D"))
            self.status_label.setText(f"正在读取 EXIF… {i + 1}/{self._scan_total}")

        def on_done(ok: int, total: int) -> None:
            self.status_label.setText(f"已载入 {len(self.paths)} 张（{total - ok} 张无 EXIF）")
            self._update_count()
            if self.listw.currentRow() < 0:
                self.listw.setCurrentRow(0)
            self.on_selection_changed()

        w.itemReady.connect(on_item)
        w.scanDone.connect(on_done)
        self.scan_worker = w
        w.start()

    def remove_selected(self) -> None:
        rows = sorted({self.listw.row(i) for i in self.listw.selectedItems()}, reverse=True)
        if not rows:
            return
        for r in rows:
            it = self.listw.takeItem(r)
            if it:
                p = it.data(Qt.ItemDataRole.UserRole)
                self.infos.pop(p, None)
                self.forget_source(p)
                if p in self.paths:
                    self.paths.remove(p)
        self._reindex()
        self._update_count()
        self.on_selection_changed()

    def clear_files(self) -> None:
        if not self.paths:
            return
        if QMessageBox.question(self, "清空列表", "确定清空图片列表？（不会删除任何文件）") \
                != QMessageBox.StandardButton.Yes:
            return
        self.listw.clear()
        self.paths.clear()
        self.infos.clear()
        self._preview_cache.clear()
        self._rendered_cache.clear()
        self._row_by_path.clear()
        self.preview.clear_images()
        self.preview.show_message("在左侧添加照片后，这里显示水印效果预览")
        self._update_count()
        self.exif_table.setRowCount(0)

    def _reindex(self) -> None:
        self._row_by_path.clear()
        for i in range(self.listw.count()):
            self._row_by_path[self.listw.item(i).data(Qt.ItemDataRole.UserRole)] = i

    def _update_count(self) -> None:
        n = len(self.paths)
        self.count_label.setText(f"共 {n} 张照片" if n else "尚未添加图片")

    def current_path(self) -> Optional[str]:
        it = self.listw.currentItem()
        return it.data(Qt.ItemDataRole.UserRole) if it else None

    def selected_paths(self) -> List[str]:
        return [i.data(Qt.ItemDataRole.UserRole) for i in self.listw.selectedItems()]

    def on_selection_changed(self) -> None:
        p = self.current_path()
        self._fill_exif_table(p)
        self.refresh_preview()

    def _fill_exif_table(self, path: Optional[str]) -> None:
        self.exif_table.setRowCount(0)
        if not path:
            return
        info = self.infos.get(path)
        if not info:
            return
        rows: List[Tuple[str, str]] = [
            ("文件", info.filename), ("分辨率", f"{info.width}×{info.height}" if info.width else "—"),
            ("相机", info.camera or "—"), ("镜头", info.lens_text or "—"),
            ("镜头型号", info.lens or "—"), ("镜头规格", info.lens_spec or "—"),
            ("光圈", info.aperture_text or "—"), ("快门", info.shutter_text or "—"),
            ("感光度", info.iso_text or "—"), ("焦距", info.focal_text or "—"),
            ("等效焦距", info.focal35_text or "—"), ("曝光补偿", info.ev_text or "—"),
            ("拍摄时间", info.datetime_text or "—"), ("GPS", info.gps_text or "—"),
            ("作者", info.artist or "—"), ("版权", info.copyright_ or "—"),
            ("处理软件", info.software or "—"),
        ]
        if info.error:
            rows.insert(0, ("⚠ 提示", info.error))
        # 解释"为什么这些字段是空的"，避免用户以为工具坏了
        if not info.make and not info.model:
            extra = "，拍摄时间也一并缺失" if not info.dt else ""
            rows.insert(0, ("⚠ 说明",
                            f"该文件里没有厂商/机型标签{extra}。常见原因是照片经过微信、QQ 等"
                            f"转发压缩，或本身就是截图——这类处理会专门抹掉厂商、机型、拍摄时间、"
                            f"GPS，但保留曝光参数。想要完整信息请用相机导出的原图。"))
        elif not info.lens and info.lens_spec:
            rows.insert(0, ("⚠ 说明",
                            f"镜头型号名缺失，只读到镜头规格 {info.lens_spec}。"
                            f"水印里的 {{lens}} 会自动退化为该规格；想要型号名请用原图。"))
        for k, v in sorted(info.tags.items()):
            rows.append((k, v[:300]))
        self.exif_table.setRowCount(len(rows))
        for i, (k, v) in enumerate(rows):
            self.exif_table.setItem(i, 0, QTableWidgetItem(k))
            self.exif_table.setItem(i, 1, QTableWidgetItem(v))

