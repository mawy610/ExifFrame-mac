# ExifFrame · macOS 照片 EXIF 图框水印

批量读取照片的 EXIF（相机、镜头、曝光三要素、拍摄时间、GPS），自动生成带**留白画框**或**图上叠加**水印的成片。水印内容、排版、字体、颜色、输出规格都可配置，并支持保存为预设复用。

> 当前主线平台：**macOS 11+ / Apple Silicon（arm64）**，Python 3.11+。本文命令均以 macOS 为准；Windows 仅保留历史工具，见文末。
>
> **要改代码？先读 [docs/DEV.md](docs/DEV.md)**：模块地图、四条调用链、数据契约、任务路由表、不变量与坑都在那一篇；按名字查函数行号用 [docs/code-map.md](docs/code-map.md)（自动生成）。本文只讲「怎么用」。

## 一、macOS 快速开始

### 1. 创建环境并安装依赖

在项目根目录执行：

```bash
cd ~/Applications/ExifFrame-mac        # 换成你的实际路径
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

`requirements.txt` 包含 Pillow、exifread、requests、piexif 和 PySide6-Essentials。HEIC 与相机 RAW 是可选能力：

```bash
.venv/bin/pip install pillow-heif rawpy   # iPhone HEIC / ARW、CR2、NEF、DNG 等
```

不装也能处理 JPEG、PNG、TIFF、WebP；遇到 HEIC/RAW 时界面会明确提示，不会静默跳过。

### 2. 启动界面

```bash
.venv/bin/python main.py
```

启动后三步：**① 添加图片或文件夹 → ② 在右侧调好水印（预览实时更新）→ ③ 点「导出全部」**。也可以直接把照片或文件夹拖进窗口；列表支持多选、按 `Delete` 移除，右侧「EXIF 详情」可查看解析出的全部字段。

### 3. 先跑一次自检

```bash
.venv/bin/python main.py --selftest
```

自检覆盖依赖、字体、EXIF、渲染、RAW、界面和目录读写，结果写入项目根目录的 `selftest.txt`；失败项会写明原因，排障先看它。

## 二、功能总览

| 能力 | 说明 |
|---|---|
| 批量导出 | 文件/文件夹混合输入；单张失败不中断整批，结束后逐条列出；可导出全部或仅导出所选 |
| 并行线程 | 界面「输出」页可调 **1–64**，默认 CPU 核数；命令行 `--jobs` 默认也是 CPU 核数，实际并发不超过照片数 |
| 预设管理 | 界面可应用、保存、重命名、删除，也可导入/导出 JSON；同名覆盖会先确认；命令行另有 `--preset-import/--preset-export/--preset-save --force` |
| 预览交互 | 缩放 **10%–800%**、滚轮缩放、拖动平移、「适应窗口」「100%」、原图↔成片「对比」滑块，均对应同一构图 |
| 主题 | 浅色/深色即时切换，选择写入配置，下次启动保持 |
| EXIF 与地名 | 默认保留原始 EXIF；可选联网把 GPS 解析成中文地名，也可手填「地点覆盖」 |
| 模板 | 字段化模板，一行一条，竖线分左右两栏；内置 8 套常用排版 |
| 输出质量 | JPEG/PNG/WebP/跟源格式；JPEG 固定 4:4:4、ICC 原样保留、16 位源正确降位深、单次有损编码 |

界面工具栏：添加图片、添加文件夹、移除所选、清空列表、导出全部、导出所选；右侧是主题和预设下拉框，以及保存/重命名/删除/导入/导出预设。

## 三、水印内容：模板语法

水印文字由**模板**决定，一行一条。默认模板是两行（不带地点行，适合没有 GPS 的相机）：

```
{camera} | {lens}
{aperture} · {shutter} · {iso} · {focal} | {datetime}
```

需要照片地点时，把 `{location}` 加到模板里（或直接用「时间地点优先」「仅时间地点」等内置排版），也可以用手填的「地点覆盖」补上：

```
{camera} | {lens}
{aperture} · {shutter} · {iso} · {focal} | {datetime}
{location}
```

三条规则：

1. **竖线分栏**：含 `|` 的行排成左右两栏，左侧贴左、右侧贴右；不含 `|` 的行按「对齐方式」排布。
2. **空值自动省略**：`{location}` 取不到值时，会连同前后的分隔符一起删掉，不留下 `2026.09.21 · ` 这种尾巴。
3. **整行皆空则隐藏**：同一套模板可同时适配有 GPS 和无 GPS 的照片。

### 可用字段

字段名大小写敏感，完整列表也可用 `.venv/bin/python main.py --placeholders` 查看。

| 字段 | 输出示例 | 字段 | 输出示例 |
|---|---|---|---|
| `{camera}` | SONY ILCE-7M4 | `{aperture}` | f/2.8 |
| `{make}` | SONY | `{shutter}` | 1/250s |
| `{model}` | ILCE-7M4 | `{shutter_no_unit}` | 1/250 |
| `{lens}` | FE 24-70mm F2.8 GM II | `{iso}` | ISO 400 |
| `{lens_model}` | 严格型号名（可能为空） | `{iso_short}` | 400 |
| `{lens_spec}` | 200-600mm f/5.6-6.3 | `{ev}` | +0.3EV |
| `{focal}` | 35mm | `{triangle}` | f/8 · 1/500s · ISO 100 |
| `{focal35}` | 53mm | `{location}` | 上海市 黄浦区 |
| `{datetime}` | 2026.09.21 07:12 | `{gps}` | 31.23040, 121.47370 |
| `{date}` / `{time}` | 2026.09.21 / 07:12:44 | `{gps_dms}` | 31°13'49.4"N 121°28'25.3"E |
| `{artist}` | 陈默 | `{copyright}` | © 陈默 |
| `{resolution}` | 4000×2667 | `{megapixels}` | 10.7MP |
| `{filename}` | DSC01234 | `{software}` | Capture One 23 |
| `{stack}` | 15s×30（需手填） | | |

> **`{lens}` 的兜底行为**：微信/QQ 转发压缩常抹掉镜头型号名（LensModel），但镜头规格（LensSpecification）往往还在。此时 `{lens}` 自动退化为规格，例如 `200-600mm f/5.6-6.3`，不会留空或吐出 `[200, 600, 28/5, 63/10]`。想严格只要型号名用 `{lens_model}`，只要规格用 `{lens_spec}`。

「内容」页签顶部可一键套用 8 套内置排版：经典双栏、经典三行、左机型右参数、极简机型、时间地点优先、完整档案、仅曝光参数、仅时间地点。

### 内置成片模板（12 套）

工具栏「预设」下拉框的**内置模板**分组里是 12 套调好的成片风格，选中即套用，**只读**——想改就改完点「保存预设」另存成自己的。它们叠加在默认配置之上，不覆盖、不写进任何已有预设，也不会在 `presets/` 里留下文件。

| 模板 | 风格 | 说明 |
|---|---|---|
| 纯白画廊 | 画廊 | 纯白留白 + 居中无衬线，字距拉开，像美术馆标签 |
| 极简黑框 | 极简 | 近黑留白 + 白字窄体，居中两行，暗场照片最稳 |
| 米色衬线画册 | 画册 | 米色纸底 + Georgia 衬线，外沿细线，画册内页质感 |
| 杂志双栏 | 杂志 | 三行满宽双栏 + 内细线，左机型右参数，杂志版权页排法 |
| 参数居中极简 | 极简 | 只有曝光三要素 + 焦距分辨率，浅灰底居中，字距很松 |
| 时间地点 | 纪实 | 纯白留白 + 苹方，时间大标题压住地点与坐标，纪实档案感 |
| 完整档案 | 档案 | 深灰底四行双栏：器材 / 参数 / 时间分辨率 / 作者坐标，信息最全 |
| 暖白胶片 | 胶片 | 暖白纸底 + 衬线标题配窄体正文 + 内细线，胶片冲印的暖调 |
| 仅机型署名 | 署名 | 不留器材参数，只右对齐一行型号 + 作者，像照片背后的签名 |
| 叠加·黑底衬 | 叠加 | 左下角半透明黑底衬 + 白字，亮暗背景都读得清 |
| 叠加·白底衬 | 叠加 | 右下角白色圆角底衬 + 深字，像贴在照片上的标签 |
| 叠加·纯文字 | 叠加 | 底部居中纯文字，无底衬，仅靠字距与透明度压住画面 |

模板不写死像素尺寸：边框、字号、底部高度仍是「自动」，随照片短边缩放；文字仍用上面那套占位符，`|` 分栏与空值省略规则照旧。condensed 系列模板统一用 `•`（U+2022）作分隔符——macOS 的 `DIN Alternate Bold` 没有 `·`（U+00B7）字形；「叠加·白底衬」不开投影，避免 JPEG 输出丢 alpha 后出现一圈黑边。

想批量看效果：`.venv/bin/python tools/preview_templates.py` 会用 `testdata/` 前 3 张样片各刷 12 套，产出 36 张 PNG 到 `testoutput/templates/`。

## 四、样式与输出

### 画框 / 叠加

| 模式 | 说明 |
|---|---|
| **留白画框（frame，默认）** | 照片外扩留白，文字排在底部；边框 `0` = 自动取短边 3.5%，也可指定像素；支持边框色、底部附加高度、内/外 1px 细线 |
| **图上叠加（overlay）** | 文字直接压在照片上，位置为左下/右下/底部居中/左上/右上/顶部居中；支持半透明底衬、圆角、投影 |

### 字体

提供 6 个字体族，标题和正文可分别指定。macOS 全部使用系统自带字体，映射表在 `app/fonts.py`：苹方（缺失时回退 Hiragino Sans GB）、Helvetica Neue、DIN Alternate Bold（无常规字重）、Georgia、苹方简洁中文、Menlo。

字号 `0` = 自动（短边 1.6%），所有「自动」尺寸都按照片短边等比推导，同一套配置在 2400px 和 6000px 的照片上视觉比例一致。文字超宽会自动整体缩字号（最多缩到 50%），不会溢出画框。

### 输出格式

| 格式 | 压缩 | 默认画质 | 适用 |
|---|---|---|---|
| **JPEG**（默认） | 有损 | 94 | 交付、发社交平台，水印小字最稳 |
| PNG | 无损 | — | 要再后期、要绝对无损 |
| WebP | 有损 | 94 | 同观感下体积约为 JPEG 的 1/5 |
| 跟源文件一致 | 随源格式 | 94 | 源是 PNG 就出 PNG；源是 HEIC/RAW 出 JPEG |

画质可调 1–100，建议 **92–96**；低于 90 水印细字边缘会发虚，高于 96 体积涨得快而肉眼收益小。

### 管线保证

| 项目 | 行为 |
|---|---|
| 色彩抽样 | JPEG 强制 4:4:4（`subsampling=0`），水印小字和彩色边缘更锐 |
| ICC | AdobeRGB / Display P3 等原样保留，避免颜色变淡偏移 |
| EXIF | 默认原样带过去，三种格式都可完整读回 |
| 16 位源 | 按位深线性映射到 8 位，避免 `convert()` 把高值截断成纯白 |
| 长边限制 | 先等比缩放（LANCZOS）再排版，省内存且构图一致 |

**尺寸与命名**：输出恒为 8 位 RGB，透明通道不保留；画框会让尺寸变大（4000×2667 默认约 4280×3000）。输出目录留空则在源目录建 `_watermarked`；不勾选覆盖时自动加 `_1`、`_2`，不会误删已有文件。

## 五、命令行

```bash
.venv/bin/python main.py --help
```

完整参数（与 `main.py --help` 一致）：

| 参数 | 说明 |
|---|---|
| `inputs ...` | 照片文件或文件夹，可多个 |
| `--out OUT` | 输出目录；默认源目录下 `_watermarked` |
| `--preset PRESET` | 使用已保存的预设 |
| `--template TEMPLATE` | 水印模板，一行一条；竖线分左右两栏 |
| `--mode {frame,overlay}` | 留白画框 / 图上叠加 |
| `--format {jpeg,png,webp,keep}` | 输出格式 |
| `--quality QUALITY` | 画质 1–100 |
| `--max-edge MAX_EDGE` | 长边限制，0 = 保持原图 |
| `--suffix SUFFIX` | 文件名后缀，默认 `_wm` |
| `--border-color BORDER_COLOR` | 边框颜色，如 `#FFFFFF` |
| `--text-color TEXT_COLOR` | 文字颜色，如 `#1A1A1A` |
| `--overlay-pos {bl,br,bc,tl,tr,tc}` | 叠加位置 |
| `--location LOCATION` | 地点覆盖；填了就不再联网解析 GPS |
| `--stack STACK` | 堆栈信息，如 `15s×30`，供 `{stack}` 使用 |
| `--geo` | 联网把 GPS 解析成地名 |
| `--no-keep-exif` | 输出不保留原始 EXIF |
| `--overwrite` | 覆盖同名输出文件 |
| `--no-recursive` | 文件夹只扫一层 |
| `--dry-run` | 只列出会处理的照片，不写文件 |
| `--jobs JOBS` | 并行线程数，默认 CPU 核数 |
| `--preset-import FILE` | 从 JSON 导入预设后退出 |
| `--name NAME` | 导入时使用的新名字（仅配合 `--preset-import`） |
| `--preset-export NAME` | 导出预设到 `--file` 后退出 |
| `--file FILE` | 导出预设的目标文件 |
| `--preset-rename OLD NEW` | 重命名预设后退出 |
| `--preset-save NAME` | 把当前配置保存为预设后退出 |
| `--force` | 覆盖已存在的预设（配合导入/保存） |
| `--placeholders` | 列出模板字段后退出 |
| `--presets` | 列出已保存的预设后退出 |
| `--selftest` | 环境自检，结果写入 `selftest.txt` |
| `-h, --help` | 查看帮助 |

