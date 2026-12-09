"""Design-document consistency check (v3).

Usage: python check_docs.py <docs_dir>

What is checked
 1 requirement ids   duplicate definitions; referenced but never defined
 2 module ids        referenced but undefined; defined but never referenced;
                     module ids may only be defined in the document numbered 02
 3 endpoints         duplicate method + path rows across all documents
 4 tables            every row of a table has the same column count
 5 cross references  book titles that look internal but match no document
 6 heading numbers   H2 must not skip; H3 must not skip or repeat and must sit
                     under the chapter that has the same number
 7 section pointers  《文档》N.M, NN 的 N.M, 见 N.M, 第 N 章, NN（第 N 章）
                     must point to a section that exists
 8 format            every document starts with an H1

Exit code is 1 when any problem is found.
"""
from __future__ import annotations

import re
import sys
from collections import Counter
from pathlib import Path

INTERNAL_HINTS = ("需求梳理", "整体设计", "技术架构", "Harness", "MCP", "规格体系", "项目管理",
                 "通用性", "需求总表", "知识库体系", "错误码", "测试、评测", "术语表", "性能容量")
HTTP = {"GET", "POST", "PUT", "DELETE", "PATCH"}

RE_DEF = re.compile(r"^\|\s*(R-[A-Za-z0-9]+(?:-[A-Za-z0-9]+)?)\s*\|", re.M)
RE_REF = re.compile(r"\b(R-[A-Za-z0-9]+(?:-[A-Za-z0-9]+)?)\b")
M_DEF = re.compile(r"^\|\s*(M\d+)\s*\|", re.M)
M_REF = re.compile(r"\b(M\d+)\b")

PA = re.compile(r"《([^》]+)》\s*(第)?\s*(\d+)(?:\.(\d+))?")
PE1 = re.compile(r"(\d{2})\s*[（(]\s*(?:重点)?第\s*(\d+)\s*章")
PE2 = re.compile(r"(\d{2})\s*[（(]\s*((?:\d+)(?:、\d+)*)\s*章")
PB1 = re.compile(r"(?<![\d.])(\d{2})\s*的\s*((?:\d+)\.(?:\d+)|附录\s*[A-Z])")
PB2 = re.compile(r"(?<![\d.])(\d{2})\s*的\s*第\s*(\d+)\s*章")
PC = re.compile(r"(?:见|参见|详见)\s*(\d+)\.(\d+)")
PD = re.compile(r"第\s*(\d+)\s*[章节]")


def norm(text: str) -> str:
    return re.sub(r"\s+", "", text)


def split_tables(lines: list[str]) -> list[list[str]]:
    tables: list[list[str]] = []
    current: list[str] = []
    in_code = False
    for line in lines:
        if line.strip().startswith("```"):
            in_code = not in_code
            if current:
                tables.append(current)
                current = []
            continue
        if in_code:
            continue
        if line.lstrip().startswith("|"):
            current.append(line)
        elif current:
            tables.append(current)
            current = []
    if current:
        tables.append(current)
    return tables


def cells(line: str) -> list[str]:
    """按未转义的 | 切分表格行。

    表格单元格里的竖线按 Markdown 规范写作 `\\|`（例如 `pending\\|approved`），
    渲染时是一个普通竖线，不是列分隔符；直接 split("|") 会把这类行算成列数不一致。
    """
    body = line.strip().strip("|")
    parts = re.split(r"(?<!\\)\|", body)
    return [c.strip() for c in parts]


