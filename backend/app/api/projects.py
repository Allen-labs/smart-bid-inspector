"""项目。"""

from __future__ import annotations

import shutil
from datetime import UTC, datetime
from pathlib import Path

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.utils import _current_user, counts_by, guard_project
from app.audit.service import record
from app.auth.access import project_ids_for
from app.auth.models import User
from app.core.config import get_settings
from app.core.db import get_session
from app.core.errors import conflict, invalid, not_found
from app.industries import industry_name
from app.models import Bidder, Document, Project
from app.schemas.material import Page, ProjectCreate, ProjectOut, ProjectUpdate

router = APIRouter(prefix="/projects", tags=["projects"])

# 项目阶段：《产品用语表》第 4 章的状态词，代码里用短字符串
PROJECT_STAGES: dict[str, str] = {
    "materials": "准备材料",
    "inspecting": "审查中",
    "reviewing": "复核中",
    "archived": "已归档",
}
# 旧的建表默认值是 draft，界面上按“准备材料”显示
LEGACY_STAGE = {"draft": "materials"}


async def _to_out(session: AsyncSession, rows: list[Project]) -> list[ProjectOut]:
    ids = [p.id for p in rows]
    documents = await counts_by(session, Document.project_id, ids)
    bidders = await counts_by(session, Bidder.project_id, ids)
    return [
        ProjectOut(
            id=p.id,
            name=p.name,
            procurement_mode=p.procurement_mode,
            jurisdiction=p.jurisdiction,
            industry=p.industry,
            industry_name=industry_name(p.industry),
            group_name=p.group_name,
            stage=p.stage,
            created_at=p.created_at,
            document_count=documents.get(p.id, 0),
            bidder_count=bidders.get(p.id, 0),
            owner_id=p.owner_id,
            reviewer_id=p.reviewer_id,
            is_sample=p.is_sample,
            rule_analysis_enabled=getattr(p, "rule_analysis_enabled", True),
            model_judgement_enabled=p.model_judgement_enabled,
            knowledge_recall_enabled=getattr(p, "knowledge_recall_enabled", True),
            rule_template_id=getattr(p, "rule_template_id", None),
            archived_at=p.archived_at,
        )
        for p in rows
    ]


def _validate_analysis_combination(rule_enabled: bool, model_enabled: bool) -> None:
    if not rule_enabled and model_enabled:
        raise invalid(
            "规则分析已关闭时不能开启模型研判",
            detail="模型以规则线索为输入；请先开启规则分析，或同时关闭模型研判",
        )


async def _get(session: AsyncSession, project_id: str) -> Project:
    project = await session.get(Project, project_id)
    if project is None:
        raise not_found("项目", project_id)
    return project


