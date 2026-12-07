"""生成 docs/code-map.md：代码符号索引（自动、可校验、幂等）。

为什么存在
----------
`docs/DEV.md` 是手写的开发指南（模块职责、调用链、任务路由、不变量），
而「某个符号现在在哪一行」属于会随每次提交腐烂的信息：写进手写文档必然过期。
所以行号只放在本脚本生成的文件里，改完代码重跑一次即可。

用法
----
    python tools/gen_code_map.py            # 重新生成 docs/code-map.md
    python tools/gen_code_map.py --check    # 只比对不写；过期时退出码 1
    python tools/gen_code_map.py --stdout   # 打印到终端，不落盘
    python tools/gen_code_map.py --out PATH # 写到别处（调试用）

约束
----
- 只用标准库（ast / os / sys），不依赖 PySide6，也不 import 被索引的模块。
- 不写时间戳、不写绝对路径：同一份代码永远生成同一份文本（可幂等、可 diff）。
- 索引范围：`main.py` + `app/**/*.py`；跳过 `__pycache__`、测试与 tools。
"""
from __future__ import annotations

import argparse
import ast
import os
import sys
from typing import Dict, List, Sequence, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_OUT = os.path.join(ROOT, "docs", "code-map.md")
SKIP_DIRS = {"__pycache__"}
SKIP_NAMES = {"__init__.py"}

HEADER = """# code-map · 符号索引（自动生成）

> **不要手改这个文件。** 它由 `tools/gen_code_map.py` 用 `ast` 生成，
> 用途是「按名字查文件:行」——手写文档 `docs/DEV.md` 只写函数名，行号一律看这里。
>
> 重新生成：`python tools/gen_code_map.py`
> 只检查是否过期：`python tools/gen_code_map.py --check`（测试 `tests/test_dev_docs.py` 会跑这条）
> 维护规则：`docs/DEV.md` → 「这份文档怎么维护」
"""


# ---------------------------------------------------------------- AST 工具

def _clip(text: str, limit: int) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _doc_first(node) -> str:
    doc = ast.get_docstring(node) or ""
    for line in doc.splitlines():
        line = line.strip()
        if line:
            return _clip(line, 96)
    return ""


def _signature_of(node, lines: Sequence[str]) -> str:
    """取 `def ...:` 的完整签名（支持多行参数与返回注解），去掉结尾冒号。"""
    start = node.lineno - 1
    body_first = node.body[0].lineno - 1 if node.body else start
    chunk = " ".join(line.strip() for line in lines[start: max(start + 1, body_first)])
    chunk = " ".join(chunk.split())
    depth = 0
    for i, ch in enumerate(chunk):
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch == ":" and depth == 0:
            chunk = chunk[:i]
            break
    chunk = chunk.strip()
    for prefix in ("async def ", "def "):
        if chunk.startswith(prefix):
            chunk = chunk[len(prefix):]
            break
    return chunk


def _is_dataclass(node: ast.ClassDef) -> bool:
    for dec in node.decorator_list:
        name = ast.unparse(dec).strip()
        if name in ("dataclass", "dataclasses.dataclass"):
            return True
    return False


def _annotation(node) -> str:
    try:
        return ast.unparse(node.annotation)
    except Exception:
        return "?"


def _value(node) -> str:
    try:
        return _clip(ast.unparse(node), 72)
    except Exception:
        return "…"


def _all_caps(name: str) -> bool:
    letters = [c for c in name if c.isalpha()]
    return bool(letters) and all(c.isupper() for c in letters)


# ---------------------------------------------------------------- 单文件渲染

