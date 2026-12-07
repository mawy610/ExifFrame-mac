# code-map · 符号索引（自动生成）

> **不要手改这个文件。** 它由 `tools/gen_code_map.py` 用 `ast` 生成，
> 用途是「按名字查文件:行」——手写文档 `docs/DEV.md` 只写函数名，行号一律看这里。
>
> 重新生成：`python tools/gen_code_map.py`
> 只检查是否过期：`python tools/gen_code_map.py --check`（测试 `tests/test_dev_docs.py` 会跑这条）
> 维护规则：`docs/DEV.md` → 「这份文档怎么维护」

## `main.py` · 260 行

> ExifFrame · 照片 EXIF 图框水印工具。

### 模块级名称

- `ROOT` (L13) = `os.path.dirname(os.path.abspath(__file__))`

### 函数

- `_collect_inputs(inputs, recursive: bool = True)` (L23)
- `_positive_int(text: str) -> int` (L42) — --jobs 取值：必须是 ≥1 的整数（argparse 以退出码 2 报错）。
- `build_parser() -> argparse.ArgumentParser` (L53)
- `_build_cfg(args) -> WatermarkConfig` (L102) — 预设（可选）+ 全部 CLI 覆盖项；导出与 --preset-save 共用。
- `_run_preset_action(args, parser: argparse.ArgumentParser)` (L134) — 执行预设管理命令；没有此类命令时返回 None。成功 0 / 失败 1。
- `main(argv=None) -> int` (L161)

## `app/batch.py` · 434 行

> 批量导出（与界面无关，GUI 和命令行共用）。

### 模块级名称

- `_NO_LIMIT` (L36) = `10 ** 7`
- `ProgressCallback` (L38) = `Callable[[int, int, str, str], None]`
- `CancelCallback` (L39) = `Callable[[], bool]`
- `ErrorCallback` (L40) = `Callable[[str, str], None]`
- `_LOSSY_EXT` (L84) = `{'.jpg', '.jpeg', '.webp'}`

### `ExportJob` (L49) · 类

> 派发前规划好的单个任务。frozen 保证并发下不可变。

**字段**

- 字段 `index: int`
- 字段 `src_path: str`
- 字段 `info: ExifInfo`
- 字段 `dst: str`
- 字段 `cfg: WatermarkConfig`
- 字段 `blocked: bool` = `False`
- 字段 `in_place: bool` = `False`
- 字段 `renamed: bool` = `False`
- 字段 `reason: str` = `''`

### `Allocation` (L68) · 类

> 一次输出路径分配的结论。

**字段**

- 字段 `dst: str`
- 字段 `blocked: bool` = `False`
- 字段 `in_place: bool` = `False`
- 字段 `renamed: bool` = `False`
- 字段 `reason: str` = `''`

### `ExportPlan` (L96) · 数据类

**字段**

- 字段 `jobs: List[ExportJob]`
- 字段 `total: int`

### `PathAllocator` (L101) · 类

> 输出路径分配：源图保护 + 内存保留集合 + 磁盘存在性检查。

**方法**

- `__init__(self, overwrite: bool = False, sources: Sequence[str] = ()) -> None` (L114)
- `allocate(self, dst: str) -> str` (L119) — 兼容旧接口：只返回路径，绝不返回某个源文件路径。
- `allocate_for(self, dst: str, src: Optional[str] = None) -> Allocation` (L123) — 规划一次输出路径。``src`` 是本次任务的源文件，用于判定原地覆盖。

### 函数

- `default_jobs() -> int` (L43) — 并发度默认值：运行时可用 CPU 核数，至少为 1。
- `source_conflict_message(src: str, dst: str) -> str` (L78) — 目标路径等于源文件时的可读报告：源文件、目标路径、建议操作（P0-1）。
- `in_place_warning(src: str, dst: str) -> str` (L87) — 目标等于源文件且已允许覆盖时的警告文案（再次有损则明确说明）。
- `unique_path(path: str) -> str` (L149) — 旧接口：路径已存在时追加 ``_1``、``_2``……（保持既有语义）。
- `plan_exports(infos: List[ExifInfo], cfg: WatermarkConfig) -> ExportPlan` (L154) — 派发前按输入顺序一次性规划全部输出路径（只读磁盘，不写文件）。
- `export_one(info: ExifInfo, cfg: WatermarkConfig, resolve_geo: bool = False, *, dst: Optional[str] = None, should_cancel: Optional[CancelCallback] = None) -> Tuple[bool, str, str]` (L168) — 处理单张，返回 (是否成功, 输出路径, 错误说明)。
- `export_many( infos: Sequence[ExifInfo], cfg: WatermarkConfig, on_progress: Optional[ProgressCallback] = None, should_cancel: Optional[CancelCallback] = None, on_error: Optional[ErrorCallback] = None, *, jobs: Optional[int] = None, resolve_geo: Optional[bool] = None, ) -> Dict[str, object]` (L227) — 批量处理。on_progress(已完成数, 总数, 当前文件, 状态文字)。

## `app/builtin_templates.py` · 301 行

> 内置成片模板库（v1）。

### 模块级名称

- `BUILTIN_TEMPLATES: List[Dict[str, Any]]` (L26) = `[{'id': 'gallery_white', 'name': '纯白画廊', 'category': '画廊', 'desc': '纯白留…`

## `app/config.py` · 341 行

> 水印配置模型 + 应用配置 + 布局预设 + 持久化。

### 模块级名称

- `LAYOUT_PRESETS: List[Tuple[str, str]]` (L38) = `[('经典双栏（机型 / 参数）', '{camera} | {lens}\n{datetime} | {aperture} {shutter…`
- `DEFAULT_TEMPLATE` (L49) = `'{camera} | {lens}\n{aperture} · {shutter} · {iso} · {focal} | {datetim…`
- `_PH_RE` (L151) = `re.compile('\\{[a-zA-Z0-9_]+\\}')`

### `WatermarkConfig` (L55) · 数据类

**字段**

- 字段 `template: str` = `DEFAULT_TEMPLATE`
- 字段 `segment_sep: str` = `'·'`
- 字段 `datetime_format: str` = `'%Y.%m.%d %H:%M'`
- 字段 `location_override: str` = `''`
- 字段 `stack: str` = `''`
- 字段 `hide_empty_lines: bool` = `True`
- 字段 `fallback_filename: bool` = `True`
- 字段 `title_lines: int` = `1`
- 字段 `mode: str` = `'frame'`
- 字段 `border_px: int` = `0`
- 字段 `border_bottom_extra_px: int` = `0`
- 字段 `border_color: str` = `'#FFFFFF'`
- 字段 `inner_line: bool` = `False`
- 字段 `inner_line_color: str` = `'#D8D8D8'`
- 字段 `inner_line_width: int` = `1`
- 字段 `outer_line: bool` = `False`
- 字段 `outer_line_color: str` = `'#E6E6E6'`
- 字段 `text_color: str` = `'#1A1A1A'`
- 字段 `font_family: str` = `'condensed'`
- 字段 `title_font_family: str` = `'condensed'`
- 字段 `font_size_px: int` = `0`
- 字段 `title_scale: float` = `1.28`
- 字段 `title_bold: bool` = `True`
- 字段 `tracking_title: float` = `0.08`
- 字段 `tracking_body: float` = `0.02`
- 字段 `line_spacing: float` = `1.62`
- 字段 `text_align: str` = `'left'`
- 字段 `two_col_align: bool` = `True`
- 字段 `text_opacity: int` = `255`
- 字段 `text_padding_ratio: float` = `0.42`
- 字段 `overlay_pos: str` = `'bl'`
- 字段 `overlay_margin_ratio: float` = `0.045`
- 字段 `overlay_bg: bool` = `True`
- 字段 `overlay_bg_color: str` = `'#000000'`
- 字段 `overlay_bg_alpha: int` = `96`
- 字段 `rounded: int` = `0`
- 字段 `shadow: bool` = `False`
- 字段 `out_dir: str` = `''`
- 字段 `suffix: str` = `'_wm'`
- 字段 `out_format: str` = `'jpeg'`
- 字段 `jpeg_quality: int` = `94`
- 字段 `max_long_edge: int` = `0`
- 字段 `keep_exif: bool` = `True`
- 字段 `overwrite: bool` = `False`
- 字段 `parse_location_online: bool` = `False`

### `UiSettings` (L115) · 数据类

> 仅属于界面的设置（不参与渲染，不随预设导出）。

**字段**

- 字段 `theme: str` = `'light'`
- 字段 `export_jobs: int` = `field(default_factory=lambda: max(1, os.cpu_count() or 1))`

### `AppConfig` (L123) · 数据类

> config.json 的完整内容（v1）。

**字段**

- 字段 `schema_version: int` = `schema.SCHEMA_VERSION`
- 字段 `watermark: WatermarkConfig` = `field(default_factory=WatermarkConfig)`
- 字段 `ui: UiSettings` = `field(default_factory=UiSettings)`
- 字段 `x_legacy: Dict[str, Any]` = `field(default_factory=dict)`

### 函数

- `hex_to_rgb(s: str, default=(0, 0, 0)) -> Tuple[int, int, int]` (L134)
- `resolve_template_line(line: str, fields: Dict[str, str], sep: str = "·") -> str` (L154) — 把一行模板里的占位符换成真实值；字段为空时连同相邻分隔符一起删掉。
- `render_template(template: str, fields: Dict[str, str], sep: str = "·", hide_empty_lines: bool = True) -> List[Tuple[str, str]]` (L180) — 渲染多行模板 -> [(左栏文本, 右栏文本)]；无 “|” 时右栏为空串。
- `to_dict(cfg: WatermarkConfig) -> Dict[str, Any]` (L199)
- `from_dict(d: Dict[str, Any]) -> WatermarkConfig` (L203)
- `apply_preset(cfg: WatermarkConfig, name: str) -> WatermarkConfig` (L213)
- `_app_config_from_v1(data: Dict[str, Any]) -> AppConfig` (L221) — 把已迁移的 v1 dict 转成 AppConfig；字段类型不对抛 ConfigError。
- `load_app_config() -> AppConfig` (L241) — 读取 config.json（自动迁移到 v1）并校验；文件不存在时返回默认配置。
- `load_app_config_state() -> Tuple[AppConfig, schema.AppConfigState]` (L249) — 读取配置并带回载入状态（P0-2）；失败时返回默认配置且**不写盘**。
- `save_app_config(ac: AppConfig, path: Optional[str] = None) -> None` (L263) — 原子写入 v1 配置；失败抛 ConfigError，不破坏旧文件。
- `backup_and_reset_config(path: Optional[str] = None) -> str` (L281) — 把现有配置复制成 `<path>.bak-<时间戳>`，再写入默认配置；返回备份路径。
- `load_last_config() -> WatermarkConfig` (L299) — GUI 启动用：任何读取/迁移失败都退回默认配置，绝不阻塞启动。
- `save_last_config(cfg: WatermarkConfig) -> None` (L307) — GUI 关闭时只保存水印设置；失败静默（与历史行为一致）。
- `list_presets() -> List[str]` (L323)
- `save_preset(name: str, cfg: WatermarkConfig, overwrite: bool = True) -> str` (L328) — 兼容别名：历史调用点默认静默覆盖（需要冲突保护请直接用 app.presets）。
- `load_preset(name: str) -> WatermarkConfig` (L334)
- `delete_preset(name: str) -> None` (L339)