### macOS 示例

```bash
# 批量导出到 ~/Pictures/out，4 个线程
.venv/bin/python main.py ~/Pictures/2026 --out ~/Pictures/out --jobs 4

# 叠加模式 + 自定义模板 + 联网解析地名
.venv/bin/python main.py ~/Pictures/2026 --template "{camera} | {lens}
{triangle} | {datetime}" --mode overlay --geo

# 只预演，不写文件
.venv/bin/python main.py ~/Pictures/2026 --out ~/Pictures/out --dry-run
```

预设管理（导入/导出/重命名/保存）：

```bash
.venv/bin/python main.py --preset-import ~/Desktop/preset.json --name "朋友预设"
.venv/bin/python main.py --preset-export "朋友预设" --file ~/Desktop/preset.json
.venv/bin/python main.py --preset-rename "朋友预设" "旅拍预设"
.venv/bin/python main.py --preset-save "我的出片样式" --template "{camera} | {lens}" --force
```

退出码：`0` 成功；`1` 有照片失败或预设操作失败；`2` 没有输入、参数非法或预设/模板错误。预设导入失败不会留下半个文件，也不会破坏已有预设。

## 六、项目结构

```
ExifFrame-mac/
├── main.py                      入口：无参数启动界面，带参数走命令行
├── app/                         核心层（不依赖 Qt）
│   ├── config.py, schema.py     配置模型、模板、schema v1 与迁移
│   ├── exif_reader.py           EXIF 解析归一化（Pillow + exifread 兜底）
│   ├── image_loader.py          像素解码（HEIC / RAW / 16 位降位深）
│   ├── renderer.py              图框与叠加渲染（Pillow）
│   ├── batch.py                 批量导出、线程池、输出路径规划
│   ├── presets.py               预设增删改查与导入导出
│   ├── geocode.py, fonts.py     地名解析、字体族与候选文件
│   ├── paths.py, errors.py      数据目录、统一错误码
│   ├── gui.py                   旧入口兼容层（仅此文件转调 ui/）
│   └── ui/                      PySide6 适配层
│       ├── main_window.py       工具栏、列表、预览、导出流程
│       ├── preview.py           缩放/平移/对比滑块/两级缓存
│       ├── tabs/                内容、画框/叠加、文字、输出、EXIF 详情
│       └── ...                  binder / library / theme / workers 等
├── tests/                       15 个 unittest 文件，当前 124 个用例
├── tools/                       测试、基准、构建、截图脚本
│   ├── run_tests.py             单元测试 + 4 个自检脚本
│   ├── gen_code_map.py          生成 docs/code-map.md（符号→文件:行）
│   ├── bench_export.py          串行/并行导出基准
│   ├── build_mac.py             构建 .app / .dmg
│   ├── make_mac_bundle.py       打源码分发包 ZIP
│   └── build_exe.py 等          Windows 历史工具（见文末）
├── docs/                        需求、架构、开发记录
├── testdata/                    9 张样片（见下）
├── presets/                     随附预设示例
├── assets/                      图标等静态资源
├── ExifFrame-mac.spec           PyInstaller 打包清单
├── requirements.txt             运行依赖
├── requirements-dev.txt         可选测试依赖（pytest）
└── config.json                  源码运行时的配置示例/当前配置
```

