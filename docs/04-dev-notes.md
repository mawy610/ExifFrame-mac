# 开发笔记（04-dev-notes）

## B3 · GUI 拆分（REQ-001 / REQ-020）

- **日期：** 2026-11-28
- **目标：** 把 `app/gui.py`（拆分前 1517 行）机械拆到 `app/ui/` 包，`app/gui.py` 只留兼容 re-export shim。
- **约束：** 方法体逐字搬、`self.` 引用不变、控件名/信号连接/中文文案不变；核心层零改动；不新增依赖；`app/ui/*` 不 import `app.gui`。

### 拆分结果（行数）

```
app/gui.py             25   （原 1517，≤400 达标）
app/ui/__init__.py      1
app/ui/binder.py       84
app/ui/library.py     197
app/ui/main_window.py 494
app/ui/preview.py      81
app/ui/theme.py        89
app/ui/workers.py     101
app/ui/widgets.py      56
app/ui/tabs/__init__.py 1
app/ui/tabs/content.py 127
app/ui/tabs/exif.py     21
app/ui/tabs/frame.py   165
app/ui/tabs/output.py  103
app/ui/tabs/text.py    130
```

### 内容映射

- `app/ui/theme.py`：`APP_TITLE`、`FILE_FILTER`、`QSS`（原 85–169 行，逐字节等值）。
- `app/ui/widgets.py`：`pil_to_qimage`、`pil_to_pixmap`、`ColorButton`。
- `app/ui/workers.py`：`ScanWorker`、`ExportWorker`。`ExportWorker.__init__(self, infos, cfg, parent=None, jobs=None)`，`run` 里 `export_many(..., jobs=self.jobs)`；`jobs=None` 时沿用 `export_many` 默认并发度，旧调用 `ExportWorker(infos, cfg)` 不变。
- `app/ui/binder.py`：`Binder`（字符串属性名绑定保持原样，未改契约）。
- `app/ui/preview.py`：`PreviewMixin` = `_get_source` / `refresh_preview` / `_show_pixmap` / `_fit_preview` / `resizeEvent`（保留 `super().resizeEvent(e)`）。
- `app/ui/library.py`：`LibraryMixin` = 文件增删/扫描/重编号/EXIF 详情表（`add_files` … `_fill_exif_table`）。
- `app/ui/tabs/{content,frame,text,output,exif}.py`：五个 `_tab_*` 页签 mixin。
- `app/ui/main_window.py`：其余全部 `MainWindow` 方法 + `run()`；类定义
  `class MainWindow(LibraryMixin, PreviewMixin, ContentTabMixin, FrameTabMixin, TextTabMixin, OutputTabMixin, ExifTabMixin, QMainWindow)`，
  MRO 顺序与要求一致。
- `app/gui.py`：仅 re-export `APP_TITLE, FILE_FILTER, QSS, ColorButton, pil_to_qimage, pil_to_pixmap, ScanWorker, ExportWorker, Binder, MainWindow, run` + `__all__`。

### 实现要点与取舍

- **机械迁移校验：** 用脚本按原行号切片生成各模块，再做 AST 级逐方法比对：除 `ExportWorker.__init__`（新增 `jobs` 参数与 `self.jobs`）和 `ExportWorker.run`（多传 `jobs=self.jobs`）外，其余函数/方法源码与拆分前**逐字符一致**；无遗漏函数。
- **relative import 修正：** `app/ui/tabs/*.py` 引用 `app.ui.widgets` 必须写 `from ..widgets import ColorButton`；`from ...widgets` 会解析成不存在的 `app.widgets`（首次 smoke 报 `ModuleNotFoundError: No module named 'app.widgets'`，已修）。`app` 级模块（config/exif_reader）仍用 `from ...config import ...`。
- **按需最小化导入：** 各文件只 import 用到的 Qt 类；原 gui.py 中未使用的 `geocode`、`APP_DIR`、`from_dict`、`to_dict` 未随迁（无行为影响）。
- **主题常量：** `QSS` 内容与拆分前完全相同（3910 字符），`APP_TITLE` / `FILE_FILTER` 亦相同（AST 字面量比对通过）。
- **MainWindow 属性/方法：** smoke_gui 依赖的 `cfg, bind, infos, paths, scan_worker, export_worker, listw, tabs, exif_table, te_template, cb_mode, gb_frame, gb_overlay, preset_combo, btn_cancel, _preview_cache, _preview_pix, _show_original` 与全部兼容方法均存在（headless 实例逐一 `hasattr`/`callable` 校验通过）。

### 验证（真实执行）

