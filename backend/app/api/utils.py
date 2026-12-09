"""路由共用的小工具：分组计数与数据范围守卫。

数据范围守卫是本文件的核心。以前只写了 `ensure_project_access` 却没有接进路由，
导致横向越权（访客能读任意项目的材料）。现在把每个粒度都做成 FastAPI 依赖，
路由只需要在参数表里加一行 `Depends(...)` 就受保护。
"""

from __future__ import annotations

from collections.abc import Sequence

from fastapi import Depends, Request
from sqlalchemy import ColumnElement, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.access import ensure_project_access
from app.core.db import get_session
from app.core.errors import not_found
from app.models import Bidder, Document, Finding, Project, Requirement, Run


async def counts_by(session: AsyncSession, column: ColumnElement, ids: Sequence[str]) -> dict[str, int]:
    """按外键分组计数：{project_id 或 bidder_id: 条数}。"""
    if not ids:
        return {}
    rows = await session.execute(select(column, func.count()).where(column.in_(list(ids))).group_by(column))
    return dict(rows.all())


def _current_user(request: Request):
    return getattr(request.state, "user", None)


async def _require_project(session: AsyncSession, request: Request, project_id: str) -> Project:
    project = await ensure_project_access(session, _current_user(request), project_id)
    if project is None:
        raise not_found("项目", project_id)
    return project


async def guard_project(
    project_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> Project:
    """项目级守卫：越界 403，不存在 404（不区分二者，避免用编号探测项目是否存在）。"""
    return await _require_project(session, request, project_id)


async def guard_run(
    run_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> Run:
    """运行级守卫：先找运行，再按它所属项目校验。"""
    run = await session.get(Run, run_id)
    if run is None:
        raise not_found("审查记录", run_id)
    await _require_project(session, request, run.project_id)
    return run


async def guard_document(
    document_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> Document:
    """材料级守卫：材料属于哪个项目，就按那个项目校验。"""
    document = await session.get(Document, document_id)
    if document is None:
        raise not_found("材料", document_id)
    await _require_project(session, request, document.project_id)
    return document


async def guard_finding(
    finding_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> Finding:
    """线索级守卫：线索属于哪个项目，就按那个项目校验。"""
    finding = await session.get(Finding, finding_id)
    if finding is None:
        raise not_found("线索", finding_id)
    await _require_project(session, request, finding.project_id)
    return finding


async def guard_bidder(
    bidder_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> Bidder:
    """投标人级守卫。"""
    bidder = await session.get(Bidder, bidder_id)
    if bidder is None:
        raise not_found("投标人", bidder_id)
    await _require_project(session, request, bidder.project_id)
    return bidder


async def guard_requirement(
    requirement_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> Requirement:
    """招标要求级守卫：要求属于哪个项目，就按那个项目校验。"""
    requirement = await session.get(Requirement, requirement_id)
    if requirement is None:
        raise not_found("招标要求", requirement_id)
    await _require_project(session, request, requirement.project_id)
    return requirement


async def guard_verification(
    task_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
):
    """人工核验任务级守卫：任务属于哪个项目，就按那个项目校验。"""
    from app.providers.models import VerificationTask

    task = await session.get(VerificationTask, task_id)
    if task is None:
        raise not_found("核验任务", task_id)
    await _require_project(session, request, task.project_id)
    return task
