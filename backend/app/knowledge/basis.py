"""法规依据的共用解析与条款匹配。

规则依据统一写成《法规名称》（可选文号）第某条第（某）项；多部法规、多个条款可以并列。
这里只解析明确写出的名称与条款，不做语义推测，供规则一致性检查和引擎精确召回共同使用。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

CN = "一二三四五六七八九十百零"
TITLE = re.compile(r"《([^》]+)》")
DOCUMENT_NO = re.compile(r"（[^（）]*）")
ARTICLE = re.compile(
    rf"第([{CN}]+)条((?:第（[{CN}]+）项(?:\s*(?:和|及|、|，|,)?\s*第（[{CN}]+）项)*)*)"
)
ITEM = re.compile(rf"第（([{CN}]+)）项")
_TITLE_NOISE = re.compile(r"[\s《》〈〉()（）【】\[\]“”\"'‘’]+")


@dataclass(frozen=True)
class BasisReference:
    """一条明确依据：某部法规的某一条，或通知类文件的某一项。"""

    title: str
    document_no: str = ""
    article: str | None = None
    item: str | None = None


def normalize_title(title: str) -> str:
    """法规名称匹配键：忽略书名号、括号样式、空白和“中华人民共和国”前缀。"""
    value = _TITLE_NOISE.sub("", str(title or "")).casefold()
    return value.removeprefix("中华人民共和国")


def split_basis(basis: str) -> list[tuple[str, str, str]]:
    """依据按《法规名称》切开：[(法规名称, 紧跟的文号括注, 这一处引用的条文), ...]。"""
    basis = str(basis or "")
    out: list[tuple[str, str, str]] = []
    for start in TITLE.finditer(basis):
        end = basis.find("《", start.end())
        rest = basis[start.end() : end if end > 0 else len(basis)]
        number = DOCUMENT_NO.match(rest)
        articles = rest[number.end() :] if number else rest
        out.append((start.group(1).strip(), number.group(0) if number else "", articles))
    return out


def parse_articles(articles: str) -> list[tuple[str | None, str | None]]:
    """一处引用里的条文：[(条, 项), ...]。意见、通知这类文件只编到“第（三）项”，条为空。"""
    refs: list[tuple[str | None, str | None]] = []
    leftover = str(articles or "")
    for article in ARTICLE.finditer(leftover):
        items = ITEM.findall(article.group(2))
        if items:
            refs.extend((article.group(1), item) for item in items)
        else:
            refs.append((article.group(1), None))
        leftover = leftover.replace(article.group(0), "")
    refs.extend((None, item) for item in ITEM.findall(leftover))
    return refs


def parse_basis(basis: str) -> list[BasisReference]:
    """展开多部法规与多个条款；完全没有可解析依据时返回空列表。"""
    return [
        BasisReference(title, document_no, article, item)
        for title, document_no, articles in split_basis(basis)
        for article, item in parse_articles(articles)
    ]


def clause_matches(clause_no: str | None, text: str, article: str | None, item: str | None) -> bool:
    """知识块的编号与正文是否就是引用到的条款，不用相似度替代编号匹配。"""
    number = str(clause_no or "").strip()
    if article:
        base = f"第{article}条"
        if item:
            with_item = f"{base}第（{item}）项"
            return number == with_item or (number == base and f"（{item}）" in str(text or ""))
        # 通知类文件可能把一项写进条号；一条分成多段时各段仍使用同一个条号。
        return number == base or number.startswith(f"{base}第（")
    return bool(item) and number == f"（{item}）"


def clause_text(regulation: dict, article: str | None, item: str | None) -> str | None:
    """从法规种子的 clauses 中取引用原文；对不上返回 None。"""
    numbers = {clause["clause_no"]: clause["text"] for clause in regulation["clauses"]}
    if article and item:
        with_item = f"第{article}条第（{item}）项"
        if with_item in numbers:
            return numbers[with_item]
        if f"第{article}条" in numbers and f"（{item}）" in numbers[f"第{article}条"]:
            return numbers[f"第{article}条"]
        return None
    if article:
        if f"第{article}条" in numbers:
            return numbers[f"第{article}条"]
        return next((text for number, text in numbers.items() if number.startswith(f"第{article}条第")), None)
    if item and f"（{item}）" in numbers:
        return numbers[f"（{item}）"]
    return None