核心层（`app/` 下除 `gui.py`、`ui/` 外的模块）不 import PySide6，可在无显示器环境直接批处理与单测；界面只做绑定和交互。

### testdata：9 张样片

| 文件 | 用途 |
|---|---|
| `01_sony_landscape.jpg` | Sony JPEG，完整 EXIF + GPS（上海），画框基准 |
| `02_nikon_portrait.jpg` | Nikon 竖构图，验证方向、旋转与排版（北京） |
| `03_fuji_street.jpg` | Fuji 6000×4000，无 GPS，验证空字段省略 |
| `04_canon_macro.jpg` | Canon 微距，验证不同厂商字段归一化（悉尼） |
| `05_phone_noexif.jpg` | 完全无 EXIF，验证文件名兜底与空模板 |
| `06_apple_heic.heic` | iPhone HEIC，验证 pillow-heif 解码与 GPS（深圳） |
| `07_stripped_superzoom.jpg` | 转发压缩样本：厂商/机型/时间被抹，仅剩镜头规格 |
| `08_synthetic_sony.dng` | 合成 DNG，验证 rawpy 元数据与像素解码 |
| `09_16bit_grayscale.png` | 16 位灰度 PNG，回归「不得整张变白」 |

## 七、测试与基准

### 单元测试

```bash
.venv/bin/python -m unittest discover -s tests -v
```

