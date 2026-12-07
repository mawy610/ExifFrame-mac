# ExifFrame 重构与优化 · 架构设计（02-architecture）

- **版本：** 1.0
- **日期：** 2026-11-27
- **状态：** 待评审（实现前）
- **上游：** [项目简报 00-brief](00-brief.md)、[需求规格 01-requirements](01-requirements.md)
- **范围声明：** 本文档只做设计决策，不写业务代码；所有设计点标注需求编号（REQ-xxx）。开发实现以本文档为契约。

---

## 1. 概述与架构原则

ExifFrame 当前是「GUI + CLI 双入口，串行批处理」的单进程桌面应用。本次重构在不改变成片像素、不增加运行时三方依赖的前提下，达成四个目标：**模块拆分**（gui.py ≤400 行）、**并行导出**（标准库并发 + 确定性输出）、**预设管理增强**（导入/导出/重命名/覆盖，schema 版本化）、**预览交互 + 主题**（缩放/平移/对比滑块/深浅主题）。

五条架构原则（每条都对应验收红线）：

1. **核心与 Qt 解耦**（REQ-002）：`app/batch.py`、`app/config.py`、`app/presets.py`、`app/schema.py`、`app/renderer.py`、`app/exif_reader.py`、`app/geocode.py`、`app/errors.py` 全部**不得** `import PySide6`。Qt 只出现在 `app/gui.py` 与 `app/ui/` 包内，作为纯适配层。
2. **调度确定性 > 调度速度**（REQ-007/009）：输出路径在派发前按输入顺序一次性规划；并发只改变「谁先算完」，不改变「每张图写到哪个路径、写什么内容」。
3. **单次解码→渲染→单次有损编码，永不因并发/主题改变**（REQ-004/017）：质量红线是硬约束，任何性能优化不得绕过。
4. **持久化数据可恢复、不可静默破坏**（REQ-003/023/024）：所有 JSON 读写先校验、再写临时文件、再原子替换；迁移前留备份；非法/未来版本只读拒绝。
5. **兼容优先、以旧字段名承载新能力**（REQ-001/002/013/020）：`MainWindow`/`run`/`QSS`/`ExportWorker` 的导入路径与既有 `tools/smoke_gui.py`、`tools/screenshot_gui.py`、`tools/self_test.py` 的依赖属性名全部保留。

---

## 2. 环境与工具链

| 项 | 现状事实 | 结论 |
|---|---|---|
| 解释器 | 项目内 `.venv`，Python 3.12（arm64 macOS） | 目标平台，`.venv/bin/python` 为开发解释器 |
| 运行时依赖 | pillow>=10.3、exifread>=3.0、requests>=2.28、piexif>=1.1.3、PySide6-Essentials>=6.6 | **不新增**（REQ 硬约束） |
| 可选依赖 | pillow-heif（HEIC）、rawpy（RAW）、pyinstaller（打包） | 保留可选；测试对缺库用例 `skip` 而非失败（REQ-019/021） |
| 并发 | 无 | 标准库 `concurrent.futures.ThreadPoolExecutor`（REQ-005） |
| 测试框架 | **pytest 未安装**（本会话以文件系统 glob 核实 `.venv/lib/python3.12/site-packages/pytest/` 不存在；会话内无法执行解释器进一步确认） | **双 runner 方案**：测试一律用 `unittest.TestCase` 编写，保证 `python -m unittest` 与 `python -m pytest` 都可跑；新增 `requirements-dev.txt` 列 `pytest>=8.0`（可选，仅开发） |

**双 runner 理由**：仓库当前无 pytest、无 tests/，且 macOS 无显示器 CI 需离线跑测试。用标准库 `unittest` 做唯一事实来源，pytest 作为可选的、更友好的收集器（pytest 原生兼容 `unittest.TestCase`）。这样 `requirements-dev.txt` 里 pytest 是否安装都不阻塞验收（REQ-019 的 `python -m pytest -q` 在装有 pytest 时同样通过）。

---

## 3. 现状评估（问题清单）

按「对本次目标的影响」排序：

| # | 位置 | 问题 | 影响的需求 | 后果 |
|---|---|---|---|---|
| P1 | `app/batch.py` | `export_many` 串行；`export_one` 内部决定输出路径（`unique_path` 依赖 `os.path.exists`，有竞态） | REQ-005/007/009 | 并发下同名会互相覆盖；输出归属不可确定 |
| P2 | `app/geocode.py` | 模块级 dict + 每次 `cache_put` 整文件重写，锁外 `_save`，无原子写 | REQ-002/003 | 并发丢更新/写坏 JSON |
| P3 | `app/renderer.py` | `_load_font` 用 `@lru_cache` 缓存 `ImageFont.FreeTypeFont`（可变对象） | REQ-005/007 | 多线程共享绘制线程不安全 |
| P4 | `app/gui.py` | 1517 行单文件；QSS 写死深色；预览 QLabel 无缩放/平移/对比；Binder 用字符串属性名 | REQ-001/014–017 | 无法维护、无新交互 |
| P5 | `app/config.py` | 运行时目录/字体表/WatermarkConfig/模板/预设持久化混在一个 487 行文件 | REQ-001/002 | 职责不清，Qt 解耦与迁移难落地 |
| P6 | `config.json` + `presets/*.json` | 根层平铺、无 schema 版本、无原子写、无备份 | REQ-023/024 | 无演进能力、损坏不可恢复 |
| P7 | `app/exif_reader.py`（954 行） | EXIF 解析与图像解码/16 位线性映射混在一起 | REQ-002/004 | 解码逻辑无法被渲染/批处理干净复用 |
| P8 | README | Windows `.bat` 为默认入口；testdata 数量写 8 实为 9；`dist/.venv` 混入源码树叙述 | REQ-025/026 | 文档与仓库不符 |

---

## 4. 目标模块结构

### 4.1 完整文件树 + 职责 + 行数预算

```
exif-frame/                    # 源码仓库根（交付 .app 在 ../Applications/ExifFrame-mac/dist）
├── main.py                     # 入口：CLI 参数解析 + 双入口分发（≤260 行，改造）
├── requirements.txt            # 运行时依赖（不变）
├── requirements-dev.txt        # 【新增】开发依赖：pytest>=8.0（可选）
├── config.json                 # 运行期用户配置（v1，自动生成/迁移，不入源码）
├── presets/                    # 运行期预设（v1，迁移自旧格式）
├── app/
│   ├── __init__.py             # __version__、__all__（不变）
│   ├── errors.py               # 【新增】异常体系 + 错误码（≤90 行）
│   ├── paths.py                # 【新增】运行时目录（APP_DIR/PRESET_DIR/CONFIG_PATH/CACHE_DIR/PORTABLE/_base_dir）（≤90 行）
│   ├── fonts.py                # 【新增】字体表 FONT_FAMILIES/find_font_file/has_cjk/resolve_family_for_text（≤140 行）
│   ├── schema.py               # 【新增】schema 常量 + 迁移器 + 原子写 + 备份（≤260 行）
│   ├── config.py               # 【改造】WatermarkConfig + UiSettings + AppConfig + 模板渲染 + 配置持久化（≤380 行）
│   ├── presets.py              # 【新增】预设管理 API（list/load/save/rename/delete/import/export/校验/名称消毒）（≤220 行）
│   ├── image_loader.py         # 【新增】load_render_image/_deep_to_8bit/prepare_preview_source（≤130 行）
│   ├── exif_reader.py          # 【改造】ExifInfo + read_exif + build_fields + PLACEHOLDERS（≤650 行，解码委托 image_loader）
│   ├── renderer.py             # 【改造】render/render_preview/scale_config/output_path_for/save_image/read_source_meta + 字体线程安全 + frame_content_offset（≤620 行）
│   ├── batch.py                # 【改造】任务规划 + 并行调度 + 取消/进度（≤280 行）
│   ├── geocode.py              # 【改造】线程安全缓存 + 原子写 + 速率限制（≤170 行）
│   ├── gui.py                  # 【改造为兼容 shim】re-export MainWindow/run/ExportWorker/ScanWorker/QSS（≤40 行，满足 ≤400）
│   └── ui/                     # 【新增包】真正 GUI 实现（Qt 仅允许在此处）
│       ├── __init__.py         # 包导出（≤20 行）
│       ├── main_window.py      # MainWindow 组装 + 状态协调 + 预设管理工具栏 action（保存/重命名/删除/导入/导出）（现状 674 行）
│       ├── binder.py           # 类型化 Binder（≤110 行）
│       ├── workers.py          # ScanWorker + ExportWorker（≤140 行）
│       ├── preview.py          # PreviewView(QGraphicsView) + PreviewState + LruCache（≤340 行）
│       ├── theme.py            # 主题令牌 + build_qss + QSS 常量（≤200 行）
│       ├── toolbar.py          # 工具栏 + 状态栏（≤180 行）
│       └── tabs/
│           ├── __init__.py     # （≤20 行）
│           ├── content.py      # 内容页签（≤200 行）
│           ├── frame.py        # 画框/叠加页签（≤200 行）
│           ├── text.py         # 文字页签（≤180 行）
│           ├── output.py       # 输出页签（≤160 行）
│           └── exif.py         # EXIF 详情页签（≤140 行）
├── tests/                      # 【新增】unittest 测试集（见 §9）
├── tools/
│   ├── run_tests.py            # 【新增】一键自检（跑 unittest/pytest + 4 个旧入口）
│   ├── bench_export.py         # 【新增】jobs=1/4 基准 + 环境报告 + RSS 代理指标
│   ├── bench_startup.py        # 【新增】GUI 冷启动 5 次中位数
│   └── （既有 tools/*.py 全部保留，不改行为）
├── docs/                       # 00-brief / 01-requirements / 02-architecture（本）/ 03-impl-notes(可选)
├── testdata/                   # 9 张样片（01..09，不动）
├── assets/                     # 图标等（保留）
└── ExifFrame-mac.spec          # PyInstaller spec（保留，仅确认）
```

