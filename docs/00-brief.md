# ExifFrame 重构优化 · 项目简报（00-brief）

- 日期：2026-11-27
- 项目根目录：`/Users/weiyangma/exif-frame`（2026-11-29 起源码与交付产物分目录：交付 `.app` 仍在 `/Users/weiyangma/Applications/ExifFrame-mac/dist/`）
- 目标平台：macOS（Apple Silicon / arm64，Python 3.11+，本项目已有 `.venv` 为 3.12）

## 一、目标

在**不牺牲成片质量**的前提下，把 ExifFrame 从「能用的单文件堆叠」推进为「可维护、可测试、可稳定迭代」的工程：

1. **重构**：拆分巨型模块（`app/gui.py` ≈1500 行、`app/exif_reader.py` ≈960 行、`app/renderer.py` ≈600 行），消除 GUI / 命令行 / 批量导出之间的重复逻辑，统一错误处理与配置读写；对外行为保持不变（除下文明确允许的变更）。
2. **功能 A · 并行导出 + 性能**：批量导出可配置并发（默认 = CPU 核数，上限可调），GUI 进度/取消语义不变；命令行新增 `--jobs`。多核机器上应有可测量的吞吐提升。
3. **功能 B · 预设管理增强**：预设支持导入/导出 JSON 文件、重命名、覆盖保存；GUI 与命令行同步可用，导入时校验并给出可读错误。
4. **功能 C · 预览交互 + 深色主题**：预览区支持缩放（滚轮/快捷键）、拖动平移、适应窗口；新增「原图 ↔ 成片」对比滑块；界面支持深色/浅色主题切换并记住选择。
5. **工程与文档**：补自动化测试（pytest，headless）、一键自检脚本；修正 README 与仓库现状的不一致（Windows `.bat` 叙述、mac 打包脚本、构建产物与源码分离说明）。

## 二、范围与兼容性

- 已确认允许**不兼容调整**，但必须提供**迁移逻辑**：旧 `config.json`、旧 `presets/*.json` 打开时自动升级，不丢配置、不报错。
- 配置需引入 schema 版本号，为后续演进留出空间。
- 新增能力通过显式开关/参数启用；默认路径尽量保持旧行为（并行导出的「结果」必须与串行一致）。

## 三、硬约束

- **输出质量红线不变**：单次解码 → 渲染 → 单次有损编码；ICC 原样保留；EXIF 默认保留；JPEG 强制 4:4:4；16 位源按位深线性映射到 8 位；长边限制先缩放后排版。
- 依赖不扩散：运行时仅 Pillow、exifread、requests、piexif、PySide6-Essentials；可选 pillow-heif、rawpy。并发用标准库（`concurrent.futures`），不引入新三方依赖。
- GUI 必须能在无显示器环境冒烟：`QT_QPA_PLATFORM=offscreen`。
- 现有自检入口保持可用：`python main.py --selftest`、`python tools/verify_render.py`、`python tools/smoke_gui.py`、`python tools/check_output_quality.py`。
- 中文界面文案保持中文；不要为了重构改动用户可见的措辞（新增功能除外）。
- 所有产物路径相对项目根目录；不提交 `.venv`、`dist`、`__pycache__` 等构建产物到源码路径（仓库整理见文档任务）。

## 四、验收直觉（可验证）

1. **重构**：`gui.py` 拆分后单文件 ≤ 400 行；`pytest` 全绿；原有 4 个自检脚本通过；GUI 冒烟项数量不少于现有 26 项且全部通过。
2. **并行**：同一批 8 张样片，`--jobs 1` 与 `--jobs N` 输出像素一致（尺寸/像素/ICC/EXIF 关键字段一致）；N>1 时总耗时低于串行；取消能在 2 秒内生效。
3. **预设**：导出再导入往返后配置等价；重命名/覆盖有确认与冲突处理；非法 JSON 给出明确错误且不破坏现有预设。
4. **预览/主题**：缩放范围与边界合理（如 10%–800%）、平移不越界；对比滑块左右对应同一构图；主题切换即时生效且重启后保持。
5. **回归**：`testdata/` 9 张样片（含 HEIC、DNG、16 位 PNG、转发压缩样本）全部可处理，16 位样片不出现纯白截断。

## 五、非目标

- 不新增图片格式支持（AVIF 编码、视频等），不改 RAW 解码库。
- 不做云同步、账号体系、在线模板市场。
- 不重做视觉设计体系（只做深色主题与预览交互，现有布局与控件结构保留）。
- 不改 Windows 打包链路（`tools/build_exe.py` 等保持可用即可），本次以 macOS 为主验证平台。
- 不做安装包签名/公证。

## 六、现状要点（供后续阶段引用）

- 入口：`main.py`（GUI / CLI 双入口，`--selftest`、`--placeholders`、`--presets` 等）。
- 核心模块：`app/config.py`（配置模型/字体/模板/预设持久化）、`app/exif_reader.py`（双路 EXIF 归一化 + 图像加载）、`app/renderer.py`（画框/叠加渲染 + 保存）、`app/batch.py`（批量导出，当前串行）、`app/geocode.py`（GPS→地名缓存）、`app/gui.py`（PySide6 界面）。
- 现有工具：`tools/verify_render.py`、`tools/smoke_gui.py`、`tools/self_test.py`、`tools/check_output_quality.py`、`tools/screenshot_gui.py`、`tools/build_mac.py`、`tools/make_mac_bundle.py` 等。
- 测试样片：`testdata/01…09`（Sony/Nikon/Fuji/Canon、无 EXIF、HEIC、转发压缩、合成 DNG、16 位灰度 PNG）。
- 仓库现状：无 git 元数据、无 `docs/`、无 pytest 测试目录；`dist/` 与 `.venv/` 位于源码树内，README 仍以 Windows `.bat` 为默认叙述。
