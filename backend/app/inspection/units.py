"""把解析结果切成可以逐条判断的条款单元。

目录行、页眉页脚、页码不是条款，切掉；表格按行切，每行一个单元。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.schemas.document import ParsedDocument

TOC_RE = re.compile(r"(\.{4,}|…{2,}|\s{6,}\d+\s*$)")
PAGE_NO_RE = re.compile(r"^\s*(第\s*\d+\s*页|\d+\s*/\s*\d+|-?\s*\d+\s*-?)\s*$")
SENTENCE_SPLIT = re.compile(r"(?<=[。；;])")
HAS_WORD_RE = re.compile(r"[\u4e00-\u9fa5A-Za-z]")


@dataclass(frozen=True)
class Unit:
    text: str
    page_no: int
    bbox: tuple[float, float, float, float]
    block_index: int


def keep(text: str, min_length: int) -> bool:
    if len(text) < min_length or not HAS_WORD_RE.search(text):
        return False
    return not (TOC_RE.search(text) or PAGE_NO_RE.match(text))


def split_units(doc: ParsedDocument, min_length: int = 12) -> list[Unit]:
    units: list[Unit] = []
    for index, block in enumerate(doc.blocks):
        if block.kind == "table" and block.table:
            for row in block.table:
                text = " ".join(cell for cell in row if cell).strip()
                if keep(text, max(4, min_length // 3)):  # 表格行通常很短，门槛放宽
                    units.append(Unit(text, block.page_no, block.bbox, index))
            continue
        for piece in SENTENCE_SPLIT.split(block.text):
            text = piece.strip()
            if keep(text, min_length):
                units.append(Unit(text, block.page_no, block.bbox, index))
    return units