**行数合规**：`app/gui.py` 为 shim 25 行（REQ-001 约束，达标）；`app/ui/main_window.py` 现状 674 行（超原内部预算 400，REQ-001 未约束该文件，见 §14 R11）；其余**新增**文件均 ≤600；改造文件（config/exif_reader/renderer/batch/geocode）均为既有文件、职责单一化后收缩，未触发「新文件 ≤600」约束。`exif_reader.py` 保留 ~650 行是「EXIF 归一化」这一单一职责的必然体量，超出 600 需在评审中说明（已在 §9 说明其为既有文件、非新增）。

### 4.2 依赖规则（编译期单向）

```
main.py ──▶ app.{gui,config,presets,exif_reader,batch,errors}
app/gui.py ──▶ app/ui/*
app/ui/* ──▶ app.{config,presets,batch,exif_reader,renderer,geocode,errors,image_loader}
app/batch.py ──▶ app.{renderer,exif_reader,geocode,errors,paths}
app/renderer.py ──▶ app.{config,exif_reader,image_loader,fonts,errors}
app/exif_reader.py ──▶ app.{image_loader,errors}
app/presets.py ──▶ app.{schema,config,errors,paths}
app/config.py ──▶ app.{schema,fonts,paths,errors}
app/geocode.py ──▶ app.{paths,errors}
app/schema.py ──▶ app.errors
app/errors.py ──▶ (无内部依赖)
```

**禁止方向**：`app/ui/*` 不可被 `app/batch.py`/`app/renderer.py`/`app/config.py` 等核心层 import；核心层绝无 `PySide6`。`tools/` 脚本可 import 任何层（测试/工具不受限），但不得被 `app/` import。

### 4.3 兼容性锚点（必须保持的既有符号）

`app/gui.py` 继续对外暴露：`MainWindow`、`run`、`ExportWorker`、`ScanWorker`、`QSS`、`ColorButton`、`pil_to_qimage`、`pil_to_pixmap`、`Binder`。

`MainWindow` 必须保留下列 `tools/smoke_gui.py` / `tools/self_test.py` 直接使用的属性/方法（拆分时不得改名）：`cfg, bind, infos, paths, scan_worker, export_worker, listw, tabs, exif_table, te_template, cb_mode, gb_frame, gb_overlay, preset_combo, btn_cancel, _preview_cache, _preview_pix, _show_original, refresh_preview(), _fit_preview(), _get_source(path), _add_paths(paths), _refresh_preset_combo(), _on_preset_selected(), closeEvent(), dragEnterEvent(), dropEvent()`。

**搬迁符号兼容（硬规则）**：任何从 `app/config.py` 搬到 `app/fonts.py`/`app/paths.py` 的公共名（`FONT_FAMILIES`、`FONT_DIRS`、`find_font_file`、`has_cjk`、`resolve_family_for_text`、`hex_to_rgb`、`APP_DIR`、`PRESET_DIR`、`CONFIG_PATH`、`CACHE_DIR` 等）必须在 `config.py` 保留**同名 re-export**；从 `app/exif_reader.py` 搬到 `app/image_loader.py` 的 `load_render_image`、`_deep_to_8bit`、`prepare_preview_source` 必须在 `exif_reader.py` 保留同名 re-export；`app/gui.py` 除本节既有清单外继续 re-export `pil_to_qimage`/`pil_to_pixmap`/`ColorButton`/`Binder`。验收：`grep -rn "from app\.\(config\|exif_reader\|gui\) import" main.py tools/ app/` 命中的每个名字都必须仍可导入。

---

## 5. 核心契约（API 签名、数据结构、错误模型）

### 5.1 错误模型 `app/errors.py`

```python
from typing import Optional, Dict

class ErrorCode:
    BAD_JSON        = "bad_json"          # JSON 解析失败
    BAD_ENCODING    = "bad_encoding"      # 非 UTF-8
    BAD_TYPE        = "bad_type"          # 字段类型错误
    BAD_VALUE       = "bad_value"         # 值域非法
    UNKNOWN_FIELD   = "unknown_field"     # 未知字段（保留进 x_legacy，不视为错误）
    FUTURE_SCHEMA   = "future_schema"     # schema_version 高于当前
    NAME_CONFLICT   = "name_conflict"     # 预设名冲突
    NAME_INVALID    = "name_invalid"      # 名称含分隔符/控制字符/路径穿越
    PATH_ESCAPE     = "path_escape"       # 导入/导出路径越界
    DECODE_FAILED   = "decode_failed"     # 单张解码失败
    RENDER_FAILED   = "render_failed"     # 渲染失败
    WRITE_FAILED    = "write_failed"      # 写文件失败
    CANCELLED       = "cancelled"         # 用户取消（非失败）
    IO_ERROR        = "io_error"

class ExifFrameError(Exception):
    """统一基类。"""
    def __init__(self, code: str, message: str,
                 path: Optional[str] = None,
                 field: Optional[str] = None,
                 detail: Optional[Dict] = None): ...
    # __str__ 输出人类可读中文：f"{code}: {message}" + (f"（{path}）" if path) + (f" 字段={field}" if field)

class ConfigError(ExifFrameError):   pass   # 配置/预设校验、版本、编码
class PresetError(ExifFrameError):   pass   # 预设名称冲突、路径穿越、导入失败
class MigrationError(ExifFrameError): pass  # 迁移失败（保证原字节不变）
class ExportError(ExifFrameError):   pass   # 单张导出失败（path=源路径）
class CancelledError(ExifFrameError): pass  # 取消（不被计入 failed）
```

**契约（REQ-003）**：单张失败（解码/渲染/保存）一律转成 `ExportError(path=源路径, message=原因)`，`str(err)` 进入失败列表，不中止其他任务。配置/预设损坏抛 `ConfigError`/`PresetError`，调用方打印可读信息且**不改源文件**。

### 5.2 配置模型 `app/config.py`

