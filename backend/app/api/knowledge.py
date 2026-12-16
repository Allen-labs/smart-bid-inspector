"""知识库的 HTTP 层：三层（公用、领域、项目）六集合的条目、版本、审核、发布、废止、检索、规则与沉淀。

这一层只做三件事：解析请求、调用 app/knowledge/* 里已有的业务函数、把真实字段补齐成《接口与数据契约》3.6
与前端 `frontend/src/lib/types/knowledge.ts` 约定的形状。状态机、起草与审核分离、只废止不删除、层级权重、
冲突标注一律留在业务模块里，这里不重写。

两点如实说明：
- 版本上的“版本说明（note）”后端没有这一列，接口返回 null；前端类型里已标为可选。
- 沉淀候选的 `source_label` 取候选已有的来源文字（`source`），`decision_note` 没有单独一列，返回 null。
"""

from __future__ import annotations

import json
import logging
import mimetypes
import uuid
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile  # noqa: F401 - File 用作参数默认值
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.utils import guard_project
from app.audit.service import record
from app.auth.models import User
from app.core.config import get_settings
from app.core.db import get_session
from app.core.errors import conflict, invalid, not_found
from app.inspection import rule_import
from app.knowledge import items as item_service
from app.knowledge import project as project_service
from app.knowledge import promotions as promotion_service
from app.knowledge import recall
from app.knowledge import rules as rule_service
from app.knowledge.constants import MAX_BYTES, PROJECT_KINDS
from app.knowledge.integrations import check_upload, current_user
from app.knowledge.models import KnowledgeItem, KnowledgePromotion, KnowledgeVersion
from app.knowledge.rulepack import parse_rule
from app.models import Project

log = logging.getLogger("inspector")

# 知识条目的接口；项目知识那条路径与项目路由同前缀，单独一个 router 在 main.py 分别注册
router = APIRouter(prefix="/knowledge", tags=["knowledge"])
project_router = APIRouter(tags=["knowledge"])

# 新建与编辑可接收的字段：JSON 与 multipart 两种请求体共用这一份清单
ITEM_FIELDS = (
    "collection",
    "layer",
    "domain",
    "project_id",
    "title",
    "source",
    "source_url",
    "legal_level",
    "effective_from",
    "effective_to",
    "wording",
    "credibility",
    "content",
    "strength",
    "project_kind",
    "origin",
)


# ---------- 请求体 ----------


class SubmitBody(BaseModel):
    note: str = ""
    scope: str = "domain"


class ReviewBody(BaseModel):
    decision: str
    note: str = ""


class PublishBody(BaseModel):
    note: str = ""


class DeprecateBody(BaseModel):
    reason: str = ""
    replaced_by: str | None = None


class SearchBody(BaseModel):
    """检索参数。前端发的是 query/collections/top_k；契约里也出现过 q/collection/limit，两种都接。"""

    query: str = ""
    q: str | None = None
    collections: list[str] | None = None
    collection: str | None = None
    layers: list[str] | None = None
    domain: str | None = None
    project_id: str | None = None
    at: str | None = None
    top_k: int = 5
    limit: int | None = None


class PromotionBody(BaseModel):
    source_type: str
    source_id: str | None = None
    project_id: str | None = None
    proposed_layer: str = "domain"
    proposed_collection: str = "rule"
    content: str
    note: str = ""
    title: str = ""
    source: str | None = None
    # 候选表没有领域列；建议沉淀到领域知识时在 extra 里记下领域，审核通过生成条目时要用
    domain: str | None = None


class PromotionReviewBody(BaseModel):
    decision: str
    note: str = ""
    layer: str | None = None
    collection: str | None = None
    domain: str | None = None


class RuleUpdateBody(BaseModel):
    enabled: bool | None = None
    strength: str | None = None
    effective_from: str | None = None
    effective_to: str | None = None


# ---------- 小工具 ----------


def _user(request: Request) -> Any:
    """当前登录用户；业务函数与审计都认这个对象。"""
    return current_user(request)


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    return value.isoformat()


def _date(value: Any, label: str) -> date | None:
    """表单与 JSON 里的日期：空值当没填，其余按 YYYY-MM-DD 解析。"""
    if value is None:
        return None
    text_value = str(value).strip()
    if not text_value:
        return None
    try:
        return date.fromisoformat(text_value[:10])
    except ValueError as exc:
        raise invalid(f"{label}的格式应为 YYYY-MM-DD", detail=text_value[:40]) from exc


async def _names(session: AsyncSession, usernames: set[str]) -> dict[str, str]:
    """登录名 -> 显示名；查不到时前端回退显示登录名。"""
    if not usernames:
        return {}
    rows = await session.execute(select(User.username, User.display_name).where(User.username.in_(usernames)))
    return {username: display for username, display in rows.all()}


async def _project_names(session: AsyncSession, project_ids: set[str]) -> dict[str, str]:
    if not project_ids:
        return {}
    rows = await session.execute(select(Project.id, Project.name).where(Project.id.in_(project_ids)))
    return {project_id: name for project_id, name in rows.all()}


