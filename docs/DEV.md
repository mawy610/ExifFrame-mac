# ExifFrame 开发文档（DEV）

> **这是唯一的开发入口文档。** 目标很具体：改一个功能时，不必再 `grep` 整个仓库去找"这行字是谁画的、这个字段谁在用"。
>
> 读法：§3 模块地图定位文件 → §6 任务路由表拿到"改哪里 + 补什么测试" → 需要精确行号时查 [`docs/code-map.md`](code-map.md)（自动生成）。
> `docs/00`–`05`、`docs/quick/06`–`07` 是设计与验收的**历史档案**，可以读结论，但不作为"当前代码是什么"的依据。

---

## 0. 这份文档怎么维护

三句话规则：

1. **结构变了就改这里**：新增/删除模块、改调用链、改数据契约（配置字段、JSON 结构、错误码、导出 stats 键）、踩到新坑 —— 直接改 `docs/DEV.md`。
2. **函数名/签名变了跑一次生成器**：`.venv/bin/python tools/gen_code_map.py`。忘了也没关系，`tests/test_dev_docs.py` 会在测试里报"code-map 已过期"并打印命令。
3. **正文绝不写行号**：行号只存在于 `docs/code-map.md`。手写文档里写死行号，下一次提交就腐烂。

| 文件 | 谁维护 | 内容 | 过期会怎样 |
| --- | --- | --- | --- |
| `docs/DEV.md` | 人 | 架构、契约、调用链、任务路由、不变量 | 靠 review + §12 changelog |
| `docs/code-map.md` | `tools/gen_code_map.py` | 每个模块的符号、签名、行号 + 反查索引 | 测试直接失败 |
| `tests/test_dev_docs.py` | 人 | 守门：索引新鲜度、文档引用的路径真实存在 | — |

新增一个模块时，除了写代码，还要：加到 §3 模块地图 → 在 §6 找到对应任务补一行 → 跑生成器。三步，不超过两分钟。

---

## 1. 30 秒上手

```bash
cd /Users/weiyangma/Applications/ExifFrame-mac

.venv/bin/python main.py                     # 起界面
.venv/bin/python main.py --placeholders      # 列出全部模板字段
.venv/bin/python main.py <目录或文件> --dry-run   # CLI 预演，不写盘

# 单元测试（无显示器也能跑；.venv 里没装 pytest，所以用 unittest）
QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests

# 全套自检：单测 + main.py --selftest + verify_render + smoke_gui + check_output_quality
.venv/bin/python tools/run_tests.py

# 代码索引（改完函数名/签名后跑）
.venv/bin/python tools/gen_code_map.py

# 一条命令发布：前置检查 → 测试 → 打包 → 装进 /Applications → 自检 → commit/push
./tools/release.sh "feat: 改了什么"
```

基线（2026-12-07 本机实测，用来判断"是不是我搞坏了"，不是契约）：单测 **120 个用例 / 约 3 秒**全绿；`tools/run_tests.py` 优先用 pytest，没装就自动退回 `unittest discover`，两者测试集相同。

运行环境要点：

- `.venv` 是项目内环境（PySide6-Essentials / Pillow / exifread / piexif / requests；可选 pillow-heif、rawpy）。不往系统 Python 写东西，PyInstaller 也只能在 macOS 上产出 `.app`。
- 数据目录由 `app/paths.py` 决定：源码运行 = 项目根；打成 `.app` 时**绝不往 bundle 里写**（会破坏签名、重装即丢），macOS 退到 `~/Library/Application Support/ExifFrame`；能写 exe 旁边就用便携模式（`PORTABLE` 为真）。

---

## 2. 分层与依赖方向

```
main.py                            入口：无参数 → GUI；带参数 → CLI
 ├─ build_parser / _build_cfg      argparse → WatermarkConfig
 ├─ _run_preset_action             预设管理子命令（import/export/rename/save）
 └─ app/gui.py                    兼容转调（25 行，为旧 import 路径存在）
      └─ app/ui/main_window.py     MainWindow(7 个 Mixin + QMainWindow)
           ├─ library / preview / binder / workers / theme / widgets / preview_state
           └─ tabs/{content,frame,text,output,exif}.py

核心层（GUI 与 CLI 共用，禁止 import PySide6）
 app/batch.py     → renderer / image_loader / exif_reader / schema / presets / geocode / paths
 app/renderer.py  → config / fonts / image_loader / exif_reader
 app/presets.py   → schema / paths / config（函数内延迟 import 破环）
 app/config.py    兼容门面：re-export paths / fonts，转发 presets
```

硬规则（违反就是真 bug，不是风格问题）：

- **核心层不许 import PySide6**。例外只有 `app/gui.py` 与 `app/ui/**`。核心层因此可以在无显示器环境直接批处理与单测。
- **依赖单向**：UI → 核心，永不反向。别在 `app/batch.py` 里读界面状态。
- **`app/config.py` 是历史门面**：新代码优先直接 `from .paths import CONFIG_PATH`、`from .presets import save_preset`；但 `from app.config import FONT_FAMILIES / APP_DIR / PORTABLE / CONFIG_PATH` 这类旧导入必须继续可用（`tools/self_test.py`、测试都在用），别删 re-export。
- **循环依赖用函数内 import 解**：`config ↔ presets`、`presets → builtin_templates`、`schema → config`（读 `WatermarkConfig` 字段默认值）都靠这一招。

---

## 3. 模块地图