| 命令 | 结果 |
|---|---|
| `.venv/bin/python -m compileall -q app` | 退出码 0 |
| `QT_QPA_PLATFORM=offscreen .venv/bin/python tools/smoke_gui.py` | 退出码 0，全部通过（脚本内 24 个 `check()` 全 ✓：45 字段绑定往返、144/144 预览渲染、8 组极端参数、9/9 导出+取消、预设读写删） |
| `QT_QPA_PLATFORM=offscreen .venv/bin/python tools/screenshot_gui.py` | 退出码 0，生成 `testoutput/gui_{0..4}_*.png` 与 `gui_overlay.png` |
| `.venv/bin/python -c "import app.gui as g; ..."` | `MainWindow`/`run` 可导入，`len(QSS)=3910` |
| `.venv/bin/python main.py --help > /dev/null` | `HELP_OK`（退出码 0） |
| `.venv/bin/python tools/verify_render.py` | 退出码 0（A–I 全部 `ok`） |
| `.venv/bin/python -m unittest discover -s tests -q` | 12 tests OK（回归） |
| 静态检查 | symtable 全局未定义名：全部模块 `OK`；`grep` 确认 `app/ui/*` 无 `from app.gui`/`import gui`；核心层无 `PySide6` |

### 已知偏差 / 后续

- **`app/ui/main_window.py` 494 行**，超过架构 §4.1 给出的 ≤400 预算。原因是 B3 任务映射把「其余全部 MainWindow 方法 + run()」都指定在 `main_window.py`（含工具栏、预设、导出流程）。未擅自再拆 `toolbar.py` / `preset_dialog.py`，以任务映射为准；如需严格满足 400 行预算，可在后续批次按架构 §4.1 再拆。
- 架构 B3 行提到新增 `tests/test_gui_smoke.py`，但本次任务明确「不要改 tools/ 与 tests/」，故未新增；现有 `tools/smoke_gui.py` 24 项全过。
- 未改动核心层（config/batch/renderer/exif_reader/geocode 等），未新增运行时依赖。

### 回滚

拆分前原文件快照：`/tmp/gui.py.b3-orig`；回滚 = 恢复该文件并删除 `app/ui/`。

## B4 · 预览交互升级（REQ-014 / REQ-015 / REQ-016 / REQ-018）

- **日期：** 2026-11-28
- **目标：** 预览从 `QLabel` 换成 `QGraphicsView` 场景，支持 10%–800% 缩放、适应窗口、拖动平移、原图/成片对比滑块，并给源图/成片加 LRU 缓存与失效。
- **约束：** 不改 `docs/01`、`docs/02`、`tools/`、核心 batch/config/exif、README；不新增依赖；`app/ui/preview_state.py` 不 import Qt。

### 变更文件

```
app/renderer.py            新增 frame_content_offset（不改 render 行为）
app/ui/preview_state.py    新增（纯 dataclass + clamp，无 Qt）
app/ui/preview.py          重写为 PreviewView + PreviewMixin + LruCache
app/ui/main_window.py      预览区控件与信号接线；删除 cb_original/_on_original_toggled
app/ui/library.py          clear_files / remove_selected 适配 QGraphicsView 与缓存
tests/test_preview_state.py 新增（10 个测试）
```

### 实现要点

- **`frame_content_offset`：** frame 模式显式 `border_px>0` 时返回 `(round(border_px*k), round(border_px*k))`；`border_px=0`（自动边框）直接按传入的 `src_size` 调 `border_size`，与 `render` 实际贴图坐标一致；overlay 按架构约定返回 `(0,0)`。`refresh_preview` 传入的是预览图 `src.size` 与 `scale_config` 后的配置，因此自动边框也不会错位。
- **缩放/平移：** `PreviewView.state` 持有 `zoom/compare/fit`；`set_zoom` 统一 clamp 到 0.1–8.0，`_apply_zoom` 以视口中心为锚点重设变换。`fit_to_window` 用 `fitInView(KeepAspectRatio)` 并置 `fit=True`；`resizeEvent` 只在 fit 模式重算。滚轮按 `angleDelta().y()` 以 1.25/0.8 缩放，不要求 Ctrl。拖动是手写 scrollbar 偏移：`mousePress/Move/Release` 改 `horizontalScrollBar()/verticalScrollBar()`，范围天然由 `sceneRect` 限制，拖到边界即停。
- **对比对齐：** 成片 item 在 `(0,0)`，原图 item 在内容偏移 `(border,border)`；视图变换两者共享。`set_compare(frac)` 只改原图 item 的裁剪宽度 `clamp(frac*rendered.width()-off_x, 0, original.width())`，因此 frac=0 只剩成片、frac=1 内容区全为原图、四周留白边框仍来自成片。
- **Qt 裁剪兼容：** PySide6 的 `QGraphicsPixmapItem` 没有公开的 `setClipRect`（运行时 `AttributeError`）。新增私有 `_ClippedPixmapItem`，保存 `QRectF` 并重写 `paint()`：clip 为空直接跳过绘制，否则 `painter.setClipRect()` 后调用基类绘制。测试与视图都通过 `clipRect()/setClipRect()` 访问。
- **缓存：** `_preview_cache` 与 `_rendered_cache` 都是 `LruCache(4)`，命中时移到队尾。源图 key=`(path, mtime_ns, size)`；成片 key=`(source_key, cfg_fingerprint)`，指纹为 `sha1(json.dumps(to_dict(cfg), sort_keys=True, ensure_ascii=False))`。文件修改（mtime/size 变化）或水印配置变化都会自然失效；删除列表项时 `forget_source(path)` 清理两级缓存，清空列表时两级缓存全清。
- **状态保持：** `refresh_preview` 只在 `set_images` 时按 `state.fit` 决定 fit 或恢复 `state.zoom`，不主动重置用户缩放/对比。`show_message` 临时改变换只用于显示提示，下一张图会按保存的 `state.zoom` 恢复。`clear_images` 把 fit 恢复为 True 并发出 0，保证清空后新增照片自动适应窗口；`compare` 保留，滑块位置与状态一致。
- **界面：** 顶部保留 `preview_info`，右侧依次为「适应窗口」「100%」、`zoom_label`、「刷新预览」；中间 `PreviewView`；底部「对比」+ `QSlider(0..1000, 初值 0)`。`zoomChanged` 只在 fit 时显示「适应」，其余显示百分比。