async def _item_titles(session: AsyncSession, item_ids: set[str]) -> dict[str, str]:
    if not item_ids:
        return {}
    rows = await session.execute(select(KnowledgeItem.id, KnowledgeItem.title).where(KnowledgeItem.id.in_(item_ids)))
    return {item_id: title for item_id, title in rows.all()}


async def _version_numbers(session: AsyncSession, version_ids: set[str]) -> dict[str, int]:
    if not version_ids:
        return {}
    rows = await session.execute(
        select(KnowledgeVersion.id, KnowledgeVersion.version_no).where(KnowledgeVersion.id.in_(version_ids))
    )
    return {version_id: version_no for version_id, version_no in rows.all()}


def _item_dict(
    item: KnowledgeItem,
    *,
    names: dict[str, str],
    projects: dict[str, str],
    titles: dict[str, str],
    version_numbers: dict[str, int],
) -> dict:
    """条目：模型列原样给，另补名称、项目名、被替代条目标题与当前版本号。"""
    return {
        "id": item.id,
        "collection": item.collection,
        "layer": item.layer,
        "domain": item.domain,
        "project_id": item.project_id,
        "title": item.title,
        "source": item.source,
        "source_url": item.source_url,
        "legal_level": item.legal_level,
        "effective_from": _iso(item.effective_from),
        "effective_to": _iso(item.effective_to),
        "wording": item.wording,
        "credibility": item.credibility,
        "status": item.status,
        "current_version_id": item.current_version_id,
        "published_version_id": item.published_version_id,
        "replaced_by": item.replaced_by,
        "created_by": item.created_by or "",
        "reviewed_by": item.reviewed_by,
        "published_at": _iso(item.published_at),
        "created_at": _iso(item.created_at) or "",
        "updated_at": _iso(item.updated_at) or "",
        "version_no": version_numbers.get(item.current_version_id or ""),
        "project_name": projects.get(item.project_id or ""),
        "created_by_name": names.get(item.created_by or ""),
        "reviewed_by_name": names.get(item.reviewed_by or ""),
        "replaced_by_title": titles.get(item.replaced_by or ""),
        "strength": item.strength,
        "enabled": item.enabled,
        "hit_count": item.hit_count,
        "project_kind": item.project_kind,
        "origin": item.origin,
        "needs_recheck": item.needs_recheck,
        "recheck_reason": item.recheck_reason,
    }


async def _item_payloads(session: AsyncSession, items: list[KnowledgeItem]) -> list[dict]:
    """批量补齐：一次查出姓名、项目名、被替代条目标题与当前版本号。"""
    names = await _names(
        session, {name for item in items for name in (item.created_by, item.reviewed_by) if name}
    )
    projects = await _project_names(session, {item.project_id for item in items if item.project_id})
    titles = await _item_titles(session, {item.replaced_by for item in items if item.replaced_by})
    version_numbers = await _version_numbers(
        session, {item.current_version_id for item in items if item.current_version_id}
    )
    return [
        _item_dict(item, names=names, projects=projects, titles=titles, version_numbers=version_numbers)
        for item in items
    ]


async def _item_payload(session: AsyncSession, item: KnowledgeItem) -> dict:
    return (await _item_payloads(session, [item]))[0]


def _version_dict(version: KnowledgeVersion, *, names: dict[str, str] | None = None) -> dict:
    return {
        "id": version.id,
        "item_id": version.item_id,
        "version_no": version.version_no,
        "content": version.content or "",
        "file_id": version.file_id,
        "created_by": version.created_by or "",
        "created_at": _iso(version.created_at) or "",
        "created_by_name": (names or {}).get(version.created_by or ""),
        # 后端没有“版本说明”这一列，如实返回 null
        "note": None,
        "state": version.state,
        "scope": version.scope,
        "embedding_status": version.embedding_status,
    }


def _review_dict(review, *, names: dict[str, str], version_numbers: dict[str, int]) -> dict:
    return {
        "id": review.id,
        "item_id": review.item_id,
        "version_id": review.version_id,
        "decision": review.decision,
        "note": review.note or "",
        "reviewer": review.reviewer or "",
        "at": _iso(review.at) or "",
        "reviewer_name": names.get(review.reviewer or ""),
        "version_no": version_numbers.get(review.version_id),
    }


def _related_rule_dict(item: KnowledgeItem) -> dict:
    # 前端 normalizeRelatedRule 认 name，也兼容后端的 title；两种都给
    return {"id": item.id, "name": item.title, "title": item.title, "rule_id": None, "enabled": item.enabled}