| 文件 | 职责 | 关键符号 | 什么时候会改 |
| --- | --- | --- | --- |
| `main.py` | CLI 入口 + `--selftest` + 预设子命令 | `build_parser`、`_build_cfg`、`_run_preset_action` | 加/改命令行参数、退出码 |
| `app/errors.py` | 统一错误类型与错误码（字符串是稳定契约） | `ErrorCode`、`ExifFrameError`、`ConfigError`、`PresetError`、`MigrationError`、`CancelledError` | 新增可预期失败类型 |
| `app/paths.py` | 数据目录解析（源码 / 打包 / 便携 / 不可写回退） | `_app_dir`、`APP_DIR`、`PORTABLE`、`CONFIG_PATH`、`PRESET_DIR`、`CACHE_DIR` | 换存储位置、支持新平台 |
| `app/fonts.py` | 字体族定义、候选文件发现、CJK 回退 | `FONT_FAMILIES`、`find_font_file`、`has_cjk`、`resolve_family_for_text` | 加字体族、修某平台字体名 |
| `app/schema.py` | schema v1 校验/迁移/原子写/载入状态 | `migrate_config_dict`、`migrate_preset_dict`、`normalize_watermark`、`atomic_write_json`、`load_config_state`、`AppConfigState` | 加配置字段、升级 schema、改坏文件策略 |
| `app/config.py` | `WatermarkConfig` 模型、模板渲染、`config.json` 读写、兼容转发 | `WatermarkConfig`、`LAYOUT_PRESETS`、`resolve_template_line`、`render_template`、`load_app_config_state`、`save_app_config`、`backup_and_reset_config` | 加字段、加布局预设、改模板语法、改关窗写回 |
| `app/presets.py` | 用户预设 CRUD + 导入导出 + 内置模板叠加 | `sanitize_name`、`validate_preset_data`、`save_preset`、`rename_preset`、`import_preset_file`、`export_preset_file`、`builtin_config`、`list_builtins` | 改预设命名规则、加内置模板 |
| `app/builtin_templates.py` | 12 套内置成片模板（纯数据，只读） | `BUILTIN_TEMPLATES` | 加/调内置模板 |
| `app/exif_reader.py` | EXIF 解析 → 归一化 `ExifInfo`；占位符表；目录扫描 | `ExifInfo`、`read_exif`、`PLACEHOLDERS`、`build_fields`、`scan_folder` | 加占位符、修厂商/镜头/时间归一化 |
| `app/image_loader.py` | 像素解码（HEIC/RAW/16 位降位深/按方向摆正）+ 两档解码质量 | `PREVIEW_MAX_EDGE`、`PREVIEW_QUALITY`、`EXPORT_QUALITY`、`load_render_image`、`load_preview_source`、`prepare_preview_source`、`_deep_to_8bit`、`_request_draft` | 支持新格式、改预览降采样策略 |
| `app/renderer.py` | 排版与绘制（frame 画框 / overlay 叠加）、尺寸推导、写盘 | `render`、`_render_frame`、`_render_overlay`、`_fit_lines`、`scale_config`、`border_size`、`base_font_size`、`output_path_for`、`save_image` | 改排版算法、加样式项、改输出编码 |
| `app/batch.py` | 批量导出：路径规划、源图保护、线程池、取消、统计 | `plan_exports`、`PathAllocator`、`export_one`、`export_many`、`default_jobs`、`source_conflict_message` | 改并发/取消、改输出路径规则、加统计字段 |
| `app/geocode.py` | GPS → 中文地名（Nominatim + 本地缓存 + 限速 + 可取消） | `reverse`、`resolve_many`、`GeocodeResult`、`cache_lookup`、`_format_address`、`_sleep_or_cancel` | 换地理服务、改缓存/限速/取消语义 |
| `app/gui.py` | 旧 GUI 入口兼容层 | `main`、`MainWindow`（转发 `app.ui`） | 基本不动 |
| `app/ui/main_window.py` | 主窗口：工具栏、左右布局、预设/主题/并发、导出编排、配置安全模式 | `MainWindow`、`_do_export`、`_export_summary`、`_sync_config_state`、`_config_backup_reset`、`closeEvent`、`_persist_config` | 加工具栏动作、改导出流程、改配置恢复入口 |
| `app/ui/library.py` | 文件列表：添加、扫描、增量填充、选中、EXIF 表 | `add_files`、`add_folder`、`_add_paths`、`_start_scan`、`current_path`、`selected_paths`、`_fill_exif_table` | 改列表交互、拖拽、批量选择语义 |
| `app/ui/preview.py` | 预览视图（缩放/平移/对比滑块）+ 两级 LRU 缓存 | `cfg_fingerprint`、`source_cache_key`、`rendered_cache_key`、`LruCache`、`PreviewView`、`PreviewMixin.refresh_preview` | 改预览交互、缓存键、性能 |
| `app/ui/binder.py` | 控件 ↔ `WatermarkConfig` 双向绑定 | `Binder.add`、`push`、`pull`、`connect_all` | 加任何新配置项都要用 |
| `app/ui/workers.py` | 扫描线程与导出线程（只通过 Signal 回主线程） | `ScanWorker`、`ExportWorker` | 改后台任务粒度、加信号 |
| `app/ui/theme.py` | 主题令牌与 QSS 模板 | `TOKENS`、`theme_tokens`、`build_qss`、`APP_TITLE`、`FILE_FILTER` | 改配色、加主题、改全局样式 |
| `app/ui/widgets.py` | 自定义控件（颜色按钮、滑块等） | `ColorButton` 等 | 需要新控件 |
| `app/ui/preview_state.py` | 预览状态机（缩放/平移/对比的纯逻辑） | 状态类与迁移函数 | 改预览手势逻辑 |
| `app/ui/tabs/content.py` | 「内容」页：模板、字段按钮流、时间格式、堆栈、地点 | `ContentTabMixin._tab_content` | 加占位符按钮、加内容项 |
| `app/ui/tabs/frame.py` | 「画框/叠加」页：边框、内/外线、叠加位置与底板、圆角阴影 | `FrameTabMixin._tab_frame` | 加画框/叠加样式 |
| `app/ui/tabs/text.py` | 「文字」页：字体族、字号、字距、行距、对齐、透明度 | `TextTabMixin._tab_text` | 加排版控制项 |
| `app/ui/tabs/output.py` | 「输出」页：目录、后缀、覆盖开关、格式、质量、长边、EXIF | `OutputTabMixin._tab_output` | 加输出选项 |
| `app/ui/tabs/exif.py` | 「EXIF 详情」页：只读表格 | `ExifTabMixin._tab_exif` | 加展示字段 |
| `tools/gen_code_map.py` | 生成/校验 `docs/code-map.md` | `build`、`main`、`--check` | 想索引更多文件时 |
| `tools/run_tests.py` | 一键自检（单测 + 4 个脚本） | `STEPS` | 加新的校验脚本 |
| `tools/release.sh` | 一条命令发布 | — | 改发布顺序 |