## `app/errors.py` · 80 行

> 统一的错误类型与错误码。

### `ErrorCode` (L12) · 类

> 稳定的错误码常量（写进日志与测试断言，值不要改）。

### `ExifFrameError` (L31) · 类 · 基类 Exception

> 所有可预期错误的基类。

**方法**

- `__init__(self, code: str, message: str, path: Optional[str] = None, field: Optional[str] = None, detail: Any = None) -> None` (L41)
- `__str__(self) -> str` (L50)

### `ConfigError` (L59) · 类 · 基类 ExifFrameError

> 配置文件读取/校验/写回失败。

### `PresetError` (L63) · 类 · 基类 ExifFrameError

> 预设名称、导入导出或读写失败。

### `MigrationError` (L67) · 类 · 基类 ExifFrameError

> 旧格式迁移失败（此时源文件必须保持原样）。

### `ExportError` (L71) · 类 · 基类 ExifFrameError

> 批量导出失败。

### `CancelledError` (L75) · 类 · 基类 ExifFrameError

> 用户主动取消（不算故障）。

**方法**

- `__init__(self, message: str = "操作已取消", path: Optional[str] = None, field: Optional[str] = None, detail: Any = None) -> None` (L78)

## `app/exif_reader.py` · 903 行

> EXIF 读取与归一化。

### 模块级名称

- `NORMAL_EXT` (L43) = `{'.jpg', '.jpeg', '.jpe', '.png', '.tif', '.tiff', '.webp', '.bmp', '.h…`
- `SUPPORTED_EXT` (L46) = `NORMAL_EXT | RAW_EXT`
- `MAKE_ALIAS` (L49) = `{'NIKON CORPORATION': 'NIKON', 'NIKON': 'NIKON', 'CANON': 'Canon', 'SON…`
- `NICE_DENOMS` (L84) = `[8000, 6400, 5000, 4000, 3200, 2500, 2000, 1600, 1250, 1000, 800, 640, …`
- `_SNAP_TOL` (L87) = `0.025`
- `_MOJI_RE` (L269) = `re.compile('^[\\x00-\\xff]*$')`
- `PLACEHOLDERS` (L848) = `[('{camera}', '相机（厂商+机型）', lambda i: i.camera), ('{make}', '相机厂商', lamb…`

### `ExifInfo` (L93) · 数据类

**字段**

- 字段 `path: str` = `''`
- 字段 `filename: str` = `''`
- 字段 `ok: bool` = `False`
- 字段 `error: str` = `''`
- 字段 `width: int` = `0`
- 字段 `height: int` = `0`
- 字段 `orientation: int` = `1`
- 字段 `megapixels: float` = `0.0`
- 字段 `make: str` = `''`
- 字段 `model: str` = `''`
- 字段 `lens: str` = `''`
- 字段 `lens_spec: str` = `''`
- 字段 `lens_make: str` = `''`
- 字段 `focal: Optional[float]` = `None`
- 字段 `focal_35: Optional[float]` = `None`
- 字段 `aperture: Optional[float]` = `None`
- 字段 `shutter: Optional[float]` = `None`
- 字段 `iso: Optional[int]` = `None`
- 字段 `ev: Optional[float]` = `None`
- 字段 `metering: str` = `''`
- 字段 `flash: str` = `''`
- 字段 `white_balance: str` = `''`
- 字段 `focus_mode: str` = `''`
- 字段 `exposure_program: str` = `''`
- 字段 `dt: Optional[_dt.datetime]` = `None`
- 字段 `artist: str` = `''`
- 字段 `copyright_: str` = `''`
- 字段 `software: str` = `''`
- 字段 `gps: Optional[Tuple[float, float]]` = `None`
- 字段 `gps_alt: Optional[float]` = `None`
- 字段 `gps_time: Optional[_dt.datetime]` = `None`
- 字段 `location: str` = `''`
- 字段 `tags: Dict[str, Any]` = `field(default_factory=dict)`

**方法**

- `camera(self) -> str` (L137) — 厂商 + 机型，自动去重（如 NIKON Z 6_2 不重复 NIKON）。
- `lens_text(self) -> str` (L149) — 镜头那一行：优先型号名；型号缺失时退化为规格。
- `iso_text(self) -> str` (L156)
- `iso_short(self) -> str` (L160)
- `aperture_text(self) -> str` (L164)
- `shutter_text(self) -> str` (L172)
- `shutter_nounit(self) -> str` (L176)
- `focal_text(self) -> str` (L180)
- `focal35_text(self) -> str` (L188)
- `ev_text(self) -> str` (L194)
- `gps_text(self) -> str` (L200)
- `gps_short(self) -> str` (L207)
- `datetime_text(self) -> str` (L213)
- `date_text(self) -> str` (L217)
- `time_text(self) -> str` (L221)
- `exposure_triangle(self) -> str` (L225) — 曝光三要素：f/2.8 · 1/250s · ISO 400
- `as_dict(self) -> Dict[str, Any]` (L230)

### 函数

- `_clean_model(md: str) -> str` (L261) — 机型名做最小清理：只去空白与结尾的连字符。品牌前缀保持原样，
- `_fix_mojibake(s: str) -> str` (L272) — EXIF 文本字段常把 UTF-8 字节按 latin-1 解出来，这里还原成中文。
- `_num1(x: float) -> str` (L291)
- `_fmt_lens_spec(v: Any) -> str` (L295) — LensSpecification(0xA432) = [最短焦距, 最长焦距, 最大光圈, 最小光圈]
- `_plausible_lens_name(s: str) -> bool` (L316) — 排除伪装成镜头型号的数值数组。exifread 对数值型字段会给出
- `_fmt_shutter(sec: Optional[float], unit: bool = True) -> str` (L330) — 秒数 -> 摄影习惯写法。>= 0.45s 用小数字符串，更短用 1/x。
- `_fmt_dms(v: float, ref: str) -> str` (L349) — 十进制度 → 度分秒，如 31°14'12"N
- `_ratio_to_float(v: Any) -> Optional[float]` (L359)
- `_gps_to_deg(coord: Any, ref: Any) -> Optional[float]` (L389) — GPS 坐标（度分秒 3 元组）→ 十进制度。
- `_parse_dt(s: str) -> Optional[_dt.datetime]` (L404)
- `_norm_make(make: str) -> str` (L423)
- `_friendly_tag_name(tag: str) -> str` (L429)
- `read_exif(path: str) -> ExifInfo` (L435) — 读取单张图片的 EXIF，返回归一化结果。失败也会返回带 error 的对象。
- `_s(v: Any) -> str` (L494) — 任意 EXIF 值 -> 干净字符串。
- `_to_int(v: Any) -> Optional[int]` (L508)
- `_fill_from_pillow(info: ExifInfo, exif: "Image.Exif") -> None` (L517) — 从 Pillow 的 Exif 对象抽取字段。
- `_stringify(v: Any) -> str` (L708)
- `_fill_from_exifread(info: ExifInfo, tags: Dict[str, Any]) -> None` (L720) — exifread 兜底：只补空字段。
- `_flash_text(v: Any) -> str` (L815)
- `_metering_text(v: Any) -> str` (L823)
- `_program_text(v: Any) -> str` (L831)
- `_wb_text(v: Any) -> str` (L839)
- `build_fields(info: ExifInfo) -> Dict[str, str]` (L880)
- `scan_folder(folder: str, recursive: bool = True) -> List[str]` (L886)

## `app/fonts.py` · 162 行

> 跨平台字体发现与中文字形回退。

### 模块级名称

- `__all__` (L14) = `['FONT_DIRS', 'FONT_FAMILIES', 'find_font_file', 'has_cjk', 'resolve_fa…`
- `FONT_DIRS` (L55) = `_font_dirs()`
- `_GENERIC_FALLBACK` (L56) = `_generic_fallback()`
- `_WIN_FONT_FAMILIES: Dict[str, Dict[str, Any]]` (L68) = `{'sans': _family('微软雅黑 · 现代无衬线', ['msyh.ttc', 'msyh.ttf', 'Deng.ttf'], …`
- `_MAC_FONT_FAMILIES: Dict[str, Dict[str, Any]]` (L86) = `{'sans': _family('苹方 · 中文无衬线', ['PingFang.ttc', 'Hiragino Sans GB.ttc']…`
- `_LINUX_FONT_FAMILIES: Dict[str, Dict[str, Any]]` (L102) = `{'sans': _family('Noto Sans CJK · 中文无衬线', ['NotoSansCJK-Regular.ttc', '…`
- `FONT_FAMILIES: Dict[str, Dict[str, Any]]` (L120) = `_MAC_FONT_FAMILIES if sys.platform == 'darwin' else _LINUX_FONT_FAMILIE…`
- `_CJK_RE` (L148) = `re.compile('[\\u2e80-\\u9fff\\uff00-\\uffef\\u3000-\\u303f]')`

### 函数

- `_font_dirs() -> List[str]` (L20) — 各平台的系统字体目录。
- `_generic_fallback() -> List[str]` (L46) — 整族都找不到时的最后兜底字体名（各平台不同）。
- `_family(label: str, regular: List[str], bold: List[str], cjk: bool, variation_bold: str = "") -> Dict[str, Any]` (L59) — 字体族描述（键顺序与旧配置一致，variation_bold 仅可变字体才有）。
- `find_font_file(family_key: str, bold: bool = False, custom_path: str = "") -> str` (L127)
- `has_cjk(text: str) -> bool` (L151)
- `resolve_family_for_text(family_key: str, text: str) -> str` (L155) — 字体不含中文字形时自动回退到中文字体，避免出现豆腐块。

## `app/geocode.py` · 243 行