```python
from dataclasses import dataclass, field, asdict
from typing import Dict, Any, Optional

@dataclass
class WatermarkConfig: ...   # 45 个字段，名字/类型/默认值全部保持不变（见 00-brief/现状）

@dataclass
class UiSettings:
    theme: str = "light"                 # "light" | "dark"（REQ-017，默认浅色）
    export_jobs: int = field(default_factory=lambda: max(1, os.cpu_count() or 1))  # REQ-005

@dataclass
class AppConfig:
    schema_version: int = 1
    watermark: WatermarkConfig = field(default_factory=WatermarkConfig)
    ui: UiSettings = field(default_factory=UiSettings)
    x_legacy: Dict[str, Any] = field(default_factory=dict)   # 未知字段保留区（REQ-023）

# 兼容旧入口（保持签名与语义）
def load_last_config() -> WatermarkConfig            # = load_app_config().watermark
def save_last_config(cfg: WatermarkConfig) -> None   # 只更新 watermark 部分，原子写
def load_app_config() -> AppConfig                   # 读 + 迁移 + 校验
def save_app_config(ac: AppConfig) -> None           # 原子写 v1

# 既有纯函数不变：to_dict / from_dict / render_template / resolve_template_line
# 字体相关委托 app/fonts.py；目录相关委托 app/paths.py
```

**并发度默认值唯一来源**：核心 `batch.default_jobs() = max(1, os.cpu_count() or 1)`；`export_many(jobs=None)` 内部调用 `default_jobs()`。GUI 在 `MainWindow`/`ExportWorker` 构造时显式传 `ui.export_jobs`；CLI 传 `--jobs`，未传则留 `None`（由 `default_jobs()` 兜底）。

### 5.3 批处理契约 `app/batch.py`

```python
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Sequence, Tuple

ProgressCallback = Callable[[int, int, str, str], None]  # (done, total, path, msg)——保持旧 4 参
CancelCallback   = Callable[[], bool]                    # 返回 True 表示请求取消
ErrorCallback    = Callable[[str, str], None]            # (src_path, error_message)

def default_jobs() -> int:
    """并发度唯一默认来源：max(1, os.cpu_count() or 1)。REQ-005/006。"""

@dataclass(frozen=True)
class ExportJob:
    """派发前规划好的单个任务。frozen 保证并发下不可变。"""
    index: int               # 输入序号（稳定归属，REQ-007）
    src_path: str
    info: ExifInfo           # 冻结引用（geocode 预解析后不再变更）
    dst: str                 # 派发前确定的输出路径（含 overwrite/unique 编号，REQ-009）
    cfg: WatermarkConfig     # 渲染用配置副本（任务私有，绝不被其他任务改写）

@dataclass
class ExportPlan:
    jobs: List[ExportJob]
    total: int

class PathAllocator:
    """并发安全的输出路径分配（先占式，无 os.path.exists 竞态）。"""
    def __init__(self, overwrite: bool) -> None: ...
    def allocate(self, dst: str) -> str:
        """overwrite=True → 原样返回 dst；否则若 dst 未被保留且磁盘不存在则登记；
        冲突则 dst_1、dst_2……（沿用现有编号语义）直到空闲并登记。"""

def plan_exports(infos: Sequence[ExifInfo], cfg: WatermarkConfig) -> ExportPlan:
    """REQ-007/009 核心：派发前按输入顺序一次性规划全部 dst。
    纯函数 + 磁盘只读检查（exists）+ 内存保留集合，无副作用、不写文件。"""

def export_one(info: ExifInfo, cfg: WatermarkConfig,
               resolve_geo: bool = False, *,
               should_cancel: Optional[CancelCallback] = None) -> Tuple[bool, str, str]:
    """返回 (成功, 输出路径, 错误信息)。save 前检查 should_cancel，命中则
    返回 (False, dst, "cancelled") 且不写盘（REQ-008）；正常路径「写临时文件后 os.replace」原子输出。"""

def export_many(
    infos: Sequence[ExifInfo],
    cfg: WatermarkConfig,
    on_progress: Optional[ProgressCallback] = None,
    should_cancel: Optional[CancelCallback] = None,
    on_error: Optional[ErrorCallback] = None,
    *,
    jobs: Optional[int] = None,          # 新增，keyword-only；None→default_jobs()（REQ-005/006）
    resolve_geo: bool = False,           # 新增，keyword-only；控制在线地名
) -> Dict[str, object]:
    """返回字典（兼容 res.get(...)），键固定：
    {
      "total": int,                       # = plan.total（稳定）
      "ok": int,
      "failed": List[Tuple[str, str]],    # [(源路径, str(ExportError))]（形状不变）
      "outputs": List[str],
      "seconds": float,
      "cancelled": bool,                  # 新增（REQ-008）
      "unprocessed": int,                 # 新增：未派发/未完成项数（REQ-008）
    }
    jobs 解析：jobs = max(1, min(jobs if jobs is not None else default_jobs(), total))。
    """
```

**向后兼容说明**：`export_many(infos, cfg, on_progress=on_prog)`、`export_many(infos, cfg, on_prog, should_cancel, on_error)` 两种既有调用（main.py 与 ExportWorker 旧体）都继续工作——新参数全部 `keyword-only` 追加在末尾。`on_progress` 语义精确为：`done` = 已结束项数（成功+失败），**单调不减**；`total` = `plan.total`，**派发后恒定**；`path`/`msg` 为刚结束项。

### 5.4 预设管理契约 `app/presets.py`

```python
from typing import List, Optional
from app.config import WatermarkConfig

def sanitize_name(name: str) -> str:
    """拒绝空名、路径分隔符(/\）、控制字符（ord<32）、'..' 路径穿越；
    允许中文/空格/Unicode。违规抛 PresetError(NAME_INVALID / PATH_ESCAPE)。REQ-012。"""

def validate_preset_data(data: dict, source: str) -> dict:
    """校验 UTF-8/JSON/schema/类型/值域/必需字段；返回规范化 dict。
    未来版本 → PresetError(FUTURE_SCHEMA)；坏结构 → PresetError(BAD_TYPE/BAD_VALUE)。REQ-010。"""

def list_presets() -> List[str]                     # sorted、去 .json（保持既有签名）
def load_preset(name: str) -> WatermarkConfig       # 自动迁移旧格式（REQ-024）
def save_preset(name: str, cfg: WatermarkConfig, overwrite: bool = False) -> str
    # overwrite=False 且重名 → PresetError(NAME_CONFLICT)；成功返回路径。REQ-012/013。
def rename_preset(old: str, new: str) -> str        # 目标被占用 → PresetError(NAME_CONFLICT)。REQ-012/013。
def delete_preset(name: str) -> None
def import_preset_file(path: str, name: Optional[str] = None, overwrite: bool = False) -> str
    # 读→validate→（name 或 JSON 内 name）→save；失败无副作用。REQ-010/011。
def export_preset_file(name: str, path: str) -> str
    # 导出含 schema_version/name/watermark 的 UTF-8 缩进 JSON，不含主题/并发/绝对路径。REQ-011。
```

`app/config.py` 保留 `save_preset/load_preset/list_presets/delete_preset` 作为**转发**到 `app/presets.py` 的兼容别名（smoke_gui 直接 `from app.config import save_preset`）。

### 5.5 地理编码契约 `app/geocode.py`

```python
def reverse(lat: float, lon: float, timeout: float = 8.0,
            respect_ratelimit: bool = True) -> str     # 签名不变
def resolve_many(coords: Sequence[Tuple[float, float]],
                 on_progress=None) -> Dict[Tuple[float,float], str]  # 单线程、顺序、受速率限制
def cache_lookup(lat: float, lon: float) -> Optional[str]
def cache_put(lat: float, lon: float, name: str) -> None
```

改造点（REQ-002/003）：`_mem` 用 `threading.RLock` 保护；`cache_put` 不再每次全量写盘，改为标记 dirty，由 `resolve_many` 结束时（或进程退出时）一次性**原子写**（temp + `os.replace`）；速率限制 `1.1s` 间隔由锁保护，串行请求。

---

## 6. 并行导出设计（含时序）

### 6.1 线程池 vs 进程池（决策 + 理由）

