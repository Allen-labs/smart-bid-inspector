"""文档结构与相对链接检查。

用法：
    python tools/check_docs.py            # 检查根 README.md 与 docs/**/*.md
    python tools/check_docs.py <目录>      # 检查指定目录下的 Markdown

检查项：
1. 每份文档有且只有一个一级标题（# ）
2. 代码围栏成对出现
3. 表格各行（忽略转义竖线）列数一致
4. 相对链接/图片路径存在（跳过 http、https、mailto、锚点与代码块）
5. 不包含已废弃的旧文档/旧路演路径

退出码：有任一问题为 1，否则为 0。
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from urllib.parse import unquote

REPO = Path(__file__).resolve().parents[1]
SKIP_PARTS = {".git", "node_modules", ".venv", "venv", "dist", "__pycache__", "release"}
LINK = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
STALE = (
    "docs/ppt/",
    "docs/演示包",
    "docs/需求清单与实现状态.md",
    "docs/同类产品对比.md",
    "docs/接口与数据契约.md",
    "docs/演示数据说明.md",
    "docs/需求对照-标前与标中.md",
)


def collect(base: Path) -> list[Path]:
    if base.name == "docs" and base.is_dir():
        docs_root = base
        root_readme = base.parent / "README.md"
    else:
        docs_root = base / "docs"
        root_readme = base / "README.md"
    files = sorted(docs_root.rglob("*.md")) if docs_root.is_dir() else []
    files = [f for f in files if not (SKIP_PARTS & set(f.relative_to(base).parts))]
    if root_readme.is_file():
        files.append(root_readme)
    return sorted(set(files), key=lambda p: (p != root_readme, str(p.resolve())))


def split_cells(line: str) -> list[str]:
    body = line.strip().strip("|")
    return [c.strip() for c in re.split(r"(?<!\\)\|", body)]


def check_file(path: Path, base: Path) -> list[str]:
    issues: list[str] = []
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    rel = path.relative_to(base).as_posix()
    in_code = False
    tables: list[list[tuple[int, str]]] = []
    current: list[tuple[int, str]] = []
    h1 = 0

    for number, line in enumerate(lines, 1):
        stripped = line.strip()
        if stripped.startswith("```"):
            in_code = not in_code
            if current:
                tables.append(current)
                current = []
            continue
        if in_code:
            continue
        if stripped.startswith("# "):
            h1 += 1
        if stripped.startswith("|"):
            current.append((number, line))
        elif current:
            tables.append(current)
            current = []
        for old in STALE:
            if old in line:
                issues.append(f"{rel}:{number} 引用了已废弃路径（{old}）")
        for match in LINK.finditer(line):
            raw = match.group(1).strip()
            if raw.startswith("<") and raw.endswith(">"):
                raw = raw[1:-1].strip()
            if not raw or raw.startswith("#"):
                continue
            if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", raw):
                if raw.startswith("file:"):
                    issues.append(f"{rel}:{number} 不应使用 file:// 链接")
                continue
            target = raw.split("#", 1)[0].split("?", 1)[0].strip()
            if not target:
                continue
            try:
                target = unquote(target)
            except Exception:  # noqa: BLE001 - 非法转义按原样检查
                pass
            resolved = (path.parent / target).resolve()
            if not resolved.exists():
                issues.append(f"{rel}:{number} 相对链接不存在：{raw}")
    if current:
        tables.append(current)
    if in_code:
        issues.append(f"{rel} 代码围栏未闭合")
    if h1 != 1:
        issues.append(f"{rel} 一级标题数量为 {h1}，应为 1")

    for table in tables:
        counts = {len(split_cells(line)) for _, line in table}
        if len(counts) > 1:
            issues.append(f"{rel}:{table[0][0]} 表格列数不一致：{sorted(counts)}")
    return issues


def main() -> int:
    base = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else REPO
    files = collect(base)
    if not files:
        print(f"未找到 Markdown 文档：{base}")
        return 1
    problems: list[str] = []
    for path in files:
        problems.extend(check_file(path, base))
    print(f"检查 {len(files)} 份文档，共 {sum(len(f.read_text(encoding='utf-8').splitlines()) for f in files)} 行")
    if problems:
        for item in problems:
            print(f"[失败] {item}")
        print(f"问题合计 {len(problems)}")
        return 1
    print("文档检查通过：标题、代码围栏、表格与相对链接均正常。")
    return 0


if __name__ == "__main__":
    sys.exit(main())