> GPS 坐标 -> 地名（可选，联网时走 OpenStreetMap Nominatim，带本地缓存）。

### 模块级名称

- `CACHE_PATH` (L13) = `os.path.join(CACHE_DIR, 'gps_cache.json')`
- `_lock` (L14) = `threading.RLock()`
- `_mem: Optional[dict]` (L15) = `None`
- `_last_request` (L16) = `0.0`
- `_dirty` (L17) = `False`
- `UA` (L18) = `'ExifFrame/1.0 (local photo watermark tool)'`

### `GeocodeResult` (L176) · 类 · 基类 dict

> {(lat, lon): 地名} 加取消状态。

**方法**

- `__init__(self, *args, cancelled: bool = False, total: int = 0, done: int = 0, **kw)` (L184)
- `complete(self) -> bool` (L191) — 没有被取消且每个唯一坐标都有结论（失败也记为空串）。
- `__repr__(self) -> str` (L195)

### 函数

- `_load() -> dict` (L21)
- `_save() -> None` (L37) — 原子写缓存：同目录 .tmp + fsync + os.replace；失败吞掉并清理 tmp。
- `flush() -> None` (L55) — 把内存里未落盘的缓存原子写回；没有改动时直接返回。
- `_key(lat: float, lon: float) -> str` (L65)
- `cache_lookup(lat: float, lon: float) -> Optional[str]` (L69)
- `cache_put(lat: float, lon: float, name: str) -> None` (L74)
- `_cancelled(should_cancel) -> bool` (L81) — 统一取消信令：``threading.Event``（有 is_set）或无参 callable。
- `_sleep_or_cancel(should_cancel, seconds: float) -> bool` (L96) — 等 seconds 秒，期间取消立即返回 True。
- `reverse(lat: float, lon: float, timeout: float = 8.0, respect_ratelimit: bool = True, should_cancel=None) -> str` (L114) — 坐标 -> "省 市 区" 之类的中文地名。失败返回空串。
- `_format_address(data: dict) -> str` (L157)
- `resolve_many(coords, on_progress=None, should_cancel=None) -> GeocodeResult` (L200) — 批量解析，返回 {(lat,lon): 地名}；同一坐标只解析一次，结束时统一落盘。

## `app/gui.py` · 25 行

> ExifFrame 图形界面（PySide6）。

### 模块级名称

- `__all__` (L13) = `['APP_TITLE', 'FILE_FILTER', 'QSS', 'ColorButton', 'pil_to_qimage', 'pi…`

## `app/image_loader.py` · 207 行

> 图片像素解码（预览与导出共用）。

### 模块级名称

- `RAW_EXT` (L36) = `{'.arw', '.srf', '.sr2', '.cr2', '.cr3', '.crw', '.nef', '.nrw', '.dng'…`
- `_HIGH_DEPTH_MODES` (L42) = `('I;16', 'I;16B', 'I;16L', 'I;16N', 'I;16S', 'I', 'F')`
- `PREVIEW_MAX_EDGE` (L47) = `1800`
- `PREVIEW_QUALITY` (L49) = `'preview'`
- `EXPORT_QUALITY` (L51) = `'export'`
- `_ORIENTATION_TAG` (L53) = `274`
- `_SWAP_ORIENTATIONS` (L55) = `(5, 6, 7, 8)`

### 函数

- `_deep_to_8bit(im: Image.Image) -> Image.Image` (L58) — 高位深图像 -> 8 位。
- `_read_orientation(im: Image.Image) -> int` (L77) — 只读读取 EXIF Orientation（不触发像素解码）。
- `_oriented_size(size: Tuple[int, int], orientation: int) -> Tuple[int, int]` (L85) — 文件里存的是未摆正的宽高；EXIF 方向 5–8 会把宽高对调。
- `_request_draft(im: Image.Image, full_size: Tuple[int, int], max_edge: int) -> None` (L92) — 让解码器直接按缩小尺寸解码（只对 JPEG / HEIC 生效，必须在 load() 前调用）。
- `_load_image(path: str, preview_max_edge: Optional[int] = None)` (L111) — 解码像素，返回 (image, 错误说明, 摆正后的全尺寸宽高)。
- `_fit_to_max_edge(img: Image.Image, full_size: Tuple[int, int], max_edge: int)` (L155) — 按**全尺寸**长边算出缩放系数并缩小；返回 (img, k, 错误)。
- `load_render_image(path: str) -> Tuple[Optional[Image.Image], str]` (L176) — 加载用于渲染的图片，返回 (image, 错误说明)。会自动按 EXIF 方向摆正。
- `prepare_preview_source(path: str, max_edge: int = 1800)` (L185) — 加载并降到预览尺寸，返回 (img, 缩放系数 k, 错误)。GUI 可缓存结果，
- `load_preview_source(path: str, max_edge: int = PREVIEW_MAX_EDGE)` (L198) — 预览专用：解码阶段就降采样，返回 (img, 缩放系数 k, 错误)。

## `app/paths.py` · 77 行

> 运行时目录：程序目录、便携模式判定、配置/预设/缓存位置。

### 模块级名称

- `__all__` (L15) = `['APP_DIR', 'CACHE_DIR', 'CONFIG_PATH', 'PORTABLE', 'PRESET_DIR', '_app…`
- `APP_DIR` (L73) = `_app_dir()`
- `PORTABLE` (L74) = `os.path.normcase(APP_DIR) == os.path.normcase(_base_dir())`
- `PRESET_DIR` (L75) = `os.path.join(APP_DIR, 'presets')`
- `CONFIG_PATH` (L76) = `os.path.join(APP_DIR, 'config.json')`
- `CACHE_DIR` (L77) = `os.path.join(APP_DIR, 'cache')`

### 函数

- `_writable(d: str) -> bool` (L21) — 真写一个探针文件来判断目录可写 —— 比查权限位靠谱。
- `_fallback_dir() -> str` (L34)
- `_base_dir() -> str` (L48) — 程序所在目录：打包后是 exe 旁边，源码运行时是项目根目录。
- `_app_dir() -> str` (L55) — 配置/预设/缓存放哪。

## `app/presets.py` · 261 行

> 预设管理：名称消毒、v1 校验、增删改查、导入导出。

### 模块级名称

- `__all__` (L17) = `['builtin_config', 'delete_preset', 'export_preset_file', 'import_prese…`

### 函数

- `sanitize_name(name: str) -> str` (L22) — 校验并归一化预设名（NFC）；非法名称一律抛 PresetError。
- `_preset_path(name: str) -> str` (L40)
- `_rethrow_preset(exc: ExifFrameError, path: str) -> None` (L44)
- `list_presets() -> List[str]` (L48)
- `load_preset(name: str) -> WatermarkConfig` (L58)
- `validate_preset_data(data: Any, source: str) -> Dict[str, Any]` (L75) — 校验任意来源的预设 JSON，返回归一化后的 v1 dict（不写盘）。
- `_write_preset(name: str, watermark: Dict[str, Any], legacy: Dict[str, Any], overwrite: bool) -> str` (L116)
- `save_preset(name: str, cfg: WatermarkConfig, overwrite: bool = False) -> str` (L132)
- `rename_preset(old_name: str, new_name: str) -> str` (L139)
- `delete_preset(name: str) -> None` (L172)
- `import_preset_file(path: str, name: Optional[str] = None, overwrite: bool = False) -> str` (L180) — 从任意用户指定路径导入预设；校验/写盘全部通过后才落盘，失败无副作用。
- `export_preset_file(name: str, path: str) -> str` (L196) — 导出为可移植的 v1 预设（只含 schema_version/name/watermark）。
- `list_builtins() -> List[Dict[str, Any]]` (L227) — 内置成片模板清单（只读，顺序即 GUI 下拉的展示顺序）。
- `builtin_config(template_id: str) -> WatermarkConfig` (L240) — 把某个内置模板叠加在 `WatermarkConfig()` 默认值上，返回全新配置。

## `app/renderer.py` · 644 行

> 图框水印渲染引擎。

### 模块级名称

- `_thread_local` (L35) = `threading.local()`
- `_FONT_CACHE_MAX` (L36) = `64`
- `_NOTDEF` (L71) = `'\ufffe'`
- `_FALLBACK_FAMILIES` (L72) = `('modern', 'sans', 'serif', 'mono')`

### `_Line` (L240) · 类

**方法**

- `__init__(self, left: str, right: str, is_title: bool)` (L243)

### 函数

