# 迭代 1 数据安全 对抗复核（iter1-verify）

结论：**可发布**。全量单测、全流程、已装 v1.1.0 selftest、HEAD=origin/main 全绿；A1–A5、B1–B6、C1 均经实跑 PASS，未找到可覆盖源图或静默重写坏配置的路径。

| 项 | 验证方式 | 结果与证据 |
|---|---|---|
| A1 同目录+空后缀+不覆盖 | `verify_p0_1.py` export_many | PASS ok=0/conflicts=1，源 sha256 与 mtime 前后一致 |
| A1b 绕过规划直调 export_one | 同上 | PASS 返回 False + 冲突文案（双重检查生效） |
| A2 同上但允许覆盖 | 同上 | PASS ok=1，warnings=1：“已原地覆盖…JPEG 会再次有损编码，原始像素不可恢复” |
| A3 同目录+后缀 `_wm` | 同上 | PASS 产出 `a_wm.jpg`，源 sha256 不变 |
| A4 两个同名源→同一输出目录 | `d1/x.jpg`+`d2/x.jpg` | PASS 输出 `x.jpg`/`x_1.jpg`，renamed=1，两源 sha256 均未变 |
| A5 冲突报告三要素 | 打印 conflicts[0] | PASS 含源、目标、建议（“请设置输出后缀/改用独立输出目录/显式打开允许覆盖”） |
| B1 坏 JSON | `verify_p0_2.py` | PASS state=invalid，writable=False，字节+mtime 不变 |
| B2 无效 UTF-8 | 同上 | PASS state=invalid，字节+mtime 不变 |
| B3 schema_version=999 | 同上 | PASS state=future_schema，“文件版本 999 高于当前支持的 1”，字节不变 |
| B4 chmod 000 | 同上 | PASS state=io_error，字节+mtime 不变，已复原 644 |
| B5 backup_and_reset_config | 同上 | PASS 生成 `config.json.bak-20261207-145437`，备份与原件 sha256 相同，新配置 state=ok |
| B6 关窗不写回 | `verify_b6_gui.py` 真实构造 MainWindow→close() | PASS invalid/future_schema 下 writable=False、提示条可见、关窗后字节+mtime 不变 |
| C1 质量红线 | `tools/run_tests.py` | PASS 5/5 步：4:4:4 无抽样、ICC 588B 带出、EXIF 完整（JPEG/PNG/WEBP）、单次有损画质 94 |
| 版本/同步 | PlistBuddy / selftest / git | PASS 1.1.0、selftest RC=0、`8ebfb18` 本地=远端、工作树干净 |

B6 代码定位：`app/ui/main_window.py:765-766`（`if self.config_state.writable: self._persist_config()`）、`:771-772`（`_persist_config` 首行短路 return）、`:700-706`（提示条文案“本次关闭不会写回”）；invalid/future_schema/io_error 的 `AppConfigState.writable` 均为 False（`app/schema.py:78-81`）。

命令：`QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests -t . -q` → 120 tests OK；`tools/run_tests.py` → 退出码 0，19.8s；`unittest tests.test_source_protection tests.test_config_state -v` → 15 tests OK。

未覆盖：无（A2 会真实覆盖临时副本，符合预期；未在真实用户配置目录上做破坏性测试）。
