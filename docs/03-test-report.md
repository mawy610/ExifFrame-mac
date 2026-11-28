# ExifFrame 验收测试报告

- 报告日期：2026-11-28（Asia/Shanghai）
- 轮次：**第 2 轮**（dev-b8 重测；第 1 轮 78 用例 → 本轮 90 用例）
- 测试者角色：独立验收测试者（只读代码 / 运行命令；唯一写盘为本报告与测试命令自身生成物）
- 结论：**Pass with issues**（26 条 REQ 全部 PASS；无失败项；存在环境限制与非阻塞遗留风险）

---

## 1. 结论（一页摘要）

- **总判定**：Pass with issues
- **用例数**：90 个 unittest 用例，全部通过（`Ran 90 tests ... OK`，退出码 0）
- **通过 / 失败 / 跳过**：90 / 0 / 0（HEIC/RAW 解码依赖已安装，render-quality 无 skip）
- **失败项清单**：**空**（无任何失败用例、无任何命令非零退出码）
- **关键命令退出码表**：

| 命令 | 退出码 | 关键结论 |
|---|---:|---|
| `.venv/bin/python -m compileall -q app tools tests` | 0 | 全量字节码编译通过 |
| `.venv/bin/python -m unittest discover -s tests -v` | 0 | **90 用例全绿**，2.75s；9 张样片全部可解码 |
| `QT_QPA_PLATFORM=offscreen .venv/bin/python tools/smoke_gui.py` | 0 | **30 项**检查全部通过（≥26） |
| `.venv/bin/python main.py --selftest` | 0 | 全部通过，环境正常 |
| `.venv/bin/python tools/verify_render.py` | 0 | 6 排版 + 3 极限情况全部 ok |
| `QT_QPA_PLATFORM=offscreen .venv/bin/python tools/run_tests.py` | 0 | 5 步全部通过，总耗时 19.3s |
| `.venv/bin/python tools/bench_export.py --jobs 1 4 --repeat 3` | 0 | **ratio=0.364** ≤ 0.70，达标 |
| `.venv/bin/python tools/bench_startup.py` | 0 | 中位 295.4ms，较上次 +4.2%，无回归 |

> 本轮 dev-b8 变更点全部通过：GUI 预设导入/导出 action、test_presets_gui.py 新增 8 例、test_preview_state.py 新增 4 例（平移 clamp / LRU 逐出 / mtime 失效）、根 `.gitignore`、requirements.txt Windows 注释清理。

---

## 2. 环境

| 项 | 值 |
|---|---|
| OS / 架构 | macOS（darwin），Apple Silicon（arm64），`os.cpu_count()=18` |
| Python | 3.12.16（`.venv/bin/python`） |
| Pillow | 13.0.0 |
| ExifRead | 3.5.1 |
| piexif | 1.1.3 |
| requests | 2.34.2 |
| PySide6_Essentials | 6.12.0 |
| pillow-heif（可选） | 1.8.1（已安装） |
| rawpy（可选） | 0.28.0（已安装） |
| PyInstaller | 6.22.3（仅打包用） |
| pytest | **未安装**（`No module named pytest`，`run_tests.py` 自动回退 unittest） |
| offscreen | `QT_QPA_PLATFORM=offscreen` 生效（smoke/selftest 均离屏成功） |
| 版本控制 | 仍无 git 仓库；根 `.gitignore` 已新增（16 行，忽略 `.venv/`、`__pycache__/`、`build/`、`dist/`、`*.dmg`、`testoutput/`、`selftest.txt`、`.DS_Store`） |

---

## 3. 逐条验收（覆盖矩阵）

> 优先级：P0 = 001-013, 018-026；P1 = 014-017, 022。结论取值 PASS / PARTIAL / FAIL。

