"""知识库：集合、文档、入库、删除、检索与规则种子。

知识与材料分开：这里存的是可复用的依据与先例，不存招标文件、投标文件原文。
"""

from __future__ import annotations

import hashlib
import logging
import shutil
import uuid
from datetime import date
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import get_session
from app.core.errors import AppError, invalid, not_found
from app.kb import service
from app.kb.models import COLLECTIONS, KBChunk, KBDocument
from app.kb.schemas import CollectionOut, DocumentPage, KnowledgeDocumentOut, SearchHit
from app.pipeline.parsing import REGISTRY

log = logging.getLogger("inspector")

router = APIRouter(tags=["kb"])


def _unlink_quietly(path: Path) -> None:
    """清文件失败不能盖掉真正的错误：解析器可能还占着句柄（Windows 上删不掉）。"""
    try:
        path.unlink(missing_ok=True)
    except OSError as exc:
        log.warning("临时文件未能删除：%s（%s）", path.name, type(exc).__name__)


def _date(value: str | None, field: str) -> date | None:
    """表单里的日期：空串当没填，其余按 YYYY-MM-DD 解析。"""
    text_value = (value or "").strip()
    if not text_value:
        return None
    try:
        return date.fromisoformat(text_value)
    except ValueError as exc:
        raise invalid(f"{field}的格式应为 YYYY-MM-DD", detail=text_value[:40]) from exc


@router.get("/kb/collections", response_model=list[CollectionOut])
async def list_collections(session: AsyncSession = Depends(get_session)) -> list[dict]:
    await service.ensure_schema()
    return await service.collection_counts(session)


@router.get("/kb/documents", response_model=DocumentPage)
async def list_documents(
    collection: str | None = None,
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    session: AsyncSession = Depends(get_session),
) -> DocumentPage:
    await service.ensure_schema()
    rows, total = await service.list_documents(session, collection=collection or None, page=page, size=size)
    return DocumentPage(
        items=[KnowledgeDocumentOut.model_validate(row, from_attributes=True) for row in rows], total=total
    )


@router.post("/kb/documents", response_model=KnowledgeDocumentOut, status_code=201)
async def upload_document(
    file: UploadFile = File(...),
    collection: str = Form(...),
    title: str | None = Form(None),
    source: str | None = Form(None),
    legal_level: str | None = Form(None),
    effective_from: str | None = Form(None),
    effective_to: str | None = Form(None),
    session: AsyncSession = Depends(get_session),
) -> KnowledgeDocumentOut:
    await service.ensure_schema()
    if collection not in COLLECTIONS:
        raise invalid(f"未知的知识库集合：{collection}", detail="可选：" + "、".join(COLLECTIONS))
    file_name = Path(file.filename or "").name[:255] or "未命名"
    ext = Path(file_name).suffix.lower()
    # 白名单直接取解析器注册表：能上传的格式一定能解析
    if ext not in REGISTRY:
        raise AppError(
            "PARSE_UNSUPPORTED_FORMAT",
            f"不支持的文件格式：{ext or '无扩展名'}",
            detail="支持：" + "、".join(sorted(REGISTRY)),
        )

    # 边收边写临时文件并算哈希：50 MB 的文件不会整块进内存
    digest = hashlib.sha256()
    size = 0
    tmp_dir = Path(get_settings().data_dir) / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp_path = tmp_dir / f"kb-upload-{uuid.uuid4().hex}"
    try:
        with tmp_path.open("wb") as handle:
            while chunk := await file.read(1 << 20):
                size += len(chunk)
                if size > service.MAX_BYTES:
                    raise invalid("文件超过 50 MB，请拆分后再上传")
                digest.update(chunk)
                handle.write(chunk)
        if size == 0:
            raise invalid("文件是空的")
    except BaseException:
        _unlink_quietly(tmp_path)  # 失败不留垃圾
        raise

    # 存储路径由服务端生成，不采用用户提供的路径；文件名带文档编号，同名文件互不覆盖
    rel = Path("kb") / "uploads" / f"{uuid.uuid4().hex}{ext}"
    target = Path(get_settings().data_dir) / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(tmp_path), str(target))

    try:
        document = await service.ingest_file(
            session,
            path=target,
            file_name=file_name,
            collection=collection,
            title=title,
            source=source,
            legal_level=legal_level,
            effective_from=_date(effective_from, "生效日期"),
            effective_to=_date(effective_to, "失效日期"),
            size=size,
            sha256=digest.hexdigest(),
            mime=file.content_type,
            storage_path=str(rel),
        )
    except BaseException:
        _unlink_quietly(target)  # 解析失败：文件不入库
        raise
    return KnowledgeDocumentOut.model_validate(document, from_attributes=True)


@router.delete("/kb/documents/{document_id}", status_code=204)
async def delete_document(document_id: str, session: AsyncSession = Depends(get_session)) -> None:
    await service.ensure_schema()
    await service.delete_document(session, document_id)


@router.get("/kb/documents/{document_id}/file")
async def document_file(document_id: str, session: AsyncSession = Depends(get_session)) -> FileResponse:
    """知识文档的原件：检索结果点“查看原文”时打开，PDF 直接在浏览器里显示。"""
    document = await session.get(KBDocument, document_id)
    if document is None or not document.storage_path:
        raise not_found("知识文档原件", document_id)
    target = (Path(get_settings().data_dir) / document.storage_path).resolve()
    if not target.is_file() or Path(get_settings().data_dir).resolve() not in target.parents:
        raise not_found("知识文档原件", document_id)
    inline = target.suffix.lower() in {".pdf"}
    return FileResponse(target, filename=document.file_name or target.name, content_disposition_type="inline" if inline else "attachment")


@router.get("/kb/documents/{document_id}/content")
async def document_content(document_id: str, session: AsyncSession = Depends(get_session)) -> dict:
    """知识文档的正文：由各分段拼起来。

    规则种子这类条目没有原件文件（只有解析出的分段），检索命中后要能看内容，
    所以提供这个只读接口；有原件的条目仍然优先用 /file 打开原件。
    """
    await service.ensure_schema()
    document = await session.get(KBDocument, document_id)
    if document is None:
        raise not_found("知识文档", document_id)
    rows = list(
        (
            await session.execute(
                select(KBChunk).where(KBChunk.document_id == document_id).order_by(KBChunk.page_no, KBChunk.id)
            )
        ).scalars()
    )
    return {
        "id": document.id,
        "title": document.title,
        "collection": document.collection,
        "source": document.source,
        "has_original": bool(document.storage_path),
        "text": "\n\n".join(chunk.text for chunk in rows),
    }


@router.get("/kb/search", response_model=list[SearchHit])
async def search(
    q: str = Query(""),
    collection: str | None = None,
    limit: int = Query(10, ge=1),
    session: AsyncSession = Depends(get_session),
) -> list[SearchHit]:
    await service.ensure_schema()
    # limit 超过上限时按上限截断，不让前端一次拉走整库
    return await service.search(session, q=q, collection=collection or None, limit=min(limit, service.SEARCH_LIMIT_MAX))


@router.post("/kb/seed")
async def seed(session: AsyncSession = Depends(get_session)) -> dict:
    """把领域包里的规则写进规则库，并把内置的法规条文装进知识库；已存在的跳过。返回 {added: 新增篇数}。"""
    await service.ensure_schema()
    from app.knowledge import seeds as knowledge_seeds

    added = await service.seed_rules(session)
    await knowledge_seeds.apply(session)
    return {"added": added}