@router.get("", response_model=Page[ProjectOut])
async def list_projects(
    request: Request,
    q: str | None = None,
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
) -> Page[ProjectOut]:
    stmt = select(Project).order_by(Project.created_at.desc())
    # 数据范围：operator/reviewer 只看自己参与的项目，访客只看示例项目。
    # 过滤必须在分页计数之前，否则 total 会把看不到的项目也算进去。
    visible = await project_ids_for(session, getattr(request.state, "user", None))
    if visible is not None:
        stmt = stmt.where(Project.id.in_(visible))
    if q:
        stmt = stmt.where(Project.name.contains(q))
    total = (await session.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = list((await session.execute(stmt.offset((page - 1) * size).limit(size))).scalars())
    return Page(items=await _to_out(session, rows), total=total)


@router.get("/stats")
async def project_stats(request: Request, session: AsyncSession = Depends(get_session)) -> dict:
    """工作台顶部统计。只统计当前用户能看到的项目——否则汇总数字会泄漏别人的项目规模。"""
    visible = await project_ids_for(session, getattr(request.state, "user", None))
    scope = () if visible is None else (Project.id.in_(visible),)
    project_stmt = select(func.count()).select_from(Project)
    document_stmt = select(func.count()).select_from(Document)
    bidder_stmt = select(func.count()).select_from(Bidder)
    with_materials_stmt = select(func.count(func.distinct(Document.project_id))).select_from(Document)
    with_bidders_stmt = select(func.count(func.distinct(Bidder.project_id))).select_from(Bidder)
    if visible is not None:
        project_stmt = project_stmt.where(*scope)
        document_stmt = document_stmt.where(Document.project_id.in_(visible or [""]))
        bidder_stmt = bidder_stmt.where(Bidder.project_id.in_(visible or [""]))
        with_materials_stmt = with_materials_stmt.where(Document.project_id.in_(visible or [""]))
        with_bidders_stmt = with_bidders_stmt.where(Bidder.project_id.in_(visible or [""]))
    projects = (await session.execute(project_stmt)).scalar_one()
    documents = (await session.execute(document_stmt)).scalar_one()
    bidders = (await session.execute(bidder_stmt)).scalar_one()
    with_materials = (await session.execute(with_materials_stmt)).scalar_one()
    with_bidders = (await session.execute(with_bidders_stmt)).scalar_one()
    return {
        "projects": projects,
        "documents": documents,
        "bidders": bidders,
        "projects_with_materials": with_materials,
        "projects_with_bidders": with_bidders,
    }


@router.post("", response_model=ProjectOut, status_code=201)
async def create_project(body: ProjectCreate, session: AsyncSession = Depends(get_session)) -> ProjectOut:
    _validate_analysis_combination(body.rule_analysis_enabled, body.model_judgement_enabled)
    project = Project(
        name=body.name.strip(),
        procurement_mode=body.procurement_mode,
        jurisdiction=body.jurisdiction.value,
        industry=(body.industry or "").strip()[:30] or None,
        group_name=(body.group_name or "").strip()[:50] or None,
        rule_analysis_enabled=body.rule_analysis_enabled,
        model_judgement_enabled=body.model_judgement_enabled,
        knowledge_recall_enabled=body.knowledge_recall_enabled,
        rule_template_id=body.rule_template_id,
    )
    session.add(project)
    await session.commit()
    return (await _to_out(session, [project]))[0]


@router.get("/{project_id}", response_model=ProjectOut)
async def get_project(
    project: Project = Depends(guard_project), session: AsyncSession = Depends(get_session)
) -> ProjectOut:
    return (await _to_out(session, [project]))[0]


@router.patch("/{project_id}", response_model=ProjectOut)
async def update_project(
    body: ProjectUpdate,
    request: Request,
    project: Project = Depends(guard_project),
    session: AsyncSession = Depends(get_session),
) -> ProjectOut:
    """改项目名称、采购方式、监管口径、指定复核人、推进阶段、归档与取消归档。

    返回与 GET 相同的 ProjectOut。归档后的项目只读：除取消归档外不再接受修改。
    """
    fields = body.model_dump(exclude_unset=True)
    if not fields:
        raise invalid("没有要修改的内容")
    unarchiving = fields.get("archived") is False or (fields.get("stage") not in (None, "archived"))
    if project.archived_at is not None and not unarchiving:
        raise conflict("项目已归档，不能再修改", detail="如需继续处理，请先取消归档")

    # 按补丁应用后的完整状态校验，不能只看本次请求里有没有另一个开关。
    next_rule = (
        fields["rule_analysis_enabled"]
        if fields.get("rule_analysis_enabled") is not None
        else getattr(project, "rule_analysis_enabled", True)
    )
    next_model = (
        fields["model_judgement_enabled"]
        if fields.get("model_judgement_enabled") is not None
        else project.model_judgement_enabled
    )
    _validate_analysis_combination(next_rule, next_model)

    # 审计要记“改之前是什么”，必须在修改前取
    before = {
        "name": project.name,
        "procurement_mode": project.procurement_mode,
        "jurisdiction": project.jurisdiction,
        "industry": project.industry,
        "group_name": project.group_name,
        "reviewer_id": project.reviewer_id,
        "stage": project.stage,
        "rule_analysis_enabled": getattr(project, "rule_analysis_enabled", True),
        "model_judgement_enabled": project.model_judgement_enabled,
        "knowledge_recall_enabled": getattr(project, "knowledge_recall_enabled", True),
        "rule_template_id": getattr(project, "rule_template_id", None),
        "archived_at": project.archived_at.isoformat() if project.archived_at else None,
    }

    if "name" in fields and fields["name"]:
        project.name = fields["name"].strip()[:200]
    if "procurement_mode" in fields:
        project.procurement_mode = (fields["procurement_mode"] or "").strip()[:50] or None
    if "jurisdiction" in fields and fields["jurisdiction"]:
        project.jurisdiction = fields["jurisdiction"].value
    if "industry" in fields:
        project.industry = (fields["industry"] or "").strip()[:30] or None
    if "group_name" in fields:
        project.group_name = (fields["group_name"] or "").strip()[:50] or None
    if "rule_template_id" in fields:
        project.rule_template_id = (fields["rule_template_id"] or "").strip()[:32] or None

    # 项目级开关：只影响下一次分析，历史运行保存自己的快照。
    for key in ("rule_analysis_enabled", "model_judgement_enabled", "knowledge_recall_enabled"):
        if fields.get(key) is not None:
            setattr(project, key, bool(fields[key]))

    if "reviewer_id" in fields:
        if fields["reviewer_id"]:
            reviewer = await session.get(User, fields["reviewer_id"])
            if reviewer is None:
                raise not_found("用户", fields["reviewer_id"])
            if reviewer.disabled:
                raise conflict("该账号已停用，不能指定为复核人")
            project.reviewer_id = reviewer.id
        else:
            project.reviewer_id = None

    if fields.get("stage") is not None:
        stage = LEGACY_STAGE.get(fields["stage"], fields["stage"])
        if stage not in PROJECT_STAGES:
            raise invalid("项目阶段只能是" + "、".join(PROJECT_STAGES.values()))
        project.stage = stage
        if stage == "archived":
            project.archived_at = datetime.now(UTC)
        else:
            project.archived_at = None

    if fields.get("archived") is not None:
        if fields["archived"]:
            project.archived_at = datetime.now(UTC)
            project.stage = "archived"
        else:
            project.archived_at = None
            if project.stage == "archived":
                project.stage = "materials"

    await session.flush()
    await record(
        session,
        _current_user(request),
        "project.update",
        "project",
        project.id,
        before=before,
        after={
            "name": project.name,
            "procurement_mode": project.procurement_mode,
            "jurisdiction": project.jurisdiction,
            "industry": project.industry,
            "group_name": project.group_name,
            "reviewer_id": project.reviewer_id,
            "stage": project.stage,
            "rule_analysis_enabled": getattr(project, "rule_analysis_enabled", True),
            "model_judgement_enabled": project.model_judgement_enabled,
            "knowledge_recall_enabled": getattr(project, "knowledge_recall_enabled", True),
            "archived_at": project.archived_at.isoformat() if project.archived_at else None,
        },
        ip=request.client.host if request.client else None,
    )
    await session.commit()
    return (await _to_out(session, [project]))[0]


@router.delete("/{project_id}", status_code=204)
async def delete_project(
    request: Request,
    project: Project = Depends(guard_project),
    session: AsyncSession = Depends(get_session),
) -> None:
    """删除项目：连同投标人档案、材料记录一起删，并清掉它上传的原文件。

    删除是不可逆动作，必须留审计：谁、什么时候、删了哪个项目。
    """
    project_id = project.id
    snapshot = {"id": project.id, "name": project.name, "stage": project.stage}
    shutil.rmtree(Path(get_settings().data_dir, "uploads", project_id), ignore_errors=True)
    await session.delete(project)
    await session.flush()
    await record(
        session, _current_user(request), "project.delete", "project", project_id,
        before=snapshot, ip=request.client.host if request.client else None,
    )
    await session.commit()