| REQ | 优先级 | 结论 | 证据 | 备注 |
|---|---|---|---|---|
| 001 gui.py ≤400 且 re-export 兼容 | P0 | PASS | `wc -l app/gui.py`=**25** 行；`app/gui.py:1-25` 仅 re-export 11 个名字（`__all__` 11 项）；`app/ui/main_window.py` 674 行承载实现 | 25 ≤ 400 |
| 002 核心无 PySide6 import | P0 | PASS | `grep -rn "PySide6" app/ --include=*.py \| grep -v app/gui.py \| grep -v app/ui/` 无匹配；PySide6 仅出现在 `app/gui.py` 与 `app/ui/`；并发仅用标准库 `app/batch.py`（`concurrent.futures`） | 依赖不扩散 |
| 003 导出异常兜底 | P0 | PASS | `tests/test_export_feedback.py:46-71`（`ExportWorker.run` 在 `export_many` 抛异常时仍发射完整 stats）；`app/batch.py` `export_many` 恒返回 `{total,ok,failed,outputs,seconds,cancelled,unprocessed}` | failed 只记真实失败 |
| 004 渲染行为（9 样片 / 4:4:4 / ICC / EXIF / 16 位线性 / 长边先缩放） | P0 | PASS | `tests/test_render_quality.py`（4 用例）；`tools/verify_render.py` 全绿；`tools/check_output_quality.py`（run_tests 第 5 步）实测 4:4:4、EXIF 完整、16 位亮度 255.0→145.4 不截白 | 真实样片无 ICC，由合成 ICC 分支覆盖 |
| 005 默认并发=CPU 核数 | P0 | PASS | `app/batch.py` `default_jobs()`；`tests/test_theme.py`（`test_default_jobs_from_cpu_count`） | 实测 CPU=18 |
| 006 `--jobs` 正整数校验 | P0 | PASS | `main.py` `_positive_int`；`tests/test_cli.py` | 报错「必须是 ≥1 的整数」 |
| 007 jobs=1/4 逐像素一致 | P0 | PASS | `tests/test_batch_parallel.py:51-85`（`test_jobs_pixel_icc_exif_equivalent`） | 像素/ICC/EXIF 一致 |
| 008 进度单调 / 取消≤2s / cancelled / unprocessed | P0 | PASS | `tests/test_batch_parallel.py:87-121`（`test_cancel_bounded`）；`tests/test_export_feedback.py` | 取消语义与架构 §5.3 一致 |
| 009 同名唯一不覆盖 | P0 | PASS | `tests/test_batch_parallel.py:35-49,123-142`（8 同名源 → 8 唯一输出） | 先占式路径分配 |
| 010 导入无副作用 | P0 | PASS | `tests/test_presets_api.py:223-234`（坏 JSON → 目录不变）；`tests/test_cli.py`；**GUI 新增覆盖**：`tests/test_presets_gui.py:183-198`（`test_import_bad_json_warns_and_keeps_list`：warning 被调、`list_presets()==before`、combo 选中不变） | GUI 导入坏 JSON 无副作用已实测 |
| 011 预设往返等价 | P0 | PASS | `tests/test_presets_api.py:84-102,200-221`（save→list→load 45 字段全等、schema_version=1）；**GUI 新增覆盖**：`tests/test_presets_gui.py:215-232`（`test_export_preset_writes_schema_v1_json`：`schema_version==1`、含 `watermark`、`assertNotIn("ui")`） | GUI 导出可移植 v1 JSON 已实测 |
| 012 覆盖确认 / 重命名 / 路径穿越 | P0 | PASS | `tests/test_presets_gui.py:57-128`（覆盖 No/Yes、重命名/冲突/路径穿越 warning）；`tests/test_presets_api.py:104-171` | 路径穿越含 `a/b`、`../x`、`C:\x` |
| 013 CLI 预设命令 | P0 | PASS | `main.py --help` 含 `--preset-import/--name/--preset-export/--file/--preset-rename/--preset-save/--force`；`tests/test_cli.py:57-127` | 语法与架构开放决策①一致 |
| 014 缩放 10–800% | P1 | PASS | `app/ui/preview_state.py:9-10,26-36`（`MIN_ZOOM=0.1`/`MAX_ZOOM=8.0`、clamp）；`tests/test_preview_state.py` `PreviewStateTest`（5 例）+ `PreviewViewSmokeTest.test_zoom_and_fit`；smoke「缩放下限 10%/上限 800%」 | 闭区间含边界 |
| 015 平移 clamp | P1 | **PASS** | **新增显式断言**：`tests/test_preview_state.py:114-156` `PreviewScrollBoundaryTest`（`test_horizontal_scroll_clamps_to_bounds`、`test_vertical_scroll_clamps_to_bounds`）——真实 `QScrollBar` 上 `setValue(max+100)` 钳制回 `maximum`、`setValue(-100)` 钳制回 `0`；实现 `app/ui/preview.py` QGraphicsView + QScrollBar 原生边界 | 上一轮为 PASS（弱），本轮转 PASS |
| 016 对比共享变换 / 留白 | P1 | PASS | `tests/test_preview_state.py:45-69`（compare clamp、`frame_content_offset` 偏移）；`PreviewViewSmokeTest.test_compare_clip`（0/0.5/1 裁剪宽度）；smoke「对比滑块驱动原图层裁剪」 | 共享变换只裁剪原图层 |
| 017 主题即时+持久化 | P1 | PASS | `tests/test_theme.py`（9 用例：apply_theme/combo 同步/持久化/缓存保留）；smoke「切到深色/浅色主题 QSS 同步」 | 默认浅色 |
| 018 缓存上限 / 失效 | P0 | **PASS** | **新增显式断言**：`tests/test_preview_state.py:159-191` `PreviewCacheTest`（`test_lru_evicts_oldest_when_over_capacity`：`LruCache(2)` put a/b/c → a 被逐出、b/c 保留；`test_mtime_change_invalidates_source_key`：`os.utime` 改 `st_mtime_ns` → key 变化、`get(key2) is None`）；实现 `app/ui/preview.py` `LruCache(maxsize=4)` + `_source_key(path)` 含 `(path,mtime_ns,size)` | 上一轮为 PASS（弱），本轮转 PASS |
| 019 测试可跑（pytest headless 双 runner） | P0 | PASS（环境限制） | `unittest discover` 90 用例全绿；`tools/run_tests.py` 优先 pytest、未装回退 unittest（实测走 `[1/5] unittest`）；pytest 未安装故 pytest 路径未实测 | 环境限制，非代码失败 |
| 020 自检入口 + smoke≥26 | P0 | PASS | `main.py --selftest` 退出码 0；`tools/run_tests.py` 5 步全过；smoke 共 **30 项**检查全过（≥26） | 4 个自检脚本均在位 |
| 021 9 样片 | P0 | PASS | `tests/test_render_quality.py:29-39` 声明 9 张 `SAMPLE_NAMES`；运行打印「9 张样片全部可解码」；smoke「列表项 9/9」；verify_render 6 排版各 9 张 | JPEG/HEIC/DNG/16 位 PNG |
| 022 bench ratio≤0.70 / 启动回归 | P1 | PASS | `bench_export.py`（repeat 3）：jobs=1 中位 **0.51s**、jobs=4 中位 **0.18s**、**ratio=0.364** ≤ 0.70 达标；`bench_startup.py`：中位 **295.4ms**，较上次 283.5ms **+4.2%**（≤10%，无回归） | |
| 023 config schema v1 / 迁移 / 备份 | P0 | PASS | `app/schema.py`；`tests/test_config_migration.py`（9 用例） | |
| 024 preset schema v1 | P0 | PASS | `app/schema.py`；`tests/test_preset_migration.py`（5 用例） | |
| 025 README 与实测一致 | P0 | PASS | 实测 `unittest discover`=90 用例、`tests/` 11 个 `test_*.py`；`README.md:224/265` 已写 90 用例，`:49` 与 `:56` 已写 GUI 预设导入/导出；grep 无 78/42 等过时计数 | 文档与实测一致 |
| 026 源码 / 产物边界 | P0 | PASS（备注） | 核心/UI 层边界由 REQ-002 验证；产物目录 `.venv/dist/build/testoutput/cache/__pycache__` 与 `selftest.txt` 均为生成物；**根 `.gitignore` 已新增**（16 行）覆盖这些产物；但仓库**仍无 git**，边界未由版本控制强制 | 见风险 R |

