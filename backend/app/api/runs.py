"""跨项目的最近审查记录：工作台用。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.inspections import _briefs
from app.auth.access import project_ids_for
from app.core import db
from app.models import Project, Run

router = APIRouter(tags=["runs"])


@router.get("/runs")
async def recent_runs(
    request: Request,
    limit: int = Query(10, ge=1, le=50),
    session: AsyncSession = Depends(db.get_session),
) -> list[dict]:
    """最近发起的审查，按时间倒序，带项目名。只看当前用户有权限的项目。"""
    stmt = select(Run).order_by(Run.created_at.desc())
    visible = await project_ids_for(session, getattr(request.state, "user", None))
    if visible is not None:
        # 看不到任何项目时用空集，避免 in_([]) 退化成“不加条件”
        stmt = stmt.where(Run.project_id.in_(visible or [""]))
    runs = list((await session.execute(stmt.limit(limit))).scalars())
    briefs = await _briefs(session, runs)
    names = dict(
        (await session.execute(select(Project.id, Project.name).where(Project.id.in_([r.project_id for r in runs])))).all()
    )
    return [{**brief.model_dump(), "project_name": names.get(brief.project_id, "")} for brief in briefs]