### 验证（真实执行）

| 命令 | 结果 |
|---|---|
| `.venv/bin/python -m compileall -q app` | 退出码 0 |
| `QT_QPA_PLATFORM=offscreen .venv/bin/python tools/smoke_gui.py` | 退出码 0，24 项全 ✓（含 144/144 预览、缓存命中、8 组极端参数、9/9 导出/取消） |
| `QT_QPA_PLATFORM=offscreen .venv/bin/python tools/screenshot_gui.py` | 退出码 0，生成 6 张 `testoutput/gui_*.png` |
| `.venv/bin/python -m unittest discover -s tests -v` | 22 tests OK（原有 12 + 新增 10） |
| `.venv/bin/python main.py --help >/dev/null` | `HELP_OK` |

### 手工验证要点（offscreen 实测）

- 1180×820 窗口、1800px 预览图：适应窗口后 `transform().m11()==0.188`；场景宽 1884（1800+左右各 42 边框）。
- 对比滑块 0/500/1000 对应的原图裁剪宽度为 0/900/1800（原图宽 1800，偏移 42），500 时正好切在内容区一半；像素级红/蓝双图层测试确认左侧原图、右侧成片、边框保留。
- 200% 缩放后水平 scrollbar 范围 0..2918，拖动使值从 1458 变到 1608；继续向负方向拖到 -5000 时值停在最大值 2918（垂直同理 2474），边界由 `sceneRect` 生效。
- 启动时预览区显示「在左侧添加照片后…」提示；清空列表后 `zoom=1.0, fit=True`，标签回到「适应」。

### 已知偏差 / 后续

- **overlay + shadow 的偏移：** 架构明确 overlay 模式 `frame_content_offset` 返回 `(0,0)`；但 `_render_overlay` 在 `shadow=True` 时会扩大画布，严格像素对齐需要 `shadow_pad` 偏移。本批按架构约定处理，未改 render 行为，阴影场景下原图/成片对比可能有几个像素的留白差。
- **主题仍是深色：** 本次只做预览交互，`app/ui/theme.py` 的浅色主题由 B5 负责；screenshot 目前仍是深色底。
- **`app/ui/main_window.py` 增至 510 行**，继续高于架构 §4.1 的 400 行预算；本批只增加预览控件与接线，未做额外拆分。
- 未改核心 batch/config/exif 行为，未新增运行时依赖；`preview_state.py` 保持零 Qt 依赖，可独立单测。

## B5 · 深浅主题 + GUI 并发配置 + 持久化（REQ-005 / REQ-017）

- **日期：** 2026-11-28
- **目标：** 新增 macOS 风格浅色主题并与深色主题即时切换、重启恢复；输出页暴露并行线程数（默认 CPU 核数）并把 `ui.theme`/`ui.export_jobs` 随 `AppConfig` 持久化。
- **约束：** 不改 `docs/01`、`docs/02`、`tools/`、核心 batch/config 语义与其余测试；不新增依赖；主题只影响 Qt 控件，不碰 PIL 渲染路径与预览/成片缓存。

### 变更文件