**决策：`concurrent.futures.ThreadPoolExecutor`。**

| 维度 | 线程池（选定） | 进程池（否决） |
|---|---|---|
| PyInstaller 冻结 + macOS spawn | 无影响 | `multiprocessing` 在 PyInstaller bootloader 下需 `freeze_support()` 且 spawn 会重新 import 主模块，bundled 资源/`__main__` 处理脆弱 |
| 启动成本 | 微秒级 | spawn 每进程重新初始化解释器 + Pillow/PySide6，秒级 |
| 内存 | 共享进程，解码图像在工作线程内释放 | 每进程复制解释器与 C 库；RAW/HEIC 解码库可能非 fork 安全 |
| 任务序列化 | 无需 | ExifInfo/Image 需可 pickle，成本与坑点增加 |
| Pillow 释放 GIL | JPEG 解码/编码、LANCZOS 缩放、FreeType 光栅化的 C 段释放 GIL | 同样收益但多进程开销吃掉 |
| 字体线程安全 | 需处理（见 §6.4，用 thread-local 解决） | 天然隔离 |

**被否掉的其他备选**：`asyncio`（对阻塞型 C 解码无收益且需重写管线，否决）；手写 `Thread` 管理（`ThreadPoolExecutor` 已提供有界提交/`wait`/`cancel_futures`，重复造轮子，否决）。**风险**：渲染纯 Python 段（`ImageDraw.text` 布局）持 GIL，可能使 jobs>核数时吞吐不达预期——由 REQ-022 基准在批次 1 就验证，若 `jobs=4 ≤ jobs=1×70%` 不达标则单独评估进程池（见 §13 风险 R5）。

### 6.2 输出路径确定性（REQ-007/009）

`plan_exports` 在派发前、单线程内完成：

```
for info in infos（按输入顺序）:
    dst = renderer.output_path_for(info.path, cfg)      # 与串行完全同一函数
    dst = allocator.allocate(dst)                        # overwrite 语义 + 唯一编号
    job = ExportJob(index=i, src_path=info.path, info=info, dst=dst, cfg=copy(cfg))
```

`PathAllocator` 内部维护「本次已分配」集合，`allocate` 优先查内存集合、再查磁盘 `os.path.exists`；一旦分配即登记。**因此 jobs=1 与 jobs=N 的 `dst` 集合与归属完全一致**，且两次独立运行因都做磁盘检查而不会覆盖既有文件（REQ-009「重复运行不破坏已有文件」）。显式 `overwrite=True` 时不编号、不检查，直接覆盖（沿用旧语义）。

### 6.3 有界派发、取消 2 秒、进度单调（REQ-005/008）

```
plan = plan_exports(infos, cfg)
if resolve_geo and cfg.parse_location_online:
    geocode.resolve_many(所有含 GPS 且无 location 的坐标)   # 单线程预解析，写回 info.location
jobs = max(1, min(jobs if jobs is not None else default_jobs(), total))
executor = ThreadPoolExecutor(max_workers=jobs)
pending = {}            # future -> job
# 有界派发：在飞数恒 ≤ jobs（每完成一个才补派一个）
for j in plan.jobs[:jobs]: submit(j)
done = 0; cancelled = False
while done < total:
    if should_cancel and should_cancel():
        cancelled = True
        break                                       # 停止派发（不再 submit）
    (finished,) = wait(pending, return_when=FIRST_COMPLETED)
    for f in finished:
        record_result(f); done += 1
        on_progress(done, total, job.src_path, msg)  # 单线程调用，单调
    if not cancelled and 还有未派发:
        submit(next job)                              # 补位，保持 ≤ jobs
# 取消命中：停止派发；取消未启动 Future；有界等待在飞任务 ≤2s
if cancelled:
    executor.shutdown(wait=False, cancel_futures=True)   # 未启动项不运行，不 join
    wait(pending, timeout=2.0)                           # 最多等 2 秒，到点直接返回
    return {..., "cancelled": True, "unprocessed": total - done}
executor.shutdown(wait=True)
```

**要点**：
- **进度单调**：`on_progress` 只在调度循环这一条线程里被调用，`done` 只增不减，`total` 恒定。
- **取消 2 秒**：`should_cancel` 在每次循环顶 + 每次 `FIRST_COMPLETED` 醒来时轮询；命中后立即停止 submit，`executor.shutdown(wait=False, cancel_futures=True)` 取消未启动项，再 `wait(pending, timeout=2.0)` 最多等 2 秒即返回（`cancelled=True`、`unprocessed=total-done`）。在飞任务在返回后自然收尾；因 `export_one(should_cancel=...)` 在 save 前检查、命中即返回 `(False, dst, "cancelled")` 不写盘，返回后不会再有新文件写入。这类「save 前取消」项计入 `unprocessed` 而非 `failed`。
- **有界内存**：在飞任务数 ≤ jobs，每个 worker 一次只持有一张解码图；`export_one` 返回即释放（`finally: out.close()` + 局部引用出栈）。未保留整批解码像素（REQ-005/022）。

### 6.4 字体/字形缓存线程安全（REQ-005/007）

- `_load_font`：**移除 `@lru_cache`，改 thread-local**。每个工作线程首次调用时创建自己的 `dict` 缓存 `(path, size, bold_variation) -> ImageFont.FreeTypeFont`。同一线程内复用，跨线程零共享。代价：N 线程各持一套字体对象（约 10 个 × 几十 KB，可忽略）。
- `_has_glyph`：**保留 `@lru_cache`**。它返回不可变 `bool`，且 `functools.lru_cache` 自带锁；并发 miss 至多多算一次，结果安全。
- **取舍**：thread-local 优于「每任务独立加载」（每次 `render` 都 `truetype()` 解析字体文件，预览/批量延迟不可接受），优于「共享缓存 + 互斥锁」（锁只保护了取对象，共享的可变 FreeTypeFont 被并发 draw 仍不安全）。
- 预览主线程独立使用自己的 thread-local 缓存，与导出线程互不干扰。

### 6.5 geocode 并发策略（REQ-002/005）

**决策：批内导出时不并发 geocode；改为派发前的单线程预解析**（§6.3）。理由：
1. 网络 + 速率限制（1.1s/次）本就是串行瓶颈，多线程无收益且易触限。
2. 预解析把 `info.location` 的写回收敛到单线程，避免并发写 `ExifInfo` 的竞态。
3. 缓存写入从「每次 cache_put 全量重写」改为「dirty 标记 + 结束一次性原子写」，消除锁外重写损坏。

### 6.6 Qt 回调跨线程安全（REQ-008）

`ExportWorker` 改造：

```python
# app/ui/workers.py
class ExportWorker(QThread):
    progress = Signal(int, int, str, str)      # 信号名/参数保持
    done = Signal(object)                       # 发射 dict（兼容 res.get(...)）
    def __init__(self, infos, cfg, jobs: Optional[int] = None,
                 resolve_geo: bool = False): ...
    def cancel(self) -> None: self._cancel = True   # 普通 bool，GIL 原子读写
    def run(self) -> None:
        result = batch.export_many(
            self._infos, self._cfg,
            on_progress=lambda d, t, p, m: self.progress.emit(d, t, p, m),
            should_cancel=lambda: self._cancel,
            jobs=self._jobs, resolve_geo=self._resolve_geo)
        self.done.emit(result)
```

**跨线程规则**：`progress.emit` 发生在工作线程，Qt 对跨线程 signal→slot 自动走 `QueuedConnection`，GUI 槽函数（更新 `QProgressBar`、`status_label`、`btn_cancel`）在主线程执行——**绝不**在 worker 线程直接改控件。`done.emit(result)` 同理。因此无需自建锁 + 主线程 marshal；文档约束「GUI 控件只允许在主线程槽中修改」。

---

## 7. 配置/预设 schema v1 与迁移（REQ-023/024）

### 7.1 JSON 结构

**`config.json`（v1）**：