---

## 4. 关键测试输出

### 4.1 unittest 汇总
- `.venv/bin/python -m unittest discover -s tests -v` → `Ran 90 tests in 2.751s / OK`，退出码 0。
- 每个文件用例数（共 11 个 `test_*.py`，合计 90）：

| 文件 | 用例数 | 覆盖 REQ | 较上轮 |
|---|---|---:|---|
| test_presets_api.py | 14 | 010/011/012 | — |
| test_preview_state.py | **14** | 014/015/016/018 | +4（平移 clamp×2、LRU 逐出、mtime 失效） |
| test_presets_gui.py | **13** | 010/011/012 | +8（导入/导出 GUI action） |
| test_config_migration.py | 9 | 023 | — |
| test_theme.py | 9 | 005/017/018 | — |
| test_cli.py | 8 | 006/010/013 | — |
| test_gui_smoke.py | 7 | 001/014/016/017/018/020 | — |
| test_preset_migration.py | 5 | 024 | — |
| test_batch_parallel.py | 4 | 007/008/009 | — |
| test_render_quality.py | 4 | 004/021 | — |
| test_export_feedback.py | 3 | 003/008 | — |

- 关键打印：`[render-quality] 9 张样片全部可解码`、`总耗时 1.2s`（9 样片无 skip）。

