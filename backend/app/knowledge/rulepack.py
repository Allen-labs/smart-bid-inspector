"""规则包结构：一条规则长什么样、怎么从正文里读出来、怎么写成可检索的文字。

规则条目的可执行属性放在版本的正文里，结构与领域包里的规则一致：
    id, category, category_name, name, grade, basis, patterns, exclude, numeric
规则生效以已发布版本为准；库里没有已发布规则时，引擎继续用规则包。
"""

from __future__ import annotations

import logging
from typing import Any

import yaml

log = logging.getLogger("inspector")

# 与规则包一致的字段；缺哪一项就用空值补上，引擎按 .get 取值时不会缺键。
PACK_KEYS = ("id", "category", "category_name", "name", "grade", "basis", "patterns", "exclude")


def parse_rule(content: str) -> dict[str, Any] | None:
    """从版本正文里读出一条规则；不是规则结构时返回 None。"""
    if not content or not content.strip():
        return None
    try:
        data = yaml.safe_load(content)
    except yaml.YAMLError as exc:
        log.debug("规则正文不是 YAML：%s", type(exc).__name__)
        return None
    if isinstance(data, list):
        data = data[0] if data else None
    if isinstance(data, dict) and "rules" in data and isinstance(data["rules"], list):
        data = data["rules"][0] if data["rules"] else None
    if not isinstance(data, dict) or not data.get("id"):
        return None
    return normalize_rule(data)


def normalize_rule(data: dict[str, Any]) -> dict[str, Any]:
    """补齐规则包的字段：数值与列表一律转成引擎能直接用的类型。"""
    rule: dict[str, Any] = {
        "id": str(data.get("id") or "").strip(),
        "category": str(data.get("category") or "").strip(),
        "category_name": str(data.get("category_name") or "").strip(),
        "name": str(data.get("name") or "").strip(),
        "grade": str(data.get("grade") or "").strip(),
        "basis": str(data.get("basis") or "").strip(),
        "patterns": [str(item) for item in (data.get("patterns") or [])],
        "exclude": [str(item) for item in (data.get("exclude") or [])],
    }
    numeric = data.get("numeric")
    if isinstance(numeric, dict) and numeric:
        rule["numeric"] = {key: numeric[key] for key in ("group", "max") if key in numeric}
    return rule


def rule_search_text(rule: dict[str, Any]) -> str:
    """一条规则写成可检索的文字：编号、名称、类别、等级、依据与判定信号。

    与旧规则库种子的写法一致，迁移过来的老条目与新条目在检索里是同一种文字。
    """
    lines = [
        f"规则 {rule.get('id', '')}：{rule.get('name', '')}",
        f"类别：{rule.get('category', '')} {rule.get('category_name', '')}".rstrip(),
        f"等级：{rule.get('grade', '')}",
        f"依据：{rule.get('basis', '')}",
        "判定信号：" + "；".join(rule.get("patterns") or []),
    ]
    if rule.get("exclude"):
        lines.append("排除情形：" + "、".join(rule["exclude"]))
    return "\n".join(lines)


def dump_rule(rule: dict[str, Any]) -> str:
    """把一条规则写成版本正文（与规则包同结构的 YAML）。"""
    ordered = {key: rule[key] for key in PACK_KEYS if key in rule}
    if rule.get("numeric"):
        ordered["numeric"] = rule["numeric"]
    return yaml.safe_dump(ordered, allow_unicode=True, sort_keys=False, default_flow_style=False)