def render_module(rel_path: str, abs_path: str) -> Tuple[List[str], List[Tuple[str, str, int]]]:
    """返回 (markdown 行, 符号索引条目)。"""
    with open(abs_path, encoding="utf-8") as f:
        source = f.read()
    lines = source.splitlines()
    tree = ast.parse(source, filename=rel_path)

    out: List[str] = [f"## `{rel_path}` · {len(lines)} 行", ""]
    doc = _doc_first(tree)
    if doc:
        out += [f"> {doc}", ""]

    index: List[Tuple[str, str, int]] = []
    consts: List[str] = []
    classes: List[List[str]] = []
    funcs: List[str] = []

    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 \
                and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            consts.append(f"- `{name}` (L{node.lineno}) = `{_value(node.value)}`")
            index.append((name, rel_path, node.lineno))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            name = node.target.id
            default = f" = `{_value(node.value)}`" if node.value is not None else ""
            consts.append(
                f"- `{name}: {_annotation(node)}` (L{node.lineno}){default}")
            index.append((name, rel_path, node.lineno))
        elif isinstance(node, ast.ClassDef):
            kind = "数据类" if _is_dataclass(node) else "类"
            bases = ", ".join(ast.unparse(b) for b in node.bases)
            block: List[str] = [f"### `{node.name}` (L{node.lineno}) · {kind}"
                                + (f" · 基类 {bases}" if bases else "")]
            doc_line = _doc_first(node)
            if doc_line:
                block += ["", f"> {doc_line}"]
            fields_out: List[str] = []
            methods_out: List[str] = []
            for item in node.body:
                if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
                    default = f" = `{_value(item.value)}`" if item.value is not None else ""
                    fields_out.append(
                        f"- 字段 `{item.target.id}: {_annotation(item)}`{default}")
                    index.append((f"{node.name}.{item.target.id}", rel_path, item.lineno))
                elif isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    sig = _signature_of(item, lines)
                    doc_line = _doc_first(item)
                    tail = f" — {doc_line}" if doc_line else ""
                    methods_out.append(f"- `{sig}` (L{item.lineno}){tail}")
                    index.append((f"{node.name}.{item.name}", rel_path, item.lineno))
            if fields_out:
                block += ["", "**字段**", ""] + fields_out
            if methods_out:
                block += ["", "**方法**", ""] + methods_out
            block.append("")
            classes.append(block)
            index.append((node.name, rel_path, node.lineno))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            sig = _signature_of(node, lines)
            doc_line = _doc_first(node)
            tail = f" — {doc_line}" if doc_line else ""
            funcs.append(f"- `{sig}` (L{node.lineno}){tail}")
            index.append((node.name, rel_path, node.lineno))

    if consts:
        out += ["### 模块级名称", ""] + consts + [""]
    for block in classes:
        out += block
    if funcs:
        out += ["### 函数", ""] + funcs + [""]
    return out, index


# ---------------------------------------------------------------- 汇总

def iter_sources(root: str = ROOT) -> List[Tuple[str, str]]:
    """(相对路径, 绝对路径)，顺序稳定：main.py 在前，其余按路径排序。"""
    items: List[Tuple[str, str]] = []
    main_py = os.path.join(root, "main.py")
    if os.path.isfile(main_py):
        items.append(("main.py", main_py))
    for dirpath, dirnames, filenames in os.walk(os.path.join(root, "app")):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in sorted(filenames):
            if not name.endswith(".py") or name in SKIP_NAMES:
                continue
            abs_path = os.path.join(dirpath, name)
            rel = os.path.relpath(abs_path, root).replace(os.sep, "/")
            items.append((rel, abs_path))
    items.sort(key=lambda pair: (pair[0] != "main.py", pair[0]))
    return items


def build(root: str = ROOT) -> str:
    chunks: List[str] = [HEADER]
    index: List[Tuple[str, str, int]] = []
    for rel, abs_path in iter_sources(root):
        body, part_index = render_module(rel, abs_path)
        chunks.append("\n".join(body).rstrip() + "\n")
        index.extend(part_index)

    grouped: Dict[str, List[str]] = {}
    for name, rel, line in index:
        grouped.setdefault(name, []).append(f"`{rel}:{line}`")
    chunks.append("## 符号反查索引\n")
    chunks.append("按名字首字母排序；同一个名字在多处定义时并列列出（以调用点为准）。\n")
    for name in sorted(grouped, key=lambda s: (s.lower(), s)):
        chunks.append(f"- `{name}` → " + "、".join(grouped[name]))
    chunks.append("")
    return "\n".join(chunks).replace("\n\n\n", "\n\n")


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="生成 / 校验 docs/code-map.md")
    ap.add_argument("--check", action="store_true", help="只检查是否过期（退出码 1=过期）")
    ap.add_argument("--stdout", action="store_true", help="打印到终端，不写文件")
    ap.add_argument("--out", default=DEFAULT_OUT, help="输出路径（默认 docs/code-map.md）")
    args = ap.parse_args(argv)

    text = build()
    if args.stdout:
        sys.stdout.write(text)
        return 0

    target = os.path.abspath(args.out)
    if args.check:
        if not os.path.isfile(target):
            print(f"缺少 {target}，请运行：python tools/gen_code_map.py")
            return 1
        with open(target, encoding="utf-8") as f:
            current = f.read()
        if current == text:
            print("code-map 与代码一致")
            return 0
        old_lines = current.splitlines()
        new_lines = text.splitlines()
        for i, (a, b) in enumerate(zip(old_lines, new_lines), start=1):
            if a != b:
                print(f"code-map 已过期（首个差异在第 {i} 行）")
                print(f"  文档: {a[:100]}")
                print(f"  代码: {b[:100]}")
                break
        else:
            print(f"code-map 已过期（行数 {len(old_lines)} → {len(new_lines)}）")
        print("请运行：python tools/gen_code_map.py")
        return 1

    os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
    with open(target, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(f"已写入 {os.path.relpath(target, ROOT)}（{len(text.splitlines())} 行）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