```
app/ui/theme.py            双主题 TOKENS + _QSS_TEMPLATE + build_qss()/theme_tokens()，保留 QSS 兼容常量
app/ui/preview.py          PreviewView.apply_theme()；预览底色/提示文字改用主题令牌
app/ui/main_window.py      AppConfig 载入、主题下拉、并行线程 SpinBox、_apply_theme/_persist_config、closeEvent 写回
app/ui/tabs/output.py      「输出位置与命名」组新增「并行线程」行（不入 Binder）
tests/test_theme.py        新增（9 个测试：QSS/令牌/主题切换/缓存不变/持久化）
```

### 实现要点

- **主题表示：** `TOKENS` 为两套键集合一致的 `dict`，除任务要求的 18 个键外，还包含模板实际用到的 `panel_alt/heading/selection_text/button_*/danger_border/scrollbar_hover/gridline`；`theme_tokens()` 与 `build_qss()` 对未知主题统一回退 `light`。
- **QSS 模板：** 用 `%(token)s` 替换而非 `str.format`，避免转义 QSS 里大量 `{}`。`QSS = build_qss("light")` 仍从 `app/gui.py` 导出，`tools/smoke_gui.py`/`screenshot_gui.py` 的 `app.setStyleSheet(QSS)` 行为不变（随后 MainWindow 会按 `ui.theme` 覆盖）。
- **主题作用域：** 采用 `MainWindow.setStyleSheet(build_qss(name))`，样式随父子关系作用于窗口内控件与以窗口为父的对话框；未采用架构 §8.3 伪代码里的 `app.setStyleSheet`。这样 B5 验收可直接断言 `win.styleSheet()`，且不会污染进程内其他窗口。浅色令牌按 B5 任务给定值（`#F5F5F7/#FFFFFF/#1D1D1F/#007AFF/#D2D2D7/#DEDEE3`），与架构 §8.3 示例色值略有差异，但机制与默认浅色决策一致。
- **切换不碰缓存：** `_apply_theme` 只重设 QSS、`ui.theme`、主题下拉与 `PreviewView` 背景刷；`cfg_fingerprint` 只序列化 watermark 字段，因此主题切换不会使 `_preview_cache`/`_rendered_cache` 失效（REQ-017「不改变导出像素」）。
- **预览区：** QSS 新增 `QGraphicsView#previewView` 规则；`PreviewView.apply_theme()` 额外 `setBackgroundBrush(preview_bg)`，保证 QSS 与画刷两条路径一致；`show_message` 的文字色改读 `muted`，删除写死的 `#191A1D`/`#8A8A93`。
- **界面接入：** 工具栏右侧为「主题 [浅色/深色]」+ 既有预设控件；输出页「并行线程」`QSpinBox(1..64)`，提示「1 = 串行；默认跟随 CPU 核数」，`valueChanged` 只更新 `self.ui.export_jobs`（`WatermarkConfig` 无此字段，故不入 Binder）。导出时 `ExportWorker(..., jobs=self.ui.export_jobs)`。
- **持久化：** 启动 `load_app_config()` 失败时回退 `AppConfig()`；关闭时 `_persist_config()` 先 `bind.pull()` 同步水印字段，再从控件读回主题/并发度，最后 `save_app_config()` 原子写回，异常静默以免卡住退出。`closeEvent` 的 worker 取消逻辑保持不变。
- **默认值：** `UiSettings.theme` 默认 `light`，`export_jobs` 默认 `max(1, os.cpu_count() or 1)`；本机 18 核，输出页显示 18。

### 验证（真实执行）

| 命令 | 结果 |
|---|---|
| `.venv/bin/python -m compileall -q app` | 退出码 0 |
| `.venv/bin/python -m unittest discover -s tests -v` | 31 tests OK（原有 22 + 新增 9） |
| `QT_QPA_PLATFORM=offscreen .venv/bin/python tools/smoke_gui.py` | 退出码 0，24/24 全 ✓ |
| `QT_QPA_PLATFORM=offscreen .venv/bin/python tools/screenshot_gui.py` | 退出码 0，生成 `gui_0_内容`…`gui_4_EXIF详情`、`gui_overlay` |
| `QT_QPA_PLATFORM=offscreen` + 内联脚本切 `_apply_theme("dark")` | 生成 `testoutput/gui_dark.png`（未改 tools/） |
| `.venv/bin/python main.py --help >/dev/null` | `HELP_OK` |

### 手工验证要点（offscreen 截图目视）

- 浅色 `testoutput/gui_0_内容.png`：窗口 `#F5F5F7`、面板白、正文近黑、次要说明灰、选项卡/工具栏浅灰，预览区 `#DEDEE3`，文字与控件对比度正常。
- 浅色 `testoutput/gui_3_输出.png`：新增「并行线程 18」一行，右侧提示「1 = 串行；默认跟随 CPU 核数」。
- 深色 `testoutput/gui_dark.png`：沿用 B4 深色观感，预览区 `#191A1D`，列表/输入框/选项卡层级清晰。