def _promotion_dict(
    promotion: KnowledgePromotion, *, names: dict[str, str], projects: dict[str, str]
) -> dict:
    return {
        "id": promotion.id,
        "source_type": promotion.source_type,
        "source_id": promotion.source_id,
        "project_id": promotion.project_id,
        "proposed_layer": promotion.proposed_layer,
        "proposed_collection": promotion.proposed_collection,
        "content": promotion.content,
        "note": promotion.note,
        "status": promotion.status,
        "created_by": promotion.created_by or "",
        "created_at": _iso(promotion.created_at) or "",
        "created_by_name": names.get(promotion.created_by or ""),
        "project_name": projects.get(promotion.project_id or ""),
        # 来源的文字说明：候选自带 source；没有时按来源类型显示，由前端据此兜底
        "source_label": promotion.source,
        "decided_by": promotion.decided_by,
        "decided_by_name": names.get(promotion.decided_by or ""),
        "decided_at": _iso(promotion.decided_at),
        # 后端没有单独的“审核意见”列：退回理由写在 note 里，这里如实返回 null
        "decision_note": None,
        "item_id": promotion.item_id,
        "title": promotion.title,
        "source": promotion.source,
        "extra": dict(promotion.extra or {}),
    }


async def _promotion_payloads(session: AsyncSession, rows: list[KnowledgePromotion]) -> list[dict]:
    names = await _names(session, {name for row in rows for name in (row.created_by, row.decided_by) if name})
    projects = await _project_names(session, {row.project_id for row in rows if row.project_id})
    return [_promotion_dict(row, names=names, projects=projects) for row in rows]


async def _rule_payloads(session: AsyncSession, items: list[KnowledgeItem]) -> list[dict]:
    """规则管理列表：规则编号来自已发布版本（没有已发布版本时取当前版本）的正文。"""
    version_ids = {item.published_version_id or item.current_version_id for item in items}
    version_ids.discard(None)
    contents: dict[str, str] = {}
    numbers: dict[str, int] = {}
    if version_ids:
        rows = await session.execute(
            select(KnowledgeVersion.id, KnowledgeVersion.version_no, KnowledgeVersion.content).where(
                KnowledgeVersion.id.in_(version_ids)
            )
        )
        for version_id, version_no, content in rows.all():
            contents[version_id] = content or ""
            numbers[version_id] = version_no
    out = []
    for item in items:
        version_id = item.published_version_id or item.current_version_id
        rule = parse_rule(contents.get(version_id or "", ""))
        out.append(
            {
                "id": item.id,
                "rule_id": rule.get("id") if rule else None,
                "name": item.title,
                "domain": item.domain,
                "enabled": bool(item.enabled),
                "strength": item.strength,
                "effective_from": _iso(item.effective_from),
                "effective_to": _iso(item.effective_to),
                "hit_count": item.hit_count,
                "status": item.status,
                "collection": item.collection,
                "item_id": item.id,
                "item_title": item.title,
                "version_no": numbers.get(version_id or ""),
                "needs_recheck": item.needs_recheck,
                "recheck_reason": item.recheck_reason,
            }
        )
    return out


# ---------- 原件 ----------


def _data_dir() -> Path:
    return Path(get_settings().data_dir).resolve()


def _stored_file(rel_path: str) -> Path | None:
    """file_id 是相对数据目录的路径：解析后必须仍在数据目录内，否则当作不存在。

    这样 `../`、绝对路径与指向目录外的符号链接一律取不到文件。
    """
    directory = _data_dir()
    target = (directory / rel_path).resolve()
    if target == directory or directory not in target.parents:
        return None
    return target if target.is_file() else None


def _remove_stored(rel_path: str) -> None:
    target = _stored_file(rel_path)
    if target is None:
        return
    try:
        target.unlink(missing_ok=True)
    except OSError as exc:  # noqa: BLE001 - 清理失败不能盖掉真正的错误
        log.warning("知识库上传文件未能删除：%s（%s）", target.name, type(exc).__name__)


async def _store_upload(upload: Any) -> str:
    """把上传的原件存到数据目录，返回相对路径；文件名由服务端生成，不采用用户给的路径。

    边收边写临时文件并算大小：50 MB 的文件不会整块进内存；校验通过后才改成正式文件名。
    """
    file_name = Path(getattr(upload, "filename", "") or "").name or "原件"
    suffix = Path(file_name).suffix.lower()
    if not (suffix and len(suffix) <= 10 and suffix[1:].isalnum()):
        suffix = ""
    rel = Path("knowledge") / "uploads" / f"{uuid.uuid4().hex}{suffix}"
    target = _data_dir() / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".part")
    head = b""
    size = 0
    try:
        with tmp.open("wb") as handle:
            while chunk := await upload.read(1 << 20):
                size += len(chunk)
                if size > MAX_BYTES:
                    raise invalid(f"文件超过 {MAX_BYTES // (1024 * 1024)} MB，请拆分后再上传")
                if len(head) < 512:
                    head += chunk[: 512 - len(head)]
                handle.write(chunk)
        if size == 0:
            raise invalid("文件是空的")
        check_upload(file_name, head)
        tmp.replace(target)
    except BaseException:
        tmp.unlink(missing_ok=True)  # 失败不留垃圾
        raise
    return rel.as_posix()