---

## 4. 四条调用链

### 4.1 加照片 → 扫描 → 列表

```
拖拽/按钮 → LibraryMixin.add_files / add_folder → _add_paths
   → 先建空行占位（列表立刻有反馈）→ _start_scan(paths, start_row)
   → ScanWorker.run：逐张 read_exif(path) + _thumb(path)
        itemReady(row, ExifInfo, QImage) ──Signal──► 主线程填行 + self.infos[path]=info
        scanDone(ok, total)              ──Signal──► 计数/状态栏
   选中变化 → on_selection_changed → _fill_exif_table(path) + refresh_preview()
```

要点：`self.infos: Dict[str, ExifInfo]` 与 `self.paths: List[str]` 是界面的唯一事实源；列表行与 `path` 的映射靠 `_row_by_path` / `_pending_rows`。扫描失败的照片也会进 `infos`（`ok=False`、`error=...`），列表里显示成错误态而不是消失。

### 4.2 改参数 → 预览（防抖 + 两级 LRU）

```
控件变化 → Binder.connect_all 注册的槽 → MainWindow._on_config_changed
   → bind.pull()（控件 → WatermarkConfig）
   → _debounce.start()（140ms 单次定时器）→ refresh_preview()

refresh_preview → _get_source(path)                     # 源图 LRU（4 张）
                    键 = source_cache_key(path, PREVIEW_QUALITY)
                       = (path, mtime_ns, size, quality)
                    miss → load_preview_source(path, PREVIEW_MAX_EDGE=1800) → (img, k)
                           （JPEG draft / RAW half_size / HEIC 缩略图，低清解码）
   → scaled = scale_config(cfg, k)                      # 按预览比例缩边框/字号
   → rkey = rendered_cache_key(src_key, cfg_fingerprint(cfg))
        cfg_fingerprint = sha1(json.dumps(to_dict(cfg), sort_keys=True))   # 只含 watermark 字段
        hit → 直接用；miss → render(info, scaled, src) → (out, offset)
   → preview.set_images(渲染图, 源图, offset)             # offset = frame_content_offset 用于对比对齐
```

要点：**任何影响成片像素的新字段都会自动改变指纹**（因为指纹就是整个 `to_dict(cfg)`），所以不需要手动维护失效逻辑；但如果新字段只在界面里有意义（不进渲染），就不要放进 `WatermarkConfig`（放 `UiSettings`，它不参与指纹也不随预设导出）。

**质量档必须进缓存键**：预览用 `PREVIEW_QUALITY`（长边 1800 低清解码），导出用 `EXPORT_QUALITY`（全清像素）。两者若共用缓存项，会出现"导出直接复用 1800px 预览图"的降质事故（P1-2）。

### 4.3 导出（唯一写盘路径）

```
导出按钮 → export_all / export_selected → _do_export(paths)
  1. bind.pull()；对未扫描过的路径补 read_exif
  2. parse_location_online 时先问一句（每张约 1 秒，OpenStreetMap 公共服务）
  3. out_dir 为空时提示"会在每张照片目录下建 _watermarked"
  4. ExportWorker(infos, cfg, jobs=ui.export_jobs)
       progress(done, total, path, msg) ──► 进度条/状态文字
       done(stats) ──► _export_summary(stats) → 结果对话框（可"打开输出目录"，详情含失败原因与原地覆盖警告）
  5. 取消：btn_cancel → ExportWorker.cancel() → batch 内部 should_cancel() 检查

ExportWorker.run → export_many(infos, cfg, on_progress, should_cancel, on_error, jobs)
  a. plan_exports：PathAllocator 一次性规划全部目标路径（只读磁盘）
       目标 == 任一源文件：
         默认 → blocked（不派发、不写盘、计入 failed + conflicts）
         overwrite=True → 只有"自己的源文件"允许原地重写（in_place，附"再次有损"警告）；
                          命中同批别人的源文件仍然改名避让
       同名已存在 → 追加 _1/_2（renamed 计数）
       每个 job 独立 copy.copy(cfg)，派发后改配置不影响已规划任务
  b. geocode 预解析：单线程 resolve_many(on_progress, should_cancel)（1.1s 限速），绝不并发写 ExifInfo
       进度回调形如 on_progress(0, total, src, "解析地名 3/12") —— 文案走状态栏，进度条不动
       返回 GeocodeResult(dict)：除映射外带 cancelled / total / done
       取消命中 → 直接 return _stats()，一个渲染任务都不派发
  c. 有界派发：在飞任务数 ≤ jobs，每完成一个才补派一个
  d. export_one(info, cfg, dst=...)
       same_path 双重检查（即使绕过 plan 也不许覆盖源图）
       → should_cancel → 如果开了联网解析且还没地名 → reverse()
       → prepare_preview_source(path, max_long_edge or 无限)  # 解码即缩到输出尺寸
       → render(info, scale_config(cfg, k), img)
       → read_source_meta(path)  # EXIF 字节 + ICC
       → should_cancel → save_image(out, dst, cfg, exif, icc)  # 原子写
```

