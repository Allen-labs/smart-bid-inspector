"""材料。按角色分四类；投标文件必须指定投标人，和招标资料分开存放。"""

from __future__ import annotations

import asyncio
import hashlib
import shutil
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Request, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.utils import _current_user, guard_document, guard_project
from app.audit.service import record
from app.core.config import get_settings
from app.core.db import get_session
from app.core.errors import AppError, invalid, not_found
from app.models import Bidder, Document, Project
from app.schemas.material import DocumentOut, DocumentRole, Page

router = APIRouter(tags=["documents"])

# 允许的扩展名与对应的 MIME。
# 只放真正能解析的格式：必须与 app.pipeline.parsing.REGISTRY 登记的解析器一致，
# 否则文件能入库、到审查阶段才报“未注册的格式”。
ALLOWED = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".csv": "text/csv",
    # 补充的文本类格式：公告、说明、导出的清单常见这几种；解析器已注册
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".html": "text/html",
    ".htm": "text/html",
    ".json": "application/json",
}
ROLE_LABEL = {
    "tender": "招标资料",
    "bid": "投标文件",
    "platform": "平台数据",
    "evaluation": "评标资料",
}
MAX_BYTES = 100 * 1024 * 1024  # 单文件 100 MB


def _pdf_pages(path: Path) -> int:
    import pymupdf

    with pymupdf.open(str(path)) as doc:
        return doc.page_count


def _sheet_count(path: Path) -> int:
    """Excel 的“页数”按工作表数算；Word 与 CSV 没有页概念，记 1。

    openpyxl 的 Workbook 不支持 with（会抛 TypeError），必须显式 close()；
    否则在 Windows 上文件句柄不释放，后续移动或删除该文件会报 WinError 32。
    """
    from openpyxl import load_workbook

    book = load_workbook(path, read_only=True, data_only=True)
    try:
        return max(1, len(book.sheetnames))
    finally:
        book.close()


async def _get_project(session: AsyncSession, project_id: str) -> Project:
    project = await session.get(Project, project_id)
    if project is None:
        raise not_found("项目", project_id)
    return project


async def _to_out(session: AsyncSession, rows: list[Document]) -> list[DocumentOut]:
    names: dict[str, str] = {}
    bidder_ids = [d.bidder_id for d in rows if d.bidder_id]
    if bidder_ids:
        names = dict((await session.execute(select(Bidder.id, Bidder.name).where(Bidder.id.in_(bidder_ids)))).all())
    return [
        DocumentOut.model_validate(d, from_attributes=True).model_copy(
            update={"bidder_name": names.get(d.bidder_id or "")}
        )
        for d in rows
    ]


@router.get("/projects/{project_id}/documents", response_model=Page[DocumentOut])
async def list_documents(
    role: DocumentRole | None = None,
    bidder_id: str | None = None,
    project: Project = Depends(guard_project),
    session: AsyncSession = Depends(get_session),
) -> Page[DocumentOut]:
    project_id = project.id
    stmt = select(Document).where(Document.project_id == project_id).order_by(Document.created_at)
    if role is not None:
        stmt = stmt.where(Document.role == role.value)
    if bidder_id is not None:
        stmt = stmt.where(Document.bidder_id == bidder_id)
    rows = list((await session.execute(stmt)).scalars())
    return Page(items=await _to_out(session, rows), total=len(rows))


@router.post("/projects/{project_id}/documents")
async def upload_document(
    project: Project = Depends(guard_project),
    response: Response = None,
    file: UploadFile = File(...),
    role: DocumentRole = Form(...),
    bidder_id: str | None = Form(None),
    title: str | None = Form(None),
    version: int = Form(1, ge=1, le=999),
    session: AsyncSession = Depends(get_session),
) -> DocumentOut:
    project_id = project.id
    file_name = Path(file.filename or "").name[:255] or "未命名"
    ext = Path(file_name).suffix.lower()
    if ext not in ALLOWED:
        raise AppError(
            "PARSE_UNSUPPORTED_FORMAT",
            f"不支持的文件格式：{ext or '无扩展名'}",
            detail="支持：.pdf、.docx、.xlsx、.csv、.txt、.md、.html、.htm、.json；"
            ".doc/.xls 请先用 Office 另存为 .docx/.xlsx 后再上传",
        )

    bidder = None
    if role is DocumentRole.bid:
        if not bidder_id:
            raise invalid("投标文件必须指定投标人", detail="先在该项目下新增投标人，再上传该家的投标文件")
        bidder = await session.get(Bidder, bidder_id)
        if bidder is None or bidder.project_id != project_id:
            raise invalid("投标人不属于本项目")
    elif bidder_id:
        raise invalid("只有投标文件才能指定投标人")

    # 边收边写临时文件并算哈希：100 MB 的文件不会整块进内存
    digest = hashlib.sha256()
    size = 0
    tmp_dir = Path(get_settings().data_dir) / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp_path = tmp_dir / f"upload-{uuid.uuid4().hex}"
    try:
        with tmp_path.open("wb") as handle:
            while chunk := await file.read(1 << 20):
                size += len(chunk)
                if size > MAX_BYTES:
                    raise AppError("SYS_INVALID_INPUT", "文件超过 100 MB，请拆分后再上传")
                digest.update(chunk)
                handle.write(chunk)
        if size == 0:
            raise invalid("文件是空的")
        sha256 = digest.hexdigest()
    except BaseException:
        tmp_path.unlink(missing_ok=True)  # 失败不留垃圾
        raise

    # 同一项目、同一投标人下的相同文件按内容哈希去重
    stmt = select(Document).where(
        Document.project_id == project_id,
        Document.bidder_id == bidder_id,
        Document.sha256 == sha256,
    )
    existing = (await session.execute(stmt)).scalars().first()
    if existing is not None:
        tmp_path.unlink(missing_ok=True)
        response.status_code = 200
        return (await _to_out(session, [existing]))[0]

    rel = Path("uploads") / project_id / role.value / (bidder_id or "-") / sha256[:2] / f"{sha256}{ext}"
    target = Path(get_settings().data_dir) / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(tmp_path), str(target))

    # 页数：PDF 取真实页数，Excel 取工作表数，Word 与 CSV 记 1；打不开的文件不入库
    page_count = 1
    try:
        if ext == ".pdf":
            page_count = await asyncio.to_thread(_pdf_pages, target)
        elif ext == ".xlsx":
            page_count = await asyncio.to_thread(_sheet_count, target)
    except Exception:  # noqa: BLE001
        # 清理失败不能盖住真正的原因：句柄还被占用时 unlink 会抛 WinError 32
        try:
            target.unlink(missing_ok=True)
        except OSError:
            pass
        raise AppError("PARSE_CORRUPTED", "文件损坏或无法打开，请重新导出后再上传") from None

    document = Document(
        project_id=project_id,
        bidder_id=bidder_id,
        role=role.value,
        title=(title or ROLE_LABEL[role.value]).strip()[:200],
        file_name=file_name,
        storage_path=str(rel),
        sha256=sha256,
        mime=ALLOWED[ext],
        size=size,
        page_count=page_count,
        version=version,
    )
    session.add(document)
    await session.commit()
    response.status_code = 201
    return (await _to_out(session, [document]))[0]