```json
{
  "schema_version": 1,
  "watermark": {
    "template": "{camera} | {lens}\n{aperture} · {shutter} · {iso} · {focal} | {datetime}\n{location}",
    "mode": "frame",
    "border_color": "#FFFFFF",
    "jpeg_quality": 94,
    "keep_exif": true,
    "...其余 41 个 WatermarkConfig 字段原样..."
  },
  "ui": { "theme": "light", "export_jobs": 8 },
  "x_legacy": {}
}
```

**`presets/银河暗框.json`（v1，迁移后）**：

```json
{
  "schema_version": 1,
  "name": "银河暗框",
  "watermark": {
    "template": "{camera} | {lens}\n{aperture} · {stack} · {iso} · {focal} | {datetime}\n{location}",
    "border_color": "#0B0B0D",
    "inner_line": true,
    "inner_line_color": "#3A4048",
    "...其余 43 个 WatermarkConfig 字段原样..."
  },
  "x_legacy": {}
}
```

### 7.2 迁移契约 `app/schema.py`

```python
SCHEMA_VERSION = 1

def migrate_config_dict(data: dict, source: str) -> dict:
    """schema 0（根层平铺 WatermarkConfig，无 schema_version）→ 1：
    已知字段移入 watermark（原值），其余移入 x_legacy，补 ui 缺省。
    source 用于错误信息。"""

def migrate_preset_dict(data: dict, source: str, fallback_name: str) -> dict:
    """schema 0 → 1：已知字段移入 watermark，name=fallback_name（取文件名，去 .json），
    其余移入 x_legacy。"""

def atomic_write_json(path: str, data: dict) -> None:
    """json.dumps(ensure_ascii=False, indent=2) → 写 path+'.tmp' → os.replace。
    任何异常保留原文件。"""

def backup_file(path: str) -> Optional[str]:
    """若 path+'.pre-v1.bak' 不存在，复制一份。仅首次迁移调用。返回备份路径或 None。"""

def load_json_migrating(path: str, kind: str) -> dict:
    """读(UTF-8)→json.loads→(校验版本)→逐级迁移→原子写回→返回 v1 dict。
    异常映射：
      解码/解析失败 → ConfigError(BAD_ENCODING/BAD_JSON)
      schema_version > SCHEMA_VERSION → ConfigError(FUTURE_SCHEMA)（不写、不改源）
      迁移失败 → MigrationError（不写、不改源）
    幂等：已是 v1 直接返回，不重复迁移。"""
```

**迁移规则（REQ-023/024）**：
- 逐级：当前只有 0→1；未来 1→2 时 `migrate_*_dict` 内部按 `while schema_version < SCHEMA_VERSION` 循环，每级只做增量。
- 未知字段：**原样保留进 `x_legacy`**，运行期不读取，供后续迁移使用；不丢弃（REQ-023）。
- 备份：每个文件**最多保留最近一份**迁移前备份 `*.pre-v1.bak`（不累计多份，REQ 开放问题 4 默认）。
- 损坏/未来版本：只读拒绝、不改源文件字节（REQ-010/023）。
- 真实 fixture：测试直接用仓库 `config.json` 与 `presets/银河暗框.json`（§9）。

---

## 8. GUI 拆分与预览/主题

### 8.1 预览控件方案（决策）

**决策：`QGraphicsView` + `QGraphicsScene`。** 被否方案与理由：

| 方案 | 否决理由 |
|---|---|
| QLabel + QScrollArea（现状） | 缩放/平移要手写 scale/translate + 边界 clamp，对比滑块需自绘分割，resizeEvent 反复重缩放 |
| 自定义 QWidget + paintEvent | 代码量最大，重造缩放/平移/边界/命中测试，只为微优化不划算 |
| **QGraphicsView（选定）** | 内置变换矩阵（scale/translate）、`fitInView`、场景边界、鼠标/滚轮事件、`QGraphicsPixmapItem` 两个图层天然承载「原图↔成片」分割裁剪 |

**状态机（`app/ui/preview.py`）**：

```python
class PreviewState:           # 纯数据，headless 可测（REQ-014/015）；与 app/ui/preview_state.py 一致
    zoom: float = 1.0         # 10%..800%，闭区间
    compare: float = 0.5      # 对比滑块 0..1
    fit: bool = True          # True=适应窗口（随窗口 resize 自动贴合）

class PreviewView(QGraphicsView):
    def set_images(self, original: Optional[QImage], rendered: Optional[QImage],
                   content_offset: Tuple[int,int]) -> None   # 两个 pixmap item
    def fit_to_window(self) -> None       # 重置 zoom=1.0, fit=True
    def zoom_in(self) / zoom_out(self)    # 1.25× 步进，clamp [0.1, 8.0]
    def wheelEvent(self, e)               # 滚轮缩放（不碰任何配置控件，REQ-014）
    def mousePressEvent/mouseMoveEvent    # 拖动平移由 QGraphicsView 的 QScrollBar 承载（REQ-015）
    def resizeEvent(self, e)              # fit=True 时重新 fitInView
    def set_compare(self, frac: float)    # 滑块驱动左右裁剪（写 self.state.compare）
```

**缩放/平移/边界/适应窗口要点**（REQ-014/015）：
- 缩放用 `self.scale(f, f)` 作用于视图变换；`zoom` 字段同步 clamp 到 `[0.10, 8.00]` 区间，含边界值。
- 平移由 QGraphicsView 内置 `QScrollBar` 承载（无 `offset` 字段）；边界由滚动范围天然 clamp，保证图像不会整体被拖出视野。
- `fit_to_window` 用 `fitInView(scene_items_bounding_rect, KeepAspectRatio)`，并重置 `zoom=1.0`（视图内部用真实缩放因子，`PreviewState.zoom` 存「相对原始像素」的用户可读比例）。

**原图↔成片共享变换 + 画框留白对齐（REQ-016）**：
- 同一场景、同一视图变换下放两个 `QGraphicsPixmapItem`：`item_rendered`（成片）与 `item_original`（原图）。
- 对比分割由 `set_compare(frac)` 控制：给 `item_original` 和 `item_rendered` 分别设置裁剪（`setClipPath` 或 item 的 bounding 裁剪）——左半显示原图、右半显示成片；滑块拖动只改 `frac`。
- **留白对齐关键**：frame 模式成片 = 四周留白 + 照片内容。原图 item 必须摆放在「成片内照片内容左上角」处。新增纯函数：

```python
# app/renderer.py
def frame_content_offset(cfg: WatermarkConfig, src_size: Tuple[int,int],
                         k: float = 1.0) -> Tuple[int, int]:
    """frame 模式返回照片内容在成片画布中的左上角偏移（= 左/上边框，k 为预览缩放系数）；
    overlay 模式返回 (0,0)；rounded/shadow 的扩边按实际补偿。REQ-016。"""
```

预览时 `item_original.setPos(*frame_content_offset(cfg, src_size, k))`，保证两侧照片内容区域逐像素对齐。`frame_content_offset` 是纯函数，headless 直接测。

### 8.2 预览缓存键与失效（REQ-018）

```python
# app/ui/preview.py
def cfg_fingerprint(cfg: WatermarkConfig) -> str:
    return hashlib.sha1(json.dumps(to_dict(cfg), sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    # 仅 watermark 字段；不含 theme/ui（主题不影响像素）

def source_cache_key(path: str, max_edge: int) -> str:
    st = os.stat(path)
    return f"{path}|{st.st_mtime_ns}|{st.st_size}|{max_edge}"

def rendered_cache_key(source_key: str, cfg_fp: str) -> str:
    return f"{source_key}|{cfg_fp}"
```

- **两级 LRU**：`SourceLru(max=4)`（源解码图，key=source_cache_key，mtime/size 变更即失效）与 `RenderedLru(max=4)`（成片，key=rendered_cache_key）。容量上限硬编码，超出逐出最旧（REQ-018「容量上限」）。
- **失效规则**：水印配置变化 → `cfg_fp` 变化 → 成片重渲染、源图复用；切换照片 → path 变化 → 两侧都换；主题切换 → 不触碰任何图像缓存（只重设 QSS）；模式切换（frame/overlay）→ cfg 变化 → 重渲染。
- **对比滑块两侧一致性**：原图与成片来自同一 `source_key`，且 `frame_content_offset` 用同一 `cfg`，保证两侧不因缓存失配（REQ-018）。

