"""知识沉淀：项目里标记“建议沉淀” → 生成候选 → 审核后入库。

触发场景：模型发现规则没覆盖的问题、误报被人工驳回、复核时给出更好的改法、发现新型冲突、
某个项目的规格覆盖被多次复用。候选由项目成员提交（finding.review），由规则维护人或法务审核（rule.maintain）。
审核通过后生成待审条目，条目里记着来源：哪个项目、哪条线索。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import conflict, invalid, not_found
from app.knowledge import items as item_service
from app.knowledge.constants import COLLECTIONS, LAYERS, PROMOTION_STATUSES
from app.knowledge.integrations import audit
from app.knowledge.models import KnowledgeItem, KnowledgePromotion

SOURCE_TYPES = ("finding", "requirement", "rule_miss", "conflict", "spec_override", "other")


async def create_promotion(
    session: AsyncSession,
    *,
    source_type: str,
    content: str,
    proposed_layer: str = "domain",
    proposed_collection: str = "rule",
    source_id: str | None = None,
    project_id: str | None = None,
    note: str = "",
    title: str = "",
    source: str | None = None,
    user: Any = None,
) -> KnowledgePromotion:
    """提交沉淀候选。内容必填：候选要能让人判断该不该入库。"""
    if source_type not in SOURCE_TYPES:
        raise invalid(f"未知的沉淀来源：{source_type}", detail="可选：" + "、".join(SOURCE_TYPES))
    if proposed_layer not in LAYERS or proposed_layer == "project":
        raise invalid("沉淀候选只能进领域知识或公用知识", detail="可选：domain、shared")
    if proposed_collection not in COLLECTIONS:
        raise invalid(f"未知的知识集合：{proposed_collection}", detail="可选：" + "、".join(COLLECTIONS))
    if not (content or "").strip():
        raise invalid("沉淀候选的内容不能为空")
    promotion = KnowledgePromotion(
        source_type=source_type,
        source_id=(source_id or "").strip() or None,
        project_id=(project_id or "").strip() or None,
        proposed_layer=proposed_layer,
        proposed_collection=proposed_collection,
        content=content.strip(),
        note=(note or "").strip(),
        title=(title or "").strip()[:300] or "沉淀候选",
        source=(source or "").strip()[:300] or None,
        created_by=getattr(user, "username", None) or getattr(user, "id", None),
    )
    session.add(promotion)
    await session.commit()
    await session.refresh(promotion)
    await audit(
        session,
        user,
        "knowledge.promote",
        "knowledge_promotion",
        promotion.id,
        after={"project_id": promotion.project_id, "source_type": promotion.source_type},
    )
    return promotion


async def list_promotions(
    session: AsyncSession, *, status: str | None = None, page: int = 1, page_size: int = 20
) -> tuple[list[KnowledgePromotion], int]:
    if status and status not in PROMOTION_STATUSES:
        raise invalid(f"未知的候选状态：{status}", detail="可选：" + "、".join(PROMOTION_STATUSES))
    stmt = select(KnowledgePromotion)
    count_stmt = select(func.count()).select_from(KnowledgePromotion)
    if status:
        stmt = stmt.where(KnowledgePromotion.status == status)
        count_stmt = count_stmt.where(KnowledgePromotion.status == status)
    total = int((await session.execute(count_stmt)).scalar_one())
    stmt = (
        stmt.order_by(KnowledgePromotion.created_at.desc(), KnowledgePromotion.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list((await session.execute(stmt)).scalars()), total


async def review_promotion(
    session: AsyncSession,
    promotion_id: str,
    *,
    decision: str,
    note: str = "",
    layer: str | None = None,
    collection: str | None = None,
    domain: str | None = None,
    user: Any = None,
) -> KnowledgePromotion:
    """审核候选。通过后生成待审条目（不是直接发布：入库还要过起草与审核分离那一关）。

    domain 是补的入参：候选表没有领域列，而领域知识的条目必须有领域；审核人可以在通过时指定，
    没给时取候选 extra 里存的 domain（由接口层在提交候选时记下）。
    """
    if decision not in {"approve", "reject"}:
        raise invalid(f"未知的审核决定：{decision}", detail="可选：approve、reject")
    promotion = await session.get(KnowledgePromotion, promotion_id)
    if promotion is None:
        raise not_found("沉淀候选", promotion_id)
    if promotion.status != "pending":
        raise conflict("这条候选已经处理过")
    decided_layer = layer or promotion.proposed_layer
    decided_collection = collection or promotion.proposed_collection
    if decided_layer not in LAYERS or decided_layer == "project":
        raise invalid("沉淀候选只能进领域知识或公用知识", detail="可选：domain、shared")
    if decided_collection not in COLLECTIONS:
        raise invalid(f"未知的知识集合：{decided_collection}", detail="可选：" + "、".join(COLLECTIONS))

    if decision == "reject":
        promotion.status = "rejected"
        promotion.note = (promotion.note + "\n" + note).strip() if note else promotion.note
    else:
        decided_domain = (domain or "").strip() or str((promotion.extra or {}).get("domain") or "").strip() or None
        item = await item_service.create_item(
            session,
            collection=decided_collection,
            layer=decided_layer,
            title=promotion.title or "沉淀候选",
            content=promotion.content,
            domain=decided_domain,
            source=promotion.source or f"项目 {promotion.project_id or '未知'} 的{_source_label(promotion.source_type)}",
            origin=f"promotion:{promotion.id}",
            user=user,
        )
        # 沉淀进来的条目先待审：公用知识还要走双人复核
        await item_service.submit(
            session, item.id, note=note, scope="global" if decided_layer == "shared" else "domain", user=user
        )
        promotion.status = "approved"
        promotion.item_id = item.id
        promotion.proposed_layer = decided_layer
        promotion.proposed_collection = decided_collection
    promotion.decided_by = getattr(user, "username", None) or getattr(user, "id", None)
    promotion.decided_at = item_service._now()
    await session.commit()
    await session.refresh(promotion)
    await audit(
        session,
        user,
        "knowledge.promotion_review",
        "knowledge_promotion",
        promotion.id,
        after={"decision": decision, "item_id": promotion.item_id, "note": note},
    )
    return promotion


def _source_label(source_type: str) -> str:
    return {
        "finding": "审查发现",
        "requirement": "招标要求",
        "rule_miss": "规则未覆盖的问题",
        "conflict": "要求冲突",
        "spec_override": "规格覆盖",
    }.get(source_type, "沉淀建议")


async def promoted_item(session: AsyncSession, promotion: KnowledgePromotion) -> KnowledgeItem | None:
    """候选通过后生成的条目。"""
    if not promotion.item_id:
        return None
    return await session.get(KnowledgeItem, promotion.item_id)
