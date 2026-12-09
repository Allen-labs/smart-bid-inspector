"""招标要求清单：从招标资料抽取、人工修订、冲突检查与处理。

要求由确定性抽取器从招标资料里来（app/pipeline/requirements.py，词典来自领域包），
与响应对照（app/inspection/matrix.py）共用同一套抽取与解析路径。
重新抽取只替换没有人工改过的抽取行；人工登记与改过的行保留。
冲突检查只做字面比对（app/inspection/conflicts.py），是否真的要改由人判断。
"""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.utils import _current_user, guard_project, guard_requirement
from app.audit.service import record
from app.core import db
from app.core.config import get_settings
from app.core.errors import AppError, invalid, not_found
from app.inspection import conflicts as conflicts_module
from app.inspection import matrix as matrix_module
from app.models import Document, Project, Requirement, RequirementConflict
from app.pipeline import requirements as req
from app.pipeline.parsing import parse
from app.schemas.requirements import (
    RequirementConflictOut,
    RequirementOut,
    RequirementPatch,
    RequirementResolve,
)

router = APIRouter(tags=["requirements"])


def _conflict_out(row: RequirementConflict) -> RequirementConflictOut:
    return RequirementConflictOut.model_validate(row, from_attributes=True).model_copy(
        update={"kind_label": conflicts_module.KIND_LABELS.get(row.kind, row.kind)}
    )


async def _open_conflicts_by_requirement(
    session: AsyncSession, project_id: str
) -> dict[str, list[RequirementConflictOut]]:
    """项目下全部 open 冲突，按要求编号分组；清单里每条要求带上自己涉及的冲突。"""
    rows = list(
        (
            await session.execute(
                select(RequirementConflict)
                .where(RequirementConflict.project_id == project_id, RequirementConflict.status == "open")
                .order_by(RequirementConflict.created_at, RequirementConflict.id)
            )
        ).scalars()
    )
    grouped: dict[str, list[RequirementConflictOut]] = {}
    for row in rows:
        out = _conflict_out(row)
        for requirement_id in row.requirement_ids or []:
            grouped.setdefault(requirement_id, []).append(out)
    return grouped


def _item_out(row: Requirement, conflicts: dict[str, list[RequirementConflictOut]]) -> RequirementOut:
    return RequirementOut.model_validate(row, from_attributes=True).model_copy(
        update={"conflicts": conflicts.get(row.id, [])}
    )