### 8.3 主题令牌与 QSS（REQ-017）

```python
# app/ui/theme.py
THEME_NAMES = ("light", "dark")

TOKENS = {
    "light": {"bg": "#F5F5F7", "panel": "#FFFFFF", "text": "#1A1A1A",
              "muted": "#6B7280", "accent": "#3B82F6", "border": "#D8D8DC",
              "selection": "#DDEAFB", "hover": "#ECECF0"},
    "dark":  {"bg": "#1E1E22", "panel": "#2A2A30", "text": "#E6E6E6",
              "muted": "#9CA3AF", "accent": "#5AA0FF", "border": "#3A3A42",
              "selection": "#33415C", "hover": "#33333B"},
}

_QSS_TEMPLATE = """QMainWindow{{background:{bg};}} QWidget{{color:{text};}} ..."""

def build_qss(theme: str) -> str:   # 令牌替换生成 QSS
QSS: str = build_qss("light")       # 模块级默认常量，供 smoke_gui/screenshot_gui 兼容
```

- **切换即时生效 + 持久化**：`MainWindow._apply_theme(name)` 调 `app.setStyleSheet(build_qss(name))` 并 `self.ui.theme = name`；关闭时随 `AppConfig` 原子写回 `ui.theme`（REQ-017 重启恢复）。
- **默认浅色**（REQ-017 明示）。QSS 只作用于 Qt 控件样式，与 PIL 渲染路径完全隔离，**不改变导出像素**（REQ-017 验收）。
- 主题令牌是**编译期 Python 常量 + 模板替换**，不引入 Qt 的动态 QSS 变量/资源文件，避免打包后资源路径问题。

### 8.4 GUI 拆分后的 MainWindow 职责边界

`app/ui/main_window.py` 只做：组装 toolbar/tabs/preview/statusbar、持有 `AppConfig`、连接信号、暴露兼容属性（§4.3）。**预设管理不建独立对话框**：保存/重命名/删除/导入/导出以 `MainWindow` 工具栏 action 实现（调用 `app/presets.py` API + 名称冲突确认流），导入/导出 action 由 dev-b8 补全。页签构建分别落在 `app/ui/tabs/*.py`，每个 `_tab_xxx` 返回 `QWidget` 并回填 MainWindow 上的控件引用（保持 `te_template`/`cb_mode` 等属性名不变）。`Binder` 从字符串属性名改为**显式字段映射**（`bind.register(widget, lambda get/set)` 或 dataclass 字段名），消除字符串拼写脆弱性，但 `push()/pull()/connect_all()` 对外签名不变。

---

## 9. 测试架构（REQ-019/020/021）

### 9.1 目录结构

```
tests/
├── __init__.py                # 置 QT_QPA_PLATFORM=offscreen（unittest 无 conftest 也能跑）
├── test_config_migration.py   # REQ-023：旧 config.json fixture 迁移/幂等/损坏/未来版/原子性
├── test_preset_migration.py   # REQ-024：presets/银河暗框.json fixture
├── test_presets_api.py        # REQ-010~013：CRUD/导入导出/往返/冲突/路径穿越/中文名
├── test_batch_parallel.py     # REQ-005~009：像素一致/取消/进度单调/冲突命名
├── test_render_quality.py     # REQ-004/021：ICC/EXIF/4:4:4/16 位/9 样片
├── test_preview_state.py      # REQ-014~016/018：缩放边界/平移 clamp/对比对齐/缓存键
├── test_theme.py              # REQ-017：build_qss/令牌/持久化/像素不变
├── test_cli.py                # REQ-006/013：--jobs/预设命令/退出码
└── test_gui_smoke.py          # REQ-001/020：离屏 MainWindow 构造/bind 往返（Qt 依赖，skip 于无 Qt）
```

**测试文件归属批次**（测试在实现它的批次创建，不在最后一次性补）：`test_config_migration.py`/`test_preset_migration.py`/`test_presets_api.py` → B0；`test_batch_parallel.py` → B1；`test_cli.py` → B2；`test_gui_smoke.py` → B3；`test_preview_state.py` → B4；`test_theme.py` → B5；`test_render_quality.py` → B6。

### 9.2 双 runner 与写法约束

- 所有测试类继承 `unittest.TestCase`，用 `setUpClass`/`setUp`/`assertXxx`，**不依赖 pytest 专属 fixture/装饰器**。
- 运行：`python -m unittest discover -s tests -v`（无 pytest 时）或 `python -m pytest -q tests`（装了 pytest 时，pytest 原生收集 unittest 类）。
- `tests/__init__.py` 顶部 `os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")`，保证 import 顺序无关。
- 可选依赖 skip：`@unittest.skipUnless(HEIF_OK, "pillow-heif 未安装")`、`@unittest.skipUnless(RAWPY_OK, "rawpy 未安装")`，复用 `app/exif_reader.py` 的 `HEIF_OK/RAWPY_OK` 判定（REQ-021「区分依赖不可用与程序回归」）。

### 9.3 关键测试方法

- **串并行像素一致（REQ-007）**：临时目录跑 `export_many(infos, cfg, jobs=1)` 与 `jobs=4`，`Image.open().getdata()` 逐像素比较 + `info["icc_profile"]` 字节 + `read_exif` 关键字段（camera/lens/iso/gps）逐一断言；用 9 张样片其中 4 张 JPEG 作固定集。
- **并发同名（REQ-009）**：构造 8 个 `info.path` 不同的任务但 `output_path_for` 目标同名，`jobs=8` 未覆盖 → 断言产出 8 个不同路径、内容对应；重复运行不破坏；`overwrite=True` 时按覆盖语义。
- **取消（REQ-008）**：`should_cancel` 在 `on_progress(done==1)` 时返回 True；断言 2 秒内 `export_many` 返回、`cancelled=True`、`unprocessed>0`、`ok+len(failed) == done`、无新文件开始（记录 on_progress 调用序列，`path` 去重计数 ≤ 已结束项）。
- **迁移（REQ-023/024）**：把仓库 `config.json` / `presets/银河暗框.json` 原始字节复制到 tmp，`load_app_config()`/`load_preset()` 后断言 45 字段逐项相等、文件已升 v1、`*.pre-v1.bak` 存在、二次载入幂等；截断 JSON / 非 UTF-8 / `schema_version: 99` → 抛异常且源文件字节 `==` 原始字节。
- **9 样片回归（REQ-021）**：遍历 `testdata/01..09`，`read_exif` + `render` + `export_one`；16 位样片断言输出亮度均值 20–250（防全白）；无 EXIF 样片断言文件名回退；缺 GPS 断言不触发 `requests`（monkeypatch 计数）。

### 9.4 一键自检 `tools/run_tests.py`

```
顺序执行，任一非零即失败汇总：
1) 若 .venv 或系统有 pytest → [python, -m, pytest, -q, tests]
   否则 → [python, -m, unittest, discover, -s, tests, -v]
2) python main.py --selftest
3) python tools/verify_render.py
4) python tools/smoke_gui.py        # ≥26 项
5) python tools/check_output_quality.py
退出码：全 0 → 0；否则 1，并打印失败项名。
```

**requirements-dev.txt**：仅 `pytest>=8.0`（注释注明「可选：unittest 双跑；不影响运行时安装」）。**不进** `requirements.txt`。

---

## 10. 性能与基准（REQ-022）

### 10.1 基准脚本 `tools/bench_export.py`

```
用法:
  python tools/bench_export.py --jobs 1 4 --samples testdata --repeat 3 --out testoutput/bench
行为:
  - 固定 8 张样片（testdata/01..08；HEIC/DNG 缺解码器时自动降为可用子集并在报告中注明）
  - 对每个 jobs 值跑 --repeat 次（默认 3），每次用独立隔离输出目录
  - 记录: os.cpu_count()、每张样片尺寸/格式、jobs、每次墙钟秒数、中位数
  - 关闭 geocode（parse_location_online=False）
  - 输出 JSON 报告 testoutput/bench/report.json + 可读 Markdown 汇总
  判定: ≥4 核且全为本地 JPEG 时 jobs=4 中位数 ≤ jobs=1 中位数×70%（不达标打印分解：
        decode 时间 / render 时间 / save 时间，分别统计）
```

