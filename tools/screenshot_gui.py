"""离屏渲染界面截图，用于人眼检查布局。
用法: python tools/screenshot_gui.py [输出png]
"""
from __future__ import annotations

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.config import WatermarkConfig  # noqa: E402

OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "testoutput", "gui.png")


def main() -> int:
    app = QApplication.instance() or QApplication([])
    from app.gui import QSS, MainWindow

    app.setStyleSheet(QSS)
    win = MainWindow()
    win.resize(1480, 940)
    win.show()

    src = os.path.join(HERE, "testdata")
    from app.exif_reader import SUPPORTED_EXT

    files = sorted(os.path.join(src, f) for f in os.listdir(src)
                   if os.path.splitext(f)[1].lower() in SUPPORTED_EXT)
    win._add_paths(files)
    loop = QEventLoop()
    if win.scan_worker:
        win.scan_worker.scanDone.connect(lambda *_: loop.quit())
        QTimer.singleShot(30000, loop.quit)
        loop.exec()
    win.listw.setCurrentRow(0)
    app.processEvents()
    for _ in range(3):
        win.refresh_preview()
        app.processEvents()

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    shots = []
    # 分别截「内容 / 画框 / 文字 / 输出 / EXIF」五个页签
    names = ["内容", "画框叠加", "文字", "输出", "EXIF详情"]
    for i, name in enumerate(names):
        win.tabs.setCurrentIndex(i)
        app.processEvents()
        QTimer.singleShot(0, lambda: None)
        app.processEvents()
        p = os.path.join(os.path.dirname(OUT), f"gui_{i}_{name}.png")
        win.grab().save(p)
        shots.append(p)
        print(f"  ✓ {p}")

    # 叠加模式单独来一张
    win.tabs.setCurrentIndex(0)
    win.cfg = WatermarkConfig(mode="overlay", overlay_pos="br", template="{camera} | {lens}\n{aperture} · {shutter} · {iso} | {datetime}")
    win.bind.cfg = win.cfg
    win.bind.push()
    win.refresh_preview()
    app.processEvents()
    p = os.path.join(os.path.dirname(OUT), "gui_overlay.png")
    win.grab().save(p)
    shots.append(p)
    print(f"  ✓ {p}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