### 已知偏差 / 后续

- `app/ui/main_window.py` 增至 565 行，仍高于架构 §4.1 的 400 行预算；本批仅加主题/并发接线与持久化，未再拆分。
- 主题持久化发生在关闭窗口时；若进程被强杀，下一次启动仍用上次保存值（符合 REQ-017 的「重启恢复」，非实时落盘）。
- `test_theme.py` 通过临时 `CONFIG_PATH` + tearDown 恢复隔离真实 `~/Library/.../config.json` 与仓库 `config.json`，测试不写真实配置。

## B6 · 回归测试 / smoke 补强 / 基准与一键自检（REQ-019 / REQ-020 / REQ-021 / REQ-022）

- **日期：** 2026-11-28
- **目标：** 给 9 张样片补导出画质回归；把 GUI 冒烟补到 ≥26 项并加独立离屏单测；提供带退出码的一键自检、导出并行基准与启动耗时基准；补 `requirements-dev.txt`。
- **约束：** 不改 `docs/01`、`docs/02`、README 与业务代码（仅 `PreviewView` 主题底色）；不新增运行时依赖；基准全程本地、不联网。

### 变更文件

```
app/ui/preview.py              新增 self._bg / drawBackground()；apply_theme 更新底色并 viewport().update()
tools/smoke_gui.py             新增 [7] 主题与预览交互 6 项，check 总数 24 → 30
tests/test_render_quality.py   新增（9 张样片 + 合成 ICC 源，4 个测试）
tests/test_gui_smoke.py        新增（7 个离屏 GUI 测试）
tools/run_tests.py             新增（单测 → selftest → verify → smoke → quality，优先 pytest，支持 --fast）
tools/bench_export.py          新增（jobs 中位比、JSON/Markdown、RSS）
tools/bench_startup.py         新增（5 次子进程启动中位、>10% 回归告警）
requirements-dev.txt           新增（pytest>=8.0，仅开发依赖）
docs/04-dev-notes.md           追加本节
```

### 实现要点

- **预览底色兜底：** `PreviewView.__init__` 先设 `self._bg = QColor(theme_tokens("light")["preview_bg"])`；`apply_theme()` 更新 `_bg`、`setBackgroundBrush()` 并 `viewport().update()`；新增 `drawBackground(painter, rect)` 直接 `fillRect(rect, self._bg)`。QSS 的 `QGraphicsView#previewView` 规则保留，两条路径同色。
- **截图前提核对：** 工作区改动前的 `testoutput/gui_0_内容.png` 预览区实际已是 `#DEDEE3`，并非任务描述里的深色底。加 `drawBackground` 后重新生成截图，采样 `(400,100)/(700,120)/(1300,300)/(320,330)` 均为 `(222,222,227)`；预览上下边带统计中 `#DEDEE3` 出现 8334 次、为绝对主色。改动作为兜底保留。
- **smoke [7]：** 在后台导出/取消之后、`delete_preset` 之前插入，覆盖深色 QSS+`ui.theme`、浅色下拉同步、缩放 10%/800% 钳制、对比滑块 1000→0 的原图层裁剪（1800px→0px）、主题切换不清缓存；结束后恢复 `light`。原有清理断言保留。
- **test_render_quality：** 每张样片先 `resize_for_output(..., 1600)`（控制耗时），再 `render` + `save_image`；断言输出存在、尺寸等于 render 尺寸、JPEG `get_sampling()==0`、源有 ICC/EXIF 时输出保留。16 位 PNG 单独渲染并检查落盘前后灰度均值 20–250。overlay 模式逐张断言输出尺寸 == 缩放后源尺寸。9 张样片都没 ICC，另建带 sRGB ICC 的合成 JPEG 覆盖 ICC 分支。HEIC/RAW 解码失败用 `skipTest` 记入 `skipped` 并在类结束时打印，不误报回归。
- **test_gui_smoke：** 临时替换 `app.config.CONFIG_PATH` 构造 `MainWindow`，不启动事件循环、不读真实照片；用 `QPixmap` 直接喂 `set_images()` 测对比裁剪，用 `QPainter` 直接调用 `drawBackground()` 校验主题色，tearDown 中 `close()/deleteLater()` 并恢复配置路径。
- **run_tests：** 5 步顺序子进程；第 1 步优先 `python -m pytest tests -v`，未安装 pytest 时回退 `unittest discover`；统一设 `QT_QPA_PLATFORM=offscreen`、`PYTHONPATH=根目录`；每步打印退出码与耗时，任一步非 0 汇总失败步骤名并返回 1；`--fast` 只跑单元测试。
- **bench_export：** `--samples` 同时接受数量（默认 8）和目录（如 `testdata`）；只选 JPEG/PNG，本批 7 张（01–05/07/09）不足 8，复制 01 为唯一文件名 `dup01_01_sony_landscape.jpg`。每个 jobs×轮次用独立输出目录，先预热 1 张，再 `perf_counter` 计时 `export_many`，断言 `ok==8`；中位数与 `ratio=median(4)/median(1)` 写 JSON/Markdown，`ru_maxrss` 在 macOS 按字节记录。
- **bench_startup：** 5 个子进程各自从计时起点导入 PySide6、建 `QApplication` 与 `MainWindow()`，子进程把 `CONFIG_PATH` 指向临时目录避免写真实配置；取中位并把上次中位读出来比较，>10% 打印警告后写回 JSON。