- `_load_font(path: str, size: int, bold_variation: str = "") -> ImageFont.FreeTypeFont` (L39)
- `_font_for(cfg: WatermarkConfig, family: str, text: str, size: int, bold: bool) -> ImageFont.FreeTypeFont` (L58)
- `_has_glyph(path: str, ch: str) -> bool` (L76) — 字体文件里是否真有这个字符。
- `_fallback_fonts(primary, size: int, bold: bool = False) -> List[ImageFont.FreeTypeFont]` (L101) — 主字体缺字形时按顺序顶上的字体（同字号，排除与主字体同文件的）。
- `_runs(text: str, font, fallbacks=()) -> List[Tuple[str, object]]` (L117) — 把文本切成 (字符, 画它的字体)：主字体缺的字逐个换字体，避免出现方框。
- `_measure(draw: ImageDraw.ImageDraw, text: str, font, tracking: float, fallbacks=()) -> float` (L135)
- `_draw_tracked( draw: ImageDraw.ImageDraw, x: float, baseline_y: float, text: str, font, fill, tracking: float, align: str = "left", box_width: Optional[float] = None, fallbacks=(), ) -> float` (L147) — 带字间距的绘制。align: left/center/right；box_width 给 center/right 用。
- `base_font_size(cfg: WatermarkConfig, short_edge: int) -> int` (L191)
- `border_size(cfg: WatermarkConfig, short_edge: int) -> int` (L197)
- `scale_config(cfg: WatermarkConfig, k: float) -> WatermarkConfig` (L203) — 等比缩放配置（用于生成缩略预览，保证与全尺寸输出视觉一致）。
- `frame_content_offset(cfg: WatermarkConfig, src_size: Tuple[int, int], k: float = 1.0) -> Tuple[int, int]` (L219) — 成片画布内原图内容左上角坐标（预览对齐用）；overlay 模式为 (0,0)。
- `_build_lines(draw: ImageDraw.ImageDraw, cfg: WatermarkConfig, fields: Dict[str, str], short_edge: int, title_lines: int = 1, font_scale: float = 1.0) -> List[_Line]` (L254)
- `_fit_lines(draw: ImageDraw.ImageDraw, cfg: WatermarkConfig, fields: Dict[str, str], short_edge: int, avail_w: float, title_lines: int = 1) -> List[_Line]` (L276) — 文字超宽时整体缩小字号，最多缩到 0.5 倍。
- `_block_height(lines: List[_Line]) -> int` (L299)
- `_line_y(lines: List[_Line], top: float) -> List[float]` (L303)
- `render(info: ExifInfo, cfg: WatermarkConfig, img: Optional[Image.Image] = None, title_lines: int = 1) -> Tuple[Optional[Image.Image], str]` (L313) — 渲染一张图，返回 (PIL.Image, 错误说明)。
- `_render_frame(img: Image.Image, cfg: WatermarkConfig, fields: Dict[str, str], title_lines: int) -> Image.Image` (L351)
- `_draw_aligned(d: ImageDraw.ImageDraw, cfg: WatermarkConfig, left_x: float, right_x: float, baseline: float, text: str, ln: _Line, color) -> None` (L410)
- `_render_overlay(img: Image.Image, cfg: WatermarkConfig, fields: Dict[str, str], title_lines: int) -> Image.Image` (L423)
- `_sample_border_color(cfg: WatermarkConfig)` (L522)
- `_rounded_mask(w: int, h: int, radius: int) -> Image.Image` (L526)
- `resize_for_output(img: Image.Image, max_long_edge: int) -> Image.Image` (L537)
- `render_preview(info: ExifInfo, cfg: WatermarkConfig, max_edge: int = 1600, title_lines: int = 1) -> Tuple[Optional[Image.Image], str]` (L548) — 快速预览：先降采样再按比例缩放配置，结果与全尺寸输出构图一致。
- `normalize_path(path: str) -> str` (L557) — 把路径规范化到「同一文件」的比较基准：绝对化 + 解析符号链接 + 统一大小写。
- `same_path(a: str, b: str) -> bool` (L569) — 两个路径是否指向同一个文件（符号链接/相对路径都算同一个）。
- `output_path_for(src_path: str, cfg: WatermarkConfig) -> str` (L574)
- `save_image(img: Image.Image, dst: str, cfg: WatermarkConfig, src_exif: bytes = b"", src_icc: bytes = b"") -> None` (L590) — 写文件。
- `read_source_meta(src_path: str) -> Tuple[bytes, bytes]` (L631) — 读取源文件的 (EXIF, ICC色彩配置) 原始字节，用于原样写到输出。
- `read_source_exif_bytes(src_path: str) -> bytes` (L642) — 只取 EXIF（保留旧接口）。

## `app/schema.py` · 356 行

> 配置/预设 JSON 的 schema 版本、校验与迁移。

### 模块级名称

- `SCHEMA_VERSION` (L31) = `1`
- `BACKUP_SUFFIX` (L32) = `'.pre-v1.bak'`
- `CONFIG_STATE_OK` (L35) = `'ok'`
- `CONFIG_STATE_MISSING` (L36) = `'missing'`
- `CONFIG_STATE_INVALID` (L37) = `'invalid'`
- `CONFIG_STATE_FUTURE_SCHEMA` (L38) = `'future_schema'`
- `CONFIG_STATE_IO_ERROR` (L39) = `'io_error'`
- `_STATE_BY_CODE` (L41) = `{ErrorCode.FUTURE_SCHEMA: CONFIG_STATE_FUTURE_SCHEMA, ErrorCode.IO_ERRO…`
- `_STATE_TEXT` (L47) = `{CONFIG_STATE_OK: '配置正常', CONFIG_STATE_MISSING: '尚无配置文件，正在使用默认设置', CONF…`
- `__all__` (L55) = `['AppConfigState', 'BACKUP_SUFFIX', 'CONFIG_STATE_FUTURE_SCHEMA', 'CONF…`

### `AppConfigState` (L66) · 类

> 配置文件载入状态：界面据此决定关闭时是否允许自动写回。

**字段**

- 字段 `state: str`
- 字段 `path: str`
- 字段 `error: Optional[ExifFrameError]` = `None`

**方法**

- `writable(self) -> bool` (L79) — 是否允许无人值守地写回配置。
- `message(self) -> str` (L84) — 给用户看的一句话说明（含原始错误原因）。

### 函数

- `state_for_error(err: ExifFrameError) -> str` (L91) — 把 ConfigError/MigrationError 的错误码映射成载入状态。
- `_watermark_fields() -> Dict[str, Any]` (L96) — 字段名 -> 默认值（按 dataclass 声明顺序）。延迟导入以避免循环依赖。
- `_type_ok(value: Any, default: Any) -> bool` (L103)
- `split_watermark_fields(raw: Any, source: str) -> Tuple[Dict[str, Any], Dict[str, Any]]` (L115) — 把水印配置拆成 (已知字段, 未知字段)；类型不符抛 ConfigError(BAD_TYPE)。
- `normalize_watermark(raw: Any, source: str) -> Tuple[Dict[str, Any], Dict[str, Any]]` (L142) — 返回 (45 个字段齐全的配置, 未知字段)，顺序与 dataclass 声明一致。
- `ui_defaults() -> Dict[str, Any]` (L150)
- `normalize_ui_dict(raw: Any, source: str) -> Dict[str, Any]` (L156) — 校验 ui 节点；取值非法时退回默认值（不因此让整份配置加载失败）。
- `_legacy_of(data: Dict[str, Any], source: str) -> Dict[str, Any]` (L172)
- `migrate_config_dict(data: Dict[str, Any], source: str) -> Dict[str, Any]` (L182) — v0 平铺配置 -> v1 结构化配置（纯函数，不写盘）。
- `migrate_preset_dict(data: Dict[str, Any], source: str, fallback_name: str = "") -> Dict[str, Any]` (L217) — v0 平铺预设 -> v1 结构化预设（纯函数，不写盘）。
- `atomic_write_json(path: str, data: Any) -> None` (L253) — JSON 原子写：同目录 .tmp + fsync + os.replace；失败不破坏原文件。
- `backup_file(path: str) -> Optional[str]` (L273) — 首次迁移前备份为 `<path>.pre-v1.bak`；已有备份绝不覆盖。
- `read_json_file(path: str) -> Dict[str, Any]` (L287) — 读取 UTF-8 JSON 对象；编码/语法/类型错误统一转成 ConfigError。
- `load_json_migrating(path: str, kind: str = "config") -> Dict[str, Any]` (L308) — 读取并（必要时）迁移到当前 schema；返回 v1 dict。
- `load_config_state(path: str) -> Tuple[AppConfigState, Optional[Dict[str, Any]]]` (L341) — 读取配置并**保留失败状态**（P0-2）；返回 (状态, v1 dict 或 None)。

## `app/ui/binder.py` · 84 行

> 控件 ↔ WatermarkConfig 双向绑定。

### `Binder` (L11) · 类

> 把控件与 WatermarkConfig 字段双向绑定，避免到处手写同步代码。

**方法**

- `__init__(self, cfg: WatermarkConfig)` (L14)
- `add(self, widget, attr: str, kind: str)` (L18)
- `push(self) -> None` (L22)
- `pull(self) -> None` (L45)
- `connect_all(self, slot) -> None` (L68)

## `app/ui/library.py` · 198 行

> 图片列表、扫描与 EXIF 详情表。

### `LibraryMixin` (L22) · 类

**方法**

- `add_files(self) -> None` (L25)
- `add_folder(self) -> None` (L30)
- `_add_paths(self, paths: List[str]) -> None` (L39)
- `_display_name(path: str) -> str` (L60)
- `_start_scan(self, paths: List[str], start_row: int) -> None` (L64)
- `remove_selected(self) -> None` (L107)
- `clear_files(self) -> None` (L123)
- `_reindex(self) -> None` (L140)
- `_update_count(self) -> None` (L145)
- `current_path(self) -> Optional[str]` (L149)
- `selected_paths(self) -> List[str]` (L153)
- `on_selection_changed(self) -> None` (L156)
- `_fill_exif_table(self, path: Optional[str]) -> None` (L161)

## `app/ui/main_window.py` · 824 行

> 主窗口：装配工具栏、页签、预览、状态栏与导出流程。

### 模块级名称

- `BUILTIN_PREFIX` (L65) = `'builtin:'`

### `MainWindow` (L77) · 类 · 基类 LibraryMixin, PreviewMixin, ContentTabMixin, FrameTabMixin, TextTabMixin, OutputTabMixin, ExifTabMixin, QMainWindow

**方法**

- `__init__(self)` (L79)
- `_build_toolbar(self) -> None` (L121)
- `_build_body(self) -> None` (L171)
- `_build_statusbar(self) -> None` (L261)
- `_sync_widgets_from_config(self) -> None` (L293)
- `_on_jobs_changed(self, value: Optional[int] = None) -> None` (L306)
- `_apply_theme(self, name: str) -> None` (L313) — 切换主题并同步状态；不触碰预览/成片缓存（主题不影响像素）。
- `_on_theme_changed(self, _idx: int) -> None` (L323)
- `_refresh_preset_combo(self) -> None` (L326) — 预设下拉：内置模板（只读）与我的预设（可存可删）分组显示。
- `_add_preset_group(self, title: str) -> None` (L345) — 插一行不可选的分组标题（灰掉，键盘方向键也会跳过）。
- `_insert_placeholder(self, name: str) -> None` (L354)
- `_on_layout_preset(self, _idx: int) -> None` (L360)
- `_update_mode_visibility(self) -> None` (L372)
- `_on_mode_changed(self) -> None` (L377) — 切换模式时给一个合理的配色默认值：白框配深色字、图上叠加配白字。
- `_on_config_changed(self) -> None` (L394)
- `_on_zoom_changed(self, z: float) -> None` (L399)
- `_pick_outdir(self) -> None` (L402)
- `_on_preset_selected(self, _i: int) -> None` (L409)
- `_select_preset_name(self, name: str) -> None` (L438)
- `_save_preset_dialog(self) -> None` (L445)
- `_rename_preset(self) -> None` (L479)
- `_delete_preset(self) -> None` (L506)
- `_import_preset_dialog(self) -> None` (L521) — 从任意 JSON 文件导入预设；名称可留空，沿用文件内的 name。
- `_export_preset_dialog(self) -> None` (L546) — 把当前选中的预设导出为可移植的 v1 JSON。
- `_update_enabled_state(self) -> None` (L568)
- `export_all(self) -> None` (L572)
- `export_selected(self) -> None` (L575)
- `_do_export(self, paths: List[str]) -> None` (L582)
- `_export_summary(stats: dict) -> Tuple[str, str]` (L655) — 把导出 stats 转成 (对话框标题, 文案)；取消与完成必须区分显示。REQ-008。
- `_cancel_export(self) -> None` (L677)
- `_open_in_explorer(path: str) -> None` (L683)
- `_sync_config_state(self) -> None` (L696) — 按配置载入状态显示非阻塞提示；异常状态才暴露恢复入口。
- `_config_save_as(self) -> None` (L711) — 把当前设置另存到用户选择的文件，原配置文件分毫不动（恢复出口之一）。
- `_config_backup_reset(self) -> None` (L728) — 备份坏配置后写入默认配置：唯一允许覆盖 config.json 的显式操作。
- `closeEvent(self, e) -> None` (L753)
- `_persist_config(self) -> None` (L769) — 把水印配置与界面设置（主题/并发度）原子写回 config.json。
- `dragEnterEvent(self, e) -> None` (L783)
- `dropEvent(self, e) -> None` (L787)

