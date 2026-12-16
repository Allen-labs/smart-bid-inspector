"""外部关系：把外部事实并入关联图谱。

同一股东、同一实际控制人、同一地址、同一电话、历史共同投标：两家投标人之间命中一条就出一条边，
每条边都带来源与数据截至时间（事实里已有），进图谱时作为一条带证据的边。

引擎组按《接口与数据契约》§7 调用 project_relations(session, project_id)：
返回 [{id, source, target, label, category, grade, count}]，source 与 target 是投标人编号。
另外提供 summarize_relations()：把外部事实归纳成待人工确认的线索，模型不可用时如实说明原因。
"""

from __future__ import annotations

import json
import logging
import re
from itertools import combinations

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.external.models import LEVEL_UNVERIFIED, ExternalFact
from app.models import Bidder

log = logging.getLogger("inspector")

CATEGORY = "外部关联"
# 关系类别：字段名 → （边上的说法, 等级, 事实里的键）
RELATION_KINDS: tuple[tuple[str, str, str, str], ...] = (
    ("shareholder", "同一股东", "重点核查", "shareholders"),
    ("controller", "同一实际控制人", "重点核查", "controller"),
    ("legal_person", "同一单位负责人", "重点核查", "legal_person"),
    ("address", "同一注册地址", "疑似异常", "address"),
    ("phone", "同一联系电话", "疑似异常", "phone"),
    ("co_bid", "历史共同投标", "一般关注", "co_bids"),
)
# 事实里的字段可能是中文表头（快照是人工导入的表），两种写法都认
FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    "shareholders": ("shareholders", "股东", "股东名称", "投资人"),
    "controller": ("controller", "实际控制人", "最终受益人"),
    "legal_person": ("legal_person", "法定代表人", "单位负责人", "负责人"),
    "address": ("address", "注册地址", "地址", "住所"),
    "phone": ("phone", "联系电话", "电话", "手机"),
    "co_bids": ("co_bids", "历史共同投标", "共同投标项目", "共同投标记录", "中标记录"),
    "credit_code": ("credit_code", "统一社会信用代码", "信用代码"),
}
_PHONE_CLEAN = re.compile(r"[^\d]")


def is_demo_fact(row: ExternalFact) -> bool:
    """演示标记只认 JSON 布尔值 true；缺失、null 与 false 都不是演示事实。"""
    return isinstance(row.facts, dict) and row.facts.get("demo") is True


def non_demo_facts_query(project_id: str) -> Select[tuple[ExternalFact]]:
    """项目事实的共享演示隔离条件；``IS NOT TRUE`` 会放行缺失键、null 和 false。"""
    return select(ExternalFact).where(
        ExternalFact.project_id == project_id,
        ExternalFact.facts["demo"].as_boolean().is_not(True),
    )


def confirmed_facts_query(project_id: str) -> Select[tuple[ExternalFact]]:
    """可供关系、图谱、缓存和评级使用的事实：已核实且不是演示数据。"""
    return non_demo_facts_query(project_id).where(ExternalFact.level != LEVEL_UNVERIFIED)


def _values(facts: dict, key: str) -> list[str]:
    """从事实里取一个字段的取值，统一成字符串列表。

    快照是人工导入的表，同一个字段的表头写法不一：「历史共同投标」「历史共同投标项目」是同一个字段。
    所以四个字以上的中文表头按“包含”认；两三个字的（股东、电话、地址）只认完全一样，免得把
    「项目负责人」当成登记里的单位负责人。
    """
    for source in (facts, facts.get("record") if isinstance(facts.get("record"), dict) else {}):
        if not isinstance(source, dict):
            continue
        for name, value in source.items():
            if not _is_field(name, key):
                continue
            if isinstance(value, list):
                return [str(item).strip() for item in value if str(item).strip()]
            if isinstance(value, dict):
                return [str(item).strip() for item in value.values() if str(item).strip()]
            text = str(value or "").strip()
            return [text] if text else []
    return []


def _is_field(name: object, key: str) -> bool:
    text = str(name or "").strip()
    for alias in FIELD_ALIASES.get(key, (key,)):
        if text == alias or (len(alias) >= 4 and not alias.isascii() and alias in text):
            return True
    return False


def _normalize(kind: str, value: str) -> str:
    text = value.strip()
    if kind == "phone":
        return _PHONE_CLEAN.sub("", text)
    return re.sub(r"\s+", "", text)


_BLANK = {"无", "-", "—", "/", "暂无", "没有"}


def split_projects(values: list[str]) -> list[str]:
    """历史共同投标在快照里是一段文字时，拆成一个个项目：「A 项目；B 项目」。

    只有项目名参与“两家是否共同参投过”的比对，所以同一项目在两家的格子里的写法要一致；
    「无」这类没填项目的值不算数。
    """
    items: list[str] = []
    for value in values:
        for part in re.split(r"[；;，,\n、|]", value):
            part = part.strip()
            if part and part not in _BLANK:
                items.append(part)
    return items