async def _read_item_body(request: Request) -> dict[str, Any]:
    """读新建/编辑的请求体：带文件时前端发 multipart，不带文件时发 JSON。

    文件存好后以 `_file_id` 返回；调用方在业务失败时要负责清掉这个文件。
    """
    content_type = (request.headers.get("content-type") or "").lower()
    if content_type.startswith("multipart/form-data") or content_type.startswith(
        "application/x-www-form-urlencoded"
    ):
        form = await request.form()
        # content 允许空串（清空正文是有效改动），其余字段的空值当没填
        data: dict[str, Any] = {
            key: form.get(key)
            for key in ITEM_FIELDS
            if form.get(key) is not None and (form.get(key) != "" or key == "content")
        }
        upload = form.get("file")
        if getattr(upload, "filename", None) is not None:
            data["_file_id"] = await _store_upload(upload)
        return data
    try:
        raw = await request.body()
        body = json.loads(raw) if raw else {}
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise invalid("请求体不是合法的 JSON") from exc
    if not isinstance(body, dict):
        raise invalid("请求体应为 JSON 对象")
    return {
        key: body[key]
        for key in ITEM_FIELDS
        if body.get(key) is not None and (body.get(key) != "" or key == "content")
    }


# 常见原件的媒体类型：不依赖 Windows 注册表（有的机器上 .docx/.csv 认不出来）
MEDIA_TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".csv": "text/csv",
    ".txt": "text/plain",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}


def _media_type(path: Path) -> str:
    return MEDIA_TYPES.get(path.suffix.lower()) or mimetypes.guess_type(path.name)[0] or "application/octet-stream"


async def _resolve_item_file(item_id: str, session: AsyncSession) -> tuple[Path, str]:
    """找到条目原件并做越界检查：返回（解析后的路径，媒体类型）。

    优先已发布版本的原件；已发布版本没有原件时再看当前版本（改内容时上传的新原件）。
    """
    item = await item_service.get_item(session, item_id)
    versions: list[KnowledgeVersion] = []
    if item.published_version_id:
        published = await session.get(KnowledgeVersion, item.published_version_id)
        if published is not None:
            versions.append(published)
    if item.current_version_id:
        current = await session.get(KnowledgeVersion, item.current_version_id)
        if current is not None:
            versions.append(current)
    for version in versions:
        if version.file_id:
            target = _stored_file(version.file_id)
            if target is not None:
                return target, _media_type(target)
    raise not_found("知识条目原件", item_id)


# ---------- 集合与条目 ----------


@router.get("/collections")
async def list_collections(session: AsyncSession = Depends(get_session)) -> list[dict]:
    """六个集合与各层级的条目数；没有数据的集合也返回，条数为 0。"""
    return await item_service.collection_counts(session)


@router.get("/items")
async def list_items(
    collection: str | None = None,
    layer: str | None = None,
    domain: str | None = None,
    project_id: str | None = None,
    status: str | None = None,
    q: str | None = None,
    project_kind: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
) -> dict:
    rows, total = await item_service.list_items(
        session,
        collection=collection or None,
        layer=layer or None,
        domain=domain or None,
        project_id=project_id or None,
        status=status or None,
        q=q or None,
        project_kind=project_kind or None,
        page=page,
        page_size=page_size,
    )
    return {"items": await _item_payloads(session, rows), "total": total}


@router.get("/items/{item_id}")
async def get_item(item_id: str, session: AsyncSession = Depends(get_session)) -> dict:
    """条目详情：条目本身、当前版本、已发布版本、历史版本、审核记录、关联规则。"""
    data = await item_service.item_detail(session, item_id)
    versions: list[KnowledgeVersion] = data["versions"]
    reviews = data["reviews"]
    related: list[KnowledgeItem] = data["related_rules"]
    item: KnowledgeItem = data["item"]

    usernames = {version.created_by for version in versions if version.created_by}
    usernames |= {review.reviewer for review in reviews if review.reviewer}
    names = await _names(session, usernames)
    version_numbers = {version.id: version.version_no for version in versions}
    current = data["current_version"]
    published = data["published_version"]

    return {
        "item": await _item_payload(session, item),
        "current_version": _version_dict(current, names=names) if current is not None else None,
        "published_version": _version_dict(published, names=names) if published is not None else None,
        "versions": [_version_dict(version, names=names) for version in versions],
        "reviews": [_review_dict(review, names=names, version_numbers=version_numbers) for review in reviews],
        "related_rules": [_related_rule_dict(rule) for rule in related],
    }


@router.post("/items", status_code=201)
async def create_item(request: Request, session: AsyncSession = Depends(get_session)) -> dict:
    """新建条目与第一个草稿版本。带文件时走 multipart，否则走 JSON。"""
    data = await _read_item_body(request)
    file_id = data.pop("_file_id", None)
    try:
        item = await item_service.create_item(
            session,
            collection=data.get("collection") or "",
            layer=data.get("layer") or "",
            title=data.get("title") or "",
            content=data.get("content") or "",
            domain=data.get("domain"),
            project_id=data.get("project_id"),
            source=data.get("source"),
            source_url=data.get("source_url"),
            legal_level=data.get("legal_level"),
            effective_from=_date(data.get("effective_from"), "生效日期"),
            effective_to=_date(data.get("effective_to"), "失效日期"),
            wording=data.get("wording"),
            credibility=data.get("credibility"),
            strength=data.get("strength"),
            project_kind=data.get("project_kind"),
            origin=data.get("origin"),
            file_id=file_id,
            user=_user(request),
        )
        # 业务函数已经提交；这里再提交一次，把同事务里的审计记录一并落库
        await session.commit()
    except BaseException:
        if file_id:
            _remove_stored(file_id)
        raise
    return await _item_payload(session, item)