### 10.2 内存有界性验证

`bench_export.py` 用 `resource.getrusage(resource.RUSAGE_SELF).ru_maxrss`（macOS 为字节）在导出前后采样；断言「8 张样片 jobs=4 的峰值 RSS」与「倍增输入到 32 张」不呈线性无界增长（REQ-022 代理指标）。同时在 `test_batch_parallel.py` 中断言在飞任务数恒 ≤ jobs（通过 `ThreadPoolExecutor._work_queue` 与 `_threads` 检查，或派发计数插桩）。

### 10.3 启动时间对比 `tools/bench_startup.py`

```
方法: 离屏启动 GUI（QT_QPA_PLATFORM=offscreen），QTimer.singleShot(0, app.quit) 于窗口 show 后退出；
      同一解释器冷启动 5 次取中位数；对比重构前基线（首跑基线用当前代码记录一次）。
输出: 5 次时间 + 中位数 + 相对基线比例；>10% 回归即告警（REQ-022）。
```

### 10.4 可复现命令汇总

```bash
.venv/bin/python tools/run_tests.py
.venv/bin/python tools/bench_export.py --jobs 1 --repeat 3
.venv/bin/python tools/bench_export.py --jobs 4 --repeat 3
.venv/bin/python tools/bench_startup.py
```

---

## 11. 安全与兼容