### 函数

- `_config_file_path() -> str` (L68) — 运行期读取 config 模块的 CONFIG_PATH（测试会替换该模块属性，不能提前绑定）。
- `run() -> int` (L802)

## `app/ui/preview.py` · 441 行

> 预览：QGraphicsView 缩放/平移/对比滑块 + 两级 LRU 缓存。

### `LruCache` (L60) · 类

> 容量固定的 LRU 字典（尾部为最近使用）。

**方法**

- `__init__(self, maxsize: int = 4) -> None` (L63)
- `__len__(self) -> int` (L67)
- `__contains__(self, key: Any) -> bool` (L70)
- `__iter__(self)` (L73)
- `__getitem__(self, key: Any) -> Any` (L76)
- `__setitem__(self, key: Any, value: Any) -> None` (L81)
- `get(self, key: Any, default: Any = None) -> Any` (L87)
- `put(self, key: Any, value: Any) -> None` (L93)
- `pop(self, key: Any, default: Any = None) -> Any` (L96)
- `keys(self)` (L99)
- `items(self)` (L102)
- `clear(self) -> None` (L105)

### `_ClippedPixmapItem` (L112) · 类 · 基类 QGraphicsPixmapItem

> 支持矩形裁剪的 pixmap item（Qt 的 QGraphicsItem 没有公开的 setClipRect）。

**方法**

- `__init__(self, parent=None) -> None` (L118)
- `setClipRect(self, rect: QRectF) -> None` (L122)
- `clipRect(self) -> QRectF` (L126)
- `paint(self, painter, option, widget=None) -> None` (L129)

### `PreviewView` (L138) · 类 · 基类 QGraphicsView

> 成片/原图双图层预览：共享视图变换，对比滑块只裁剪原图层。

**方法**

- `__init__(self, parent=None) -> None` (L143)
- `apply_theme(self, name: str) -> None` (L172) — 跟随主窗口主题：只换预览区底色，不碰图像/缓存。
- `drawBackground(self, painter: QPainter, rect: QRectF) -> None` (L179) — 始终用当前主题底色铺满视口，避免 QSS 未生效时露出深色默认底。
- `_make_items(self) -> None` (L185)
- `_remove_text(self) -> None` (L195)
- `set_images(self, rendered: QPixmap, original: QPixmap, offset: QPoint) -> None` (L200) — 设置成片/原图与内容偏移；共享当前缩放/对比状态。
- `set_rendered(self, pm: QPixmap) -> None` (L219) — 只显示成片（兼容旧的 _show_pixmap 调用）。
- `clear_images(self) -> None` (L232)
- `show_message(self, text: str) -> None` (L245) — 清空场景并居中显示一条提示。
- `set_compare(self, frac: float) -> None` (L265) — frac=0 只看成片；frac=1 内容区全为原图，边框仍来自成片。
- `set_zoom(self, z: float) -> None` (L280)
- `_apply_zoom(self, z: float) -> None` (L285)
- `zoom_in(self) -> None` (L291)
- `zoom_out(self) -> None` (L294)
- `fit_to_window(self) -> None` (L297)
- `resizeEvent(self, event) -> None` (L308)
- `wheelEvent(self, event) -> None` (L313)
- `mousePressEvent(self, event) -> None` (L325)
- `mouseMoveEvent(self, event) -> None` (L333)
- `mouseReleaseEvent(self, event) -> None` (L347)

### `PreviewMixin` (L359) · 类

**方法**

- `_source_key(self, path: str) -> Tuple[str, int, int, str]` (L362)
- `_get_source(self, path: str)` (L365) — 带 LRU 的预览源图（最多 4 张）。返回 (img, 缩放系数, 错误)。
- `refresh_preview(self) -> None` (L381)
- `_show_pixmap(self, pm: QPixmap) -> None` (L427)
- `_fit_preview(self) -> None` (L431)
- `forget_source(self, path: str) -> None` (L434) — 文件被移出列表时清掉它的源图/成片缓存。

### 函数

- `cfg_fingerprint(cfg: WatermarkConfig) -> str` (L34) — 水印配置指纹；只含 watermark 字段，主题/并发度不影响成片像素。
- `source_cache_key(path: str, quality: str) -> Tuple[str, int, int, str]` (L40) — 源图缓存键：路径 + mtime_ns + 文件大小 + 解码质量档位。
- `rendered_cache_key(source_key: Tuple[str, int, int, str], cfg_fp: str)` (L55) — 成片缓存键：源图键（已含质量档位）+ 水印配置指纹。

## `app/ui/preview_state.py` · 45 行

> 预览交互状态（纯数据，不 import Qt，便于 headless 单测）。

### 模块级名称

- `MIN_ZOOM` (L9) = `0.1`
- `MAX_ZOOM` (L10) = `8.0`

### `PreviewState` (L19) · 数据类

> 预览的「用户意图」状态：缩放倍率、对比分割、是否适应窗口。

**字段**

- 字段 `zoom: float` = `1.0`
- 字段 `compare: float` = `0.0`
- 字段 `fit: bool` = `True`

**方法**

- `set_zoom(self, v: float) -> float` (L26) — 设置缩放倍率（clamp 到 10%–800%），并退出「适应窗口」。
- `zoom_by(self, f: float) -> float` (L32) — 按倍率步进缩放（如 1.25 / 0.8），结果 clamp 到 10%–800%。
- `set_compare(self, v: float) -> float` (L38) — 设置对比分割位置，clamp 到 [0, 1]。
- `fit_to_window(self) -> None` (L43) — 进入「适应窗口」模式。

### 函数

- `clamp(v: float, lo: float, hi: float) -> float` (L13) — 把 ``v`` 限制到闭区间 [lo, hi]。

## `app/ui/tabs/content.py` · 127 行

> 配置页签：内容。

### `ContentTabMixin` (L25) · 类

**方法**

- `_tab_content(self) -> QWidget` (L28)

## `app/ui/tabs/exif.py` · 21 行

> 配置页签：EXIF 详情。

### `ExifTabMixin` (L7) · 类

**方法**

- `_tab_exif(self) -> QWidget` (L10)

## `app/ui/tabs/frame.py` · 165 行

> 配置页签：画框 / 叠加。

### `FrameTabMixin` (L24) · 类

**方法**

- `_tab_frame(self) -> QWidget` (L27)

## `app/ui/tabs/output.py` · 115 行

> 配置页签：输出。

### `OutputTabMixin` (L21) · 类

**方法**

- `_tab_output(self) -> QWidget` (L24)

## `app/ui/tabs/text.py` · 130 行

> 配置页签：文字。

### `TextTabMixin` (L24) · 类

**方法**

- `_tab_text(self) -> QWidget` (L27)

## `app/ui/theme.py` · 191 行

> 界面常量、主题令牌与 QSS（REQ-017）。

### 模块级名称

- `APP_TITLE` (L11) = `'ExifFrame · 照片 EXIF 图框水印'`
- `FILE_FILTER` (L12) = `'图片文件 (*.jpg *.jpeg *.png *.tif *.tiff *.webp *.bmp *.heic *.heif *.arw…`
- `THEME_NAMES` (L15) = `('light', 'dark')`
- `TOKENS: Dict[str, Dict[str, str]]` (L18) = `{'light': {'bg': '#F5F5F7', 'panel': '#FFFFFF', 'panel_alt': '#FAFAFC',…`
- `_QSS_TEMPLATE` (L86) = `'\nQWidget { background: %(bg)s; color: %(text)s; font-size: 12px; }\nQ…`
- `QSS: str` (L191) = `build_qss('light')`

### 函数

- `theme_tokens(name: str) -> Dict[str, str]` (L80) — 返回主题令牌；未知主题回退浅色。
- `build_qss(name: str = "light") -> str` (L184) — 按主题令牌生成 QSS；未知主题回退浅色。

## `app/ui/widgets.py` · 56 行

> PIL → Qt 图像转换与颜色按钮控件。

### `ColorButton` (L23) · 类 · 基类 QPushButton

> 显示当前颜色的按钮，点击打开取色器。

**方法**

- `__init__(self, color: str = "#FFFFFF", parent=None)` (L26)
- `_refresh(self) -> None` (L33)
- `color(self) -> str` (L42)
- `set_color(self, c: str) -> None` (L45)
- `_pick(self) -> None` (L49)

### 函数

- `pil_to_qimage(im: Image.Image) -> QImage` (L12)
- `pil_to_pixmap(im: Image.Image) -> QPixmap` (L19)

## `app/ui/workers.py` · 117 行

> 后台线程：EXIF 扫描与批量导出。

### `ScanWorker` (L19) · 类 · 基类 QThread

> 逐个解析 EXIF 并生成缩略图。

**方法**

- `__init__(self, paths: List[str], parent=None)` (L25)
- `cancel(self) -> None` (L30)
- `run(self) -> None` (L33)
- `_thumb(path: str) -> QImage` (L45)

### `ExportWorker` (L80) · 类 · 基类 QThread

**方法**

- `__init__(self, infos: List[ExifInfo], cfg: WatermarkConfig, parent=None, jobs=None)` (L84)
- `cancel(self) -> None` (L91)
- `run(self) -> None` (L94)

## 符号反查索引

按名字首字母排序；同一个名字在多处定义时并列列出（以调用点为准）。