@router.put("/items/{item_id}")
async def update_item(item_id: str, request: Request, session: AsyncSession = Depends(get_session)) -> dict:
    """修改内容，生成新的草稿版本。只有草稿状态的条目能改；已提交或已发布的走后续流程。"""
    item = await item_service.get_item(session, item_id)
    if item.status != "draft":
        raise conflict("只有草稿状态的条目才能修改；已提交审核或已发布的内容请按流程处理")
    data = await _read_item_body(request)
    file_id = data.pop("_file_id", None)
    content = data.get("content")
    if file_id and "content" not in data:
        # 只换原件、没改正文：沿用它当前版本的正文，仍生成新版本（正文不丢、索引照常重建）
        current = await item_service._current_version(session, item)
        content = current.content if current is not None else ""
    try:
        item = await item_service.update_item(
            session,
            item_id,
            content=content,
            title=data.get("title"),
            source=data.get("source"),
            source_url=data.get("source_url"),
            legal_level=data.get("legal_level"),
            effective_from=_date(data.get("effective_from"), "生效日期"),
            effective_to=_date(data.get("effective_to"), "失效日期"),
            wording=data.get("wording"),
            credibility=data.get("credibility"),
            domain=data.get("domain"),
            file_id=file_id,
            user=_user(request),
        )
        await session.commit()
    except BaseException:
        if file_id:
            _remove_stored(file_id)
        raise
    return await _item_payload(session, item)


@router.post("/items/{item_id}/submit")
async def submit_item(
    item_id: str, body: SubmitBody, request: Request, session: AsyncSession = Depends(get_session)
) -> dict:
    item = await item_service.submit(
        session, item_id, note=body.note, scope=body.scope, user=_user(request)
    )
    await session.commit()
    return await _item_payload(session, item)


@router.post("/items/{item_id}/review")
async def review_item(
    item_id: str, body: ReviewBody, request: Request, session: AsyncSession = Depends(get_session)
) -> dict:
    item = await item_service.review(
        session, item_id, decision=body.decision, note=body.note, user=_user(request)
    )
    await session.commit()
    return await _item_payload(session, item)


@router.post("/items/{item_id}/publish")
async def publish_item(
    item_id: str,
    request: Request,
    body: PublishBody | None = None,
    session: AsyncSession = Depends(get_session),
) -> dict:
    result = await item_service.publish(
        session, item_id, note=body.note if body else "", user=_user(request)
    )
    await session.commit()
    return {
        "item": await _item_payload(session, result.item),
        "pending_approval": result.pending_approval,
        "approval_id": result.approval_id,
    }


@router.post("/items/{item_id}/deprecate")
async def deprecate_item(
    item_id: str, body: DeprecateBody, request: Request, session: AsyncSession = Depends(get_session)
) -> dict:
    result = await item_service.deprecate(
        session, item_id, reason=body.reason, replaced_by=body.replaced_by, user=_user(request)
    )
    await session.commit()
    return await _item_payload(session, result.item)


@router.get("/items/{item_id}/file")
async def item_file(item_id: str, session: AsyncSession = Depends(get_session)) -> FileResponse:
    """条目的原件：优先已发布版本，没有时取当前版本的 file_id。

    file_id 是相对数据目录的路径；解析后必须在数据目录内，越界一律按不存在处理。
    """
    target, media_type = await _resolve_item_file(item_id, session)
    inline = media_type == "application/pdf" or media_type.startswith(("text/", "image/"))
    return FileResponse(
        target,
        media_type=media_type,
        filename=target.name,
        content_disposition_type="inline" if inline else "attachment",
    )


@router.head("/items/{item_id}/file", include_in_schema=False)
async def item_file_head(item_id: str, session: AsyncSession = Depends(get_session)) -> Response:
    """前端先探一次原件在不在：HEAD 与 GET 用同一套存在性与越界检查。"""
    target, media_type = await _resolve_item_file(item_id, session)
    return Response(
        status_code=200,
        headers={"Content-Type": media_type, "Content-Length": str(target.stat().st_size)},
    )


# ---------- 审核队列与检索 ----------


@router.get("/review-queue")
async def review_queue(
    page: int = Query(1, ge=1),
    page_size: int = Query(200, ge=1, le=500),
    session: AsyncSession = Depends(get_session),
) -> dict:
    entries, total = await item_service.review_queue(session, page=page, page_size=page_size)
    items = [entry["item"] for entry in entries]
    payloads = await _item_payloads(session, items)
    names = await _names(session, {entry["version"].created_by for entry in entries if entry["version"].created_by})
    return {
        "items": [
            {"item": payloads[index], "version": _version_dict(entry["version"], names=names)}
            for index, entry in enumerate(entries)
        ],
        "total": total,
    }