### 4.2 GUI 预设导入/导出（手工核对，读测试代码确认真实断言）
dev-b8 在 `app/ui/main_window.py:151-152` 新增工具栏 action「导入预设」「导出预设」，分别调用 `_import_preset_dialog`（`:449`）与 `_export_preset_dialog`（`:474`），转发到 `app/presets.py` 的 `import_preset_file`/`export_preset_file`。测试覆盖已满足三项核对要求：

1. **列表刷新**：`test_import_preset_adds_to_list_and_selects`（`tests/test_presets_gui.py:145-157`）断言 `assertIn("导入名", list_presets())` 且 `preset_combo.currentData()=="导入名"`。
2. **导出文件 schema_version=1**：`test_export_preset_writes_schema_v1_json`（`:215-232`）断言 `data["schema_version"]==1`、`data["name"]=="导出源"`、`assertIn("watermark", data)`、`assertNotIn("ui", data)`。
3. **坏 JSON 无副作用**：`test_import_bad_json_warns_and_keeps_list`（`:183-198`）断言 `warning.called`、`list_presets()==before`、`preset_combo.currentData()==""`。

另有取消（`:172`）、留空名沿用 JSON 内 name（`:159`）、重名冲突保留原文件（`:200`）、导出写入失败告警（`:244`）覆盖。**GUI 预设导入/导出不再是缺口。**

### 4.3 REQ-015/018 新测试真实断言核对（读测试代码，非只看名字）
- REQ-015：`PreviewScrollBoundaryTest`（`tests/test_preview_state.py:114-156`）并非 mock，而是构造真实 `PreviewView`（320×240，1200×900 图，`set_zoom(8.0)`），对真实 `QScrollBar` 断言 `setValue(max+100)==max`、`setValue(-100)==0`——确为边界 clamp 的显式断言。
- REQ-018：`PreviewCacheTest`（`:159-191`）直接实例化 `LruCache(maxsize=2)` 断言逐出最旧；并用 `os.utime(ns=(atime, mtime_ns+1_000_000_000))` 改文件 mtime 后断言 `_source_key` 变化且 `cache.get(new_key) is None`——确为 LRU 逐出与 mtime 失效的显式断言。

### 4.4 run_tests 5 步
`.venv/bin/python tools/run_tests.py` → `全部 5 步通过 ✓ 总耗时 19.3s`（退出码 0）。5 步 = unittest（`[1/5] unittest`，回退路径）/ selftest / verify_render / smoke_gui / check_output_quality。

### 4.5 bench 中位 / ratio / 启动回归
- `bench_export.py --jobs 1 4 --repeat 3`：CPU 18 核｜8 样本｜3 轮。jobs=1 各轮 0.53/0.51/0.50s（中位 0.51s），jobs=4 各轮 0.18/0.18/0.19s（中位 0.18s），`ratio = 0.18/0.51 = 0.364`，打印「达标：jobs=4 中位 ≤ jobs=1 的 70%（REQ-022）」。
- `bench_startup.py`：5 次 299.8/295.4/286.6/288.7/298.5ms，中位 **295.4ms**，上次 283.5ms → **+4.2%**（≤10%，启动无回归）。

---

## 5. 失败与缺陷

**失败项清单：空。** 无代码失败、无失败用例、无命令非零退出码。按严重度分类的非阻塞项：

### 5.1 环境限制（非代码缺陷）
1. **pytest 未安装**：`.venv/bin/python -m pytest --version` → `No module named pytest`。REQ-019 的「pytest 路径」未实测；以 `unittest discover` 90 用例全绿 + `run_tests.py` 自动回退作为等价证据。安装方式见 README（`pip install -r requirements-dev.txt`）。**不阻塞验收。**