### 4.4 配置载入 → 写回（安全模式）

```
MainWindow.__init__
  → load_app_config_state() → schema.load_config_state(CONFIG_PATH)
       文件不存在 → (missing, None)                  允许写回
       正常/ v0 迁移成功 → (ok, dict)                 允许写回（v0 会先备份再原子写回）
       坏 JSON / 非 UTF-8 / 类型错 → (invalid, None)   禁止写回
       schema 版本高于程序 → (future_schema, None)    禁止写回
       读不了（权限/IO）→ (io_error, None)            禁止写回
  → self.cfg = app_config.watermark；self.ui = app_config.ui
  → Binder(self.cfg) → bind.push() 把配置灌进控件
  → _sync_config_state()：不可写时显示横幅 + 两个恢复入口（另存 / 备份并重置）

关窗 closeEvent
  导出/扫描在跑 → 先问，取消并 wait
  **只有 config_state.writable 才 _persist_config()** → save_app_config(AppConfig(cfg, ui))
  坏配置的源文件保持原字节，一个字节都不动
```

---

## 5. 数据契约

### 5.1 `WatermarkConfig`（`app/config.py`）

字段默认值就是"关掉一切花活"的裸配置。`0` 一律表示**自动**（按短边比例算），空串表示**派生**（如 `out_dir=""` → 源目录下 `_watermarked/`）。

**内容**

| 字段 | 默认 | 语义 / 坑 |
| --- | --- | --- |
| `template` | 2 行默认模板（机型/镜头 + 参数/时间） | `\n` 分行；行内含 `|` 即两栏（左贴左、右贴右）；地点不再默认进模板 |
| `segment_sep` | `·` | 字段分隔符；空字段会连同相邻分隔符一起吞掉（`resolve_template_line`） |
| `datetime_format` | `%Y.%m.%d %H:%M` | `{datetime}` 的格式；空串则用 `ExifInfo.datetime_text` 的默认格式 |
| `location_override` | `""` | 非空则覆盖**所有**照片的地点 |
| `stack` | `""` | 堆栈信息（如 `15s×30`），EXIF 里没有，只能手填 |
| `hide_empty_lines` | `True` | 整行都是空字段时隐藏该行 |
| `fallback_filename` | `True` | 完全没 EXIF 时退化为只显示文件名（否则只剩一个空画框） |
| `title_lines` | `1` | 前几行用标题样式（大字号/加粗）。**当前不生效，见 §11** |

**画框（frame 模式）**

| 字段 | 默认 | 语义 |
| --- | --- | --- |
| `mode` | `frame` | `frame`=留白画框 / `overlay`=直接叠在图上 |
| `border_px` | `0` | 0 → 短边 3.5%（`border_size`） |
| `border_bottom_extra_px` | `0` | 0 → 按文字块高度自动 |
| `border_color` | `#FFFFFF` | 留白色；overlay 加投影时也用它填画布底色 |
| `inner_line` / `inner_line_color` / `inner_line_width` | `False` / `#D8D8D8` / `1` | 照片与留白之间的细线 |
| `outer_line` / `outer_line_color` | `False` / `#E6E6E6` | 画框外沿细线 |

**文字**

| 字段 | 默认 | 语义 |
| --- | --- | --- |
| `text_color` | `#1A1A1A` | 正文色 |
| `font_family` / `title_font_family` | `condensed` / `condensed` | 见 `FONT_FAMILIES`（macOS：condensed=DIN Alternate） |
| `font_size_px` | `0` | 0 → 短边 1.6%（`base_font_size`，下限 11px） |
| `title_scale` | `1.28` | 标题字号倍率 |
| `title_bold` | `True` | 标题用粗体字重 |
| `tracking_title` / `tracking_body` | `0.08` / `0.02` | 字间距（em），逐字绘制实现 |
| `line_spacing` | `1.62` | 行高倍率 |
| `text_align` | `left` | 不带 `|` 的行的对齐 |
| `two_col_align` | `True` | 带 `|` 的行：左栏靠左、右栏靠右 |
| `text_opacity` | `255` | 0–255 |
| `text_padding_ratio` | `0.42` | 文字块到照片边的距离 = 边框宽 × 该值 |

**overlay 专属**

| 字段 | 默认 | 语义 |
| --- | --- | --- |
| `overlay_pos` | `bl` | `bl/br/bc/tl/tr/tc` |
| `overlay_margin_ratio` | `0.045` | 到画布边的距离 = 短边 × 该值 |
| `overlay_bg` / `overlay_bg_color` / `overlay_bg_alpha` | `True` / `#000000` / `96` | 文字底板 |
| `rounded` | `0` | 照片圆角（px） |
| `shadow` | `False` | 投影；开启时画布四周扩 `短边×1.8%` |

**输出**

| 字段 | 默认 | 语义 |
| --- | --- | --- |
| `out_dir` | `""` | 空 → 源目录下 `_watermarked/` |
| `suffix` | `_wm` | 文件名后缀 |
| `out_format` | `jpeg` | `jpeg/png/webp/keep`；keep 遇到 tif/heic/bmp/RAW 会落到 `.jpg` |
| `jpeg_quality` | `94` | 1–100 |
| `max_long_edge` | `0` | 0 → 保持原尺寸 |
| `keep_exif` | `True` | 关掉只丢 EXIF，**ICC 永远保留** |
| `overwrite` | `False` | 关掉时目标撞源图直接 blocked（见 §7） |

**其他**：`parse_location_online=False`（联网解析地名，默认关）。

`UiSettings` 只有 `theme`（light/dark）与 `export_jobs`——**不参与渲染、不随预设导出、不进预览指纹**。

