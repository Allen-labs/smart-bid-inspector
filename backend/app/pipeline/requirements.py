"""招标文件要求抽取（确定性部分）。

标记符号、义务词、后果词、类别关键词全部来自领域包，不在代码里写死。
语义部分（不可量化的要求、隐含要求）由模型补充，输出仍走同一套 Requirement 结构。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from app.schemas.document import ParsedDocument

CLAUSE_RE = re.compile(
    r"^\s*((?:\d+(?:\.\d+)*)|(?:[一二三四五六七八九十]+[、．.])|(?:（[一二三四五六七八九十]+）)|(?:第[一二三四五六七八九十\d]+[条款]))"
)
VALUE_RE = re.compile(
    r"(≥|≤|>=|<=|>|<|不低于|不高于|不少于|不超过|以上|以下)?\s*"
    r"(\d+(?:\.\d+)?)\s*"
    r"(%|％|元|万元|台|套|人|天|小时|个月|年|GB|MB|TB|英寸|kg|米|㎡|分|次|个|项|页|张|件|V|W|kW|Hz|℃|lm|cd/m²)?"
)
COMPARATORS = ("不低于", "不高于", "不少于", "不超过", "以上", "以下", "≥", "≤", ">=", "<=")


@dataclass
class Requirement:
    kind: str
    text: str
    page_no: int
    bbox: tuple
    marker: str | None = None
    marker_meaning: str | None = None
    obligation: str | None = None
    consequence: str | None = None
    values: list[str] = field(default_factory=list)
    clause_no: str | None = None
    source: str = "rule"


class Lexicon:
    def __init__(self, data: dict):
        self.markers: dict[str, str] = data.get("markers", {})
        self.obligations: list[str] = data.get("obligations", [])
        self.consequences: dict[str, str] = data.get("consequences", {})
        self.kinds: dict[str, list[str]] = data.get("kinds", {})
        self.skip_patterns: list[str] = data.get("skip_patterns", [])
        self.min_length: int = data.get("min_length", 12)

    @classmethod
    def load(cls, path: str | Path) -> Lexicon:
        return cls(yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {})


def classify(text: str, lex: Lexicon) -> str | None:
    best, best_score = None, 0
    for kind, words in lex.kinds.items():
        score = sum(1 for w in words if w in text)
        if score > best_score:
            best, best_score = kind, score
    return best


def extract(doc: ParsedDocument, lex: Lexicon) -> list[Requirement]:
    out: list[Requirement] = []
    for block in doc.blocks:
        units: list[tuple[str, tuple]] = []
        if block.kind == "table" and block.table:
            for row in block.table:
                cells = [c for c in row if c]
                if len(cells) >= 2:
                    units.append((" ".join(cells), block.bbox))
        else:
            units.append((block.text, block.bbox))

        for text, bbox in units:
            text = text.strip()
            if len(text) < lex.min_length:
                continue
            if any(re.search(p, text) for p in lex.skip_patterns):
                continue

            marker = next((m for m in lex.markers if m in text), None)
            obligation = next((o for o in lex.obligations if o in text), None)
            consequence_kw = next((k for k in lex.consequences if k in text), None)
            values = [m.group(0).strip() for m in VALUE_RE.finditer(text)][:6]

            has_hard = bool(marker or obligation or consequence_kw)
            has_quant = bool(values) and any(c in text for c in COMPARATORS)
            if not (has_hard or has_quant):
                continue

            kind = classify(text, lex)
            if kind is None:
                continue

            m = CLAUSE_RE.match(text)
            out.append(
                Requirement(
                    kind=kind,
                    text=text[:400],
                    page_no=block.page_no,
                    bbox=bbox,
                    marker=marker,
                    marker_meaning=lex.markers.get(marker) if marker else None,
                    obligation=obligation,
                    consequence=lex.consequences.get(consequence_kw) if consequence_kw else None,
                    values=values,
                    clause_no=m.group(1) if m else None,
                )
            )
    return out
