"""开发文档守门测试：`docs/code-map.md` 必须与代码一致，文档不能漏模块。

为什么需要这个测试
------------------
手写开发文档最怕"静默过期"：函数改名了、行号飘了，而文档还写着旧名字，
后来的人照着文档找半天。所以：
- 行号/签名全部由 `tools/gen_code_map.py` 生成，本测试断言生成结果 == 仓库里的文件；
- `docs/DEV.md` 是手写主文档，本测试只守两件机械可查的事：
  1. 里面引用的 `app/...py` 路径真实存在（防手写路径打错）；
  2. 每个被索引的代码文件都在 `docs/DEV.md` 里出现过（防新增模块忘记登记）。

失败时按提示跑 `python tools/gen_code_map.py` 即可，不需要手改 code-map。
"""
from __future__ import annotations

import importlib.util
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL_PATH = os.path.join(ROOT, "tools", "gen_code_map.py")
MAP_PATH = os.path.join(ROOT, "docs", "code-map.md")
DEV_PATH = os.path.join(ROOT, "docs", "DEV.md")


def _load_tool():
    """tools/ 不是包，用 spec 直接加载生成器（它只依赖标准库，import 安全）。"""
    spec = importlib.util.spec_from_file_location("gen_code_map", TOOL_PATH)
    assert spec and spec.loader, f"加载失败：{TOOL_PATH}"
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class CodeMapFreshTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tool = _load_tool()

    def test_code_map_matches_code(self) -> None:
        self.assertTrue(os.path.isfile(MAP_PATH), "缺少 docs/code-map.md")
        with open(MAP_PATH, encoding="utf-8") as f:
            committed = f.read()
        generated = self.tool.build(ROOT)
        if committed == generated:
            return
        old = committed.splitlines()
        new = generated.splitlines()
        detail = ""
        for i, (a, b) in enumerate(zip(old, new), start=1):
            if a != b:
                detail = f"\n首个差异在第 {i} 行：\n  文档: {a[:160]}\n  代码: {b[:160]}"
                break
        self.fail("docs/code-map.md 与代码不一致，请运行：python tools/gen_code_map.py" + detail)

    def test_generator_is_idempotent(self) -> None:
        """同一份代码连续生成两次必须逐字节相同（不含时间戳/绝对路径）。"""
        self.assertEqual(self.tool.build(ROOT), self.tool.build(ROOT))


class DevDocTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        with open(DEV_PATH, encoding="utf-8") as f:
            cls.text = f.read()

    def test_referenced_paths_exist(self) -> None:
        missing = [
            rel for rel in ("main.py", "tools/gen_code_map.py",
                            "app/batch.py", "app/renderer.py", "app/schema.py",
                            "app/config.py", "app/presets.py", "app/exif_reader.py",
                            "app/ui/main_window.py", "app/ui/preview.py",
                            "app/ui/binder.py", "app/ui/workers.py",
                            "tests/test_dev_docs.py", "docs/code-map.md")
            if not os.path.exists(os.path.join(ROOT, rel))
        ]
        self.assertFalse(missing, f"docs/DEV.md 引用了不存在的文件：{missing}")
        for rel in ("app/batch.py", "app/renderer.py", "app/schema.py"):
            self.assertIn(f"`{rel}`", self.text, f"DEV.md 的模块地图没有登记 {rel}")

    def test_every_indexed_module_is_documented(self) -> None:
        """新增模块必须在 DEV.md 里出现，否则它就是"没人知道存在"的代码。"""
        tool = _load_tool()
        undocumented = [
            rel for rel, _abs in tool.iter_sources(ROOT)
            if f"`{rel}`" not in self.text
        ]
        self.assertFalse(
            undocumented,
            "以下模块已进入 code-map 但没写进 docs/DEV.md 的模块地图："
            + "、".join(undocumented),
        )


if __name__ == "__main__":
    unittest.main()
