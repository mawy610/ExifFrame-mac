"""界面常量、主题令牌与 QSS（REQ-017）。

主题是「编译期 Python 常量 + 模板替换」：不引入 Qt 动态 QSS 变量或资源文件，
避免打包后资源路径问题。主题只影响 Qt 控件样式，与 PIL 渲染路径完全隔离，
不会改变导出像素。
"""
from __future__ import annotations

from typing import Dict

APP_TITLE = "ExifFrame · 照片 EXIF 图框水印"
FILE_FILTER = ("图片文件 (*.jpg *.jpeg *.png *.tif *.tiff *.webp *.bmp *.heic *.heif "
               "*.arw *.cr2 *.cr3 *.nef *.dng *.raf *.rw2 *.orf *.pef *.srw *.x3f *.raw);;所有文件 (*.*)")

THEME_NAMES = ("light", "dark")

# 两套主题的键集合必须完全一致；新增键时两边都要补。
TOKENS: Dict[str, Dict[str, str]] = {
    "light": {
        "bg": "#F5F5F7",
        "panel": "#FFFFFF",
        "panel_alt": "#FAFAFC",
        "text": "#1D1D1F",
        "muted": "#6E6E73",
        "heading": "#3A3A3C",
        "accent": "#007AFF",
        "accent_hover": "#0A84FF",
        "border": "#D2D2D7",
        "selection": "#DDEAFB",
        "selection_text": "#1D1D1F",
        "hover": "#ECECEF",
        "input_bg": "#FFFFFF",
        "toolbar_bg": "#ECECEF",
        "tab_bg": "#FFFFFF",
        "button_bg": "#FFFFFF",
        "button_hover": "#F0F0F3",
        "button_pressed": "#E4E4E9",
        "danger": "#C42B1C",
        "danger_hover": "#D93A2B",
        "danger_border": "#A62214",
        "disabled_text": "#9A9AA0",
        "disabled_bg": "#F2F2F5",
        "preview_bg": "#DEDEE3",
        "scrollbar": "#C1C1C6",
        "scrollbar_hover": "#A8A8AE",
        "gridline": "#E5E5EA",
    },
    "dark": {
        "bg": "#1F1F22",
        "panel": "#232327",
        "panel_alt": "#26262B",
        "text": "#E4E4E7",
        "muted": "#A0A0A8",
        "heading": "#C8C8D0",
        "accent": "#2F6FEB",
        "accent_hover": "#3A7CF7",
        "border": "#3C3C42",
        "selection": "#2B3B55",
        "selection_text": "#FFFFFF",
        "hover": "#3A3A41",
        "input_bg": "#2A2A2F",
        "toolbar_bg": "#26262A",
        "tab_bg": "#26262A",
        "button_bg": "#303035",
        "button_hover": "#3A3A41",
        "button_pressed": "#45454D",
        "danger": "#7A2E2E",
        "danger_hover": "#8C3636",
        "danger_border": "#933939",
        "disabled_text": "#77777E",
        "disabled_bg": "#29292E",
        "preview_bg": "#191A1D",
        "scrollbar": "#45454D",
        "scrollbar_hover": "#55555F",
        "gridline": "#2E2E33",
    },
}


def theme_tokens(name: str) -> Dict[str, str]:
    """返回主题令牌；未知主题回退浅色。"""
    return TOKENS.get(name, TOKENS["light"])