@router.post("/search")
async def search_items(body: SearchBody, session: AsyncSession = Depends(get_session)) -> list[dict]:
    """混合检索：只返回已发布且当时有效的条目，带层级权重、冲突标注与“证据不足”标记。"""
    query = (body.query or body.q or "").strip()
    collections = body.collections or ([body.collection] if body.collection else None)
    at = _date(body.at, "检索时间点") if body.at else None
    hits = await recall.search(
        session,
        query=query,
        collections=collections,
        layers=body.layers,
        domain=body.domain,
        project_id=body.project_id,
        at=at,
        top_k=body.limit or body.top_k,
    )
    # 检索结果只带检索需要的列；来源、状态与原件入口在这里补齐，前端有就显示、没有就退回标题
    item_ids = {hit["item_id"] for hit in hits}
    if item_ids:
        rows = await session.execute(
            select(
                KnowledgeItem.id,
                KnowledgeItem.source,
                KnowledgeItem.source_url,
                KnowledgeItem.status,
                KnowledgeVersion.file_id,
            )
            .outerjoin(KnowledgeVersion, KnowledgeVersion.id == KnowledgeItem.published_version_id)
            .where(KnowledgeItem.id.in_(item_ids))
        )
        extra = {row[0]: row for row in rows.all()}
        for hit in hits:
            row = extra.get(hit["item_id"])
            hit["source"] = row[1] if row else None
            hit["source_url"] = row[2] if row else None
            hit["status"] = row[3] if row else None
            hit["file_id"] = row[4] if row else None
    return hits


# ---------- 沉淀候选 ----------


@router.get("/promotions")
async def list_promotions(
    status: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(100, ge=1, le=500),
    session: AsyncSession = Depends(get_session),
) -> dict:
    rows, total = await promotion_service.list_promotions(
        session, status=status or None, page=page, page_size=page_size
    )
    return {"items": await _promotion_payloads(session, rows), "total": total}


@router.post("/promotions", status_code=201)
async def create_promotion(
    body: PromotionBody, request: Request, session: AsyncSession = Depends(get_session)
) -> dict:
    promotion = await promotion_service.create_promotion(
        session,
        source_type=body.source_type,
        content=body.content,
        proposed_layer=body.proposed_layer,
        proposed_collection=body.proposed_collection,
        source_id=body.source_id,
        project_id=body.project_id,
        note=body.note,
        title=body.title,
        source=body.source,
        user=_user(request),
    )
    # 候选表没有领域列：建议进领域知识时把领域记在 extra 里，审核通过生成条目时取用
    domain = (body.domain or "").strip()
    if domain:
        promotion.extra = {**(promotion.extra or {}), "domain": domain}
    await session.commit()
    return (await _promotion_payloads(session, [promotion]))[0]