- **路径安全（REQ-012）**：只对「预设名 → 文件路径」做消毒与目录约束——`sanitize_name` 拒绝 `/`、`\`、`..`、绝对路径、控制字符，预设写入一律经 `os.path.join(PRESET_DIR, name + ".json")` 且 name 已消毒。`--preset-import FILE` 的源路径与 `--preset-export --file FILE` 的目标路径是用户显式选择的文件位置，允许任意可读写路径，**不限制在 PRESET_DIR 内**。
- **原子写覆盖所有持久化**：`config.json`、`presets/*.json`、`cache/gps_cache.json` 全走 temp + `os.replace`。
- **不执行代码**：JSON 只用 `json.loads` 解析为数据，无 `eval`/`pickle`/`yaml`。
- **依赖不扩散**：并发只用标准库；pytest 仅开发依赖。
- **冻结路径（REQ-026）**：`app/paths.py` 是 APP_DIR/PRESET_DIR/CONFIG_PATH/CACHE_DIR 的**唯一**来源；`build_mac.py` 的 `seed_user_dir()` 与 `self_test.py` 目录读写检查都改为 import `paths.py`，杜绝打包后路径不一致。
- **输出原子性（REQ-008）**：`export_one` 保存改为「写 `dst + '.tmp-<pid>-<tid>'` → `os.replace`」，避免取消/崩溃留下半文件。

---

## 12. 实施计划（7 个可独立验证批次）

> 仓库无 git 元数据（brief §六）。**每个批次开工前先对将改动文件做一次快照**（`tar`/`cp -a` 到 `testoutput/snapshots/` 或自建 git），回滚 = 恢复快照。迁移产生的 `.bak` 独立于代码回滚。

| 批次 | 改动文件 | 验收命令（全部通过才算完成） | 依赖 | 回滚点 |
|---|---|---|---|---|
| **B0 地基** | 新增 errors/paths/fonts/image_loader/schema/presets + `tests/test_config_migration.py`、`tests/test_preset_migration.py`、`tests/test_presets_api.py`；改造 config/exif_reader/geocode（缓存原子写） | `python -m unittest tests/test_config_migration.py tests/test_preset_migration.py tests/test_presets_api.py -v`；`python main.py --selftest`；`python tools/verify_render.py` | — | 快照恢复 config/exif_reader/geocode |
| **B1 并行核心** | 改造 batch（plan_exports/PathAllocator/export_many 并行/原子输出）+ `tests/test_batch_parallel.py`；geocode 预解析接线 | `python -m unittest tests/test_batch_parallel.py -v`；`python tools/check_output_quality.py` | B0 | 快照恢复 batch |
| **B2 CLI** | 改 main.py：`--jobs`、`--preset-import/--export/--rename/--save [--force]`（保留 `--presets`）+ `tests/test_cli.py` | `python -m unittest tests/test_cli.py -v`；`python main.py --help`；`python main.py <dir> --jobs 1/2` | B0,B1 | 快照恢复 main.py |
| **B3 GUI 拆分** | 新增 app/ui/* 全部 + `tests/test_gui_smoke.py`；gui.py 改 shim | `wc -l app/gui.py`（≤400）；`QT_QPA_PLATFORM=offscreen python tools/smoke_gui.py`（≥26 项全过）；`python tools/screenshot_gui.py` | B0,B1 | 快照恢复 gui.py + 删 app/ui/ |
| **B4 预览交互** | 改 app/ui/preview.py（QGraphicsView/对比滑块/缓存键）+ `tests/test_preview_state.py`；renderer 加 frame_content_offset | `python -m unittest tests/test_preview_state.py -v`；人工：滚轮缩放/平移/滑块对齐 | B3 | 快照恢复 preview.py |
| **B5 主题** | 改 app/ui/theme.py + main_window 接入 + ui.theme 持久化 + `tests/test_theme.py` | `python -m unittest tests/test_theme.py -v`；`python tools/screenshot_gui.py`（浅/深各一） | B3 | 快照恢复 theme.py |
| **B6 测试+基准收口** | 新增 `tests/test_render_quality.py`、`tools/run_tests.py`、`tools/bench_export.py`、`tools/bench_startup.py`、`requirements-dev.txt` | `python tools/run_tests.py` 全绿；`python tools/bench_export.py --jobs 1 4` 出报告 | B1–B5 | 删新增 tests/tools 文件 |
| **B7 文档** | 改 README（§12.1）、docs 产物 | 人工核验 REQ-025/026 清单；`ls` 确认所有声称脚本存在 | B6 | 快照恢复 README |

**批次间依赖链**：B0 → B1 → B2；B0 → B3 → {B4, B5}；B1 → B6；B6 → B7。

### 12.1 README 改写章节清单（REQ-025/026）

| 章节 | 改动 |
|---|---|
| 一、快速开始 | 改为 macOS 优先：`.venv/bin/python main.py`、`python3 tools/build_mac.py --dmg`、`open dist/ExifFrame.app`；删除「双击 `启动 ExifFrame.bat`」为默认；把 `.bat`、`tools/build_exe.py`、`make_portable_package.py` 明确标注为 **Windows 专用**、非 macOS 入口 |
| 六、命令行 | 补 `--jobs N`、`--preset-import/--export/--rename/--save [--force]`；示例路径从 `D:\photos` 改为 macOS 路径 |
| 八、项目结构 | 更新为拆分后 `app/` + `app/ui/` + `tests/` + `docs/`；移除 `启动 ExifFrame.bat 等` 与 `bat_src/` 作为现役入口（标历史/Windows）；testdata 数量 8→9 |
| 九、部署 | macOS 段落提到「macOS 打包产物 `dist/ExifFrame.app`、`dist/ExifFrame-1.0.0-macOS-arm64.dmg`」与 `tools/make_mac_bundle.py`；Windows 段落标为「Windows 机器上执行，本轮不做 macOS 验证」 |
| 十、FAQ | 「想换字体」中 `C:\Windows\Fonts` 改为 macOS `/System/Library/Fonts` 与 `app/fonts.py` |

### 12.2 docs/ 产物清单

| 文件 | 状态 |
|---|---|
| `docs/00-brief.md`、`docs/01-requirements.md` | 已有 |
| `docs/02-architecture.md` | 本文件 |
| `docs/03-impl-notes.md` | 可选：字段→JSON 映射全表、迁移决策记录 |
| `docs/04-benchmark-report.md` | 可选：B6 跑出的基准报告落点 |

---

## 13. 需求映射表（REQ-001..026）

| REQ | 落点模块/文件 | 主要测试 | 批次 |
|---|---|---|---|
| 001 拆分 GUI | `app/gui.py`(shim) + `app/ui/*` | `test_gui_smoke.py`、`smoke_gui.py` | B3 |
| 002 核心解耦复用 | `app/batch|config|presets|schema|renderer|exif_reader|geocode`（无 Qt） | `test_batch_parallel.py`、GUI/CLI 导出对照 | B0,B1 |
| 003 统一错误 | `app/errors.py` | `test_config_migration.py`、坏输入用例 | B0 |
| 004 保持渲染行为 | `app/renderer.py`、`app/exif_reader.py`、`app/image_loader.py` | `verify_render.py`、`check_output_quality.py`、`test_render_quality.py` | B0,B6 |
| 005 并发配置/默认 | `app/config.py`(UiSettings)、`app/batch.py` | `test_batch_parallel.py`、`test_gui_smoke.py` | B1,B3 |
| 006 CLI --jobs | `main.py` | `test_cli.py` | B2 |
| 007 并行像素一致 | `app/batch.py`(plan_exports/frozen cfg)、`app/renderer.py`(thread-local) | `test_batch_parallel.py` 逐像素 | B1 |
| 008 进度/取消/部分结果 | `app/batch.py`、`app/ui/workers.py` | `test_batch_parallel.py` 取消计时 | B1,B3 |
| 009 同名唯一不覆盖 | `app/batch.py`(PathAllocator) | `test_batch_parallel.py` 8 同名压力 | B1 |
| 010 导入严格校验无副作用 | `app/presets.py`(validate_preset_data) | `test_presets_api.py` | B0,B2 |
| 011 导出往返等价 | `app/presets.py`(export/import) | `test_presets_api.py` 45 字段比较 | B0,B2 |
| 012 重命名/覆盖冲突保护 | `app/presets.py`(sanitize_name/save/rename)、`app/ui/main_window.py`（工具栏 action） | `test_presets_api.py`、GUI 确认流 | B0,B3 |
| 013 CLI 预设管理共用规则 | `main.py` + `app/presets.py` | `test_cli.py`、GUI 下拉互通 | B2 |
| 014 预览缩放/快捷键 | `app/ui/preview.py`(PreviewView) | `test_preview_state.py` | B4 |
| 015 拖动平移/边界 | `app/ui/preview.py` | `test_preview_state.py` | B4 |
| 016 对比滑块对齐 | `app/ui/preview.py` + `app/renderer.py`(frame_content_offset) | `test_preview_state.py` 坐标断言 | B4 |
| 017 深浅主题 | `app/ui/theme.py`、`app/config.py`(ui.theme) | `test_theme.py` | B5 |
| 018 预览缓存与一致性 | `app/ui/preview.py`(cache key/LRU) | `test_preview_state.py` 解码计数 | B4 |
| 019 pytest headless | `tests/` 全量（unittest 双跑） | `tools/run_tests.py` | B6 |
| 020 一键自检 + 旧入口 | `tools/run_tests.py` | `tools/run_tests.py` | B6 |
| 021 九张样片回归 | `tests/test_render_quality.py` | 9 样片 + 可选依赖 skip | B6 |
| 022 性能/内存/启动 | `tools/bench_export.py`、`tools/bench_startup.py` | 基准报告 | B6 |
| 023 config schema+迁移 | `app/schema.py`、`app/config.py` | `test_config_migration.py` | B0 |
| 024 preset schema+迁移 | `app/schema.py`、`app/presets.py` | `test_preset_migration.py` | B0 |
| 025 README macOS 一致 | `README.md` | 人工清单 | B7 |
| 026 产物边界/自检说明 | `README.md`、`app/paths.py` | 人工清单 | B7 |

---

## 14. 风险登记

| # | 风险 | 影响 | 概率 | 缓解 | 验证 |
|---|---|---|---|---|---|
| R1 | 字体线程安全：`ImageFont` 跨线程共享绘制崩溃/花字 | 高（导出崩溃） | 中 | `_load_font` 改 thread-local（§6.4） | `test_batch_parallel.py` jobs=4 渲染多张 + 字形回退断言 |
| R2 | Qt 跨线程：worker 直接改控件崩溃/未定义 | 高 | 中 | 只允许 signal→QueuedConnection；`on_progress` 单线程 emit（§6.6） | `smoke_gui.py` 离屏导出 + `test_gui_smoke.py` |
| R3 | 迁移丢配置：未知/旧字段被丢 | 高 | 低 | `x_legacy` 保留 + `*.pre-v1.bak` 备份 + 真实 fixture 测试（§7） | `test_config/preset_migration.py` 45 字段逐项 + 字节不变断言 |
| R4 | 并行像素不一致：scale_config/render 有隐藏共享状态 | 高 | 低 | frozen `ExportJob.cfg` + 每任务私有 cfg + geocode 预解析收拢写回（§6） | `test_batch_parallel.py` jobs=1/4 逐像素 + ICC/EXIF 比较 |
| R5 | 性能不达标：线程因 GIL 达不到 ≤70% | 中 | 中 | B1 即跑基准；不达标先分解 decode/render/save，再评估进程池（记录理由） | `bench_export.py` jobs=1/4 中位数 |
| R6 | 预览内存：两级缓存无界增长 | 中 | 中 | LRU 容量上限（Source 4 + Rendered 4） | `test_preview_state.py` 缓存键/逐出 |
| R7 | 打包后路径：frozen app 找不到字体/预设/缓存 | 中 | 低 | `app/paths.py` 单点来源 + `build_mac.py` seed_user_dir + self_test 字体/目录检查 | `tools/build_mac.py --selftest` |
| R8 | schema 未来版本：新版本文件被旧程序写坏 | 低 | 低 | `schema_version > SCHEMA_VERSION` 只读拒绝、不降级写回 | `test_*_migration.py` future 版本用例 |
| R9 | 取消留下半文件：取消/崩溃时输出损坏 | 中 | 低 | `export_one` 写 temp + `os.replace` 原子输出（§11） | `test_batch_parallel.py` 取消后校验输出目录无 `.tmp-` 且文件可解码 |
| R10 | 兼容锚点回归：拆分后 smoke_gui 属性名破坏 | 高 | 低 | §4.3 兼容锚点清单作为 B3 验收硬指标 | `smoke_gui.py` ≥26 项 + `self_test.py` 图形界面节 |
| R11 | 行数/测试规模现状（收口同步，非新增风险）：`app/ui/main_window.py` 现状 674 行，超 §4.1 内部预算 400；REQ-001 仅约束 `app/gui.py`（现状 25 行，达标） | 低 | —（既定事实） | 承认 main_window 无 REQ 行数上限，内部预算放宽 | tests/ 现有 11 个测试模块、90 个用例（含新补测） |

---

## 15. 开放决策（最多 5 条，给出默认）

1. **CLI 预设参数语法**（REQ-013）：默认采用 `--preset-import FILE [--name NAME] [--force]`、`--preset-export NAME --file FILE`、`--preset-rename OLD NEW`、`--preset-save NAME [--force]`；保留 `--presets` 列表行为不变。
2. **并发数是否设硬上限**（REQ-005/006）：默认**不设**与 CPU 核数绑定的硬上限；用户可设任意正整数，实际 `jobs = max(1, min(设定值, 任务数))`。
3. **取消统计字段**（REQ-008）：默认新增 `cancelled: bool` 与 `unprocessed: int` 两个键；`failed` 只记真实失败，未处理项不计入失败；GUI 显示「已取消」。
4. **迁移备份保留策略**（REQ-023/024）：默认每文件保留最近一份迁移前备份 `*.pre-v1.bak`，正常写走临时文件 + 原子替换，不累计多份历史。
5. **主题是否提供「跟随系统」**（REQ-017）：默认只提供浅/深两种，首次默认浅色，不实现系统跟随。