当前 **124 个用例**，约 3 秒，覆盖批处理并行一致性、CLI、配置/预设迁移、配置安全模式、源图保护、预设 API/GUI、导出反馈、GUI 冒烟（30 项）、预览状态（缩放/平移/对比）、渲染质量、主题，以及 `docs/code-map.md` 的索引新鲜度。数量随测试增删变化，以 `tests/` 实际为准。默认 `.venv` **没有安装 pytest**，默认命令走 unittest；想用 pytest 需先装开发依赖：

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest tests -v
```

现有测试模块（`tests/`）：`test_batch_parallel.py`、`test_builtin_templates.py`、`test_cli.py`、`test_config_migration.py`、`test_config_state.py`、`test_dev_docs.py`、`test_export_feedback.py`、`test_gui_smoke.py`、`test_preset_migration.py`、`test_presets_api.py`、`test_presets_gui.py`、`test_preview_state.py`、`test_render_quality.py`、`test_source_protection.py`、`test_theme.py`（共 15 个）。

改了函数名或签名后跑一次 `.venv/bin/python tools/gen_code_map.py`；忘了也没事，`test_dev_docs.py` 会直接报「code-map 已过期」并给出该命令。

### 一键回归

```bash
.venv/bin/python tools/run_tests.py          # 全量：单元测试 + 自检 + 渲染 + GUI + 输出质量
.venv/bin/python tools/run_tests.py --fast   # 只跑单元测试
```

全量共 5 步，任意一步失败都会返回非 0 并列出失败项；GUI 步骤自动使用 `QT_QPA_PLATFORM=offscreen`，不需要显示器。

### 导出基准

```bash
.venv/bin/python tools/bench_export.py --jobs 1 4 --repeat 3
```

B6 在 **18 核 CPU 的 arm64 Mac** 上的参考数据（8 个样本，含 1 张重复样本；B6 记录为两轮中位数，仅作示例，数字随机器、磁盘和照片内容变化）：

| 线程数 | 中位耗时 | 相对串行 |
|---|---|---|
| `--jobs 1` | 0.55 s | 1.00 |
| `--jobs 4` | 0.24 s | 0.44 |

并行导出与串行导出的文件名、尺寸、像素和 EXIF 关键字段一致；`jobs` 超过照片数时自动收敛。结果写入 `testoutput/bench/bench_export.json` 和 `.md`；启动耗时可用 `tools/bench_startup.py`。

## 八、数据位置与 schema

| 运行方式 | 数据目录 |
|---|---|
| 直接跑源码 | 项目根目录（便携模式） |
| 打包后的 `ExifFrame.app` | `~/Library/Application Support/ExifFrame/` |

目录内有 `config.json`（当前配置）、`presets/`（预设 JSON）和 `cache/gps_cache.json`（地名缓存）。`config.json` 为 schema v1：根层是 `schema_version: 1`、`watermark`（45 个水印字段）、`ui`（`theme`、`export_jobs`）和 `x_legacy`。

旧版平铺配置会在打开时自动迁移：已知字段保留、未知字段收进 `x_legacy`、首次迁移前备份为 `config.json.pre-v1.bak`（已有备份不覆盖），写回使用临时文件 + 原子替换。若文件版本高于当前支持的 v1，程序会明确拒绝并保持原文件不动。

预设 JSON 同样是 v1，包含 `schema_version`、`name`、`watermark`（以及迁移用的 `x_legacy`），不含主题、线程数或绝对路径，可直接拷给别人。随附的 `presets/银河暗框.json` 是旧格式示例，首次加载会自动迁移。

想彻底重置：退出程序后删除上述数据目录（源码运行则删项目根目录的 `config.json`、`presets/`、`cache/`），下次启动会重新生成。

## 九、构建 macOS .app / DMG

在项目根目录执行：

```bash
.venv/bin/python tools/build_mac.py --dmg
```

如果还没有 `.venv`，也可 `python3 tools/build_mac.py --dmg`：脚本会自动创建项目专用 `.venv`（约 450 MB，可随时删掉重建）并安装打包依赖，不污染系统 Python 或 Homebrew 目录。常用选项：`--dmg` 出 DMG，`--selftest` 打包后自检，`--clean` 清理中间产物，`--no-optional` 不带 HEIC/RAW 解码库，`--no-venv` 复用现有环境。

产物：

```
dist/ExifFrame.app
dist/ExifFrame-1.2.0-macOS-arm64.dmg
```

打包后自检并启动：

```bash
dist/ExifFrame.app/Contents/MacOS/ExifFrame --selftest
open dist/ExifFrame.app
```

生成源码分发包（给需要改代码的人）：

```bash
python3 tools/make_mac_bundle.py
# 产物：dist/ExifFrame-mac-源码包-YYYYMMDD.zip
```

ZIP 顶层目录为 `ExifFrame-mac/`，包含 `main.py`、`app/`、`tools/`、`assets/`、`presets/`、`testdata/`、`requirements.txt`、`README.md`、spec 和自动生成的 `Mac-第一看这里.txt`；排除 `dist/`、`build/`、`testoutput/`、`__pycache__/`。

**架构与签名**：

- 主验证平台是 Apple Silicon（arm64）；PyInstaller 产物跟随构建机架构，不产出 universal2。
- `rawpy` 官方只提供 macOS arm64 轮子，Intel Mac 通常装不上 RAW 解码，但 JPEG/HEIC/PNG 仍可用。
- 构建脚本只做 **ad-hoc 签名**并清理隔离属性，本机可双击打开；**不做 Developer ID 签名、不做公证**，这两项不是本轮目标。
- 首次把 `.app` 发给别人，对方可能看到「无法验证开发者」：右键 →「打开」，或执行 `xattr -dr com.apple.quarantine /Applications/ExifFrame.app`。
- 最低系统版本为 macOS 11.0（见 spec 的 `LSMinimumSystemVersion`）。

### 源码 / 产物边界

**源码与配置样例**：`main.py`、`app/`、`tests/`、`tools/`、`docs/`、`testdata/`、`presets/`、`assets/`、`requirements*.txt`、`ExifFrame-mac.spec`、`README.md`、`config.json`。

**生成产物，不属于源码**：

| 路径 | 内容 |
|---|---|
| `.venv/` | 项目专用虚拟环境（约 454 MB） |
| `dist/` | `.app`、DMG、源码 ZIP（本机已单独放到交付目录，见下节） |
| `build/` | PyInstaller 中间文件与缓存 |
| `testoutput/` | 基准、冒烟、截图等测试输出 |
| `__pycache__/`、`*.pyc`、`selftest.txt` | 字节码与自检报告 |
| `config.json.pre-v1.bak`、`cache/`、`presets/` 的运行时改动 | 本机运行数据 |

`.app` 的打包清单只收集 `main.py` 及其 `app/` 依赖（外加图标与可选解码库），不会把 `tests/`、`tools/`、`docs/`、`testdata/` 塞进应用包。源码交付或拷贝时不要带 `.venv/`、`dist/`、`build/`、`testoutput/`、`__pycache__/`；这些目录随时可由上面的命令重新生成。

### 源码与交付产物分目录（2026-11-29）

```text
/Users/weiyangma/exif-frame/                        # 源码仓库（git / .venv / build / testoutput）
/Users/weiyangma/Applications/ExifFrame-mac/dist/   # 交付产物（ExifFrame.app、zip），位置固定
/Applications/ExifFrame.app                         # 已安装的交付版
```

- 源码仓库只放代码、测试、文档和本机构建缓存；交付目录只放 `.app` 与分发包。
- 在源码仓库里执行 `python3 tools/build_mac.py` 会在仓库内临时生成 `dist/`（已被 gitignore）；验收通过后把产物拷到上面的交付目录，仓库内的 `dist/` 可以删掉。
- 两份目录互不依赖：交付目录不含源码；源码仓库日常状态不含交付物。

### 版本控制（git）

源码已由 git 管理，主分支 `main`；上表的产物与本机数据写在 `.gitignore`，不会进入提交。

```bash
git status                    # 当前改动
git add -A && git commit -m "说明"   # 提交
git log --oneline             # 历史
git diff                      # 未暂存的差异
```

- `.gitattributes` 统一以 LF 入库，并把 `testdata/`、`assets/` 里的图片标记为二进制。
- 提交前建议先跑 `.venv/bin/python tools/run_tests.py --fast`（单元测试），界面相关用例需要 `QT_QPA_PLATFORM=offscreen`。
- `config.json` 与 `presets/` 既作为样例入库，也会被界面运行改写；若只想提交代码，可先 `git stash push -- config.json presets/` 再提交。
- 干净 clone 即可跑通全部测试：`tests/fixtures/config_v0.json` 是固定的 v0 迁移 fixture，不依赖本机的 `config.json.pre-v1.bak`。

## 十、Windows：历史与可选

本项目当前以 macOS 为默认路径，**仓库根目录不提供 `.bat` 启动脚本，也不把 `.bat` 作为入口**。历史 Windows 批处理由 `tools/bat_src/` 的源文本生成，属于旧分发方式的遗留物；`tools/build_exe.py`（PyInstaller EXE）和 `tools/make_portable_package.py`（便携 ZIP）也仅适用于 Windows，本轮没有重做 Windows 打包链路。

Windows 用户如果确有需要，可自行阅读上述脚本并在 Windows 上验证；它们不在 macOS 的快速开始、测试和验收路径中。本文其余命令、路径、数据目录、构建产物均以 macOS 为准。

## 十一、常见问题（FAQ）

**Q：界面文字或水印里的中文变成方框 / 字体缺失？**
macOS 正常安装自带苹方等字体，自检「2. 字体」应全部通过。若被系统精简或想换字体：把字体文件放进 `~/Library/Fonts`，再在 `app/fonts.py` 的 `FONT_FAMILIES` 里增加候选文件名。系统字体目录为 `/System/Library/Fonts`、`/System/Library/Fonts/Supplemental`、`/Library/Fonts`、`~/Library/Fonts`。改完重新跑 `--selftest`，确认字体可加载且有度量。

**Q：HEIC 或 DNG/RAW 打不开？**
HEIC/HEIF 需要 `pillow-heif`，RAW 需要 `rawpy`；全新环境用 `.venv/bin/pip install pillow-heif rawpy`。缺失时程序会明确提示并建议先导出 JPEG，不会崩溃。Intel Mac 通常没有可用的 `rawpy` 轮子，这是上游限制。

**Q：GPS 地名解析很慢 / 会不会一直联网？**
地名解析默认关闭，只有加 `--geo` 或在界面勾选后才联网。使用 OpenStreetMap Nominatim 公共服务，请求间隔约 1.1 秒，超时 8 秒；同一坐标只解析一次，结果永久缓存到 `cache/gps_cache.json`，之后不再联网。批量处理请控制频率、遵守公共服务使用约定；不联网时可用 `{gps}` / `{gps_dms}`，或在「内容」页填「地点覆盖」统一写地名。

**Q：导出到「下载」或「图片」目录失败 / 系统弹权限提示？**
macOS 会保护「下载」「桌面」「图片」等目录。首次写入时若弹出授权请求，请在「系统设置 → 隐私与安全性 → 文件与文件夹」中允许终端或 ExifFrame；也可以先把输出目录设为用户目录下的可写路径（如 `~/Pictures/out`）。不要用 `sudo` 启动应用。

**开发先读 [docs/DEV.md](docs/DEV.md)**（架构、契约、任务路由、不变量），按名字查行号用 [docs/code-map.md](docs/code-map.md)。历史设计/验收材料：[docs/01-requirements.md](docs/01-requirements.md)、[docs/02-architecture.md](docs/02-architecture.md)、[docs/04-dev-notes.md](docs/04-dev-notes.md)；发布流程见 [docs/quick/06-release-runbook.md](docs/quick/06-release-runbook.md)。