### 5.2 `config.json` 与预设 JSON（schema v1）

```jsonc
// config.json
{"schema_version": 1,
 "watermark": { /* 5.1 的全部字段 */ },
 "ui": {"theme": "light", "export_jobs": 18},
 "x_legacy": {}}
```

```jsonc
// presets/<name>.json
{"schema_version": 1, "name": "银河暗框", "watermark": { /* 同上 */ }, "x_legacy": {}}
```

- **`x_legacy` 是"未知字段回收站"**：读文件时不属于 `WatermarkConfig` 的键不丢弃、也不报错，收进 `x_legacy` 并在下次写回时原样带回。这样"旧版本程序打开新配置"不会毁掉用户数据，也不会因为多一个键就整份配置作废。
- 类型必须严格匹配默认值类型；**`bool` 不算 `int`**（`schema._type_ok` 单独判），否则 `True` 会被当成 `1` 塞进 `border_px`。
- 预设文件名即预设名（NFC 归一化 + 非法字符校验）；`presets/` 里的是用户预设，**内置模板不落盘**。

### 5.3 schema 迁移与载入状态机

| 状态 | 触发 | `AppConfigState.writable` | 界面行为 |
| --- | --- | --- | --- |
| `ok` | 读成功（v1 原样 / v0 迁移成功） | ✅ | 正常 |
| `missing` | 还没有配置文件（首次运行） | ✅ | 正常（用默认值） |
| `invalid` | 坏 JSON / 非 UTF-8 / 类型不符 / 迁移失败 | ❌ | 横幅 + 另存/备份重置，关窗不写回 |
| `future_schema` | `schema_version > 1` | ❌ | 同上，提示升级程序 |
| `io_error` | 权限/IO 失败 | ❌ | 同上 |

迁移规则（`schema.load_json_migrating`）：

- 已是 v1 → 原样返回，**不重写文件**。
- v0（平铺键）→ 先备份为 `<path>.pre-v1.bak`（**已有备份绝不覆盖**），再 `atomic_write_json` 写回 v1；任何失败抛 `MigrationError` 且源文件不变。
- 版本高于程序 → 抛 `ConfigError(FUTURE_SCHEMA)`，**绝不改写**。

### 5.4 错误码（`app/errors.py`，字符串是稳定契约）

| 码 | 含义 | 典型触发 |
| --- | --- | --- |
| `bad_json` | JSON 语法错 | 手改配置漏了逗号 |
| `bad_encoding` | 不是 UTF-8 | 编辑器存成 GBK |
| `bad_type` | 节点/字段类型不符 | `border_px: "12"` |
| `bad_value` | 类型对但取值非法 | 负数边框 |
| `unknown_field` | 未知字段（已进 `x_legacy`，不算错误） | 新版本配置被旧版读 |
| `future_schema` | 文件版本高于程序 | 降级运行 |
| `name_conflict` | 预设重名 | 保存同名预设 |
| `name_invalid` | 预设名非法 | 空名 / 控制字符 |
| `path_escape` | 预设名试图逃出预设目录 | `../../etc/passwd` |
| `decode_failed` | 像素解码失败 | 损坏 JPEG / 缺 rawpy |
| `render_failed` | 渲染失败 | 字体/绘制异常 |
| `write_failed` | 写盘失败 | 磁盘满 / 只读目录 |
| `cancelled` | 用户取消（不算故障） | 批量中点取消 |
| `io_error` | 其他读写错误 | 权限不足 |

`ExifFrameError(code, message, path, field, detail)`；界面按 `code` 翻译，按 `path/field` 定位。

### 5.5 `ExifInfo` 与模板占位符

`PLACEHOLDERS` 是三元组 `(占位符, 说明, 取属性的函数)` 的**单一来源**：「内容」页的字段按钮由它生成，`build_fields` 由它构建。加字段只需加在这里（+ README 表格）。

| 占位符 | 来源 | 空值行为 |
| --- | --- | --- |
| `{camera}` | `camera`（厂商 + 机型，规范化） | 行被隐藏 |
| `{make}` / `{model}` | `make` / `model` | 同上 |
| `{lens}` | `lens_text`（型号名，缺失退化到规格） | 同上 |
| `{lens_model}` / `{lens_spec}` | `lens` / `lens_spec`（严格，常被微信剥掉） | 同上 |
| `{focal}` | `focal_text`（`24mm`） | 同上 |
| `{focal35}` | `focal35_text`（等效焦距） | 同上 |
| `{aperture}` | `aperture_text`（`f/2.8`） | 同上 |
| `{shutter}` / `{shutter_no_unit}` | `1/250s` / `1/250` | 同上 |
| `{iso}` / `{iso_short}` | `ISO 400` / `400` | 同上 |
| `{stack}` | `cfg.stack`（EXIF 没有，手填） | 同上 |
| `{ev}` | `ev_text`（`+0.3EV`） | 同上 |
| `{triangle}` | `exposure_triangle`（三要素合写） | 同上 |
| `{datetime}` / `{date}` / `{time}` | `dt` 按 `cfg.datetime_format` 格式化 / 日期 / 时刻 | 同上 |
| `{location}` | `location`（需联网解析或覆盖） | 同上 |
| `{gps}` / `{gps_dms}` | 十进制度 / 度分秒 | 同上 |
| `{artist}` / `{copyright}` / `{software}` | 对应字段（含 mojibake 修复） | 同上 |
| `{resolution}` / `{megapixels}` | `宽×高` / `xx.xMP` | 同上 |
| `{filename}` | 文件名（也是无 EXIF 时的兜底模板） | — |

`render()` 会在 `build_fields` 之后**再覆盖** `{datetime}`（用 `cfg.datetime_format`）、`{location}`（`location_override`）、`{stack}`（`cfg.stack`）。