### 验证（真实执行）

| 命令 | 结果 |
|---|---|
| `.venv/bin/python -m compileall -q app tools tests` | 退出码 0 |
| `.venv/bin/python -m unittest discover -s tests -v` | 42 tests OK（B5 的 31 + 新增 11），2.7s |
| `QT_QPA_PLATFORM=offscreen .venv/bin/python tools/smoke_gui.py` | 退出码 0，30 项（含 [7] 6 项）全 ✓；144/144 预览、9/9 导出、取消正常 |
| `.venv/bin/python tools/run_tests.py` | 5/5 步退出码 0，总耗时 19.1s |
| `.venv/bin/python tools/run_tests.py --fast` | 42 tests OK，退出码 0，2.4s |
| `.venv/bin/python tools/bench_export.py --jobs 1 4 --repeat 2` | jobs=1：0.56/0.54s，中位 0.55；jobs=4：0.21/0.27s，中位 0.24；ratio 0.435 ≤ 0.70 → 达标；CPU 18 核；`ru_maxrss=1845100544` bytes；8/8 成功 |
| `.venv/bin/python tools/bench_startup.py`（连跑两次） | 第一次 436.5/310.0/308.5/308.4/307.1 ms，中位 308.5；第二次 363.3/313.7/333.6/334.2/322.6 ms，中位 333.6，较上次 +7.7%，未触发 >10% 警告 |
| `QT_QPA_PLATFORM=offscreen .venv/bin/python tools/screenshot_gui.py` | 退出码 0，6 张截图；预览区采样 `#DEDEE3` |

### 已知偏差 / 后续

- `.venv` 未安装 `pytest`（系统 Python 也没有），因此本环境只真实跑了 unittest runner；`requirements-dev.txt` 已按架构写明 `pytest>=8.0`，测试全部是 `unittest.TestCase`，pytest 环境可直接 collect。未联网安装，避免引入未授权依赖。
- 任务描述「浅色截图预览区仍是深色底」与工作区实际截图不符（改动前已是 `#DEDEE3`）；已按任务要求加 `drawBackground` 兜底并重新采样确认。
- bench 为凑满 8 张复制了 1 张 JPEG，ratio 结果已按「8 张全本地 JPEG/PNG」条件记录；未区分 decode/render/save 分解（达标时架构未强制）。
- 启动基准首轮 436ms 是冷启动离群值，5 次中位数 308.5ms；回归判定使用中位，符合架构 §10.3。

## B7 · 迁移/预设 API 测试与 GUI 预设收口（REQ-010 / REQ-012 / REQ-023 / REQ-024）

- **日期：** 2026-11-28
- **目标：** 补齐配置/预设迁移与预设 CRUD/导入导出测试；GUI 增加预设重命名、保存同名时二次确认；导出线程异常/取消时给出可读反馈。
- **约束：** 不改 `docs/01`、`docs/02`、README 与 `tools/`；不新增依赖；测试只使用临时目录，真实 `config.json`/`presets/` 仅只读复制。

### 变更文件

```
app/ui/main_window.py           新增重命名入口、保存同名确认、取消/完成文案分流
app/ui/workers.py               export_many 异常时仍 emit 兜底 stats
tests/test_config_migration.py  新增（9 个测试：v0 迁移、幂等、真实 fixture、坏 JSON/编码/未来版本、原子写）
tests/test_preset_migration.py  新增（5 个测试：预设 v0 迁移、name 优先、v1 直出、未来版本、真实 fixture）
tests/test_presets_api.py       新增（14 个测试：名称消毒、CRUD、冲突/重命名、导入导出、校验）
tests/test_presets_gui.py       新增（5 个测试：保存冲突确认、重命名成功/冲突/路径非法/未选中）
tests/test_export_feedback.py   新增（3 个测试：完成/取消文案、ExportWorker 异常兜底）
docs/04-dev-notes.md            追加本节
```

### 实现要点