async def project_relations(session: AsyncSession, project_id: str) -> list[dict]:
    """项目下投标人之间的外部关系。source 与 target 是投标人编号。"""
    rows = [
        row
        for row in (await session.execute(confirmed_facts_query(project_id))).scalars()
        if not is_demo_fact(row)  # 数据库条件之外再守一道，演示事实绝不进关系计算
    ]
    if not rows:
        return []
    bidder_ids = list({row.bidder_id for row in rows})
    known = {
        bid
        for (bid,) in (await session.execute(select(Bidder.id).where(Bidder.id.in_(bidder_ids)))).all()
    }
    # 每家投标人每个字段取最新一条事实；事实里没有的字段不参与比对
    latest: dict[tuple[str, str], dict] = {}
    for row in sorted(rows, key=lambda item: item.queried_at):
        facts = row.facts or {}
        for kind, _label, _grade, key in RELATION_KINDS:
            values = _values(facts, key)
            if kind == "co_bid":
                values = split_projects(values)
            if values:
                latest[(row.bidder_id, kind)] = {
                    "shown": {_normalize(kind, value): value for value in values},
                    "source": row.source or row.verifier_id,
                    "as_of": row.data_as_of or "",
                }
    edges: list[dict] = []
    for kind, label, grade, _key in RELATION_KINDS:
        for left, right in combinations(sorted(known), 2):
            a = latest.get((left, kind))
            b = latest.get((right, kind))
            if not a or not b:
                continue
            shared = a["shown"].keys() & b["shown"].keys()
            if not shared:
                continue
            edges.append(
                {
                    "id": f"{kind}:{left}:{right}",
                    "kind": kind,
                    "source": left,
                    "target": right,
                    "label": label,
                    "category": CATEGORY,
                    "grade": grade,
                    "count": len(shared),
                    # 相同项在两份事实里各自的写法，以及出处与数据截至时间：线索要能回到来源
                    "shared": [
                        {"left": a["shown"][value], "right": b["shown"][value]} for value in sorted(shared)
                    ],
                    "sources": [a["source"], b["source"]],
                    "as_of": [a["as_of"], b["as_of"]],
                }
            )
    return edges


def _rule_summary(relations: list[dict], names: dict[str, str]) -> list[dict]:
    """模型不可用时的兜底归纳：只说事实，不下结论。"""
    clues: list[dict] = []
    for edge in relations:
        left = names.get(edge["source"], edge["source"])
        right = names.get(edge["target"], edge["target"])
        clues.append(
            {
                "title": f"{edge['label']}：{left}与{right}",
                "reason": f"{left}与{right}{edge['label']}，共 {edge['count']} 项相同。",
                "suggestion": "请核对两家投标人的工商登记信息或历史投标记录，确认是否需要进一步核查。",
                "category": CATEGORY,
                "grade": edge["grade"],
                "channel": "needs_human",
                "relation_ids": [edge["id"]],
                "judged_by": "rule",
                "note": "未启用模型研判，以上为规则结论",
            }
        )
    return clues


async def summarize_relations(
    session: AsyncSession,
    project_id: str,
    relations: list[dict] | None = None,
) -> list[dict]:
    """把外部关系归纳成待人工确认的线索。模型没配置或调用失败时如实写明原因，不假装有模型结论。"""
    relations = relations if relations is not None else await project_relations(session, project_id)
    if not relations:
        return []
    bidder_ids = list({edge["source"] for edge in relations} | {edge["target"] for edge in relations})
    names = {
        bid: name
        for bid, name in (
            await session.execute(select(Bidder.id, Bidder.name).where(Bidder.id.in_(bidder_ids)))
        ).all()
    }
    clues = _rule_summary(relations, names)
    try:
        from app.llm.client import chat, first_provider
    except ImportError:
        return clues
    provider = first_provider()
    if provider is None:
        for clue in clues:
            clue["note"] = "模型未配置，未启用模型研判，以上为规则结论"
        return clues
    models = provider.get("models") or [{}]
    model = models[0].get("remote_name") or models[0].get("id")
    facts = [
        {
            "关系": edge["label"],
            "甲方": names.get(edge["source"], edge["source"]),
            "乙方": names.get(edge["target"], edge["target"]),
            "相同项数": edge["count"],
        }
        for edge in relations
    ]
    prompt = (
        "下面是两家投标人之间的外部关联事实。请把每一条归纳成一句待人工确认的线索，"
        "先说事实再说含义，不要下结论，不要编造事实。\n"
        f"事实：{json.dumps(facts, ensure_ascii=False)}\n"
        '返回 JSON 数组，每项形如 {"title":"","reason":"","suggestion":""}。'
    )
    try:
        result = await chat(
            [{"role": "user", "content": prompt}],
            base_url=provider["base_url"],
            api_key=provider.get("api_key"),
            model=model,
            timeout=30.0,
            max_tokens=800,
            reasoning_effort="none",
        )
    except Exception as exc:  # noqa: BLE001 - 模型调用失败不影响已经有的规则结论
        log.warning("归纳外部关系时模型调用失败：%s %s", type(exc).__name__, exc)
        for clue in clues:
            clue["note"] = "模型调用失败，未启用模型研判，以上为规则结论"
        return clues
    if not result.ok or not result.content:
        for clue in clues:
            clue["note"] = "模型未返回可用结论，未启用模型研判，以上为规则结论"
        return clues
    try:
        text = result.content.strip()
        start, end = text.find("["), text.rfind("]")
        parsed = json.loads(text[start : end + 1]) if start >= 0 and end > start else []
    except (ValueError, json.JSONDecodeError):
        for clue in clues:
            clue["note"] = "模型返回的不是可解析的结论，未启用模型研判，以上为规则结论"
        return clues
    for index, item in enumerate(parsed):
        if not isinstance(item, dict) or index >= len(clues):
            continue
        clue = clues[index]
        clue["title"] = str(item.get("title") or clue["title"])[:200]
        clue["reason"] = str(item.get("reason") or clue["reason"])[:1000]
        clue["suggestion"] = str(item.get("suggestion") or clue["suggestion"])[:500]
        clue["judged_by"] = "rule+model"
        clue["note"] = ""
    return clues