def parse_headings(text: str) -> dict:
    """Collect H1 title, numbered H2/H3 sections and numbering problems of one document."""
    h1 = ""
    h2: list[int] = []
    h3: list[tuple[int, int]] = []
    appendices: set[str] = set()
    issues: list[str] = []
    in_code = False
    current = None
    for line in text.split("\n"):
        if line.strip().startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue
        if not h1 and line.startswith("# "):
            h1 = line[2:].strip()
            continue
        m = re.match(r"^## (\d+)\. ", line)
        if m:
            current = int(m.group(1))
            h2.append(current)
            continue
        m = re.match(r"^## 附录 ([A-Z])", line)
        if m:
            current = None
            appendices.add(m.group(1))
            continue
        if line.startswith("## "):
            current = None
            continue
        m = re.match(r"^### (\d+)\.(\d+) ", line)
        if m:
            n, k = int(m.group(1)), int(m.group(2))
            h3.append((n, k))
            if current != n:
                issues.append(f"三级标题 {n}.{k} 不在第 {n} 章下（它所在的章：{current}）")
    if h2 and h2 != list(range(h2[0], h2[0] + len(h2))):
        issues.append(f"二级标题跳号：{h2}")
    for (n, k), count in Counter(h3).items():
        if count > 1:
            issues.append(f"三级标题重号：{n}.{k} 出现 {count} 次")
    by_chapter: dict[int, list[int]] = {}
    for n, k in set(h3):
        by_chapter.setdefault(n, []).append(k)
    for n, ks in sorted(by_chapter.items()):
        ks.sort()
        if ks != list(range(1, len(ks) + 1)):
            issues.append(f"第 {n} 章三级标题不连续：{ks}")
    return {"h1": h1, "h2": set(h2), "h3": set(h3), "appendices": appendices, "issues": issues}


