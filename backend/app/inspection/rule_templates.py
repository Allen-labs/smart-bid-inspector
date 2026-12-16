"""规则模板：多组规则启停/强度方案，项目可加载指定模板，避免彼此冲突。

内置“标准模板”不做覆盖；管理员可通过自然语言生成自定义模板（停用某类规则、强化某类规则等），
项目设置里选择后只影响该项目后续新运行，不改历史结论。
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.inspection.rules import load_mid_config, load_pre_rules
from app.models import RuleTemplate

BUILTIN_STANDARD = "builtin-standard"
BUILTIN_TEMPLATES = [
    {
        "id": BUILTIN_STANDARD,
        "name": "标准模板（全量规则）",
        "description": "全部 55 条规则按标准强度执行，适合常规项目。",
        "rules": {},
    },
]


def _all_rule_meta() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for rule in load_pre_rules():
        rows.append({"code": rule.id, "name": rule.name, "category": rule.category, "category_name": rule.category_name, "stage": "pre"})
    for rule in load_mid_config().rules.values():
        rows.append({"code": rule.id, "name": rule.name, "category": rule.category, "category_name": rule.category_name, "stage": "mid"})
    return rows


async def ensure_builtins(session: AsyncSession) -> None:
    for item in BUILTIN_TEMPLATES:
        row = await session.get(RuleTemplate, item["id"])
        if row is None:
            session.add(
                RuleTemplate(
                    id=item["id"],
                    name=item["name"],
                    description=item["description"],
                    rules=item["rules"],
                    builtin=True,
                    created_by="system",
                )
            )
    await session.flush()


async def list_templates(session: AsyncSession) -> list[RuleTemplate]:
    await ensure_builtins(session)
    return list((await session.execute(select(RuleTemplate).order_by(RuleTemplate.builtin.desc(), RuleTemplate.created_at))).scalars())


def template_counts(rules: dict[str, Any]) -> tuple[int, int]:
    """返回(启用规则数, 强化规则数)，仅用于列表展示。"""
    disabled = sum(1 for cfg in rules.values() if cfg.get("enabled") is False)
    total = len(_all_rule_meta())
    strong = sum(1 for cfg in rules.values() if cfg.get("strength") == "strong")
    return max(0, total - disabled), strong


KEYWORD_CATEGORY: list[tuple[tuple[str, ...], str]] = [
    (("同人编制", "同一编制", "文档属性", "作者", "创建时间"), "B1"),
    (("联系人", "联系电话", "人员一致", "代表"), "B2"),
    (("文本相似", "章节", "文件异常", "雷同"), "B3"),
    (("混装", "相互混装"), "B4"),
    (("评标", "打分", "评分", "专家"), "B5"),
    (("股东", "股权", "实际控制人", "关联企业"), "B6"),
    (("保证金", "账户", "出账", "同源"), "B7"),
    (("报价", "清单", "价格"), "B8"),
    (("上传", "机器码", "加密锁", "制作机器"), "B9"),
    (("陪标", "约定", "中标"), "B10"),
    (("招标文件", "排他", "资格", "业绩", "市场壁垒", "评分办法", "所有制"), "A"),
]


def parse_natural_template(text: str, name: str = "") -> dict[str, Any]:
    """把一段中文规则要求解析为模板覆盖项（确定性解析，不联网也能用）。

    支持：按规则编号、规则名称、类别名称或常见特征词指定；支持停用/关闭、只看、
    强化/从严、弱化等表达。无法识别时明确报错，不生成空模板。
    """
    source = (text or "").strip()
    if not source:
        raise ValueError("请先描述要调整的规则或关注范围")
    meta = _all_rule_meta()
    by_code = {row["code"].lower(): row for row in meta}
    overrides: dict[str, dict[str, Any]] = {}
    only_mode = False
    matched_any = False

    def add(codes: set[str], *, enabled: bool | None = None, strength: str | None = None) -> None:
        nonlocal matched_any
        for code in codes:
            matched_any = True
            entry = overrides.setdefault(code, {})
            if enabled is not None:
                entry["enabled"] = enabled
            if strength is not None:
                entry["strength"] = strength

    clauses = [part.strip() for part in re.split(r"[。；;，," + chr(10) + r"]+", source) if part.strip()]
    for clause in clauses:
        lowered = clause.lower()
        matched: set[str] = set()
        # 1. 规则编号
        for code in re.findall(r"[abAB]\d{1,2}-\d{2}", clause):
            if code.lower() in by_code:
                matched.add(code.upper())
        # 2. 类别编号（独立出现，如 B1 / A3）
        for cat in re.findall(r"(?<![A-Za-z0-9])([ABab]\d{1,2})(?!-|\d)", clause):
            cat_up = cat.upper()
            matched.update(row["code"] for row in meta if row["category"] == cat_up)
        # 3. 类别名与特征词
        for row in meta:
            if row["category_name"] and row["category_name"] in clause and len(row["category_name"]) >= 2:
                matched.add(row["code"])
            if row["name"] and row["name"] in clause and len(row["name"]) >= 4:
                matched.add(row["code"])
        for words, cat in KEYWORD_CATEGORY:
            if any(word in clause for word in words):
                if cat == "A":
                    matched.update(row["code"] for row in meta if row["category"].startswith("A"))
                else:
                    matched.update(row["code"] for row in meta if row["category"] == cat)
        if not matched:
            continue
        if any(word in lowered for word in ["停用", "关闭", "不启用", "不查", "排除", "取消", "删除"]):
            add(matched, enabled=False)
        elif any(word in lowered for word in ["只看", "仅保留", "只启用", "只查", "仅查", "仅关注"]):
            only_mode = True
            add(matched, enabled=True)
        elif any(word in lowered for word in ["弱化", "降低", "从轻", "设为弱", "调弱"]):
            add(matched, enabled=True, strength="weak")
        elif any(word in lowered for word in ["强化", "从严", "提高", "从重", "设为强", "调强"]):
            add(matched, enabled=True, strength="strong")
        else:
            add(matched, enabled=True)

    if not matched_any:
        raise ValueError("没有识别到具体规则或类别；请写明规则名称、编号或“同人编制/联系人/评标打分”等类别")
    if only_mode:
        for row in meta:
            if not any(overrides.get(code, {}).get("enabled") is True for code in [row["code"]]):
                overrides.setdefault(row["code"], {})["enabled"] = False
    clean_name = (name or "").strip()
    if not clean_name:
        clean_name = "自然语言模板 " + datetime.now().strftime("%m-%d %H:%M")
    return {
        "name": clean_name[:80],
        "description": source[:500],
        "rules": overrides,
    }


def merge_rule_state(base: dict[str, dict], override: dict[str, Any] | None) -> dict[str, dict]:
    merged: dict[str, dict] = {code: dict(cfg) for code, cfg in (base or {}).items()}
    for code, cfg in (override or {}).items():
        entry = merged.setdefault(str(code), {"enabled": True, "strength": None})
        if isinstance(cfg, dict):
            if "enabled" in cfg:
                entry["enabled"] = bool(cfg["enabled"])
            if cfg.get("strength") in ("strong", "weak"):
                entry["strength"] = cfg["strength"]
    return merged