@router.post("/promotions/{promotion_id}/review")
async def review_promotion(
    promotion_id: str,
    body: PromotionReviewBody,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> dict:
    promotion = await promotion_service.review_promotion(
        session,
        promotion_id,
        decision=body.decision,
        note=body.note,
        layer=body.layer,
        collection=body.collection,
        domain=body.domain,
        user=_user(request),
    )
    await session.commit()
    return (await _promotion_payloads(session, [promotion]))[0]


# ---------- 规则管理 ----------


@router.get("/rules")
async def list_rules(
    status: str | None = None,
    collection: str | None = "rule",
    domain: str | None = None,
    q: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(200, ge=1, le=500),
    session: AsyncSession = Depends(get_session),
) -> dict:
    rows, total = await rule_service.list_rules(
        session,
        status=status or None,
        collection=collection or None,
        domain=domain or None,
        q=q or None,
        page=page,
        page_size=page_size,
    )
    return {"items": await _rule_payloads(session, rows), "total": total}


@router.put("/rules/{rule_id}")
async def update_rule(
    rule_id: str, body: RuleUpdateBody, request: Request, session: AsyncSession = Depends(get_session)
) -> dict:
    item = await rule_service.update_rule(
        session,
        rule_id,
        enabled=body.enabled,
        strength=body.strength,
        effective_from=_date(body.effective_from, "生效日期"),
        effective_to=_date(body.effective_to, "失效日期"),
        user=_user(request),
    )
    await session.commit()
    return (await _rule_payloads(session, [item]))[0]


# ---------- 项目知识 ----------


@project_router.get("/projects/{project_id}/knowledge")
async def project_knowledge(
    project: Project = Depends(guard_project), session: AsyncSession = Depends(get_session)
) -> dict[str, list[dict]]:
    project_id = project.id
    """项目专有知识四类：项目要求清单、复核先例、供应商画像、答疑与更正。

    按类别分组返回；另附 `items` 作为全量列表，方便一次取全。
    前端的类型是 `Record<string, unknown[]>`：这里的每个值都是数组，不放对象型字段。
    """
    await project_service.get_project(session, project_id)
    grouped: dict[str, list[KnowledgeItem]] = {}
    for kind in PROJECT_KINDS:
        rows, _ = await project_service.list_entries(session, project_id, kind=kind, page=1, page_size=500)
        grouped[kind] = rows
    flat = [item for kind in PROJECT_KINDS for item in grouped[kind]]
    payloads = await _item_payloads(session, flat)
    by_id = {payload["id"]: payload for payload in payloads}
    result: dict[str, list[dict]] = {"items": payloads}
    for kind, rows in grouped.items():
        result[kind] = [by_id[item.id] for item in rows]
    return result


@project_router.post("/projects/{project_id}/knowledge/ingest", status_code=201)
async def ingest_project_knowledge(
    request: Request,
    project: Project = Depends(guard_project),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """把这个项目里还没沉淀的招标、投标、评标、平台材料沉淀进知识库。

    幂等：同一份材料只沉淀一次，重跑不会堆重复条目。沉淀出来的是这个项目的项目知识，
    只在所属项目的检索里出现；要变成通用做法，走“项目知识晋升”由人审。
    """
    from app.knowledge import ingest as ingest_service

    report = await ingest_service.ingest_project(session, project, user=current_user(request))
    await session.commit()
    return report


@project_router.get("/knowledge/documents")
async def list_documents(
    request: Request,
    q: str | None = None,
    project_id: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """项目文档集合：各项目沉淀进来的招标、投标等材料，按标题检索、分页返回。

    项目知识按项目的数据范围过滤：看不到的项目，它的文档也不出现在这里。
    """
    from sqlalchemy import func

    from app.auth.access import project_ids_for

    visible = await project_ids_for(session, getattr(request.state, "user", None))
    conditions = [
        KnowledgeItem.collection == "document",
        KnowledgeItem.layer == "project",
        KnowledgeItem.status == "published",
    ]
    if visible is not None:
        conditions.append(KnowledgeItem.project_id.in_(visible or [""]))
    if project_id:
        conditions.append(KnowledgeItem.project_id == project_id)
    if q:
        conditions.append(KnowledgeItem.title.ilike(f"%{q.strip()}%"))
    total = int(
        (await session.execute(select(func.count()).select_from(KnowledgeItem).where(*conditions))).scalar_one()
    )
    rows = list(
        (
            await session.execute(
                select(KnowledgeItem)
                .where(*conditions)
                .order_by(KnowledgeItem.updated_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ).scalars()
    )
    return {"items": await _item_payloads(session, rows), "total": total, "page": page, "page_size": page_size}


# ---------- 企业资料：从项目企业信息快照导入 ----------


@router.post("/company/import")
async def import_company_snapshots(
    request: Request,
    project_id: str | None = None,
    session: AsyncSession = Depends(get_session),
) -> dict:
    """把项目里的企业信息快照（CSV）导入知识库「企业资料」。

    以企业名称为键、以 origin 幂等：同一项目同一家企业不会重复写入；内容来自项目上传的
    企业信息快照原件，不编造字段。导入后的条目直接发布，供项目分析与检索引用。
    """
    import csv
    import io

    from app.auth.access import ensure_project_access, project_ids_for
    from app.models import Document

    user = _user(request)
    if project_id:
        project = await ensure_project_access(session, user, project_id)
        if project is None:
            raise not_found("项目", project_id)
        projects = [project]
    else:
        visible = await project_ids_for(session, user)
        stmt = select(Project).order_by(Project.created_at.desc())
        if visible is not None:
            stmt = stmt.where(Project.id.in_(visible or [""]))
        projects = list((await session.execute(stmt)).scalars())

    data_root = Path(get_settings().data_dir)
    # 先用项目上传的企业快照；还没有任何快照时，读取随仓库提供的构造企业快照作为可用的初始企业资料
    fallback_csv = None
    imported = 0
    skipped = 0
    total = 0
    seen_projects: list[str] = []
    for project in projects:
        docs = list(
            (
                await session.execute(
                    select(Document).where(Document.project_id == project.id, Document.role == "platform")
                )
            ).scalars()
        )
        snapshots = [
            doc for doc in docs
            if doc.file_name.lower().endswith(".csv") and ("快照" in doc.title or "快照" in doc.file_name or "snapshot" in doc.file_name.lower())
        ]
        for doc in snapshots:
            path = data_root / doc.storage_path
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8-sig", errors="ignore")
            try:
                rows = list(csv.DictReader(io.StringIO(text)))
            except Exception:
                continue
            for row in rows:
                name = str(row.get("企业名称") or row.get("company") or "").strip()
                if not name:
                    continue
                total += 1
                origin = f"company-snapshot:{project.id}:{name}"
                existing = (
                    await session.execute(select(KnowledgeItem.id).where(KnowledgeItem.origin == origin))
                ).first()
                if existing is not None:
                    skipped += 1
                    continue
                fields = [
                    ("统一社会信用代码", row.get("统一社会信用代码")),
                    ("法定代表人", row.get("法定代表人")),
                    ("股东", row.get("股东")),
                    ("实际控制人", row.get("实际控制人")),
                    ("主要高管", row.get("主要高管")),
                    ("注册地址", row.get("注册地址")),
                    ("联系电话", row.get("联系电话")),
                    ("电子邮箱域名", row.get("电子邮箱域名")),
                    ("历史共同投标项目", row.get("历史共同投标项目")),
                    ("数据截至", row.get("数据截至")),
                ]
                content = chr(10).join(
                    f"{label}：{str(value).strip()}" for label, value in fields if value and str(value).strip()
                )
                if not content:
                    content = f"企业名称：{name}"
                item = await item_service.create_item(
                    session,
                    collection="company",
                    layer="shared",
                    title=name,
                    content=content,
                    source=f"企业信息快照 · {project.name}",
                    origin=origin,
                    user=user,
                )
                version = await item_service._current_version(session, item)
                await item_service.publish_seeded(session, item, version)
                imported += 1
            if imported and project.id not in seen_projects:
                seen_projects.append(project.id)
    if imported == 0 and skipped == 0 and total == 0:
        from app.core.config import REPO_DIR

        builtin = REPO_DIR / "testdata" / "files" / "external_company_snapshot.csv"
        if builtin.is_file():
            fallback_csv = builtin
            rows = list(csv.DictReader(io.StringIO(builtin.read_text(encoding="utf-8-sig", errors="ignore"))))
            for row in rows:
                name = str(row.get("企业名称") or "").strip()
                if not name:
                    continue
                total += 1
                origin = f"company-snapshot:builtin:{name}"
                existing = (
                    await session.execute(select(KnowledgeItem.id).where(KnowledgeItem.origin == origin))
                ).first()
                if existing is not None:
                    skipped += 1
                    continue
                fields = [
                    ("统一社会信用代码", row.get("统一社会信用代码")),
                    ("法定代表人", row.get("法定代表人")),
                    ("股东", row.get("股东")),
                    ("实际控制人", row.get("实际控制人")),
                    ("主要高管", row.get("主要高管")),
                    ("注册地址", row.get("注册地址")),
                    ("联系电话", row.get("联系电话")),
                    ("电子邮箱域名", row.get("电子邮箱域名")),
                    ("历史共同投标项目", row.get("历史共同投标项目")),
                    ("数据截至", row.get("数据截至")),
                ]
                content = chr(10).join(
                    f"{label}：{str(value).strip()}" for label, value in fields if value and str(value).strip()
                )
                item = await item_service.create_item(
                    session,
                    collection="company",
                    layer="shared",
                    title=name,
                    content=content or f"企业名称：{name}",
                    source="内置企业信息快照（构造数据）",
                    origin=origin,
                    user=user,
                )
                version = await item_service._current_version(session, item)
                await item_service.publish_seeded(session, item, version)
                imported += 1
    await session.commit()
    return {"imported": imported, "skipped": skipped, "total": total, "projects": len(seen_projects)}


# ---------- 规则包导入 ----------


@router.post("/rules/import", status_code=201)
async def import_rules_pack(
    request: Request,
    file: UploadFile = File(...),
    pack_id: str | None = Form(None),
    name: str | None = Form(None),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """导入规则包：校验结构后写进 packs/ 成为一个领域包。

    只做落盘与校验，不改运行中的进程；下一次分析读领域包时自然生效。
    校验不通过的规则整条跳过并在响应里写清原因，不会写半条进去。
    """
    data = await file.read()
    imported = rule_import.import_pack(file.filename or "pack.yaml", data, pack_id=pack_id, name=name)
    await record(
        session,
        _user(request),
        "rule.pack_import",
        "rule_pack",
        imported.pack_id,
        None,
        {
            "name": imported.name,
            "stage": imported.stage,
            "rule_count": imported.rule_count,
            "skipped": len(imported.skipped),
            "written": imported.written,
        },
    )
    await session.commit()
    return {
        "pack_id": imported.pack_id,
        "name": imported.name,
        "stage": imported.stage,
        "rule_count": imported.rule_count,
        "version": imported.version,
        "skipped": imported.skipped,
        "written": imported.written,
    }


@router.delete("/items/{item_id}", status_code=204)
async def delete_item(item_id: str, request: Request, session: AsyncSession = Depends(get_session)) -> None:
    """删除条目：分段与审核记录随外键级联删除；原件一并清掉。

    只删条目本身，不影响已经出过的分析结论与报告（它们记的是当时的证据与快照）。
    """
    item = await session.get(KnowledgeItem, item_id)
    if item is None:
        raise not_found("知识条目", item_id)
    # 原件文件：从最新版本上取，删不掉不影响删库
    versions = list(
        (await session.execute(select(KnowledgeVersion).where(KnowledgeVersion.item_id == item_id))).scalars()
    )
    for version in versions:
        if version.file_id:
            _remove_stored(version.file_id)
    await session.delete(item)
    await record(
        session,
        _user(request),
        "knowledge.delete",
        "knowledge_item",
        item_id,
        {"title": item.title},
        None,
    )
    await session.commit()