- `__all__` → `app/fonts.py:14`、`app/gui.py:13`、`app/paths.py:15`、`app/presets.py:17`、`app/schema.py:55`
- `_app_config_from_v1` → `app/config.py:221`
- `_app_dir` → `app/paths.py:55`
- `_base_dir` → `app/paths.py:48`
- `_block_height` → `app/renderer.py:299`
- `_build_cfg` → `main.py:102`
- `_build_lines` → `app/renderer.py:254`
- `_cancelled` → `app/geocode.py:81`
- `_CJK_RE` → `app/fonts.py:148`
- `_clean_model` → `app/exif_reader.py:261`
- `_ClippedPixmapItem` → `app/ui/preview.py:112`
- `_ClippedPixmapItem.__init__` → `app/ui/preview.py:118`
- `_ClippedPixmapItem.clipRect` → `app/ui/preview.py:126`
- `_ClippedPixmapItem.paint` → `app/ui/preview.py:129`
- `_ClippedPixmapItem.setClipRect` → `app/ui/preview.py:122`
- `_collect_inputs` → `main.py:23`
- `_config_file_path` → `app/ui/main_window.py:68`
- `_deep_to_8bit` → `app/image_loader.py:58`
- `_dirty` → `app/geocode.py:17`
- `_draw_aligned` → `app/renderer.py:410`
- `_draw_tracked` → `app/renderer.py:147`
- `_fallback_dir` → `app/paths.py:34`
- `_FALLBACK_FAMILIES` → `app/renderer.py:72`
- `_fallback_fonts` → `app/renderer.py:101`
- `_family` → `app/fonts.py:59`
- `_fill_from_exifread` → `app/exif_reader.py:720`
- `_fill_from_pillow` → `app/exif_reader.py:517`
- `_fit_lines` → `app/renderer.py:276`
- `_fit_to_max_edge` → `app/image_loader.py:155`
- `_fix_mojibake` → `app/exif_reader.py:272`
- `_flash_text` → `app/exif_reader.py:815`
- `_fmt_dms` → `app/exif_reader.py:349`
- `_fmt_lens_spec` → `app/exif_reader.py:295`
- `_fmt_shutter` → `app/exif_reader.py:330`
- `_FONT_CACHE_MAX` → `app/renderer.py:36`
- `_font_dirs` → `app/fonts.py:20`
- `_font_for` → `app/renderer.py:58`
- `_format_address` → `app/geocode.py:157`
- `_friendly_tag_name` → `app/exif_reader.py:429`
- `_GENERIC_FALLBACK` → `app/fonts.py:56`
- `_generic_fallback` → `app/fonts.py:46`
- `_gps_to_deg` → `app/exif_reader.py:389`
- `_has_glyph` → `app/renderer.py:76`
- `_HIGH_DEPTH_MODES` → `app/image_loader.py:42`
- `_key` → `app/geocode.py:65`
- `_last_request` → `app/geocode.py:16`
- `_legacy_of` → `app/schema.py:172`
- `_Line` → `app/renderer.py:240`
- `_Line.__init__` → `app/renderer.py:243`
- `_line_y` → `app/renderer.py:303`
- `_LINUX_FONT_FAMILIES` → `app/fonts.py:102`
- `_load` → `app/geocode.py:21`
- `_load_font` → `app/renderer.py:39`
- `_load_image` → `app/image_loader.py:111`
- `_lock` → `app/geocode.py:14`
- `_LOSSY_EXT` → `app/batch.py:84`
- `_MAC_FONT_FAMILIES` → `app/fonts.py:86`
- `_measure` → `app/renderer.py:135`
- `_mem` → `app/geocode.py:15`
- `_metering_text` → `app/exif_reader.py:823`
- `_MOJI_RE` → `app/exif_reader.py:269`
- `_NO_LIMIT` → `app/batch.py:36`
- `_norm_make` → `app/exif_reader.py:423`
- `_NOTDEF` → `app/renderer.py:71`
- `_num1` → `app/exif_reader.py:291`
- `_ORIENTATION_TAG` → `app/image_loader.py:53`
- `_oriented_size` → `app/image_loader.py:85`
- `_parse_dt` → `app/exif_reader.py:404`
- `_PH_RE` → `app/config.py:151`
- `_plausible_lens_name` → `app/exif_reader.py:316`
- `_positive_int` → `main.py:42`
- `_preset_path` → `app/presets.py:40`
- `_program_text` → `app/exif_reader.py:831`
- `_QSS_TEMPLATE` → `app/ui/theme.py:86`
- `_ratio_to_float` → `app/exif_reader.py:359`
- `_read_orientation` → `app/image_loader.py:77`
- `_render_frame` → `app/renderer.py:351`
- `_render_overlay` → `app/renderer.py:423`
- `_request_draft` → `app/image_loader.py:92`
- `_rethrow_preset` → `app/presets.py:44`
- `_rounded_mask` → `app/renderer.py:526`
- `_run_preset_action` → `main.py:134`
- `_runs` → `app/renderer.py:117`
- `_s` → `app/exif_reader.py:494`
- `_sample_border_color` → `app/renderer.py:522`
- `_save` → `app/geocode.py:37`
- `_sleep_or_cancel` → `app/geocode.py:96`
- `_SNAP_TOL` → `app/exif_reader.py:87`
- `_STATE_BY_CODE` → `app/schema.py:41`
- `_STATE_TEXT` → `app/schema.py:47`
- `_stringify` → `app/exif_reader.py:708`
- `_SWAP_ORIENTATIONS` → `app/image_loader.py:55`
- `_thread_local` → `app/renderer.py:35`
- `_to_int` → `app/exif_reader.py:508`
- `_type_ok` → `app/schema.py:103`
- `_watermark_fields` → `app/schema.py:96`
- `_wb_text` → `app/exif_reader.py:839`
- `_WIN_FONT_FAMILIES` → `app/fonts.py:68`
- `_writable` → `app/paths.py:21`
- `_write_preset` → `app/presets.py:116`
- `Allocation` → `app/batch.py:68`
- `Allocation.blocked` → `app/batch.py:72`
- `Allocation.dst` → `app/batch.py:71`
- `Allocation.in_place` → `app/batch.py:73`
- `Allocation.reason` → `app/batch.py:75`
- `Allocation.renamed` → `app/batch.py:74`
- `APP_DIR` → `app/paths.py:73`
- `APP_TITLE` → `app/ui/theme.py:11`
- `AppConfig` → `app/config.py:123`
- `AppConfig.schema_version` → `app/config.py:126`
- `AppConfig.ui` → `app/config.py:128`
- `AppConfig.watermark` → `app/config.py:127`
- `AppConfig.x_legacy` → `app/config.py:129`
- `AppConfigState` → `app/schema.py:66`
- `AppConfigState.error` → `app/schema.py:76`
- `AppConfigState.message` → `app/schema.py:84`
- `AppConfigState.path` → `app/schema.py:75`
- `AppConfigState.state` → `app/schema.py:74`
- `AppConfigState.writable` → `app/schema.py:79`
- `apply_preset` → `app/config.py:213`
- `atomic_write_json` → `app/schema.py:253`
- `backup_and_reset_config` → `app/config.py:281`
- `backup_file` → `app/schema.py:273`
- `BACKUP_SUFFIX` → `app/schema.py:32`
- `base_font_size` → `app/renderer.py:191`
- `Binder` → `app/ui/binder.py:11`
- `Binder.__init__` → `app/ui/binder.py:14`
- `Binder.add` → `app/ui/binder.py:18`
- `Binder.connect_all` → `app/ui/binder.py:68`
- `Binder.pull` → `app/ui/binder.py:45`
- `Binder.push` → `app/ui/binder.py:22`
- `border_size` → `app/renderer.py:197`
- `build_fields` → `app/exif_reader.py:880`
- `build_parser` → `main.py:53`
- `build_qss` → `app/ui/theme.py:184`
- `builtin_config` → `app/presets.py:240`
- `BUILTIN_PREFIX` → `app/ui/main_window.py:65`
- `BUILTIN_TEMPLATES` → `app/builtin_templates.py:26`
- `CACHE_DIR` → `app/paths.py:77`
- `cache_lookup` → `app/geocode.py:69`
- `CACHE_PATH` → `app/geocode.py:13`
- `cache_put` → `app/geocode.py:74`
- `CancelCallback` → `app/batch.py:39`
- `CancelledError` → `app/errors.py:75`
- `CancelledError.__init__` → `app/errors.py:78`
- `cfg_fingerprint` → `app/ui/preview.py:34`
- `clamp` → `app/ui/preview_state.py:13`
- `ColorButton` → `app/ui/widgets.py:23`
- `ColorButton.__init__` → `app/ui/widgets.py:26`
- `ColorButton._pick` → `app/ui/widgets.py:49`
- `ColorButton._refresh` → `app/ui/widgets.py:33`
- `ColorButton.color` → `app/ui/widgets.py:42`
- `ColorButton.set_color` → `app/ui/widgets.py:45`
- `CONFIG_PATH` → `app/paths.py:76`
- `CONFIG_STATE_FUTURE_SCHEMA` → `app/schema.py:38`
- `CONFIG_STATE_INVALID` → `app/schema.py:37`
- `CONFIG_STATE_IO_ERROR` → `app/schema.py:39`
- `CONFIG_STATE_MISSING` → `app/schema.py:36`
- `CONFIG_STATE_OK` → `app/schema.py:35`
- `ConfigError` → `app/errors.py:59`
- `ContentTabMixin` → `app/ui/tabs/content.py:25`
- `ContentTabMixin._tab_content` → `app/ui/tabs/content.py:28`
- `default_jobs` → `app/batch.py:43`
- `DEFAULT_TEMPLATE` → `app/config.py:49`
- `delete_preset` → `app/config.py:339`、`app/presets.py:172`
- `ErrorCallback` → `app/batch.py:40`
- `ErrorCode` → `app/errors.py:12`
- `ExifFrameError` → `app/errors.py:31`
- `ExifFrameError.__init__` → `app/errors.py:41`
- `ExifFrameError.__str__` → `app/errors.py:50`
- `ExifInfo` → `app/exif_reader.py:93`
- `ExifInfo.aperture` → `app/exif_reader.py:112`
- `ExifInfo.aperture_text` → `app/exif_reader.py:164`
- `ExifInfo.artist` → `app/exif_reader.py:123`
- `ExifInfo.as_dict` → `app/exif_reader.py:230`
- `ExifInfo.camera` → `app/exif_reader.py:137`
- `ExifInfo.copyright_` → `app/exif_reader.py:124`
- `ExifInfo.date_text` → `app/exif_reader.py:217`
- `ExifInfo.datetime_text` → `app/exif_reader.py:213`
- `ExifInfo.dt` → `app/exif_reader.py:122`
- `ExifInfo.error` → `app/exif_reader.py:97`
- `ExifInfo.ev` → `app/exif_reader.py:115`
- `ExifInfo.ev_text` → `app/exif_reader.py:194`
- `ExifInfo.exposure_program` → `app/exif_reader.py:120`
- `ExifInfo.exposure_triangle` → `app/exif_reader.py:225`
- `ExifInfo.filename` → `app/exif_reader.py:95`
- `ExifInfo.flash` → `app/exif_reader.py:117`
- `ExifInfo.focal` → `app/exif_reader.py:110`
- `ExifInfo.focal35_text` → `app/exif_reader.py:188`
- `ExifInfo.focal_35` → `app/exif_reader.py:111`
- `ExifInfo.focal_text` → `app/exif_reader.py:180`
- `ExifInfo.focus_mode` → `app/exif_reader.py:119`
- `ExifInfo.gps` → `app/exif_reader.py:127`
- `ExifInfo.gps_alt` → `app/exif_reader.py:128`
- `ExifInfo.gps_short` → `app/exif_reader.py:207`
- `ExifInfo.gps_text` → `app/exif_reader.py:200`
- `ExifInfo.gps_time` → `app/exif_reader.py:129`
- `ExifInfo.height` → `app/exif_reader.py:100`
- `ExifInfo.iso` → `app/exif_reader.py:114`
- `ExifInfo.iso_short` → `app/exif_reader.py:160`
- `ExifInfo.iso_text` → `app/exif_reader.py:156`
- `ExifInfo.lens` → `app/exif_reader.py:106`
- `ExifInfo.lens_make` → `app/exif_reader.py:108`
- `ExifInfo.lens_spec` → `app/exif_reader.py:107`
- `ExifInfo.lens_text` → `app/exif_reader.py:149`
- `ExifInfo.location` → `app/exif_reader.py:130`
- `ExifInfo.make` → `app/exif_reader.py:104`
- `ExifInfo.megapixels` → `app/exif_reader.py:102`
- `ExifInfo.metering` → `app/exif_reader.py:116`
- `ExifInfo.model` → `app/exif_reader.py:105`
- `ExifInfo.ok` → `app/exif_reader.py:96`
- `ExifInfo.orientation` → `app/exif_reader.py:101`
- `ExifInfo.path` → `app/exif_reader.py:94`
- `ExifInfo.shutter` → `app/exif_reader.py:113`
- `ExifInfo.shutter_nounit` → `app/exif_reader.py:176`
- `ExifInfo.shutter_text` → `app/exif_reader.py:172`
- `ExifInfo.software` → `app/exif_reader.py:125`
- `ExifInfo.tags` → `app/exif_reader.py:132`
- `ExifInfo.time_text` → `app/exif_reader.py:221`
- `ExifInfo.white_balance` → `app/exif_reader.py:118`
- `ExifInfo.width` → `app/exif_reader.py:99`
- `ExifTabMixin` → `app/ui/tabs/exif.py:7`
- `ExifTabMixin._tab_exif` → `app/ui/tabs/exif.py:10`
- `export_many` → `app/batch.py:227`
- `export_one` → `app/batch.py:168`
- `export_preset_file` → `app/presets.py:196`
- `EXPORT_QUALITY` → `app/image_loader.py:51`
- `ExportError` → `app/errors.py:71`
- `ExportJob` → `app/batch.py:49`
- `ExportJob.blocked` → `app/batch.py:61`
- `ExportJob.cfg` → `app/batch.py:60`
- `ExportJob.dst` → `app/batch.py:59`
- `ExportJob.in_place` → `app/batch.py:62`
- `ExportJob.index` → `app/batch.py:56`
- `ExportJob.info` → `app/batch.py:58`
- `ExportJob.reason` → `app/batch.py:64`
- `ExportJob.renamed` → `app/batch.py:63`
- `ExportJob.src_path` → `app/batch.py:57`
- `ExportPlan` → `app/batch.py:96`
- `ExportPlan.jobs` → `app/batch.py:97`
- `ExportPlan.total` → `app/batch.py:98`
- `ExportWorker` → `app/ui/workers.py:80`
- `ExportWorker.__init__` → `app/ui/workers.py:84`
- `ExportWorker.cancel` → `app/ui/workers.py:91`
- `ExportWorker.run` → `app/ui/workers.py:94`
- `FILE_FILTER` → `app/ui/theme.py:12`
- `find_font_file` → `app/fonts.py:127`
- `flush` → `app/geocode.py:55`
- `FONT_DIRS` → `app/fonts.py:55`
- `FONT_FAMILIES` → `app/fonts.py:120`
- `frame_content_offset` → `app/renderer.py:219`
- `FrameTabMixin` → `app/ui/tabs/frame.py:24`
- `FrameTabMixin._tab_frame` → `app/ui/tabs/frame.py:27`
- `from_dict` → `app/config.py:203`
- `GeocodeResult` → `app/geocode.py:176`
- `GeocodeResult.__init__` → `app/geocode.py:184`
- `GeocodeResult.__repr__` → `app/geocode.py:195`
- `GeocodeResult.complete` → `app/geocode.py:191`
- `has_cjk` → `app/fonts.py:151`
- `hex_to_rgb` → `app/config.py:134`
- `import_preset_file` → `app/presets.py:180`
- `in_place_warning` → `app/batch.py:87`
- `LAYOUT_PRESETS` → `app/config.py:38`
- `LibraryMixin` → `app/ui/library.py:22`
- `LibraryMixin._add_paths` → `app/ui/library.py:39`
- `LibraryMixin._display_name` → `app/ui/library.py:60`
- `LibraryMixin._fill_exif_table` → `app/ui/library.py:161`
- `LibraryMixin._reindex` → `app/ui/library.py:140`
- `LibraryMixin._start_scan` → `app/ui/library.py:64`
- `LibraryMixin._update_count` → `app/ui/library.py:145`
- `LibraryMixin.add_files` → `app/ui/library.py:25`
- `LibraryMixin.add_folder` → `app/ui/library.py:30`
- `LibraryMixin.clear_files` → `app/ui/library.py:123`
- `LibraryMixin.current_path` → `app/ui/library.py:149`
- `LibraryMixin.on_selection_changed` → `app/ui/library.py:156`
- `LibraryMixin.remove_selected` → `app/ui/library.py:107`
- `LibraryMixin.selected_paths` → `app/ui/library.py:153`
- `list_builtins` → `app/presets.py:227`
- `list_presets` → `app/config.py:323`、`app/presets.py:48`
- `load_app_config` → `app/config.py:241`
- `load_app_config_state` → `app/config.py:249`
- `load_config_state` → `app/schema.py:341`
- `load_json_migrating` → `app/schema.py:308`
- `load_last_config` → `app/config.py:299`
- `load_preset` → `app/config.py:334`、`app/presets.py:58`
- `load_preview_source` → `app/image_loader.py:198`
- `load_render_image` → `app/image_loader.py:176`
- `LruCache` → `app/ui/preview.py:60`
- `LruCache.__contains__` → `app/ui/preview.py:70`
- `LruCache.__getitem__` → `app/ui/preview.py:76`
- `LruCache.__init__` → `app/ui/preview.py:63`
- `LruCache.__iter__` → `app/ui/preview.py:73`
- `LruCache.__len__` → `app/ui/preview.py:67`
- `LruCache.__setitem__` → `app/ui/preview.py:81`
- `LruCache.clear` → `app/ui/preview.py:105`
- `LruCache.get` → `app/ui/preview.py:87`
- `LruCache.items` → `app/ui/preview.py:102`
- `LruCache.keys` → `app/ui/preview.py:99`
- `LruCache.pop` → `app/ui/preview.py:96`
- `LruCache.put` → `app/ui/preview.py:93`
- `main` → `main.py:161`
- `MainWindow` → `app/ui/main_window.py:77`
- `MainWindow.__init__` → `app/ui/main_window.py:79`
- `MainWindow._add_preset_group` → `app/ui/main_window.py:345`
- `MainWindow._apply_theme` → `app/ui/main_window.py:313`
- `MainWindow._build_body` → `app/ui/main_window.py:171`
- `MainWindow._build_statusbar` → `app/ui/main_window.py:261`
- `MainWindow._build_toolbar` → `app/ui/main_window.py:121`
- `MainWindow._cancel_export` → `app/ui/main_window.py:677`
- `MainWindow._config_backup_reset` → `app/ui/main_window.py:728`
- `MainWindow._config_save_as` → `app/ui/main_window.py:711`
- `MainWindow._delete_preset` → `app/ui/main_window.py:506`
- `MainWindow._do_export` → `app/ui/main_window.py:582`
- `MainWindow._export_preset_dialog` → `app/ui/main_window.py:546`
- `MainWindow._export_summary` → `app/ui/main_window.py:655`
- `MainWindow._import_preset_dialog` → `app/ui/main_window.py:521`
- `MainWindow._insert_placeholder` → `app/ui/main_window.py:354`
- `MainWindow._on_config_changed` → `app/ui/main_window.py:394`
- `MainWindow._on_jobs_changed` → `app/ui/main_window.py:306`
- `MainWindow._on_layout_preset` → `app/ui/main_window.py:360`
- `MainWindow._on_mode_changed` → `app/ui/main_window.py:377`
- `MainWindow._on_preset_selected` → `app/ui/main_window.py:409`
- `MainWindow._on_theme_changed` → `app/ui/main_window.py:323`
- `MainWindow._on_zoom_changed` → `app/ui/main_window.py:399`
- `MainWindow._open_in_explorer` → `app/ui/main_window.py:683`
- `MainWindow._persist_config` → `app/ui/main_window.py:769`
- `MainWindow._pick_outdir` → `app/ui/main_window.py:402`
- `MainWindow._refresh_preset_combo` → `app/ui/main_window.py:326`
- `MainWindow._rename_preset` → `app/ui/main_window.py:479`
- `MainWindow._save_preset_dialog` → `app/ui/main_window.py:445`
- `MainWindow._select_preset_name` → `app/ui/main_window.py:438`
- `MainWindow._sync_config_state` → `app/ui/main_window.py:696`
- `MainWindow._sync_widgets_from_config` → `app/ui/main_window.py:293`
- `MainWindow._update_enabled_state` → `app/ui/main_window.py:568`
- `MainWindow._update_mode_visibility` → `app/ui/main_window.py:372`
- `MainWindow.closeEvent` → `app/ui/main_window.py:753`
- `MainWindow.dragEnterEvent` → `app/ui/main_window.py:783`
- `MainWindow.dropEvent` → `app/ui/main_window.py:787`
- `MainWindow.export_all` → `app/ui/main_window.py:572`
- `MainWindow.export_selected` → `app/ui/main_window.py:575`
- `MAKE_ALIAS` → `app/exif_reader.py:49`
- `MAX_ZOOM` → `app/ui/preview_state.py:10`
- `migrate_config_dict` → `app/schema.py:182`
- `migrate_preset_dict` → `app/schema.py:217`
- `MigrationError` → `app/errors.py:67`
- `MIN_ZOOM` → `app/ui/preview_state.py:9`
- `NICE_DENOMS` → `app/exif_reader.py:84`
- `NORMAL_EXT` → `app/exif_reader.py:43`
- `normalize_path` → `app/renderer.py:557`
- `normalize_ui_dict` → `app/schema.py:156`
- `normalize_watermark` → `app/schema.py:142`
- `output_path_for` → `app/renderer.py:574`
- `OutputTabMixin` → `app/ui/tabs/output.py:21`
- `OutputTabMixin._tab_output` → `app/ui/tabs/output.py:24`
- `PathAllocator` → `app/batch.py:101`
- `PathAllocator.__init__` → `app/batch.py:114`
- `PathAllocator.allocate` → `app/batch.py:119`
- `PathAllocator.allocate_for` → `app/batch.py:123`
- `pil_to_pixmap` → `app/ui/widgets.py:19`
- `pil_to_qimage` → `app/ui/widgets.py:12`
- `PLACEHOLDERS` → `app/exif_reader.py:848`
- `plan_exports` → `app/batch.py:154`
- `PORTABLE` → `app/paths.py:74`
- `prepare_preview_source` → `app/image_loader.py:185`
- `PRESET_DIR` → `app/paths.py:75`
- `PresetError` → `app/errors.py:63`
- `PREVIEW_MAX_EDGE` → `app/image_loader.py:47`
- `PREVIEW_QUALITY` → `app/image_loader.py:49`
- `PreviewMixin` → `app/ui/preview.py:359`
- `PreviewMixin._fit_preview` → `app/ui/preview.py:431`
- `PreviewMixin._get_source` → `app/ui/preview.py:365`
- `PreviewMixin._show_pixmap` → `app/ui/preview.py:427`
- `PreviewMixin._source_key` → `app/ui/preview.py:362`
- `PreviewMixin.forget_source` → `app/ui/preview.py:434`
- `PreviewMixin.refresh_preview` → `app/ui/preview.py:381`
- `PreviewState` → `app/ui/preview_state.py:19`
- `PreviewState.compare` → `app/ui/preview_state.py:23`
- `PreviewState.fit` → `app/ui/preview_state.py:24`
- `PreviewState.fit_to_window` → `app/ui/preview_state.py:43`
- `PreviewState.set_compare` → `app/ui/preview_state.py:38`
- `PreviewState.set_zoom` → `app/ui/preview_state.py:26`
- `PreviewState.zoom` → `app/ui/preview_state.py:22`
- `PreviewState.zoom_by` → `app/ui/preview_state.py:32`
- `PreviewView` → `app/ui/preview.py:138`
- `PreviewView.__init__` → `app/ui/preview.py:143`
- `PreviewView._apply_zoom` → `app/ui/preview.py:285`
- `PreviewView._make_items` → `app/ui/preview.py:185`
- `PreviewView._remove_text` → `app/ui/preview.py:195`
- `PreviewView.apply_theme` → `app/ui/preview.py:172`
- `PreviewView.clear_images` → `app/ui/preview.py:232`
- `PreviewView.drawBackground` → `app/ui/preview.py:179`
- `PreviewView.fit_to_window` → `app/ui/preview.py:297`
- `PreviewView.mouseMoveEvent` → `app/ui/preview.py:333`
- `PreviewView.mousePressEvent` → `app/ui/preview.py:325`
- `PreviewView.mouseReleaseEvent` → `app/ui/preview.py:347`
- `PreviewView.resizeEvent` → `app/ui/preview.py:308`
- `PreviewView.set_compare` → `app/ui/preview.py:265`
- `PreviewView.set_images` → `app/ui/preview.py:200`
- `PreviewView.set_rendered` → `app/ui/preview.py:219`
- `PreviewView.set_zoom` → `app/ui/preview.py:280`
- `PreviewView.show_message` → `app/ui/preview.py:245`
- `PreviewView.wheelEvent` → `app/ui/preview.py:313`
- `PreviewView.zoom_in` → `app/ui/preview.py:291`
- `PreviewView.zoom_out` → `app/ui/preview.py:294`
- `ProgressCallback` → `app/batch.py:38`
- `QSS` → `app/ui/theme.py:191`
- `RAW_EXT` → `app/image_loader.py:36`
- `read_exif` → `app/exif_reader.py:435`
- `read_json_file` → `app/schema.py:287`
- `read_source_exif_bytes` → `app/renderer.py:642`
- `read_source_meta` → `app/renderer.py:631`
- `rename_preset` → `app/presets.py:139`
- `render` → `app/renderer.py:313`
- `render_preview` → `app/renderer.py:548`
- `render_template` → `app/config.py:180`
- `rendered_cache_key` → `app/ui/preview.py:55`
- `resize_for_output` → `app/renderer.py:537`
- `resolve_family_for_text` → `app/fonts.py:155`
- `resolve_many` → `app/geocode.py:200`
- `resolve_template_line` → `app/config.py:154`
- `reverse` → `app/geocode.py:114`
- `ROOT` → `main.py:13`
- `run` → `app/ui/main_window.py:802`
- `same_path` → `app/renderer.py:569`
- `sanitize_name` → `app/presets.py:22`
- `save_app_config` → `app/config.py:263`
- `save_image` → `app/renderer.py:590`
- `save_last_config` → `app/config.py:307`
- `save_preset` → `app/config.py:328`、`app/presets.py:132`
- `scale_config` → `app/renderer.py:203`
- `scan_folder` → `app/exif_reader.py:886`
- `ScanWorker` → `app/ui/workers.py:19`
- `ScanWorker.__init__` → `app/ui/workers.py:25`
- `ScanWorker._thumb` → `app/ui/workers.py:45`
- `ScanWorker.cancel` → `app/ui/workers.py:30`
- `ScanWorker.run` → `app/ui/workers.py:33`
- `SCHEMA_VERSION` → `app/schema.py:31`
- `source_cache_key` → `app/ui/preview.py:40`
- `source_conflict_message` → `app/batch.py:78`
- `split_watermark_fields` → `app/schema.py:115`
- `state_for_error` → `app/schema.py:91`
- `SUPPORTED_EXT` → `app/exif_reader.py:46`
- `TextTabMixin` → `app/ui/tabs/text.py:24`
- `TextTabMixin._tab_text` → `app/ui/tabs/text.py:27`
- `THEME_NAMES` → `app/ui/theme.py:15`
- `theme_tokens` → `app/ui/theme.py:80`
- `to_dict` → `app/config.py:199`
- `TOKENS` → `app/ui/theme.py:18`
- `UA` → `app/geocode.py:18`
- `ui_defaults` → `app/schema.py:150`
- `UiSettings` → `app/config.py:115`
- `UiSettings.export_jobs` → `app/config.py:119`
- `UiSettings.theme` → `app/config.py:118`
- `unique_path` → `app/batch.py:149`
- `validate_preset_data` → `app/presets.py:75`
- `WatermarkConfig` → `app/config.py:55`
- `WatermarkConfig.border_bottom_extra_px` → `app/config.py:69`
- `WatermarkConfig.border_color` → `app/config.py:70`
- `WatermarkConfig.border_px` → `app/config.py:68`
- `WatermarkConfig.datetime_format` → `app/config.py:59`
- `WatermarkConfig.fallback_filename` → `app/config.py:63`
- `WatermarkConfig.font_family` → `app/config.py:79`
- `WatermarkConfig.font_size_px` → `app/config.py:81`
- `WatermarkConfig.hide_empty_lines` → `app/config.py:62`
- `WatermarkConfig.inner_line` → `app/config.py:71`
- `WatermarkConfig.inner_line_color` → `app/config.py:72`
- `WatermarkConfig.inner_line_width` → `app/config.py:73`
- `WatermarkConfig.jpeg_quality` → `app/config.py:105`
- `WatermarkConfig.keep_exif` → `app/config.py:107`
- `WatermarkConfig.line_spacing` → `app/config.py:86`
- `WatermarkConfig.location_override` → `app/config.py:60`
- `WatermarkConfig.max_long_edge` → `app/config.py:106`
- `WatermarkConfig.mode` → `app/config.py:67`
- `WatermarkConfig.out_dir` → `app/config.py:102`
- `WatermarkConfig.out_format` → `app/config.py:104`
- `WatermarkConfig.outer_line` → `app/config.py:74`
- `WatermarkConfig.outer_line_color` → `app/config.py:75`
- `WatermarkConfig.overlay_bg` → `app/config.py:95`
- `WatermarkConfig.overlay_bg_alpha` → `app/config.py:97`
- `WatermarkConfig.overlay_bg_color` → `app/config.py:96`
- `WatermarkConfig.overlay_margin_ratio` → `app/config.py:94`
- `WatermarkConfig.overlay_pos` → `app/config.py:93`
- `WatermarkConfig.overwrite` → `app/config.py:108`
- `WatermarkConfig.parse_location_online` → `app/config.py:111`
- `WatermarkConfig.rounded` → `app/config.py:98`
- `WatermarkConfig.segment_sep` → `app/config.py:58`
- `WatermarkConfig.shadow` → `app/config.py:99`
- `WatermarkConfig.stack` → `app/config.py:61`
- `WatermarkConfig.suffix` → `app/config.py:103`
- `WatermarkConfig.template` → `app/config.py:57`
- `WatermarkConfig.text_align` → `app/config.py:87`
- `WatermarkConfig.text_color` → `app/config.py:78`
- `WatermarkConfig.text_opacity` → `app/config.py:89`
- `WatermarkConfig.text_padding_ratio` → `app/config.py:90`
- `WatermarkConfig.title_bold` → `app/config.py:83`
- `WatermarkConfig.title_font_family` → `app/config.py:80`
- `WatermarkConfig.title_lines` → `app/config.py:64`
- `WatermarkConfig.title_scale` → `app/config.py:82`
- `WatermarkConfig.tracking_body` → `app/config.py:85`
- `WatermarkConfig.tracking_title` → `app/config.py:84`
- `WatermarkConfig.two_col_align` → `app/config.py:88`