- **配置迁移测试：** 用 `WatermarkConfig` 的 `to_dict()` 生成 45 字段 v0 平铺数据，验证 `migrate_config_dict` 补齐 `ui.theme=="light"`、`ui.export_jobs>=1`、未知键进入 `x_legacy`，且对迁移结果再次迁移完全相等。真实 fixture 优先取仓库 `config.json.pre-v1.bak`（当前 `config.json` 已是 v1），复制后断言 `.pre-v1.bak` 首次生成、二次加载不重复备份且内容不变。
- **预设迁移测试：** `migrate_preset_dict(..., fallback_name="旧预设")` 与数据内 `name` 优先两条路径；v1 全等返回；未来版本经 `validate_preset_data` 抛 `PresetError(FUTURE_SCHEMA)`；真实 `presets/银河暗框.json` 复制后迁移出 45 字段、`name=="银河暗框"` 与 `.bak`。
- **预设 API 测试：** `setUp` 同时替换 `app.paths.PRESET_DIR` 与 `app.config.PRESET_DIR`（`app.presets` 通过 `paths` 动态读取，没有自己的 `PRESET_DIR` 属性），`tearDown` 恢复。覆盖 UTF-8 名称往返、同名 `NAME_CONFLICT` 原文件字节不变、`overwrite=True` 覆盖、重命名旧无新有/目标冲突/`a/b` 路径逃逸、导入坏 JSON 无副作用、导出 payload 仅含 `schema_version/name/watermark`。
- **GUI 保存：** `_save_preset_dialog` 改为 `presets.save_preset(name, cfg, overwrite=False)`；`PresetError.code == NAME_CONFLICT` 时弹「预设已存在，是否覆盖？」（Yes 才以 `overwrite=True` 重写），其它 `PresetError` 用 `warning(e.message)`；成功后刷新下拉并选中返回文件 stem。`app.config.save_preset` 的旧默认 `overwrite=True` 未改动，smoke 仍按旧 API 工作。
- **GUI 重命名：** 工具栏「保存预设」与「删除预设」之间新增「重命名预设」；未选中先 `information`，否则 `QInputDialog.getText(text=old)` → `presets.rename_preset`。成功刷新并选中新名，`NAME_CONFLICT/PATH_ESCAPE/NAME_INVALID` 走 `warning(e.message)`，旧选中与文件保持不变。
- **导出反馈：** `ExportWorker.run` 用 try/except 包 `export_many`，异常时仍 emit `total/ok/failed/outputs/seconds/cancelled/unprocessed`，避免 `done` 不发射导致 GUI 停在「导出中」；`_export_summary` 将 `cancelled` 映射为标题「已取消」、文案「已取消：成功 X 张，未处理 Y 张。」，正常路径保持「导出完成」原文案。`ExifInfo` 的实际路径字段是 `.path`，兜底 failed 使用 `.path`（不是任务描述里的 `.src_path`）。

### 验证（真实执行）

| 命令 | 结果 |
|---|---|
| `.venv/bin/python -m compileall -q app tests` | 退出码 0 |
| `.venv/bin/python -m unittest discover -s tests -v` | 78 tests OK（B6 的 42 + 新增 36），2.6s |
| `QT_QPA_PLATFORM=offscreen .venv/bin/python tools/smoke_gui.py` | 退出码 0，30/30 检查全 ✓；144/144 预览、9/9 导出、取消正常 |
| `tests.test_presets_api`（单独跑） | 14 tests OK |
| `tests.test_presets_gui`（单独跑） | 5 tests OK（含 1 次 font alias 性能提示，无失败） |

### 已知偏差 / 冲突

- **`delete_preset` 返回值：** 任务 C 要求「存在返回 True、缺失返回 False」，但架构 §5.4 明确签名为 `delete_preset(name: str) -> None`。按「以架构为准」保留 `None`，测试改为断言存在时删除且返回 `None`、缺失时静默返回 `None`，不破坏 `app.config.delete_preset` 兼容转发。
- **测试 patch 位置：** 任务写 patch `app.presets.PRESET_DIR`，该模块没有此属性；实际路径常量在 `app.paths.PRESET_DIR`，测试同时同步 `app.config.PRESET_DIR` 的历史快照。
- **真实 fixture：** 仓库根 `config.json` 已是 v1，v0 fixture 实际是 `config.json.pre-v1.bak`；测试优先使用后者，避免把 v1 当 v0 迁移。
- **额外测试：** 为保证新增 GUI/线程逻辑可回归，超出 A/B/C 追加了 `test_presets_gui.py` 与 `test_export_feedback.py`；未改 smoke 计数与 `tools/`。
- `app/ui/main_window.py` 增至 622 行，仍高于架构 §4.1 的 400 行预算；本批仅增加预设/导出反馈接线，未拆文件。

