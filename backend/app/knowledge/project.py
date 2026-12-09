"""项目知识四类：项目要求清单、复核先例、供应商画像、答疑与更正。

项目知识随项目走，归档后只读：归档的项目不能再写（只能标记作废），但可以被后续项目按“历史项目”检索。
四类都存成层级为项目知识的条目，条目上的 project_kind 区分是哪一类；
项目要求清单等数据在别的组落地后，用 materialize 从他们的表里幂等地生成条目。
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import conflict, invalid, not_found
from app.knowledge import items as item_service
from app.knowledge.constants import PROJECT_KIND_COLLECTION, PROJECT_KINDS
from app.knowledge.integrations import audit
from app.knowledge.models import KnowledgeItem
from app.models import Bidder, Document, Finding, FindingReview, Project

log = logging.getLogger("inspector")


async def get_project(session: AsyncSession, project_id: str) -> Project:
    project = await session.get(Project, project_id)
    if project is None:
        raise not_found("项目", project_id)
    return project


async def ensure_writable(session: AsyncSession, project_id: str) -> Project:
    """归档后只读：项目一旦归档，项目知识不再接受写入。"""
    project = await get_project(session, project_id)
    if project.archived_at is not None:
        raise conflict("项目已归档，项目知识转为只读")
    return project


async def add_entry(
    session: AsyncSession,
    project_id: str,
    *,
    kind: str,
    title: str,
    content: str,
    source: str | None = None,
    source_url: str | None = None,
    origin: str | None = None,
    user: Any = None,
) -> KnowledgeItem:
    """写一条项目知识。项目成员直接写，不需要审核；敏感项由项目负责人把关。"""
    if kind not in PROJECT_KINDS:
        raise invalid(f"未知的项目知识类别：{kind}", detail="可选：" + "、".join(PROJECT_KINDS))
    project = await ensure_writable(session, project_id)
    item = await item_service.create_item(
        session,
        collection=PROJECT_KIND_COLLECTION[kind],
        layer="project",
        project_id=project.id,
        project_kind=kind,
        title=title,
        content=content,
        source=source,
        source_url=source_url,
        origin=origin,
        user=user,
    )
    # 项目知识写完即生效：项目成员自己维护，不走审核
    version = await item_service._current_version(session, item)
    await item_service.publish_seeded(session, item, version)
    await session.commit()
    await session.refresh(item)
    await audit(
        session,
        user,
        "knowledge.project_write",
        "knowledge_item",
        item.id,
        after={"project_id": project.id, "kind": kind, "title": item.title},
    )
    return item


async def list_entries(
    session: AsyncSession,
    project_id: str,
    *,
    kind: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[KnowledgeItem], int]:
    """项目知识列表，可按类别过滤。"""
    if kind and kind not in PROJECT_KINDS:
        raise invalid(f"未知的项目知识类别：{kind}", detail="可选：" + "、".join(PROJECT_KINDS))
    stmt = select(KnowledgeItem).where(
        KnowledgeItem.layer == "project",
        KnowledgeItem.project_id == project_id,
        KnowledgeItem.status != "draft",
    )
    count_stmt = select(func.count()).select_from(KnowledgeItem).where(
        KnowledgeItem.layer == "project",
        KnowledgeItem.project_id == project_id,
        KnowledgeItem.status != "draft",
    )
    if kind:
        stmt = stmt.where(KnowledgeItem.project_kind == kind)
        count_stmt = count_stmt.where(KnowledgeItem.project_kind == kind)
    total = int((await session.execute(count_stmt)).scalar_one())
    stmt = (
        stmt.order_by(KnowledgeItem.created_at.desc(), KnowledgeItem.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list((await session.execute(stmt)).scalars()), total


async def kind_counts(session: AsyncSession, project_id: str) -> list[dict]:
    """四类各有多少条，没有的类别也返回，条数为 0。"""
    rows = await session.execute(
        select(KnowledgeItem.project_kind, func.count())
        .where(
            KnowledgeItem.layer == "project",
            KnowledgeItem.project_id == project_id,
            KnowledgeItem.status != "draft",
        )
        .group_by(KnowledgeItem.project_kind)
    )
    counts = {row[0]: int(row[1]) for row in rows.all()}
    return [
        {"key": key, "label": label, "count": counts.get(key, 0)} for key, label in PROJECT_KINDS.items()
    ]


async def _existing_origins(session: AsyncSession, project_id: str) -> set[str]:
    rows = await session.execute(
        select(KnowledgeItem.origin).where(
            KnowledgeItem.layer == "project", KnowledgeItem.project_id == project_id, KnowledgeItem.origin.is_not(None)
        )
    )
    return {row[0] for row in rows.all()}


async def _table_exists(session: AsyncSession, table: str) -> bool:
    row = await session.execute(
        text("SELECT 1 FROM information_schema.tables WHERE table_schema = 'public' AND table_name = :name"),
        {"name": table},
    )
    return row.first() is not None


async def materialize(session: AsyncSession, project_id: str, *, user: Any = None) -> dict:
    """从项目已有的数据里生成四类条目，幂等：已经生成过的（按来源标识）跳过。

    - 项目要求清单：来自招标要求清单表（引擎组），表还没建就跳过；
    - 复核先例：来自线索的复核记录；
    - 供应商画像：来自投标人档案；
    - 答疑与更正：来自重新上传过的材料（第二版及以后的招标资料）。
    """
    await ensure_writable(session, project_id)
    existing = await _existing_origins(session, project_id)
    added = {"requirements": 0, "precedents": 0, "suppliers": 0, "clarifications": 0}

    if await _table_exists(session, "requirements"):
        rows = (
            await session.execute(
                text(
                    "SELECT id, kind, marker, text, consequence FROM requirements "
                    "WHERE project_id = :project_id ORDER BY created_at"
                ),
                {"project_id": project_id},
            )
        ).all()
        for row in rows:
            origin = f"project:requirement:{row.id}"
            if origin in existing:
                continue
            body = f"要求：{row.text}"
            if row.marker:
                body += f"\n标记：{row.marker}"
            if row.consequence:
                body += f"\n不满足的后果：{row.consequence}"
            await add_entry(
                session,
                project_id,
                kind="requirements",
                title=(row.text or "招标要求")[:120],
                content=body,
                source="招标要求清单",
                origin=origin,
                user=user,
            )
            added["requirements"] += 1
    else:
        log.info("招标要求清单表还没建，项目要求清单暂时没有可沉淀的来源")

    review_rows = (
        await session.execute(
            select(FindingReview, Finding)
            .join(Finding, Finding.id == FindingReview.finding_id)
            .where(Finding.project_id == project_id)
            .order_by(FindingReview.created_at)
        )
    ).all()
    for review, finding in review_rows:
        origin = f"project:precedent:{review.id}"
        if origin in existing:
            continue
        action = {"accept": "采纳", "reject": "驳回", "regrade": "改判"}.get(review.action, review.action)
        body = f"复核结论：{action}\n线索：{finding.title}\n理由：{review.note or '未填写'}"
        if review.new_grade:
            body += f"\n等级：{review.old_grade or finding.grade} → {review.new_grade}"
        await add_entry(
            session,
            project_id,
            kind="precedents",
            title=f"{action}：{finding.title}"[:120],
            content=body,
            source="本项目复核记录",
            origin=origin,
            user=user,
        )
        added["precedents"] += 1

    for bidder in (
        await session.execute(select(Bidder).where(Bidder.project_id == project_id).order_by(Bidder.created_at))
    ).scalars():
        origin = f"project:supplier:{bidder.id}"
        if origin in existing:
            continue
        body = f"投标人：{bidder.name}"
        if bidder.credit_code:
            body += f"\n统一社会信用代码：{bidder.credit_code}"
        if bidder.package_no:
            body += f"\n采购包：{bidder.package_no}"
        if bidder.note:
            body += f"\n备注：{bidder.note}"
        await add_entry(
            session,
            project_id,
            kind="suppliers",
            title=bidder.name[:120],
            content=body,
            source="本项目投标人档案",
            origin=origin,
            user=user,
        )
        added["suppliers"] += 1

    for document in (
        await session.execute(
            select(Document)
            .where(Document.project_id == project_id, Document.version > 1)
            .order_by(Document.created_at)
        )
    ).scalars():
        origin = f"project:clarification:{document.id}"
        if origin in existing:
            continue
        await add_entry(
            session,
            project_id,
            kind="clarifications",
            title=f"{document.title}（第 {document.version} 版）"[:120],
            content=f"材料：{document.title}\n文件名：{document.file_name}\n版本：第 {document.version} 版（答疑或更正后重新上传）",
            source="本项目材料",
            origin=origin,
            user=user,
        )
        added["clarifications"] += 1

    return added
