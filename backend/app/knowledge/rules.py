"""规则管理：库里已发布的规则、启停、强度、有效期与命中次数。

规则生效以库内已发布版本为准：引擎组调 published_rules 拿规则，库里没有已发布规则时返回空列表，
引擎继续用规则包。命中次数由引擎组在出线索后调 record_rule_hits 累计。
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import db
from app.core.errors import invalid, not_found
from app.kb.models import KBChunk
from app.knowledge.constants import COLLECTIONS, STRENGTHS
from app.knowledge.integrations import audit
from app.knowledge.models import KnowledgeItem, KnowledgeVersion
from app.knowledge.rulepack import normalize_rule, parse_rule

log = logging.getLogger("inspector")


def _today() -> date:
    return datetime.now(UTC).date()


async def published_rules(domain: str | None = None, *, only_executable: bool = False) -> list[dict]:
    """库里已发布、已启用、在有效期内的规则，结构与规则包一致。

    domain 传了就返回该领域的规则加公用规则；不传返回全部。
    only_executable 为真时只返回带判定信号（正则）的规则：投标文件审查规则与通用规则是自然语言规则，
    没有正则，引擎按原逻辑处理。

    规则正文不是规则包结构时跳过并记一笔日志：迁移过来的老条目可能是纯文字。
    """
    await db.startup()
    async with db.session_factory()() as session:
        stmt = (
            select(KnowledgeVersion.content)
            .join(KnowledgeItem, KnowledgeItem.published_version_id == KnowledgeVersion.id)
            .where(
                KnowledgeItem.collection == "rule",
                KnowledgeItem.status == "published",
                KnowledgeItem.enabled.is_(True),
                or_(KnowledgeItem.effective_from.is_(None), KnowledgeItem.effective_from <= _today()),
                or_(KnowledgeItem.effective_to.is_(None), KnowledgeItem.effective_to > _today()),
            )
            .order_by(KnowledgeItem.id)
        )
        if domain:
            stmt = stmt.where(or_(KnowledgeItem.domain == domain, KnowledgeItem.layer == "shared"))
        rows = (await session.execute(stmt)).scalars().all()

    out: list[dict] = []
    for content in rows:
        rule = parse_rule(content or "")
        if rule is None:
            log.debug("规则正文不是规则包结构，已跳过")
            continue
        if only_executable and not rule.get("patterns"):
            continue
        out.append(normalize_rule(rule))
    out.sort(key=lambda item: item.get("id") or "")
    return out


async def record_rule_hits(rule_ids: list[str] | set[str] | tuple[str, ...]) -> int:
    """引擎组出线索后调用：给命中的规则累计命中次数。rule_ids 可以是规则编号，也可以是条目编号。

    返回这次累计了多少条规则。命中次数只用于规则管理页面展示，不影响审查结论。
    """
    ids = {str(value).strip() for value in (rule_ids or []) if str(value).strip()}
    if not ids:
        return 0
    await db.startup()
    async with db.session_factory()() as session:
        # 规则分段上的条款号就是规则编号，所以按编号也能找到条目
        by_clause = select(KBChunk.item_id).where(KBChunk.clause_no.in_(ids), KBChunk.item_id.is_not(None))
        stmt = (
            update(KnowledgeItem)
            .where(
                KnowledgeItem.collection == "rule",
                or_(KnowledgeItem.id.in_(ids), KnowledgeItem.id.in_(by_clause)),
            )
            .values(hit_count=KnowledgeItem.hit_count + 1)
        )
        result = await session.execute(stmt)
        await session.commit()
        return int(result.rowcount or 0)


async def list_rules(
    session: AsyncSession,
    *,
    status: str | None = None,
    collection: str | None = "rule",
    domain: str | None = None,
    q: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[KnowledgeItem], int]:
    """规则管理列表：每条带启用状态、有效期、强度、命中次数（都在条目上，接口层负责展开）。"""
    stmt = select(KnowledgeItem)
    count_stmt = select(func.count()).select_from(KnowledgeItem)
    filters = []
    if collection:
        if collection not in COLLECTIONS:
            raise invalid(f"未知的知识集合：{collection}", detail="可选：" + "、".join(COLLECTIONS))
        filters.append(KnowledgeItem.collection == collection)
    if status:
        filters.append(KnowledgeItem.status == status)
    if domain:
        filters.append(KnowledgeItem.domain == domain)
    if q and q.strip():
        keyword = f"%{q.strip()}%"
        content_hit = select(KnowledgeVersion.item_id).where(KnowledgeVersion.content.ilike(keyword))
        filters.append(
            or_(
                KnowledgeItem.title.ilike(keyword),
                KnowledgeItem.source.ilike(keyword),
                KnowledgeItem.id.in_(content_hit),
            )
        )
    for condition in filters:
        stmt = stmt.where(condition)
        count_stmt = count_stmt.where(condition)
    total = int((await session.execute(count_stmt)).scalar_one())
    stmt = (
        stmt.order_by(KnowledgeItem.title.asc(), KnowledgeItem.id.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list((await session.execute(stmt)).scalars()), total


async def update_rule(
    session: AsyncSession,
    rule_id: str,
    *,
    enabled: bool | None = None,
    strength: str | None = None,
    effective_from: date | None = None,
    effective_to: date | None = None,
    user: Any = None,
) -> KnowledgeItem:
    """启停、强度、有效期：这三项是条目属性，不是内容，改它们不需要发新版本。"""
    item = await session.get(KnowledgeItem, rule_id)
    if item is None:
        raise not_found("规则条目", rule_id)
    before = {
        "enabled": item.enabled,
        "strength": item.strength,
        "effective_from": item.effective_from.isoformat() if item.effective_from else None,
        "effective_to": item.effective_to.isoformat() if item.effective_to else None,
    }
    if strength is not None:
        if strength not in STRENGTHS:
            raise invalid(f"未知的规则强度：{strength}", detail="可选：" + "、".join(STRENGTHS))
        item.strength = strength
    if enabled is not None:
        item.enabled = bool(enabled)
    if effective_from is not None:
        item.effective_from = effective_from
    if effective_to is not None:
        item.effective_to = effective_to
    if item.effective_from and item.effective_to and item.effective_to <= item.effective_from:
        raise invalid("失效时间要晚于生效时间")
    await session.commit()
    await session.refresh(item)
    await audit(
        session,
        user,
        "knowledge.rule_update",
        "knowledge_item",
        item.id,
        before=before,
        after={
            "enabled": item.enabled,
            "strength": item.strength,
            "effective_from": item.effective_from.isoformat() if item.effective_from else None,
            "effective_to": item.effective_to.isoformat() if item.effective_to else None,
        },
    )
    return item


async def rule_detail(session: AsyncSession, item: KnowledgeItem) -> dict:
    """规则管理页面要的一条：规则编号、名称、依据等来自已发布版本的正文。"""
    version = None
    if item.published_version_id:
        version = await session.get(KnowledgeVersion, item.published_version_id)
    rule = parse_rule(version.content) if version else None
    return {
        "id": item.id,
        "rule_id": rule.get("id") if rule else None,
        "title": item.title,
        "collection": item.collection,
        "layer": item.layer,
        "domain": item.domain,
        "status": item.status,
        "enabled": item.enabled,
        "strength": item.strength,
        "wording": item.wording,
        "effective_from": item.effective_from,
        "effective_to": item.effective_to,
        "hit_count": item.hit_count,
        "needs_recheck": item.needs_recheck,
        "recheck_reason": item.recheck_reason,
        "source": item.source,
        "source_url": item.source_url,
        "grade": rule.get("grade") if rule else None,
        "basis": rule.get("basis") if rule else None,
        "category": rule.get("category") if rule else None,
        "category_name": rule.get("category_name") if rule else None,
        "updated_at": item.updated_at,
    }