## B8 · GUI 预设导入导出 + REQ-015/018 显式单测（REQ-010 / REQ-011 / REQ-015 / REQ-018）

- **日期：** 2026-11-28
- **目标：** 收口预设导入/导出 GUI 入口；补齐预览平移边界与 LRU/mtime 失效的显式单测；整理工程边界文件。
- **约束：** 不改 `docs/01`、`docs/02`、`docs/03`、README；不新增依赖；不改动 Windows 打包工具。

### 变更文件

```
app/ui/main_window.py           预设工具栏新增「导入预设」「导出预设」两个 QAction 及对应对话框方法
tests/test_presets_gui.py       新增 8 个 GUI 用例（导入成功/留空用 JSON name/取消/坏 JSON/重名冲突/导出 schema/未选中/写失败）
tests/test_preview_state.py     新增 4 个用例（水平/垂直滚动条边界 clamp、LRU 逐出、mtime 失效）
.gitignore                      新增（.venv、build/dist、testoutput、__pycache__、*.pyc、selftest.txt、.DS_Store、*.dmg）
requirements.txt                删除 Windows/D 盘历史注释，保留 macOS/Linux 通用说明与原有依赖集合
docs/04-dev-notes.md            追加本节
```

### 实现要点

- **导入：** 工具栏预设区顺序为「保存预设 → 重命名预设 → 删除预设 → 导入预设 → 导出预设」。`_import_preset_dialog()` 先 `QFileDialog.getOpenFileName(..., "预设 JSON (*.json)")`，再 `QInputDialog.getText(text=文件名 stem)`；名称留空时传 `None` 给 `app.presets.import_preset_file`，由 JSON 内 `name` 决定（也为空时回退文件名）。成功后 `_refresh_preset_combo()`、按返回文件 stem 选中并更新状态栏；`PresetError` 用 `QMessageBox.warning(..., e.message)`，不刷新列表。
- **导出：** 未选中预设（`currentData()` 为空）先 `information`；否则 `getSaveFileName(..., f"{name}.json", "预设 JSON (*.json)")` → `export_preset_file(name, path)`；成功状态栏显示绝对路径，`PresetError`/其它异常分别 warning 且不崩溃。
- **REQ-015 测试：** `PreviewScrollBoundaryTest` 离屏 `show()` 后给 `PreviewView` 喂 1200×900 双图并 `set_zoom(8.0)`，确认水平/垂直滚动条 `maximum()>0`；`setValue(max)` 后 `value()==maximum()`，`setValue(max+100)` 仍被 Qt 钳制为 max；`setValue(0)` 与 `setValue(-100)` 同理。是真实 QScrollBar 范围断言，不是模拟值。
- **REQ-018 测试：** `LruCache(maxsize=2)` 依次 put a/b/c，断言 a 被逐出、b/c 保留；临时 PNG 上 `PreviewMixin._source_key` 取 key 后 `os.utime(ns=...)` 把 mtime_ns 加 1s，断言新旧 key 不同且旧 key 的缓存对新 key 未命中。临时目录内完成，不读真实用户目录/网络。
- **工程边界：** 已核查 `tools/make_portable_package.py` 只导入 `app.__version__`、`tools/build_exe.py` 只以 `main.py` 为 PyInstaller 入口，均不引用旧 `app/gui.py` 内部符号，未修改。`smoke_gui.py`/`screenshot_gui.py`/`self_test.py` 仍从 `app.gui` 导入 `MainWindow/QSS/ExportWorker`，由兼容 shim 正常 re-export。

### 验证（真实执行）

| 命令 | 结果 |
|---|---|
| `.venv/bin/python -m compileall -q app tools tests` | 退出码 0 |
| `.venv/bin/python -m unittest discover -s tests -v` | 90 tests OK（原 78 + 新增 12），2.7s |
| `QT_QPA_PLATFORM=offscreen .venv/bin/python tools/smoke_gui.py` | 退出码 0，30/30 检查全 ✓；144/144 预览、9/9 导出、取消正常 |
| `QT_QPA_PLATFORM=offscreen .venv/bin/python tools/screenshot_gui.py` | 退出码 0，6 张截图；工具栏可见新增「导入预设」「导出预设」 |

### 已知偏差 / 后续

- `app/ui/main_window.py` 现为 674 行，仍高于架构 §4.1 的 400 行预算；本批只按任务在预设区追加两个入口，未再拆文件（任务明确「可 >400 行，不阻塞」）。
- 架构 §8.2 写 `source_cache_key(path, max_edge)` 返回字符串，实际 B4 实现是 `source_cache_key(path) -> (path, mtime_ns, size)`（预览固定 max_edge=1800）；本次按既有实现补测试，未改签名/缓存行为。
