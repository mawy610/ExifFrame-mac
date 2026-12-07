"""主窗口：装配工具栏、页签、预览、状态栏与导出流程。"""
from __future__ import annotations

import os
import sys
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QSplitter,
    QTabWidget,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from ..config import (
    AppConfig,
    LAYOUT_PRESETS,
    backup_and_reset_config,
    delete_preset,
    list_presets,
    load_app_config_state,
    load_preset,
    save_app_config,
)
from ..errors import ErrorCode, PresetError
from ..exif_reader import SUPPORTED_EXT, ExifInfo, read_exif, scan_folder
from ..presets import (
    builtin_config,
    export_preset_file,
    import_preset_file,
    list_builtins,
    rename_preset,
    save_preset,
)
from .binder import Binder
from .library import LibraryMixin
from .preview import LruCache, PreviewMixin, PreviewView
from .tabs.content import ContentTabMixin
from .tabs.exif import ExifTabMixin
from .tabs.frame import FrameTabMixin
from .tabs.output import OutputTabMixin
from .tabs.text import TextTabMixin
from .theme import APP_TITLE, THEME_NAMES, build_qss
from .workers import ExportWorker, ScanWorker


# 预设下拉里内置模板项的 data 前缀（"builtin:<id>"），用于与用户预设名区分
BUILTIN_PREFIX = "builtin:"


def _config_file_path() -> str:
    """运行期读取 config 模块的 CONFIG_PATH（测试会替换该模块属性，不能提前绑定）。"""
    from .. import config as config_mod

    return config_mod.CONFIG_PATH


# ---------------------------------------------------------------- 主窗口

