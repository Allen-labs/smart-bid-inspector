"""模板引用检查：拦住“字符串引用绑不上”这类静默失效。

背景：阅读器的三个容器原来写的是 ref="docxRef" 这种字符串引用，变量从组合式函数里解构出来。
类型检查不认为模板里的字符串引用“使用”了这个变量，于是报未使用；照提示删掉后，
PDF 与 Word 的在线预览一起失效，而静态检查、单测、构建全部是绿的。

规则（二选一，推荐第一种）：
1. 用函数式引用 :ref="bindXxx"，函数在 script 里有定义——显式、类型检查认得、生产构建下成立；
2. 确实要用字符串引用 ref="xxx" 时，xxx 必须是本组件 script 里直接写出来的 `ref()` 调用，
   这样编译器能识别成引用并在生产构建下正确绑定。从别的函数解构出来的不算。

用法：python backend/scripts/check_template_refs.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

FRONTEND_SRC = Path(__file__).resolve().parents[2] / "frontend" / "src"
STATIC_REF = re.compile(r'(?<![:\w-])ref="([A-Za-z_$][\w$]*)"')
FUNCTION_REF = re.compile(r':ref="([A-Za-z_$][\w$]*(?:\([^"]*\))?)"')


def _script_of(source: str) -> str:
    blocks = re.findall(r"<script\b[^>]*>(.*?)</script>", source, flags=re.S)
    return "\n".join(blocks)


def _declared_as_direct_ref(script: str, name: str) -> bool:
    """`const xxx = ref(...)` / `shallowRef(...)` / `useTemplateRef(...)`：编译器认得出的引用。"""
    return re.search(rf"\b(?:const|let)\s+{re.escape(name)}\s*=\s*(?:shallowRef|ref|useTemplateRef|customRef)\b", script) is not None


def _is_defined(script: str, name: str) -> bool:
    """函数式引用的名字在 script 里有定义（声明、解构或函数）。"""
    head = name.split("(")[0]
    return re.search(rf"\b{re.escape(head)}\b", script) is not None


def check(path: Path) -> list[str]:
    source = path.read_text(encoding="utf-8")
    script = _script_of(source)
    problems: list[str] = []
    for match in STATIC_REF.finditer(source):
        name = match.group(1)
        line = source.count("\n", 0, match.start()) + 1
        if _declared_as_direct_ref(script, name):
            continue
        hint = "script 里没有定义" if not _is_defined(script, name) else "不是本组件直接声明的 ref()"
        problems.append(f"{path.relative_to(FRONTEND_SRC)}:{line} 字符串引用 ref=\"{name}\"（{hint}），生产构建下绑不上；改用 :ref=\"函数\"")
    for match in FUNCTION_REF.finditer(source):
        name = match.group(1)
        line = source.count("\n", 0, match.start()) + 1
        head = name.split("(")[0]
        if not re.match(r"^[A-Za-z_$][\w$]*$", head) or head in {"null", "undefined"}:
            continue
        if not _is_defined(script, head):
            problems.append(f"{path.relative_to(FRONTEND_SRC)}:{line} 函数式引用 :ref=\"{name}\" 在 script 里没有定义")
    return problems


def main() -> int:
    if not FRONTEND_SRC.exists():
        print(f"找不到前端源码目录：{FRONTEND_SRC}")
        return 1
    problems: list[str] = []
    for path in sorted(FRONTEND_SRC.rglob("*.vue")):
        problems.extend(check(path))
    if problems:
        print(f"模板引用检查：失败 {len(problems)} 处")
        for item in problems:
            print(f"  {item}")
        return 1
    print("模板引用检查：通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