### 5.6 导出统计字典（`export_many` 的返回，GUI/CLI 共用）

| 键 | 值类型 | 说明 |
| --- | --- | --- |
| `total` / `ok` | int | 计划数 / 成功数 |
| `failed` | `[(src, reason)]` | 失败或 blocked；按任务序号排序 |
| `outputs` | `[dst]` | 成功产物路径，顺序同任务序号 |
| `seconds` | float | 耗时 |
| `cancelled` | bool | 是否被取消（含地名阶段取消） |
| `unprocessed` | int | `total - ok - len(failed)`：取消时没轮到的数量 |
| `conflicts` | `[(src, dst, reason)]` | 因会覆盖源图而**被阻止**的任务 |
| `warnings` | `[(src, msg)]` | 原地覆盖等风险留痕 |
| `renamed` | int | 因重名追加 `_1` 的任务数 |

`_stats()` 是唯一构造点（地名阶段提前返回与正常结束共用同一份键集合），`export_many` 的每个返回路径都必须走它 —— 加新键只改这一处。界面文案在 `MainWindow._export_summary`；加新键必须同时改它和 `tests/test_export_feedback.py`。

### 5.7 预设与内置模板

- 用户预设：`PRESET_DIR/<name>.json`，`save_preset` 默认**不覆盖**（`overwrite=False`），冲突抛 `NAME_CONFLICT`；`app/config.py:save_preset` 是历史别名，默认静默覆盖——新代码别用它。
- 导入/导出：`import_preset_file` 先完整校验再落盘（失败无副作用）；`export_preset_file` 只写 `schema_version/name/watermark`，不带 `x_legacy` 之外的内部状态。
- 内置模板：`BUILTIN_TEMPLATES` 12 套，`builtin_config(id)` 把 `overrides` 叠在 `WatermarkConfig()` 默认值上并走 `schema.split_watermark_fields` 的同一套类型校验；未知 id 直接 `KeyError`。下拉框里用 `builtin:<id>` 前缀和用户预设区分（`main_window.BUILTIN_PREFIX`）。

| id | 名称 | 类别 |
| --- | --- | --- |
| `gallery_white` | 纯白画廊 | 画廊 |
| `minimal_black` | 极简黑框 | 极简 |
| `album_serif_beige` | 米色衬线画册 | 画册 |
| `magazine_two_col` | 杂志双栏 | 杂志 |
| `params_center_min` | 参数居中极简 | 极简 |
| `time_place` | 时间地点 | 纪实 |
| `full_archive` | 完整档案 | 档案 |
| `warm_film` | 暖白胶片 | 胶片 |
| `signature_model` | 仅机型署名 | 署名 |
| `overlay_black` | 叠加·黑底衬 | 叠加 |
| `overlay_white` | 叠加·白底衬 | 叠加 |
| `overlay_plain` | 叠加·纯文字 | 叠加 |

---

## 6. 任务路由表

| 我要… | 改这里 | 必须同时 | 验证 |
| --- | --- | --- | --- |
| 加一个模板占位符 | `app/exif_reader.py` 的 `PLACEHOLDERS`（+ `ExifInfo` 属性） | 「内容」页按钮自动出现；README 字段表；`LAYOUT_PRESETS` 可用它 | `tests/test_render_quality.py` + 手动预览 |
| 加一个内置成片模板 | `app/builtin_templates.py` 的 `BUILTIN_TEMPLATES` | 只能写 `WatermarkConfig` 已有字段（未知字段会抛 `BAD_TYPE`）；README 的模板表 | `tests/test_builtin_templates.py` |
| 加一个水印配置项 | `WatermarkConfig` 加字段 → `schema._watermark_fields` 自动覆盖 → 对应 Tab 里 `bind.add(w, "字段名", kind)` | 渲染里真正用它（否则就是死配置）；预设/配置迁移不需要额外代码；`to_dict` 自动带上 | 加一条渲染断言 + `tests/test_config_migration.py` |
| 加一个「输出」选项 | `app/ui/tabs/output.py` + `WatermarkConfig` + `renderer.output_path_for` / `save_image` | `export_one` 是否要读它；CLI 是否暴露 | `tests/test_cli.py` / `test_batch_parallel.py` |
| 改画框排版（边距/行距/两栏） | `renderer._build_lines` / `_fit_lines` / `_render_frame` | `scale_config` 与 `frame_content_offset` 要同步（否则预览与成片错位） | `test_render_quality.py` + 打开预览对比 |
| 改叠加样式（位置/底板/投影） | `renderer._render_overlay` | `overlay_bg_color/alpha`、`rounded`、`shadow` 的边界（画布扩展量） | 手动 + `test_render_quality.py` |
| 改输出编码/元数据 | `renderer.save_image`、`read_source_meta` | ICC 必须透传；JPEG `subsampling=0`；临时文件 + `os.replace` | `tools/check_output_quality.py` |
| 改并发/取消/进度 | `batch.export_many`、`ui/workers.ExportWorker` | 有界派发、取消点（解码前/写盘前）、`done` 计数含 blocked、信号只在主线程更新 UI | `tests/test_batch_parallel.py`、`test_export_feedback.py` |
| 改输出路径规则/源图保护 | `batch.PathAllocator.allocate_for`、`renderer.output_path_for`、`same_path` | blocked → `failed`+`conflicts`；`overwrite=True` 只许覆盖自己；界面文案 `source_conflict_message` | `tests/test_source_protection.py`（**改这里必跑**） |
| 升级 schema（v2） | `schema.SCHEMA_VERSION` + 新迁移函数 + `load_json_migrating` 分支 | 旧备份后缀、`FUTURE_SCHEMA` 拒绝、`x_legacy` 保留；预设与配置都要迁 | `tests/test_config_migration.py`、`test_preset_migration.py` |
| 改"坏配置不写回"策略 | `schema.load_config_state`、`MainWindow._sync_config_state/closeEvent/_config_backup_reset` | 原文件必须保持原字节，只能显式"备份并重置/另存" | `tests/test_config_state.py`（**改这里必跑**） |
| 改主题/配色 | `ui/theme.py` 的 `TOKENS` 与 `_QSS_TEMPLATE` | 两套主题都要给齐令牌；`build_qss` 用 `%(token)s` 不是 `format` | `tests/test_theme.py` + 离屏截图 `tools/screenshot_gui.py` |
| 加命令行参数 | `main.build_parser` + `_build_cfg` | `--dry-run`/退出码语义；README 命令行段 | `tests/test_cli.py` |
| 改 EXIF 归一化（厂商/镜头/时间） | `exif_reader.read_exif`、`_fill_from_pillow` 及 `_clean_model/_fix_mojibake/_fmt_shutter/...` | 只改归一层，别在渲染里补丁；空值必须留空串让"吞字段"生效 | `test_render_quality.py` + `testdata/` 9 张样片 |
| 改地名解析 | `geocode.reverse` / `resolve_many` / `_format_address` | 限速在锁内、HTTP 在锁外；只走单线程预解析；缓存落到 `CACHE_DIR` | 手动（联网） |
| 加/改测试 | `tests/test_*.py` | 命名 `test_*.py`、unittest 风格（GUI 用 `QApplication` + offscreen） | `tools/run_tests.py` |
| 发版 | `tools/build_mac.py` 的 `VERSION` → `./tools/release.sh "…"` | 见 §9；不要手拷 `.app` | 摘要里的测试数/自检码/commit |

