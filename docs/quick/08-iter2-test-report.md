# 迭代 2 对抗复核（独立测试代理 iter2-verify）

结论：**可发布**。D/E1-E3/F1-F4/G1-G3 全部 PASS（11/11），必跑命令 6/6 PASS；导出像素与 86dc7c4 逐字节一致，含已发布 .app 的 CLI 导出。

| 项 | 命令/手法 | 结果 | 关键数值 |
|---|---|---|---|
| 命令1 | `unittest discover -s tests -t . -q` | PASS | Ran 157 tests, OK |
| 命令2 | `tools/run_tests.py` | PASS | 5/5 步通过，17.4s |
| 命令3 | 3 模块 `-v` | PASS | Ran 33 tests, OK |
| 命令4 | `tools/bench_preview.py -n 5` | PASS | 03_fuji 37.6ms vs 102.7ms = 2.73× |
| 命令5 | PlistBuddy + `--selftest` | PASS | 1.2.0；RC=0 |
| 命令6 | git log/status/ls-remote | PASS | main=d7bd142=origin/main，工作树干净 |
| D | worktree 86dc7c4 vs 当前，4 张（JPEG×2/HEIC/RAW）导出 sha256 | PASS | 全一致，字节数亦相同 |
| E1 | `load_preview_source` vs `load_render_image` | PASS | 预览 1800×1200（≤1800），导出 6000×4000 |
| E2 | `source_cache_key`/`rendered_cache_key` 两档 | PASS | 键位差在 quality 字段：`preview` vs `export`，rendered 键同样不同 |
| E3 | 构造 Orientation=6 rot.jpg（样片全为 1） | PASS | 预览 800×1200 / 导出 800×1200，宽高比相对差 0.0 |
| F1 | 假 session 计数，首请求后置位取消 | PASS | 请求 1 次，cancelled=True，0.0ms |
| F2 | 不取消基线 | PASS | 请求 4 次，complete=True，4414.8ms（含 3×1.1s 限速） |
| F3 | 代码层核验 | PASS | `app/batch.py:299-300` resolve_many(should_cancel=)；`app/ui/workers.py:101` lambda→export_many |
| F4 | 导出目录 `.tmp` 扫描 | PASS | 0 个残留 |
| G1 | `repr(DEFAULT_TEMPLATE)`（app/config.py:49） | PASS | `'{camera} \| {lens}\n{aperture} · {shutter} · {iso} · {focal} \| {datetime}'`，2 行，无 `{location}` |
| G2 | 默认模板渲染 + 末尾追加空 `{location}` 行对比 | PASS | 有效行 2、无空行；两图 PNG sha 完全相同（6280×4535） |
| G3 | `location_override="杭州西湖"` + `{location}` | PASS | 第二行渲染出「杭州西湖」，与无覆盖图有像素差 |

导出 sha256（old=86dc7c4 / new=d7bd142，`cmp` 逐字节一致）：
- 03_fuji_street.jpg `60dd8f760149c108…`
- 02_nikon_portrait.jpg `c338aa59a6459278…`
- 06_apple_heic.heic `d8435d363a973794…`
- 08_synthetic_sony.dng `8e6b9dbbf36571d0…`
- 追加 `--max-edge 3000` 场景：03_fuji `9891d30854d7f9a0…`、06_apple `fae5eeba510060f9…`，亦一致
- 已发布 `/Applications/ExifFrame.app`（16:24 构建）CLI 导出 03_fuji = `60dd8f760149c108…`，与新仓库导出**完全相同**

失败项：无（无原始报错可贴）。
未覆盖：①bench 仅 2 张样片，HEIC/PNG/RAW 的提速倍数未实测，RAW 样片仅 512×342 无代表性；②安装包内嵌 pyc 被 PyInstaller 压缩，strings 取不到模板/常量，改用 CLI 导出 sha 反证；③F1/F2 用注入假 session，未打真实 nominatim 网络；④`export_one` 单张 `resolve_geo` 路径（app/batch.py:188）未接 should_cancel，不在本次验收点内，仅记录。

清理：`git worktree remove /tmp/iter2-verify/old --force` 已执行（`git worktree list` 仅主工作树）；报告外未改仓库任何文件。