# 用 %(token)s 而不是 str.format，避免把 QSS 里成百上千的 {} 全部转义。
_QSS_TEMPLATE = """
QWidget { background: %(bg)s; color: %(text)s; font-size: 12px; }
QMainWindow::separator { background: %(border)s; width: 1px; height: 1px; }
QSplitter::handle { background: %(border)s; }
QToolBar { background: %(toolbar_bg)s; border: none; padding: 4px; spacing: 4px; }
QToolButton, QPushButton {
    background: %(button_bg)s; border: 1px solid %(border)s; border-radius: 5px;
    padding: 5px 11px; color: %(text)s;
}
QToolButton:hover, QPushButton:hover { background: %(button_hover)s; }
QToolButton:pressed, QPushButton:pressed { background: %(button_pressed)s; }
QPushButton:disabled { color: %(disabled_text)s; background: %(disabled_bg)s; border-color: %(border)s; }
QPushButton#primary {
    background: %(accent)s; border: 1px solid %(accent)s; color: #FFFFFF;
    font-weight: 600; padding: 6px 18px;
}
QPushButton#primary:hover { background: %(accent_hover)s; border-color: %(accent_hover)s; }
QPushButton#primary:disabled {
    background: %(disabled_bg)s; border-color: %(border)s; color: %(disabled_text)s;
}
QPushButton#danger { background: %(danger)s; border-color: %(danger_border)s; color: #FFFFFF; }
QPushButton#danger:hover { background: %(danger_hover)s; }
QLineEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {
    background: %(input_bg)s; border: 1px solid %(border)s; border-radius: 4px;
    padding: 4px 6px; color: %(text)s; selection-background-color: %(accent)s;
    selection-color: #FFFFFF;
}
QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {
    border-color: %(accent)s;
}
QLineEdit:disabled, QPlainTextEdit:disabled, QSpinBox:disabled, QComboBox:disabled {
    color: %(disabled_text)s; background: %(disabled_bg)s;
}
QPlainTextEdit { font-family: "Consolas", "Cascadia Mono", "SF Mono", "Menlo", "Monaco", monospace; font-size: 12px; }
QComboBox::drop-down { border: none; width: 18px; }
QComboBox QAbstractItemView {
    background: %(input_bg)s; border: 1px solid %(border)s;
    selection-background-color: %(selection)s; selection-color: %(selection_text)s;
}
QMenu { background: %(panel)s; border: 1px solid %(border)s; }
QMenu::item { padding: 4px 18px; color: %(text)s; }
QMenu::item:selected { background: %(selection)s; color: %(selection_text)s; }
QToolTip { background: %(panel)s; color: %(text)s; border: 1px solid %(border)s; padding: 3px; }
QTabWidget::pane { border: 1px solid %(border)s; border-radius: 6px; background: %(panel)s; }
QTabBar::tab {
    background: %(tab_bg)s; border: 1px solid %(border)s; border-bottom: none;
    padding: 6px 14px; margin-right: 2px; border-top-left-radius: 5px; border-top-right-radius: 5px;
    color: %(muted)s;
}
QTabBar::tab:selected { background: %(panel)s; color: %(text)s; }
QTabBar::tab:hover { color: %(text)s; }
QListWidget {
    background: %(panel)s; border: 1px solid %(border)s; border-radius: 6px;
    outline: none; padding: 4px;
}
QListWidget::item {
    border: 1px solid transparent; border-radius: 5px; margin: 2px; padding: 4px;
    color: %(text)s;
}
QListWidget::item:selected { background: %(selection)s; border-color: %(accent)s; color: %(selection_text)s; }
QListWidget::item:hover { background: %(hover)s; }
QGroupBox {
    border: 1px solid %(border)s; border-radius: 6px; margin-top: 14px; padding: 10px 8px 8px 8px;
    font-weight: 600; color: %(heading)s;
}
QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 4px; }
QProgressBar {
    background: %(input_bg)s; border: 1px solid %(border)s; border-radius: 4px;
    height: 14px; text-align: center; color: %(text)s;
}
QProgressBar::chunk { background: %(accent)s; border-radius: 3px; }
QSlider::groove:horizontal { height: 4px; background: %(border)s; border-radius: 2px; }
QSlider::handle:horizontal {
    background: %(accent)s; width: 12px; margin: -5px 0; border-radius: 6px;
}
QTableWidget {
    background: %(panel)s; border: 1px solid %(border)s; gridline-color: %(gridline)s;
    alternate-background-color: %(panel_alt)s;
}
QHeaderView::section {
    background: %(input_bg)s; border: none; border-right: 1px solid %(border)s;
    border-bottom: 1px solid %(border)s; padding: 4px 6px; color: %(text)s;
}
QScrollBar:vertical { background: %(panel)s; width: 10px; margin: 0; }
QScrollBar::handle:vertical { background: %(scrollbar)s; border-radius: 5px; min-height: 24px; }
QScrollBar::handle:vertical:hover { background: %(scrollbar_hover)s; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
QScrollBar:horizontal { background: %(panel)s; height: 10px; }
QScrollBar::handle:horizontal { background: %(scrollbar)s; border-radius: 5px; min-width: 24px; }
QStatusBar { background: %(toolbar_bg)s; color: %(muted)s; }
QLabel#hint { color: %(muted)s; font-size: 11px; }
QLabel#sectionTitle { color: %(heading)s; font-weight: 600; }
QGraphicsView#previewView {
    background: %(preview_bg)s; border: 1px solid %(border)s; border-radius: 6px;
}
"""


def build_qss(name: str = "light") -> str:
    """按主题令牌生成 QSS；未知主题回退浅色。"""
    tokens = theme_tokens(name)
    return _QSS_TEMPLATE % tokens


# 兼容 gui.py / tools 的模块级常量（历史默认深色已改为默认浅色，REQ-017）
QSS: str = build_qss("light")