---

## 7. 不变量与坑

1. **源图保护（最高优先级）**：目标路径等于任一源文件时默认 `blocked` —— 不派发、不写盘、记进 `failed` + `conflicts`。`overwrite=True` 只允许覆盖**自己**的源文件（且提示"JPEG/WebP 会再次有损"）；命中同批别人的源文件仍改名避让。`export_one` 还有一道 `same_path` 双检，防止绕过 `plan_exports` 的调用把原图写坏。
2. **绝不静默重写坏配置**：`config_state.writable` 为假时，`closeEvent` 不写回，原文件保持原字节。恢复只能显式点"备份并重置"（`backup_and_reset_config`，先 `copy2` 到 `<path>.bak-<时间戳>`）或"另存"。
3. **ICC 永远透传**：`save_image` 无条件带 `icc_profile`，只有 EXIF 受 `keep_exif` 控制。丢掉 profile 会让 AdobeRGB / Display P3（iPhone 常见）的颜色明显变淡。
4. **只做一次有损编码**：解码 → 渲染 → 编码一次成型，临时文件 `os.replace` 落盘；`subsampling=0` + `optimize=True`（后者无损）。别"先存一张再叠加"。
5. **16 位深不能用 `convert("RGB")`**：会把 >255 全截断成纯白。走 `image_loader._deep_to_8bit` 的线性缩放（刻意不依赖 numpy）。
6. **配置对象可变，但派发后不可变**：`plan_exports` 给每个 job `copy.copy(cfg)`；预览侧用 `scale_config` 生成副本。别把同一个 `cfg` 实例丢给多线程还边跑边改。
7. **geocode 只单线程预解析**：`export_many` 派发前用 `resolve_many` 一次性解析，避免多线程写同一个 `ExifInfo.location`；限速 1.1s 在锁内排队，HTTP 请求在锁外。
8. **预览缓存键要"覆盖全部像素输入"**：`source_cache_key`=(path, mtime_ns, size)、`cfg_fingerprint`=整个 `to_dict(cfg)` 的 sha1。新增渲染相关字段自动进指纹；新增"只影响界面"的字段请放 `UiSettings`。
9. **核心层不 import PySide6**；`QThread` 里只能 emit Signal，禁止直接碰控件（Qt 控件非线程安全）。
10. **类型校验严格**：`bool` 不是 `int`；新增字段的默认值类型就是它的契约类型。
11. **预设名即文件名**：必须过 `sanitize_name`（NFC + 非法字符 + 路径逃逸检查），否则会写到自己不该写的地方。
12. **`title_lines` 目前是死配置**：见 §11。
13. **预览与导出的解码质量必须分开**：缓存键里带 `PREVIEW_QUALITY` / `EXPORT_QUALITY`，任何新缓存层（缩略图、EXIF 表预览）都要沿用这个维度，否则导出会悄悄用上 1800px 的预览像素。
14. **取消是"每张之间"的检查**：`should_cancel` 是 `threading.Event` 或返回 bool 的 callable（`geocode._cancelled` 统一两种形态）。地名阶段用 50ms 分片轮询等待，所以点取消后几十毫秒内就停，不会卡满 1.1s 限速。

---

## 8. 测试地图