def main() -> None:
    docs = Path(sys.argv[1])
    files = sorted(docs.glob("*.md"))
    texts = {f.name: f.read_text(encoding="utf-8") for f in files}
    parsed = {name: parse_headings(text) for name, text in texts.items()}
    derived = {n for n in texts if "需求总表" in n}
    source_text = "\n".join(t for n, t in texts.items() if n not in derived)
    all_text = "\n".join(texts.values())
    problems = 0

    print(f"文档 {len(files)} 份，共 {sum(len(t.splitlines()) for t in texts.values())} 行\n")

    # 1 需求编号
    defined = re.findall(RE_DEF.pattern, source_text, re.M)
    dup = sorted(k for k, v in Counter(defined).items() if v > 1)
    refs = {r for r in re.findall(RE_REF.pattern, all_text) if not re.fullmatch(r"R-[a-z]+", r)}
    undef = sorted(refs - set(defined))
    print(f"[需求编号] 定义 {len(set(defined))} 个；重复 {dup or '无'}；引用但未定义 {undef or '无'}")
    problems += len(dup) + len(undef)

    # 2 模块编号
    mdef: set[str] = set()
    wrong_place: list[str] = []
    for name, text in texts.items():
        found = re.findall(M_DEF.pattern, text, re.M)
        if found and not name.startswith("02-"):
            wrong_place.append(f"{name[:2]}:{','.join(found[:4])}")
        mdef.update(found)
    mrefs = set(re.findall(M_REF.pattern, all_text))
    print(f"[模块编号] 定义 {len(mdef)} 个；只在《整体设计》定义：{'是' if not wrong_place else '否 ' + str(wrong_place)}")
    print(f"           引用但未定义：{sorted(mrefs - mdef) or '无'}；定义但未引用：{sorted(mdef - mrefs) or '无'}")
    problems += len(wrong_place) + len(mrefs - mdef) + len(mdef - mrefs)

    # 3 接口
    endpoints: list[str] = []
    for text in texts.values():
        for table in split_tables(text.split("\n")):
            for line in table:
                row = cells(line)
                if len(row) >= 2 and row[0] in HTTP and row[1].startswith("/api/"):
                    endpoints.append(f"{row[0]} {row[1]}")
    ep_dup = sorted(k for k, v in Counter(endpoints).items() if v > 1)
    print(f"[接口] 共 {len(endpoints)} 条；重复 {ep_dup or '无'}")
    problems += len(ep_dup)

    # 4 表格
    bad = []
    for name, text in texts.items():
        for table in split_tables(text.split("\n")):
            # 用切分后的列数，不是数竖线：单元格内的 \| 是内容，不是分隔
            counts = {len(cells(line)) for line in table}
            if len(counts) > 1:
                bad.append((name, sorted(counts), table[0][:56]))
    print(f"[表格] 列数不一致：{len(bad)} 个")
    for name, counts, head in bad[:12]:
        print(f"    {name[:2]}  列数 {counts}  首行 {head}")
    problems += len(bad)

    # 5 交叉引用
    names: dict[str, str] = {}
    for name, info in parsed.items():
        stem = Path(name).stem
        short = stem.split("-", 1)[1] if "-" in stem else stem
        names[norm(short)] = name
        if "·" in info["h1"]:
            names[norm(info["h1"].split("·", 1)[1])] = name
    shorts = set(names)
    unmatched = []
    for title in sorted(set(re.findall(r"《([^》]+)》", all_text))):
        if not any(h in title for h in INTERNAL_HINTS):
            continue
        key = norm(title)
        if not any(key in s or s in key for s in shorts):
            unmatched.append(title)
    print(f"[交叉引用] 指向本文档集但找不到对应文件：{unmatched or '无'}")
    problems += len(unmatched)

    # 6 标题编号
    head_issues = [f"{name[:2]} {issue}" for name, info in parsed.items() for issue in info["issues"]]
    print(f"[标题编号] 问题 {len(head_issues)} 个")
    for issue in head_issues[:20]:
        print(f"    {issue}")
    problems += len(head_issues)

    # 7 章节指针
    by_prefix = {name[:2]: name for name in texts}
    dangling: list[str] = []

    def check(target: str, chapter: int, section: str | None, where: str, raw: str) -> None:
        info = parsed[target]
        ok = (chapter, int(section)) in info["h3"] if section else chapter in info["h2"]
        if not ok:
            dangling.append(f"{where} → 《{Path(target).stem.split('-', 1)[-1]}》{raw}")

    for name, text in texts.items():
        in_code = False
        for no, line in enumerate(text.split("\n"), 1):
            if line.strip().startswith("```"):
                in_code = not in_code
                continue
            if in_code or line.startswith("#"):
                continue
            where = f"{name[:2]}:{no}"
            outer: list[tuple[int, int]] = []
            for m in PE1.finditer(line):
                outer.append(m.span())
                if m.group(1) in by_prefix:
                    check(by_prefix[m.group(1)], int(m.group(2)), None, where, f"（第 {m.group(2)} 章）")
            for m in PE2.finditer(line):
                outer.append(m.span())
                if m.group(1) in by_prefix:
                    for chapter in m.group(2).split("、"):
                        check(by_prefix[m.group(1)], int(chapter), None, where, f"（{m.group(2)} 章）")
            for m in PA.finditer(line):
                outer.append(m.span())
                target = names.get(norm(m.group(1)))
                if not target:
                    continue  # external law or file
                check(target, int(m.group(3)), m.group(4), where, m.group(0)[len(m.group(1)) + 1:])
                rest = line[m.end():]
                if rest[:1] in "（(" and not m.group(4):
                    inner = re.match(r"[（(]([^（）()]*)[）)]", rest)
                    if inner:
                        for section in re.findall(r"\d+\.\d+", inner.group(1)):
                            a, b = section.split(".")
                            check(target, int(a), b, where, section)
            for m in PB1.finditer(line):
                outer.append(m.span())
                if m.group(1) in by_prefix:
                    ref = m.group(2)
                    if ref.startswith("附录"):
                        if re.sub(r"\s+", "", ref)[-1] not in parsed[by_prefix[m.group(1)]]["appendices"]:
                            dangling.append(f"{where} → {m.group(1)} {ref}")
                    else:
                        a, b = ref.split(".")
                        check(by_prefix[m.group(1)], int(a), b, where, ref)
            for m in PB2.finditer(line):
                outer.append(m.span())
                if m.group(1) in by_prefix:
                    check(by_prefix[m.group(1)], int(m.group(2)), None, where, f"第 {m.group(2)} 章")
            for m in PC.finditer(line):
                if not any(s <= m.start() < e for s, e in outer):
                    check(name, int(m.group(1)), m.group(2), where, m.group(0))
            for m in PD.finditer(line):
                if not any(s <= m.start() < e for s, e in outer):
                    check(name, int(m.group(1)), None, where, m.group(0))
    print(f"[章节指针] 指向不存在的章节：{len(dangling)} 个")
    for item in dangling[:30]:
        print(f"    {item}")
    problems += len(dangling)

    # 8 一级标题
    for name, text in texts.items():
        if not text.lstrip().startswith("# "):
            print(f"[格式] {name} 缺少一级标题")
            problems += 1

    print(f"\n问题合计 {problems}")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