### 5.2 文档 / 实现轻微不一致（非阻塞）
2. **`app/ui/main_window.py` 674 行 > 架构 400 行预算**：架构风险 R11 已知项（docs/02:796 已登记 674 行）；REQ-001 仅约束 `app/gui.py`（25 行，达标），main_window 拆分预算属架构目标而非硬性 REQ。**不阻塞。**

### 5.3 弱覆盖（本轮已消除两项）
上一轮的 REQ-015 平移 clamp、REQ-018 LRU 逐出/mtime 失效两项「弱 PASS」已由 dev-b8 新测试补齐显式断言（见 §4.3），本轮转 PASS，从弱覆盖清单移除。GUI 预设导入/导出缺口同样已消除（见 §4.2）。

### 5.4 复现命令（供复验）
```bash
cd /Users/weiyangma/Applications/ExifFrame-mac
.venv/bin/python -m compileall -q app tools tests
.venv/bin/python -m unittest discover -s tests -v          # 90 用例
QT_QPA_PLATFORM=offscreen .venv/bin/python tools/smoke_gui.py   # 30 项
.venv/bin/python main.py --selftest
.venv/bin/python tools/verify_render.py
QT_QPA_PLATFORM=offscreen .venv/bin/python tools/run_tests.py
.venv/bin/python tools/bench_export.py --jobs 1 4 --repeat 3
.venv/bin/python tools/bench_startup.py
.venv/bin/python -m pytest --version    # 预期：No module named pytest
wc -l app/gui.py app/ui/main_window.py  # 预期：25 / 674
```

---

## 6. 风险与遗留

| 项 | 是否阻塞验收 | 说明 |
|---|---|---|
| pytest 未安装（REQ-019 pytest 路径未实测） | 否 | 环境限制；unittest 双跑等价 |
| `app/ui/main_window.py` 674 行超 400 内部预算 | 否 | 架构目标非 REQ；REQ-001 已满足（gui.py 25 行） |
| 无 git 仓库 | 否 | 无法用版本控制验证「产物不提交」与干净环境复现；但根 `.gitignore` 已新增，产物边界有忽略清单 |
| overlay+shadow 内容偏移 | 否 | `frame_content_offset` 对 overlay 返回 (0,0)，overlay 叠加 shadow 的内容偏移未专门测试 |
| 架构文档字段名漂移 | 否 | docs/02 已同步实际设计（PreviewState zoom/compare/fit、无 preset_dialog、R11） |

---

## 7. 可复现性

从干净环境跑测试的步骤（无 git，按现有目录结构）：

```bash
cd /Users/weiyangma/Applications/ExifFrame-mac
.venv/bin/python -m compileall -q app tools tests
.venv/bin/python -m unittest discover -s tests -v                      # 90 用例，约 2.8s
QT_QPA_PLATFORM=offscreen .venv/bin/python tools/smoke_gui.py          # 30 项
.venv/bin/python main.py --selftest
.venv/bin/python tools/verify_render.py
QT_QPA_PLATFORM=offscreen .venv/bin/python tools/run_tests.py          # 5 步，约 19.3s
.venv/bin/python tools/bench_export.py --jobs 1 4 --repeat 3           # ratio 预期 ≈0.36
.venv/bin/python tools/bench_startup.py                                # 中位预期 ≈295ms
```

- 总耗时：约 1 分钟（含 bench 与 selftest）。
- 前置：macOS arm64 + Python 3.12 venv + `pip install -r requirements.txt`（heif/rawpy 建议一并安装）；无显示器设 `QT_QPA_PLATFORM=offscreen`。
- 生成产物（测试输出，非源码）：`selftest.txt`、`testoutput/bench/`、`testoutput/bench_startup.json`、`__pycache__/`。

---

### 附：本报告执行中的唯一写盘
- 本报告 `docs/03-test-report.md`（唯一人工写盘）。
- 由**必跑命令本身**产生的生成物：`selftest.txt`（`--selftest` 重写）、`testoutput/bench/`、`testoutput/bench_startup.json`、`testoutput/`（verify_render/check_output_quality）、`__pycache__/`（compileall）。
- 未修改任何源码、测试、README、`config.json`、`presets/`、`docs/01`、`docs/02`、`.gitignore`、`requirements.txt`。