class DocumentUpdate(BaseModel):
    """改材料的归属与标题。文件本身不在这里改：换文件要重新上传一版。"""

    title: str | None = Field(default=None, max_length=200)
    bidder_id: str | None = None


@router.patch("/projects/{project_id}/documents/{document_id}", response_model=DocumentOut)
async def update_document(
    body: DocumentUpdate,
    request: Request,
    project: Project = Depends(guard_project),
    document: Document = Depends(guard_document),
    session: AsyncSession = Depends(get_session),
) -> DocumentOut:
    """改材料的标题或归属投标人。

    传销归属只在投标文件之间改：招标资料、平台导出表、评标资料不属于某一家。
    改完把解析状态打回“待解析”，下一次分析重新读一遍，不会拿旧解析结果凑。
    """
    if document.project_id != project.id:
        raise not_found("材料", document.id)
    if body.title is None and body.bidder_id is None:
        raise invalid("没有要修改的内容")

    before = {"title": document.title, "bidder_id": document.bidder_id}
    if body.title is not None:
        title = body.title.strip()[:200]
        if not title:
            raise invalid("标题不能为空")
        document.title = title
    if body.bidder_id is not None:
        if document.role != "bid":
            raise invalid("只有投标文件能指定投标人", detail="招标资料、平台数据、评标资料不属于某一家")
        if body.bidder_id:
            bidder = await session.get(Bidder, body.bidder_id)
            if bidder is None or bidder.project_id != project.id:
                raise invalid("投标人不属于本项目")
            document.bidder_id = bidder.id
        else:
            document.bidder_id = None
    document.parse_status = "pending"
    await record(
        session,
        _current_user(request),
        "document.update",
        "document",
        document.id,
        before=before,
        after={"title": document.title, "bidder_id": document.bidder_id},
        ip=request.client.host if request.client else None,
    )
    await session.commit()
    return (await _to_out(session, [document]))[0]


@router.delete("/projects/{project_id}/documents/{document_id}", status_code=204)
async def delete_document(
    request: Request,
    project: Project = Depends(guard_project),
    document: Document = Depends(guard_document),
    session: AsyncSession = Depends(get_session),
) -> None:
    # 双重校验：project_id 与 document_id 都要过数据范围，且两者必须一致，
    # 否则可以拿自己项目的编号去删别人项目的材料。
    project_id = project.id
    if document.project_id != project_id:
        raise not_found("材料", document.id)
    Path(get_settings().data_dir, document.storage_path).unlink(missing_ok=True)
    snapshot = {"title": document.title, "role": document.role}
    await session.delete(document)
    await session.flush()
    # 删除不可逆，必须留审计：删了哪份材料、原来是什么类别
    await record(
        session,
        _current_user(request),
        "document.delete",
        "document",
        document.id,
        before=snapshot,
        ip=request.client.host if request.client else None,
    )
    await session.commit()


@router.get("/documents/{document_id}/file")
async def download_document(document: Document = Depends(guard_document)) -> FileResponse:
    return FileResponse(
        Path(get_settings().data_dir, document.storage_path),
        media_type=document.mime,
        filename=document.file_name,
        content_disposition_type="inline" if document.mime == "application/pdf" else "attachment",
        headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosiff"},
    )


@router.get("/documents/{document_id}/content")
async def document_content(document: Document = Depends(guard_document)) -> dict:
    """解析后的正文段落（按原文顺序）。原文对照用它在命中的证据前后取上下文，不改原件。"""
    from app.pipeline.parsing import parse

    path = Path(get_settings().data_dir, document.storage_path)
    try:
        parsed = await asyncio.to_thread(parse, path)
    except Exception as exc:  # noqa: BLE001 - 读取失败说明原因，让界面能如实提示
        raise AppError("PARSE_FAILED", "这份材料暂时无法读取正文", detail=str(exc)[:200]) from None
    return {
        "document_id": document.id,
        "file_name": document.file_name,
        "page_count": parsed.page_count,
        "blocks": [{"page_no": block.page_no, "kind": block.kind, "text": block.text} for block in parsed.blocks if (block.text or "").strip()],
    }
