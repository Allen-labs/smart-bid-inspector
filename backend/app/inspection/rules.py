"""规则包加载与匹配。规则内容全部来自领域包，不在代码里写死。

招标文件审查的规则带正则；投标文件审查的规则带等级、强度、依据与是否属于法定情形，
比对逻辑仍在 app/inspection/mid.py，规则的可配部分都在 packs/<领域包>/rules/mid_bid.yaml。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from app.core.config import PACKS_DIR
from app.inspection import packs

STRONG = "strong"
WEAK = "weak"

# 招标文件审查规则包的位置：走领域包注册表；注册表里没有时退回默认领域包的约定路径。
# 保留这个名字是为了不改动知识组已经在用的导入。
PRE_RULES_PATH = packs.rule_file("pre_tender") or (
    PACKS_DIR / packs.DEFAULT_PACK_ID / "rules" / "pre_tender.yaml"
)


@dataclass(frozen=True)
class Rule:
    id: str
    category: str
    category_name: str
    name: str
    grade: str
    basis: str
    patterns: tuple[re.Pattern[str], ...]
    exclude: tuple[str, ...] = ()
    numeric_group: int | None = None  # 需要按数值判断时：取正则的第几组
    numeric_max: int | None = None  # 该数值大于这个上限就不报
    strength: str = WEAK  # strong：单独即可定级；weak：需要模型或证据支持


@dataclass(frozen=True)
class Hit:
    rule: Rule
    snippet: str  # 命中处前后各取一点，逐字来自条款原文


@dataclass(frozen=True)
class MidRule:
    """投标文件审查的一条规则。"""

    id: str
    category: str
    category_name: str
    name: str
    grade: str
    basis: str
    strength: str = WEAK
    kind: str = "behavior"  # subject：主体关联线索；behavior：行为线索
    statutory: bool = False  # 是否属于法定“视为串通”情形
    model_review: bool = False  # 即使等级高也要送模型排除公共素材
    needs: str = ""  # 这一类依赖什么资料；空表示本系统可自行判定
    note: str = ""  # 规则自身的使用边界说明


@dataclass(frozen=True)
class MidConfig:
    """投标文件审查的规则包：规则、阈值、平台表列名映射。"""

    rules: dict[str, MidRule] = field(default_factory=dict)
    defaults: dict = field(default_factory=dict)
    platform_columns: dict[str, tuple[str, ...]] = field(default_factory=dict)
    version: str = "未知"


def load_pre_rules(path: Path | None = None) -> list[Rule]:
    file = path or packs.rule_file("pre_tender")
    if file is None or not Path(file).is_file():
        return []
    data = yaml.safe_load(Path(file).read_text(encoding="utf-8")) or {}
    rules: list[Rule] = []
    for item in data.get("rules", []):
        numeric = item.get("numeric") or {}
        rules.append(
            Rule(
                id=item["id"],
                category=item["category"],
                category_name=item["category_name"],
                name=item["name"],
                grade=item["grade"],
                basis=str(item.get("basis", "")),
                patterns=tuple(re.compile(p) for p in item["patterns"]),
                exclude=tuple(item.get("exclude", [])),
                numeric_group=numeric.get("group"),
                numeric_max=numeric.get("max"),
                strength=str(item.get("strength") or WEAK),
            )
        )
    return rules


def load_mid_config(path: Path | None = None) -> MidConfig:
    file = path or packs.rule_file("mid_bid")
    if file is None or not Path(file).is_file():
        return MidConfig()
    data = yaml.safe_load(Path(file).read_text(encoding="utf-8")) or {}
    rules = {
        str(item["id"]): MidRule(
            id=str(item["id"]),
            category=str(item.get("category") or str(item["id"]).split("-")[0]),
            category_name=str(item.get("category_name") or ""),
            name=str(item.get("name") or ""),
            grade=str(item.get("grade") or "疑似异常"),
            basis=str(item.get("basis") or ""),
            strength=str(item.get("strength") or WEAK),
            kind=str(item.get("kind") or "behavior"),
            statutory=bool(item.get("statutory", False)),
            model_review=bool(item.get("model_review", False)),
            needs=str(item.get("needs") or ""),
            note=str(item.get("note") or ""),
        )
        for item in data.get("rules", [])
    }
    columns = {
        str(key): tuple(str(word) for word in words)
        for key, words in (data.get("platform_columns") or {}).items()
    }
    return MidConfig(
        rules=rules,
        defaults=data.get("defaults") or {},
        platform_columns=columns,
        version=str(data.get("version") or "未知"),
    )


def match(text: str, rules: list[Rule]) -> list[Hit]:
    """一条条款命中了哪些规则。一条规则只报一次，取第一个命中的位置。"""
    hits: list[Hit] = []
    for rule in rules:
        if any(word in text for word in rule.exclude):
            continue
        for pattern in rule.patterns:
            found = pattern.search(text)
            if not found:
                continue
            if rule.numeric_group is not None:
                try:
                    value = int(found.group(rule.numeric_group))
                except (TypeError, ValueError):
                    continue
                if value > (rule.numeric_max or 0):
                    continue
            hits.append(Hit(rule, text[max(0, found.start() - 14) : found.end() + 26].strip()))
            break
    return hits