class MainWindow(LibraryMixin, PreviewMixin, ContentTabMixin, FrameTabMixin,
                 TextTabMixin, OutputTabMixin, ExifTabMixin, QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_TITLE)
        self.resize(1480, 940)
        self.setMinimumSize(1120, 720)

        try:
            self.app_config, self.config_state = load_app_config_state()
        except Exception as e:  # 配置状态层自身出错也不阻塞启动
            self.app_config = AppConfig()
            from ..schema import AppConfigState, state_for_error
            self.config_state = AppConfigState(state_for_error(e), _config_file_path(), e)
        # 状态非 ok/missing 时禁止自动写回：坏文件保持原字节（P0-2）。
        self.cfg = self.app_config.watermark
        self.ui = self.app_config.ui
        self.bind = Binder(self.cfg)
        self.infos: Dict[str, ExifInfo] = {}
        self.paths: List[str] = []
        self.scan_worker: Optional[ScanWorker] = None
        self.export_worker: Optional[ExportWorker] = None
        self._preview_cache = LruCache(4)
        self._rendered_cache = LruCache(4)
        self._preview_pix: Optional[QPixmap] = None
        self._pending_rows: Dict[int, QListWidgetItem] = {}
        self._row_by_path: Dict[str, int] = {}

        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(140)
        self._debounce.timeout.connect(self.refresh_preview)

        self._build_toolbar()
        self._build_body()
        self._build_statusbar()
        self._sync_config_state()
        self._sync_widgets_from_config()
        self._update_enabled_state()
        self._apply_theme(self.ui.theme)
        self.refresh_preview()

    # -------------------------------------------------- 界面搭建

    def _build_toolbar(self) -> None:
        tb = QToolBar("主工具栏")
        tb.setMovable(False)
        tb.setIconSize(QSize(16, 16))
        self.addToolBar(tb)

        def act(text: str, slot, shortcut: str = "", tip: str = ""):
            a = QAction(text, self)
            if shortcut:
                a.setShortcut(QKeySequence(shortcut))
            if tip:
                a.setToolTip(tip)
            a.triggered.connect(slot)
            tb.addAction(a)
            return a

        act("添加图片", self.add_files, "Ctrl+O")
        act("添加文件夹", self.add_folder, "Ctrl+Shift+O")
        tb.addSeparator()
        act("移除所选", self.remove_selected, "Delete")
        act("清空列表", self.clear_files)
        tb.addSeparator()
        act("导出全部", self.export_all, "Ctrl+E")
        act("导出所选", self.export_selected)

        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        tb.addWidget(spacer)

        tb.addWidget(QLabel("主题 "))
        self.cb_theme = QComboBox()
        self.cb_theme.addItem("浅色", "light")
        self.cb_theme.addItem("深色", "dark")
        self.cb_theme.setMinimumWidth(88)
        self.cb_theme.setToolTip("只影响界面样式，不改变水印颜色与导出结果")
        self.cb_theme.currentIndexChanged.connect(self._on_theme_changed)
        tb.addWidget(self.cb_theme)

        tb.addWidget(QLabel("  预设 "))
        self.preset_combo = QComboBox()
        self.preset_combo.setMinimumWidth(180)
        self.preset_combo.setToolTip("保存好的水印配置，切换即生效")
        self.preset_combo.currentIndexChanged.connect(self._on_preset_selected)
        tb.addWidget(self.preset_combo)
        act("保存预设", self._save_preset_dialog, "")
        act("重命名预设", self._rename_preset)
        act("删除预设", self._delete_preset)
        act("导入预设", self._import_preset_dialog)
        act("导出预设", self._export_preset_dialog)

    def _build_body(self) -> None:
        splitter = QSplitter(Qt.Orientation.Horizontal)

        # ---- 左侧：图片列表
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(8, 8, 4, 8)
        lv.setSpacing(6)
        head = QHBoxLayout()
        self.count_label = QLabel("尚未添加图片")
        self.count_label.setObjectName("sectionTitle")
        head.addWidget(self.count_label)
        head.addStretch(1)
        lv.addLayout(head)
        self.listw = QListWidget()
        self.listw.setViewMode(QListWidget.ViewMode.IconMode)
        self.listw.setIconSize(QSize(150, 150))
        self.listw.setGridSize(QSize(170, 190))
        self.listw.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.listw.setMovement(QListWidget.Movement.Static)
        self.listw.setWordWrap(True)
        self.listw.setUniformItemSizes(True)
        self.listw.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.listw.setAcceptDrops(True)
        self.listw.currentItemChanged.connect(lambda *_: self.on_selection_changed())
        lv.addWidget(self.listw, 1)
        splitter.addWidget(left)

        # ---- 右侧：预览 + 配置
        right = QSplitter(Qt.Orientation.Vertical)

        prev = QWidget()
        pv = QVBoxLayout(prev)
        pv.setContentsMargins(4, 8, 8, 4)
        pv.setSpacing(6)
        bar = QHBoxLayout()
        self.preview_info = QLabel("预览区")
        self.preview_info.setObjectName("sectionTitle")
        bar.addWidget(self.preview_info)
        bar.addStretch(1)
        self.btn_fit = QPushButton("适应窗口")
        self.btn_fit.setToolTip("把整张预览等比例放入预览区")
        bar.addWidget(self.btn_fit)
        self.btn_100 = QPushButton("100%")
        self.btn_100.setToolTip("按原始像素 1:1 显示")
        bar.addWidget(self.btn_100)
        self.zoom_label = QLabel("适应")
        self.zoom_label.setMinimumWidth(48)
        self.zoom_label.setAlignment(Qt.AlignmentFlag.AlignRight
                                     | Qt.AlignmentFlag.AlignVCenter)
        bar.addWidget(self.zoom_label)
        btn_refresh = QPushButton("刷新预览")
        btn_refresh.clicked.connect(self.refresh_preview)
        bar.addWidget(btn_refresh)
        pv.addLayout(bar)

        self.preview = PreviewView()
        pv.addWidget(self.preview, 1)
        self.btn_fit.clicked.connect(self.preview.fit_to_window)
        self.btn_100.clicked.connect(lambda: self.preview.set_zoom(1.0))
        self.preview.zoomChanged.connect(self._on_zoom_changed)

        compare_row = QHBoxLayout()
        compare_row.addWidget(QLabel("对比"))
        self.slider_compare = QSlider(Qt.Orientation.Horizontal)
        self.slider_compare.setRange(0, 1000)
        self.slider_compare.setValue(0)
        self.slider_compare.setToolTip("向右拖动查看原图")
        compare_row.addWidget(self.slider_compare, 1)
        pv.addLayout(compare_row)
        self.slider_compare.valueChanged.connect(
            lambda v: self.preview.set_compare(v / 1000.0))
        right.addWidget(prev)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._tab_content(), "内容")
        self.tabs.addTab(self._tab_frame(), "画框 / 叠加")
        self.tabs.addTab(self._tab_text(), "文字")
        self.tabs.addTab(self._tab_output(), "输出")
        self.tabs.addTab(self._tab_exif(), "EXIF 详情")
        right.addWidget(self.tabs)
        right.setStretchFactor(0, 3)
        right.setStretchFactor(1, 4)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([300, 1180])

        self.setCentralWidget(splitter)

    def _build_statusbar(self) -> None:
        sb = self.statusBar()
        self.progress = QProgressBar()
        self.progress.setFixedWidth(240)
        self.progress.setVisible(False)
        self.btn_cancel = QPushButton("取消")
        self.btn_cancel.setObjectName("danger")
        self.btn_cancel.setVisible(False)
        self.btn_cancel.clicked.connect(self._cancel_export)
        self.status_label = QLabel("就绪")
        sb.addWidget(self.status_label, 1)
        # 配置载入异常时的非阻塞提示与恢复入口（P0-2）：默认隐藏，不打断启动。
        self.config_notice = QLabel("")
        self.config_notice.setWordWrap(False)
        self.config_notice.setVisible(False)
        self.btn_config_save_as = QPushButton("另存配置…")
        self.btn_config_save_as.setVisible(False)
        self.btn_config_save_as.setToolTip("把当前设置另存到别的文件，原配置保持不变")
        self.btn_config_save_as.clicked.connect(self._config_save_as)
        self.btn_config_reset = QPushButton("备份并重置")
        self.btn_config_reset.setObjectName("danger")
        self.btn_config_reset.setVisible(False)
        self.btn_config_reset.setToolTip("先把原配置备份成 config.json.bak-<时间戳>，再写入默认配置")
        self.btn_config_reset.clicked.connect(self._config_backup_reset)
        sb.addPermanentWidget(self.config_notice)
        sb.addPermanentWidget(self.btn_config_save_as)
        sb.addPermanentWidget(self.btn_config_reset)
        sb.addPermanentWidget(self.progress)
        sb.addPermanentWidget(self.btn_cancel)

    # -------------------------------------------------- 配置绑定装配

    def _sync_widgets_from_config(self) -> None:
        self.bind.push()  # 配置 -> 控件（此时控件还是默认值，绝不能反向拉取）
        self.bind.connect_all(self._on_config_changed)
        self.sb_jobs.blockSignals(True)
        self.sb_jobs.setValue(int(self.ui.export_jobs))
        self.sb_jobs.blockSignals(False)
        i = self.cb_theme.findData(self.ui.theme)
        self.cb_theme.blockSignals(True)
        self.cb_theme.setCurrentIndex(i if i >= 0 else 0)
        self.cb_theme.blockSignals(False)
        self._refresh_preset_combo()
        self._update_mode_visibility()

    def _on_jobs_changed(self, value: Optional[int] = None) -> None:
        if value is None:
            value = self.sb_jobs.value()
        self.ui.export_jobs = int(value)

    # -------------------------------------------------- 主题

    def _apply_theme(self, name: str) -> None:
        """切换主题并同步状态；不触碰预览/成片缓存（主题不影响像素）。"""
        self.setStyleSheet(build_qss(name))
        self.ui.theme = name if name in THEME_NAMES else "light"
        self.preview.apply_theme(self.ui.theme)
        i = self.cb_theme.findData(self.ui.theme)
        self.cb_theme.blockSignals(True)
        self.cb_theme.setCurrentIndex(i if i >= 0 else 0)
        self.cb_theme.blockSignals(False)

    def _on_theme_changed(self, _idx: int) -> None:
        self._apply_theme(self.cb_theme.currentData() or "light")

    def _refresh_preset_combo(self) -> None:
        """预设下拉：内置模板（只读）与我的预设（可存可删）分组显示。"""
        self.preset_combo.blockSignals(True)
        self.preset_combo.clear()
        self.preset_combo.addItem("（当前配置）", "")
        self.preset_combo.insertSeparator(self.preset_combo.count())
        self._add_preset_group("内置模板")
        for t in list_builtins():
            self.preset_combo.addItem(str(t.get("name") or t.get("id") or ""),
                                      BUILTIN_PREFIX + str(t.get("id") or ""))
            i = self.preset_combo.count() - 1
            self.preset_combo.setItemData(i, t.get("desc", ""), Qt.ItemDataRole.ToolTipRole)
        self.preset_combo.insertSeparator(self.preset_combo.count())
        self._add_preset_group("我的预设")
        for n in list_presets():
            self.preset_combo.addItem(n, n)
        self.preset_combo.setCurrentIndex(0)
        self.preset_combo.blockSignals(False)

    def _add_preset_group(self, title: str) -> None:
        """插一行不可选的分组标题（灰掉，键盘方向键也会跳过）。"""
        self.preset_combo.addItem(title, "")
        item = self.preset_combo.model().item(self.preset_combo.count() - 1)
        if item is not None:
            item.setEnabled(False)

    # -------------------------------------------------- 交互

    def _insert_placeholder(self, name: str) -> None:
        cur = self.te_template.textCursor()
        cur.insertText(name)
        self.te_template.setTextCursor(cur)
        self.te_template.setFocus()

    def _on_layout_preset(self, _idx: int) -> None:
        name = self.cb_layout.currentData()
        if not name:
            return
        for n, tpl in LAYOUT_PRESETS:
            if n == name:
                self.te_template.setPlainText(tpl)
                break
        self.cb_layout.blockSignals(True)
        self.cb_layout.setCurrentIndex(0)
        self.cb_layout.blockSignals(False)

    def _update_mode_visibility(self) -> None:
        is_overlay = self.cb_mode.currentData() == "overlay"
        self.gb_overlay.setVisible(is_overlay)
        self.gb_frame.setVisible(not is_overlay)

    def _on_mode_changed(self) -> None:
        """切换模式时给一个合理的配色默认值：白框配深色字、图上叠加配白字。
        只在颜色仍等于**另一模式的默认色**时才自动改，用户自己调过就不动。"""
        self.bind.pull()
        c = (self.bind.cfg.text_color or "").upper()
        new = None
        if self.bind.cfg.mode == "overlay" and c == "#1A1A1A":
            new = "#FFFFFF"
        elif self.bind.cfg.mode == "frame" and c == "#FFFFFF":
            new = "#1A1A1A"
        if new:
            self.bind.cfg.text_color = new
            btn = getattr(self, "_btn_text_color", None)
            if btn is not None:
                btn.set_color(new)
        self._debounce.start()

    def _on_config_changed(self) -> None:
        self.bind.pull()
        self._update_mode_visibility()
        self._debounce.start()

    def _on_zoom_changed(self, z: float) -> None:
        self.zoom_label.setText(f"{z * 100:.0f}%" if z else "适应")

    def _pick_outdir(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "选择输出目录", self.ed_outdir.text() or "")
        if d:
            self.ed_outdir.setText(os.path.normpath(d))

    # -------------------------------------------------- 预设

    def _on_preset_selected(self, _i: int) -> None:
        name = self.preset_combo.currentData()
        if not name:
            return
        if name.startswith(BUILTIN_PREFIX):
            # 内置模板：只读叠加在默认配置上，套用后立即刷新预览
            try:
                self.cfg = builtin_config(name[len(BUILTIN_PREFIX):])
            except Exception as e:
                QMessageBox.warning(self, "内置模板不可用", str(e))
                return
            self.bind.cfg = self.cfg
            self.bind.push()
            self._update_mode_visibility()
            self.refresh_preview()
            self.status_label.setText(
                f"已套用内置模板「{self.preset_combo.currentText()}」（只读，不写入预设）")
            return
        try:
            self.cfg = load_preset(name)
        except Exception as e:
            QMessageBox.warning(self, "读取预设失败", str(e))
            return
        self.bind.cfg = self.cfg
        self.bind.push()
        self._update_mode_visibility()
        self.refresh_preview()
        self.status_label.setText(f"已载入预设「{name}」")

    def _select_preset_name(self, name: str) -> None:
        i = self.preset_combo.findData(name)
        if i >= 0:
            self.preset_combo.blockSignals(True)
            self.preset_combo.setCurrentIndex(i)
            self.preset_combo.blockSignals(False)

    def _save_preset_dialog(self) -> None:
        from PySide6.QtWidgets import QInputDialog

        name, ok = QInputDialog.getText(self, "保存预设", "预设名称：")
        if not ok or not name.strip():
            return
        name = name.strip()
        self.bind.pull()
        try:
            try:
                path = save_preset(name, self.cfg, overwrite=False)
            except PresetError as e:
                if e.code != ErrorCode.NAME_CONFLICT:
                    raise
                answer = QMessageBox.question(
                    self, "预设已存在",
                    f"预设「{name}」已存在，是否覆盖？",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                if answer != QMessageBox.StandardButton.Yes:
                    return
                path = save_preset(name, self.cfg, overwrite=True)
        except PresetError as e:
            QMessageBox.warning(self, "保存失败", e.message)
            return
        except Exception as e:
            QMessageBox.warning(self, "保存失败", str(e))
            return
        self._refresh_preset_combo()
        saved = os.path.splitext(os.path.basename(path))[0]
        self._select_preset_name(saved)
        self.status_label.setText(f"预设「{saved}」已保存")

    def _rename_preset(self) -> None:
        from PySide6.QtWidgets import QInputDialog

        old = self.preset_combo.currentData()
        if not old:
            QMessageBox.information(self, "重命名预设", "请先在下拉框里选中一个预设。")
            return
        if old.startswith(BUILTIN_PREFIX):
            # 内置模板只读：与删除一致，只给状态栏提示，不弹框、不进重命名流程
            self.status_label.setText("内置模板是只读的，不能重命名；要改就「保存预设」另存一份")
            return
        new, ok = QInputDialog.getText(self, "重命名预设", "新名称：", text=old)
        if not ok or not new.strip():
            return
        try:
            path = rename_preset(old, new.strip())
        except PresetError as e:
            QMessageBox.warning(self, "重命名失败", e.message)
            return
        except Exception as e:
            QMessageBox.warning(self, "重命名失败", str(e))
            return
        self._refresh_preset_combo()
        renamed = os.path.splitext(os.path.basename(path))[0]
        self._select_preset_name(renamed)
        self.status_label.setText(f"预设已重命名为「{renamed}」")

    def _delete_preset(self) -> None:
        name = self.preset_combo.currentData()
        if not name:
            QMessageBox.information(self, "删除预设", "请先在下拉框里选中一个预设。")
            return
        if name.startswith(BUILTIN_PREFIX):
            # 内置模板只读：给状态栏提示，绝不弹确认框，也不进删除流程
            self.status_label.setText("内置模板是只读的，不能删除；要改就「保存预设」另存一份")
            return
        if QMessageBox.question(self, "删除预设", f"确定删除预设「{name}」？") \
                != QMessageBox.StandardButton.Yes:
            return
        delete_preset(name)
        self._refresh_preset_combo()

    def _import_preset_dialog(self) -> None:
        """从任意 JSON 文件导入预设；名称可留空，沿用文件内的 name。"""
        from PySide6.QtWidgets import QInputDialog

        path, _ = QFileDialog.getOpenFileName(self, "导入预设", "", "预设 JSON (*.json)")
        if not path:
            return
        stem = os.path.splitext(os.path.basename(path))[0]
        name, ok = QInputDialog.getText(
            self, "导入预设", "预设名称（留空则使用文件内的名称）：", text=stem)
        if not ok:
            return
        try:
            saved_path = import_preset_file(path, name.strip() or None)
        except PresetError as e:
            QMessageBox.warning(self, "导入失败", e.message)
            return
        except Exception as e:
            QMessageBox.warning(self, "导入失败", str(e))
            return
        self._refresh_preset_combo()
        imported = os.path.splitext(os.path.basename(saved_path))[0]
        self._select_preset_name(imported)
        self.status_label.setText(f"预设「{imported}」已导入")

    def _export_preset_dialog(self) -> None:
        """把当前选中的预设导出为可移植的 v1 JSON。"""
        name = self.preset_combo.currentData()
        if not name:
            QMessageBox.information(self, "导出预设", "请先在下拉框里选中一个预设。")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "导出预设", f"{name}.json", "预设 JSON (*.json)")
        if not path:
            return
        try:
            saved_path = export_preset_file(name, path)
        except PresetError as e:
            QMessageBox.warning(self, "导出失败", e.message)
            return
        except Exception as e:
            QMessageBox.warning(self, "导出失败", str(e))
            return
        self.status_label.setText(f"预设已导出到 {saved_path}")

    # -------------------------------------------------- 导出

    def _update_enabled_state(self) -> None:
        busy = self.export_worker is not None and self.export_worker.isRunning()
        self.btn_cancel.setVisible(busy)

    def export_all(self) -> None:
        self._do_export(self.paths)

    def export_selected(self) -> None:
        sel = self.selected_paths()
        if not sel:
            QMessageBox.information(self, "导出所选", "请先在左侧选中要导出的照片。")
            return
        self._do_export(sel)

    def _do_export(self, paths: List[str]) -> None:
        if not paths:
            QMessageBox.information(self, "没有照片", "请先添加要处理的照片。")
            return
        self.bind.pull()
        infos = [self.infos[p] for p in paths if p in self.infos]
        pending = [p for p in paths if p not in self.infos]
        if pending:
            infos.extend(read_exif(p) for p in pending)
        if not infos:
            return
        if self.cfg.parse_location_online:
            n_gps = sum(1 for i in infos if i.gps and not i.location)
            if n_gps and QMessageBox.question(
                self, "联网解析地名",
                f"将对 {n_gps} 张照片联网查询地名，每张约 1 秒。\n"
                f"（使用 OpenStreetMap 公共服务，结果会缓存到本地）\n\n继续吗？",
            ) != QMessageBox.StandardButton.Yes:
                return
        if not self.cfg.out_dir:
            QMessageBox.information(
                self, "输出位置",
                "未指定输出目录，将在每张照片所在目录下新建 _watermarked 子目录。\n"
                "如需统一输出到一个目录，请在「输出」页选择。")

        self.progress.setRange(0, len(infos))
        self.progress.setValue(0)
        self.progress.setVisible(True)
        self.btn_cancel.setVisible(True)
        self.status_label.setText(f"开始处理 {len(infos)} 张…")

        w = ExportWorker(infos, self.cfg, self, jobs=self.ui.export_jobs)

        def on_prog(done: int, total: int, path: str, msg: str) -> None:
            self.progress.setValue(done)
            name = os.path.basename(path) if path else ""
            self.status_label.setText(f"{msg}  {done}/{total}   {name}")

        def on_done(stats) -> None:
            self.progress.setVisible(False)
            self.btn_cancel.setVisible(False)
            ok = stats.get("ok", 0)
            fails = stats.get("failed", []) or []
            title, txt = self._export_summary(stats)
            self.status_label.setText(txt)
            box = QMessageBox(self)
            box.setWindowTitle(title)
            box.setText(txt)
            detail = "\n".join(f"{os.path.basename(p)}：{e}" for p, e in fails[:40])
            # 原地覆盖源文件的警告也放进详情，批量完成后仍可追溯（P0-1）。
            warns = stats.get("warnings", []) or []
            if warns:
                detail = (detail + "\n\n" if detail else "") + "\n".join(
                    f"⚠ {msg}" for _src, msg in warns[:40])
            if detail:
                box.setDetailedText(detail)
            open_btn = None
            if ok:
                open_btn = box.addButton("打开输出目录", QMessageBox.ButtonRole.ActionRole)
            box.addButton("关闭", QMessageBox.ButtonRole.AcceptRole)
            box.exec()
            self._update_enabled_state()
            if open_btn and box.clickedButton() is open_btn:
                outs = stats.get("outputs") or []
                if outs:
                    self._open_in_explorer(os.path.dirname(outs[0]))

        w.progress.connect(on_prog)
        w.done.connect(on_done)
        self.export_worker = w
        w.start()

    @staticmethod
    def _export_summary(stats: dict) -> Tuple[str, str]:
        """把导出 stats 转成 (对话框标题, 文案)；取消与完成必须区分显示。REQ-008。

        源图冲突（P0-1）与原地覆盖警告都会计入文案，保证批量里单张冲突不被静默吞掉。
        """
        ok = stats.get("ok", 0) or 0
        n_conflicts = len(stats.get("conflicts", []) or [])
        n_warns = len(stats.get("warnings", []) or [])
        conflict_note = (f"源图冲突 {n_conflicts} 张（已阻止写入，避免覆盖原图）。"
                         if n_conflicts else "")
        if stats.get("cancelled"):
            unprocessed = stats.get("unprocessed", 0) or 0
            text = f"已取消：成功 {ok} 张，未处理 {unprocessed} 张。"
            return "已取消", text + conflict_note
        fails = stats.get("failed", []) or []
        secs = stats.get("seconds", 0.0) or 0.0
        text = f"完成：成功 {ok} 张，失败 {len(fails)} 张，用时 {secs:.1f} 秒。"
        text += conflict_note
        if n_warns:
            text += f"{n_warns} 张原地覆盖了源文件，原始像素已被替换。"
        return "导出完成", text

    def _cancel_export(self) -> None:
        if self.export_worker and self.export_worker.isRunning():
            self.export_worker.cancel()
            self.status_label.setText("正在取消…")

    @staticmethod
    def _open_in_explorer(path: str) -> None:
        try:
            if sys.platform.startswith("win"):
                os.startfile(path)  # noqa: S606
            elif sys.platform == "darwin":
                os.system(f'open "{path}"')
            else:
                os.system(f'xdg-open "{path}"')
        except Exception:
            pass

    # -------------------------------------------------- 配置载入状态（P0-2）

    def _sync_config_state(self) -> None:
        """按配置载入状态显示非阻塞提示；异常状态才暴露恢复入口。"""
        st = self.config_state
        writable = st.writable
        for w in (self.config_notice, self.btn_config_save_as, self.btn_config_reset):
            w.setVisible(not writable)
        if writable:
            return
        text = (f"配置未能载入（{st.state}）：{st.message} ｜ 原文件已保留：{st.path}"
                f" ｜ 本次关闭不会写回")
        self.config_notice.setText(text)
        self.config_notice.setToolTip(text)
        self.status_label.setText(
            f"配置未能载入（{st.state}），已使用默认设置；原文件保持原样：{st.path}")

    def _config_save_as(self) -> None:
        """把当前设置另存到用户选择的文件，原配置文件分毫不动（恢复出口之一）。"""
        self.bind.pull()
        default = _config_file_path() + ".new.json"
        path, _ = QFileDialog.getSaveFileName(self, "另存配置", default, "JSON 文件 (*.json)")
        if not path:
            return
        self.app_config.watermark = self.cfg
        self.app_config.ui.theme = self.cb_theme.currentData() or self.ui.theme
        self.app_config.ui.export_jobs = int(self.sb_jobs.value())
        try:
            save_app_config(self.app_config, path)
        except Exception as e:
            QMessageBox.warning(self, "另存配置失败", str(e))
            return
        self.status_label.setText(f"已另存配置：{path}（原配置文件仍未改动）")

    def _config_backup_reset(self) -> None:
        """备份坏配置后写入默认配置：唯一允许覆盖 config.json 的显式操作。"""
        path = self.config_state.path
        if QMessageBox.question(
            self, "备份并重置配置",
            f"将把原文件复制备份为：\n{path}.bak-<时间戳>\n然后写入一份默认配置。\n\n"
            f"原文件不会被删除或改名。继续吗？",
        ) != QMessageBox.StandardButton.Yes:
            return
        try:
            bak = backup_and_reset_config(path)
        except Exception as e:
            QMessageBox.warning(self, "重置配置失败", str(e))
            return
        self.config_state = load_app_config_state()[1]
        if self.config_state.writable:
            self._persist_config()  # 把当前内存设置写进刚重建的配置
        self._sync_config_state()
        if self.config_state.writable:
            self.status_label.setText(f"已备份原配置到 {bak}，并写入新的配置文件：{path}")
        else:
            QMessageBox.warning(self, "重置未完成", f"备份已生成：{bak}\n但新配置仍无法写入：{self.config_state.message}")

    # -------------------------------------------------- 关闭

    def closeEvent(self, e) -> None:  # noqa: N802
        if self.export_worker and self.export_worker.isRunning():
            if QMessageBox.question(self, "正在导出", "导出尚未完成，确定退出？") \
                    != QMessageBox.StandardButton.Yes:
                e.ignore()
                return
            self.export_worker.cancel()
            self.export_worker.wait(4000)
        if self.scan_worker and self.scan_worker.isRunning():
            self.scan_worker.cancel()
            self.scan_worker.wait(2000)
        # 坏配置/未来版本：绝不自动写回（P0-2），原文件保持原字节。
        if self.config_state.writable:
            self._persist_config()
        e.accept()

    def _persist_config(self) -> None:
        """把水印配置与界面设置（主题/并发度）原子写回 config.json。"""
        if not self.config_state.writable:
            return  # 双重保险：异常状态不允许任何自动写回
        self.bind.pull()
        theme = self.cb_theme.currentData() or self.ui.theme
        self.ui.theme = theme if theme in THEME_NAMES else "light"
        self.ui.export_jobs = int(self.sb_jobs.value())
        self.app_config.watermark = self.cfg
        try:
            save_app_config(self.app_config)
        except Exception:
            pass  # 关闭流程里绝不因写配置失败而卡住

    def dragEnterEvent(self, e) -> None:  # noqa: N802
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e) -> None:  # noqa: N802
        paths: List[str] = []
        for url in e.mimeData().urls():
            p = url.toLocalFile()
            if os.path.isdir(p):
                paths.extend(scan_folder(p, True))
            elif os.path.splitext(p)[1].lower() in SUPPORTED_EXT:
                paths.append(p)
        if paths:
            self._add_paths(paths)
            e.acceptProposedAction()


# ---------------------------------------------------------------- 入口

def run() -> int:
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("ExifFrame")
    # 显式指定中文字体，避免少数系统上界面中文变成方框
    try:
        from PySide6.QtGui import QFont, QFontDatabase

        fams = set(QFontDatabase.families())
        if sys.platform == "darwin":
            cands = ("PingFang SC", "Hiragino Sans GB", "Heiti SC", "STHeiti")
        elif sys.platform.startswith("win"):
            cands = ("Microsoft YaHei UI", "Microsoft YaHei", "微软雅黑", "Microsoft JhengHei UI")
        else:
            cands = ("Noto Sans CJK SC", "Source Han Sans SC", "WenQuanYi Micro Hei", "DejaVu Sans")
        for cand in cands:
            if cand in fams:
                app.setFont(QFont(cand, 9))
                break
    except Exception:
        pass
    win = MainWindow()
    win.show()
    return app.exec()