@router.get("/projects/{project_id}/requirements")
async def list_requirements(
    project: Project = Depends(guard_project),
    kind: str | None = None,
    marker: str | None = None,
    q: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(100, ge=1, le=200),
    session: AsyncSession = Depends(db.get_session),
) -> dict:
    """招标要求清单：实质性、带后果的排前面；筛选与分页，每条带上当前未处理的冲突。"""
    project_id = project.id
    stmt = select(Requirement).where(Requirement.project_id == project_id)
    if kind:
        stmt = stmt.where(Requirement.kind == kind)
    if marker:
        stmt = stmt.where(Requirement.marker == marker)
    if q:
        stmt = stmt.where(Requirement.text.contains(q))
    # priority 是负数排名（越实质性越小），NULL（人工登记的行）排在最后
    stmt = stmt.order_by(Requirement.priority, Requirement.created_at, Requirement.id)
    total = (await session.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = list((await session.execute(stmt.offset((page - 1) * page_size).limit(page_size))).scalars())
    conflicts = await _open_conflicts_by_requirement(session, project_id)
    return {
        "items": [_item_out(row, conflicts) for row in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.post("/projects/{project_id}/requirements/extract")
async def extract_requirements(
    request: Request,
    project: Project = Depends(guard_project),
    session: AsyncSession = Depends(db.get_session),
) -> dict:
    """从招标资料重新抽取要求：只替换没被人工改过的抽取行，人工登记与改过的行保留，再重算冲突。"""
    project_id = project.id
    data_dir = get_settings().data_dir
    lexicon = req.Lexicon.load(matrix_module.LEXICON)

    tender_rows = list(
        (
            await session.execute(
                select(Document).where(Document.project_id == project_id, Document.role == "tender")
            )
        ).scalars()
    )
    errors: list[str] = []
    extracted: list[tuple[req.Requirement, str]] = []
    for row in tender_rows:
        try:
            doc = await asyncio.to_thread(parse, data_dir / row.storage_path)
        except Exception as exc:  # noqa: BLE001 - 单份失败如实列出，其余照常
            errors.append(f"{row.file_name}：{type(exc).__name__}")
            continue
        # 与响应对照一致：去掉页眉、标题行，行间不留硬换行
        extracted.extend(
            (replace(item, text=matrix_module._tidy(item.text)), row.id) for item in req.extract(doc, lexicon)
        )

    previous = list(
        (await session.execute(select(Requirement).where(Requirement.project_id == project_id))).scalars()
    )
    kept: list[Requirement] = []
    for row in previous:
        if row.source == "manual" or row.edited:
            kept.append(row)
        else:
            await session.delete(row)
    removed_count = len(previous) - len(kept)

    # 同一段要求只留一条：先占住人工行的原文，抽取结果与它相同的跳过
    seen_texts = {row.text for row in kept}
    created: list[Requirement] = []
    for item, document_id in extracted:
        if item.text in seen_texts:
            continue
        seen_texts.add(item.text)
        row = Requirement(
            project_id=project_id,
            document_id=document_id,
            kind=item.kind,
            marker=item.marker,
            text=item.text,
            consequence=item.consequence,
            page_no=item.page_no,
            bbox=list(item.bbox) if item.bbox else None,
            priority=matrix_module._priority(item)[0],
            source="extracted",
        )
        created.append(row)
        session.add(row)
    await session.flush()

    # 要求被替换后，引用了旧编号的冲突（含人工已处理的）一起清掉，再重算
    await conflicts_module.drop_conflicts_of_missing_rows(session, project_id)
    conflict_count = await conflicts_module.recompute(session, project_id, lexicon)

    await record(
        session,
        _current_user(request),
        "requirement.extract",
        "project",
        project_id,
        after={
            "count": len(created),
            "kept": len(kept),
            "removed": removed_count,
            "conflicts": conflict_count,
        },
        ip=request.client.host if request.client else None,
    )
    await session.commit()
    return {
        "count": len(created),
        "total": len(kept) + len(created),
        "kept": len(kept),
        "removed": removed_count,
        "conflicts": conflict_count,
        "errors": errors,
    }


@router.patch("/requirements/{requirement_id}", response_model=RequirementOut)
async def update_requirement(
    body: RequirementPatch,
    request: Request,
    requirement: Requirement = Depends(guard_requirement),
    session: AsyncSession = Depends(db.get_session),
) -> RequirementOut:
    """人工修订一条要求。来源不变（extracted/manual），但标记为改过：重新抽取时这行保留。"""
    fields = body.model_dump(exclude_unset=True)
    if not fields:
        raise invalid("没有要修改的内容")
    before = {
        "text": requirement.text,
        "kind": requirement.kind,
        "marker": requirement.marker,
        "consequence": requirement.consequence,
    }
    if "text" in fields:
        requirement.text = fields["text"].strip()
    if "kind" in fields:
        requirement.kind = fields["kind"].strip()
    if "marker" in fields:
        requirement.marker = fields["marker"]
    if "consequence" in fields:
        requirement.consequence = fields["consequence"]
    requirement.edited = True
    await session.flush()

    # 修订可能恰好补上了后果、改掉了数值：冲突清单跟着重算，页面看到的始终是当前状态
    conflict_count = await conflicts_module.recompute(session, requirement.project_id, req.Lexicon.load(matrix_module.LEXICON))

    current = _current_user(request)
    await record(
        session,
        current,
        "requirement.update",
        "requirement",
        requirement.id,
        before=before,
        after={
            "text": requirement.text,
            "kind": requirement.kind,
            "marker": requirement.marker,
            "consequence": requirement.consequence,
            "edited": True,
            "conflicts": conflict_count,
        },
        ip=request.client.host if request.client else None,
    )
    await session.commit()
    conflicts = await _open_conflicts_by_requirement(session, requirement.project_id)
    return _item_out(requirement, conflicts)


@router.get("/projects/{project_id}/requirement-conflicts", response_model=list[RequirementConflictOut])
async def list_requirement_conflicts(
    project: Project = Depends(guard_project),
    status: str | None = Query(None, pattern="^(open|resolved)$"),
    session: AsyncSession = Depends(db.get_session),
) -> list[RequirementConflictOut]:
    """要求冲突清单：默认全部，也可以只看未处理或已处理的。"""
    stmt = select(RequirementConflict).where(RequirementConflict.project_id == project.id)
    if status:
        stmt = stmt.where(RequirementConflict.status == status)
    stmt = stmt.order_by(RequirementConflict.created_at, RequirementConflict.id)
    rows = list((await session.execute(stmt)).scalars())
    return [_conflict_out(row) for row in rows]


@router.post("/requirements/{requirement_id}/resolve", response_model=RequirementConflictOut)
async def resolve_requirement_conflict(
    body: RequirementResolve,
    request: Request,
    requirement: Requirement = Depends(guard_requirement),
    session: AsyncSession = Depends(db.get_session),
) -> RequirementConflictOut:
    """标记一条冲突已处理。处理人取当前登录用户，不认请求体里的名字。"""
    row = await session.get(RequirementConflict, body.conflict_id)
    if row is None or row.project_id != requirement.project_id:
        raise not_found("要求冲突", body.conflict_id)
    if row.status == "resolved":
        raise AppError("SYS_CONFLICT", "这条冲突已经处理过，不用重复处理", status=409)

    current = _current_user(request)
    resolver = (current.display_name if current else "") or (current.username if current else "") or "未记录"
    note = body.note.strip()
    row.status = "resolved"
    row.note = note
    row.resolved_by = resolver
    row.resolved_at = datetime.now(UTC)
    await session.flush()
    await record(
        session,
        current,
        "requirement.resolve",
        "requirement_conflict",
        row.id,
        before={"status": "open"},
        after={"status": "resolved", "note": note, "resolved_by": resolver},
        ip=request.client.host if request.client else None,
    )
    await session.commit()
    return _conflict_out(row)
