"""实体关系推理接口。

三个能力：
- 重建图：从投标人档案、外部事实、材料与线索里抽实体、连关系，写进图库；
- 查图：按主体取子图，带连通块与连接度（NetworkX 算的）；
- 推关系：把"被同一主体连起来的多家投标人"归纳成待确认线索。

与规则库的区别写在响应里：这里给的是图上的结构关系，不是规则命中。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.utils import guard_project
from app.audit.service import record
from app.core import db
from app.entities import service as entity_service
from app.models import Project

router = APIRouter(tags=["entities"])


@router.post("/projects/{project_id}/entities/rebuild")
async def rebuild_graph(
    request: Request,
    project: Project = Depends(guard_project),
    session: AsyncSession = Depends(db.get_session),
) -> dict:
    """按当前材料与外部事实重建这个项目的实体图。"""
    project_id = project.id
    result = await entity_service.build_project_graph(session, project_id)
    await record(
        session,
        getattr(request.state, "user", None),
        "entity.rebuild",
        "project",
        project_id,
        None,
        result,
        ip=request.client.host if request.client else None,
    )
    await session.commit()
    return result


@router.get("/projects/{project_id}/entities/graph")
async def get_graph(
    subject: str | None = Query(None, max_length=200),
    depth: int = Query(1, ge=1, le=3),
    project: Project = Depends(guard_project),
    session: AsyncSession = Depends(db.get_session),
) -> dict:
    """取实体图。给 subject 时只取与该主体相连的 depth 层子图。"""
    return await entity_service.project_graph(session, project.id, subject=subject, depth=depth)


@router.get("/projects/{project_id}/entities/clues")
async def get_clues(
    project: Project = Depends(guard_project),
    session: AsyncSession = Depends(db.get_session),
) -> dict:
    """基于实体图推出来的关系线索：被同一主体连起来的多家投标人。"""
    clues = await entity_service.infer(session, project.id)
    return {
        "items": clues,
        "total": len(clues),
        "note": "这些是图上的结构关系，不是规则命中；要定等级请交复核人确认。",
    }