| 测试文件 | 守护什么 |
| --- | --- |
| `tests/test_batch_parallel.py` | 路径规划、串并行结果一致、取消、同名唯一 |
| `tests/test_source_protection.py` | P0-1：目标=源图时绝不静默覆盖；`overwrite` 语义；报告文案 |
| `tests/test_config_state.py` | P0-2：坏 JSON / 非 UTF-8 / 未来版本 / 不可读都不写回；备份重置可用 |
| `tests/test_config_migration.py` | v0 → v1 迁移、幂等、备份、类型校验、`x_legacy` |
| `tests/test_preset_migration.py` | 预设迁移与旧格式兼容 |
| `tests/test_presets_api.py` | 预设 CRUD / 导入导出 / 命名冲突 |
| `tests/test_presets_gui.py` | GUI 预设收口：保存冲突确认、重命名、错误提示 |
| `tests/test_builtin_templates.py` | 12 套内置模板可叠加、字段合法、只读不写盘 |
| `tests/test_render_quality.py` | 9 张样片导出可解码 + 画质门槛（构图/边框/文字存在） |
| `tests/test_preview_state.py` | 预览状态机（缩放/平移/对比）纯逻辑 |
| `tests/test_export_feedback.py` | 取消/异常时 `_export_summary` 文案与 stats 兜底 |
| `tests/test_theme.py` | 主题令牌齐全 + `UiSettings` 持久化 |
| `tests/test_gui_smoke.py` | 离屏 GUI 冒烟（构建、页签、绑定、基本交互） |
| `tests/test_cli.py` | `--jobs`、预设子命令、退出码 |
| `tests/test_dev_docs.py` | `docs/code-map.md` 与代码一致；`docs/DEV.md` 引用的路径存在 |

组合建议：动 `renderer` → `test_render_quality.py` + 预览手动对比；动 `batch` → `test_batch_parallel.py` + `test_source_protection.py`；动 `schema`/配置 → `test_config_migration.py` + `test_config_state.py`；动 UI 绑定 → `test_gui_smoke.py`。拿不准就 `tools/run_tests.py` 全套。

---

## 9. 构建与发布

- 版本号唯一来源：`tools/build_mac.py` 的 `VERSION`（当前 `1.1.0`）。
- 一条命令：`./tools/release.sh "feat: 说明"`。顺序是 前置检查 → 测试（unittest + `tools/run_tests.py`）→ PyInstaller 打包 → `ditto` 安装到 `/Applications` → 运行 `--selftest` → commit/push → 摘要。无代码差异时只重新打包并打印"无代码变更，仅重新打包"，不产生空提交。
- 产物：`dist/ExifFrame.app`（脚本内 ad-hoc `codesign --force --deep --sign -` + `xattr -cr`）→ `/Applications/ExifFrame.app`。
- 只打源码分发包：`tools/make_mac_bundle.py`；基准：`tools/bench_export.py`、`tools/bench_startup.py`；离屏截图：`tools/screenshot_gui.py`。
- 详细故障处理与回滚见 [`docs/quick/06-release-runbook.md`](quick/06-release-runbook.md)（其中 VERSION 的数字以本文与 `build_mac.py` 为准）。

---

## 10. 文档索引

| 文档 | 定位 | 新鲜度 |
| --- | --- | --- |
| `docs/DEV.md`（本文） | **开发主入口**：架构、契约、路由、坑 | 随代码维护 |
| `docs/code-map.md` | 符号 → 文件:行（自动生成） | 测试强校验 |
| `docs/00-brief.md` | 重构目标、范围、硬约束 | 历史（2026-11-29） |
| `docs/01-requirements.md` | REQ 编号与验收口径（写测试/PR 时引用） | 历史基线，编号仍有效 |
| `docs/02-architecture.md` | 重构时的架构设计与决策论证 | 设计稿，**不代表当前实现** |
| `docs/03-test-report.md` | 那次重构的测试证据 | 历史 |
| `docs/04-dev-notes.md` | B3–B8 分批开发记录（拆分/预览/主题/回归） | 历史 |
| `docs/05-next-optimization-delivery.md` | P0/P1 风险清单与迭代 1 交付说明 | 部分已落地（P0-1/P0-2 已实现） |
| `docs/quick/06-release-runbook.md` | 发布流水线与故障处理 | 有效（版本号以 §9 为准） |
| `docs/quick/07-iter1-test-report.md` | 迭代 1 对抗复核报告 | 历史 |

**新事实一律写进 `docs/DEV.md`**，不要再开第 N 份平行文档。

---

## 11. 已知偏差与待办

1. **`title_lines` 是死配置（真实缺陷，未修）**：`config.title_lines` 在「内容」页可改，内置模板里也有 `title_lines: 0`，但 `batch.export_one` 与 `preview.refresh_preview` 调用 `render()` 时都没传它，全部走默认值 `1`。修法：两处调用改成 `render(..., title_lines=cfg.title_lines)`（预览侧用缩放后的 cfg），并补一条"标题行字号 > 正文"的断言。本次只记录，不改行为。
2. **README 里的历史数字**：README 曾写"11 个 unittest 文件 / 90 个用例"，实际已 14 个文件 / 120 用例；已按当前值修正并注明"以 `tests/` 为准"。同类数字以后只写在本文 §1 作为"基线"，且标注实测日期。
3. **pytest 是可选的**：`.venv` 默认只装运行依赖，`tools/run_tests.py` 会自动退回 unittest；要 `-k`/`-x` 之类能力再 `pip install -r requirements-dev.txt`。
4. **联网地名依赖公共 Nominatim**：限速 1.1s/次，批量大时慢是正常的；失败一律返回空串（地名行自动隐藏），不抛异常中断导出。
5. **`app/config.py:save_preset` 历史别名默认覆盖**：新代码用 `app.presets.save_preset`（默认不覆盖）。
6. **本文与工作区同步节奏**：写本文时工作区里还有并行改动落地（P0-3 地名阶段进度/取消、P1-2 预览低清解码与质量档缓存键），§4.2 / §4.3 / §5.6 / §7 已按**改后**的实现改写。凡是"行为与契约"类描述，以本文 + `code-map` 为准；如果代码又变了，先跑 `python tools/gen_code_map.py` 看差异，再把结论回写本文，不要在别处另起一份说明。

---

## 12. 变更记录

- **2026-12-07**：建立本文；新增 `tools/gen_code_map.py` + `docs/code-map.md`（自动符号索引）+ `tests/test_dev_docs.py`（索引新鲜度守门）；修正 README 测试数量与 runbook 版本号引用；记录 `title_lines` 缺陷。
