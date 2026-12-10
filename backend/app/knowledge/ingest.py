"""项目的招标、投标文件沉淀进知识库：解析一次，切成段，写成项目知识的“项目文档”条目。

为什么单独一个模块：知识库的其余部分（法规、规则、术语）是随代码发布的种子，
项目文档是随业务持续长出来的。它只做一件事——把项目材料变成可检索的知识条目，
并且是幂等的：同一份材料沉淀过一次就不再沉淀，重跑分析不会堆出重复条目。

沉淀出来的条目层级是“项目知识”，只在所属项目的检索里出现；
需要变成通用做法的，走 promotions 的“项目知识晋升”流程，由人审。
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.knowledge import chunks as chunk_service
from app.knowledge import items as item_service
from app.knowledge.integrations import audit
from app.knowledge.models import KnowledgeItem
from app.models import Bidder, Document, Project
from app.pipeline.parsing import parse

log = logging.getLogger("inspector")

# 角色 → 条目标题的前缀。知识库里看到的是“招标文件 · 某项目”，不看内部枚举
ROLE_LABEL = {"tender": "招标文件", "bid": "投标文件", "platform": "平台导出表", "evaluation": "评标资料"}

# 一份材料切成段的上限：超长材料只沉淀前这么多段，免得一次写入几万段
MAX_SEGMENTS = 400
# 原件正文进版本内容的字符上限（全文仍可从原件打开）
MAX_CONTENT = 200_000


def _origin_of(document_id: str) -> str:
    return f"material:{document_id}"


async def ingested_ids(session: AsyncSession, project_id: str) -> set[str]:
    """这个项目里已经沉淀过的材料编号（从条目的 origin 读回来）。"""
    rows = (
        await session.execute(
            select(KnowledgeItem.origin).where(
                KnowledgeItem.layer == "project",
                KnowledgeItem.project_id == project_id,
                KnowledgeItem.collection == "document",
            )
        )
    ).scalars()
    out: set[str] = set()
    for origin in rows:
        if origin and origin.startswith("material:"):
            out.add(origin.split("material:", 1)[1])
    return out


async def ingest_document(
    session: AsyncSession,
    *,
    project: Project,
    document: Document,
    bidder_name: str | None,
    user: Any = None,
) -> KnowledgeItem | None:
    """把一份已解析的材料写成知识条目。已经沉淀过、源文件不在、解析失败都跳过。"""
    path = get_settings().data_dir / document.storage_path
    if not path.exists():
        return None
    try:
        parsed = parse(path)
        segments = chunk_service.segments_of_blocks(parsed)[:MAX_SEGMENTS]
    except Exception as exc:  # noqa: BLE001 - 一份材料解析不了，不耽误其余材料沉淀
        log.warning("材料沉淀失败 document=%s：%s", document.id, exc)
        return None
    text = "\n".join(block.text for block in parsed.blocks if block.text).strip()
    if not text:
        return None

    role = ROLE_LABEL.get(document.role, "材料")
    title = f"{role} · {document.title or document.file_name}"
    if bidder_name:
        title = f"{role} · {bidder_name}"
    item = await item_service.create_item(
        session,
        collection="document",
        layer="project",
        project_id=project.id,
        title=title,
        content=text[:MAX_CONTENT],
        source=f"{project.name}",
        origin=_origin_of(document.id),
        segments=segments or None,
        user=user,
    )
    version = await item_service._current_version(session, item)
    # 项目材料沉淀即发布：项目成员自己上传的材料，不走审核
    await item_service.publish_seeded(session, item, version)
    return item


async def ingest_project(
    session: AsyncSession,
    project: Project,
    *,
    user: Any = None,
    limit: int | None = None,
) -> dict:
    """把项目里还没沉淀的材料沉淀进知识库。

    不按解析状态筛：解析状态说的是“这一次分析读没读过它”，与“这份材料能不能进知识库”是两回事。
    能不能沉淀由 ingest_document 自己解析一遍决定：解析不了就跳过，解析得了就入库。
    返回 {ingested, skipped, total}：ingested 这次新增的份数，skipped 之前已沉淀或解析不了的份数。
    limit 给自动沉淀用：一次最多补几份，避免一次分析收尾时写入过多。
    """
    done = await ingested_ids(session, project.id)
    documents = list(
        (await session.execute(select(Document).where(Document.project_id == project.id).order_by(Document.created_at))).scalars()
    )
    bidders = {
        row.id: row.name for row in (await session.execute(select(Bidder).where(Bidder.project_id == project.id))).scalars()
    }
    ingested = 0
    skipped = 0
    for document in documents:
        if document.id in done:
            skipped += 1
            continue
        if limit is not None and ingested >= limit:
            skipped += 1
            continue
        item = await ingest_document(session, project=project, document=document, bidder_name=bidders.get(document.bidder_id or ""), user=user)
        if item is None:
            skipped += 1
            continue
        ingested += 1
        await session.commit()
        await audit(
            session,
            user,
            "knowledge.project_ingest",
            "knowledge_item",
            item.id,
            after={"project_id": project.id, "document_id": document.id},
        )
        await session.commit()
    return {"ingested": ingested, "skipped": skipped, "total": len(documents)}
