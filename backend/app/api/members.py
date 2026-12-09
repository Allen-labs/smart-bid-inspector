"""项目成员、双人复核申请。

项目基础信息的修改（PATCH /projects/{id}）在 app/api/projects.py，与其他项目路由在一起。

权限点由 app/auth/middleware.py 按 route_permissions.py 校验；数据范围用 app/auth/access.py。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record
from app.auth import approvals, service
from app.auth.access import ensure_project_access, project_ids_for
from app.auth.models import Approval, ProjectMember, User
from app.auth.schemas import (
    ApprovalCreate,
    ApprovalDecision,
    ApprovalOut,
    MemberIn,
    MemberOut,
)
from app.core.db import get_session
from app.core.errors import AppError, conflict, invalid, not_found
from app.models import Finding, Run

router = APIRouter(tags=["members"])

ROLE_IN_PROJECT: dict[str, str] = {"owner": "负责人", "member": "成员", "reviewer": "复核人"}


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def _current(request: Request) -> service.CurrentUser:
    user: service.CurrentUser | None = getattr(request.state, "user", None)
    if user is None:
        raise AppError("AUTH_REQUIRED", "请先登录", status=401)
    return user


# ---------- 项目成员 ----------


@router.get("/projects/{project_id}/members")
async def list_members(project_id: str, request: Request, session: AsyncSession = Depends(get_session)) -> dict:
    current = _current(request)
    await ensure_project_access(session, current, project_id)
    rows = list(
        (
            await session.execute(
                select(ProjectMember, User)
                .join(User, User.id == ProjectMember.user_id)
                .where(ProjectMember.project_id == project_id)
                .order_by(ProjectMember.role_in_project, User.username)
            )
        ).all()
    )
    items = [
        MemberOut(
            user_id=member.user_id,
            username=user.username,
            display_name=user.display_name,
            role_in_project=member.role_in_project,
            role_in_project_name=ROLE_IN_PROJECT.get(member.role_in_project, member.role_in_project),
        ).model_dump()
        for member, user in rows
    ]
    return {"items": items, "total": len(items)}


@router.post("/projects/{project_id}/members", status_code=201)
async def add_member(
    project_id: str, body: MemberIn, request: Request, session: AsyncSession = Depends(get_session)
) -> MemberOut:
    current = _current(request)
    project = await ensure_project_access(session, current, project_id)
    if project is None:
        raise not_found("项目", project_id)
    if body.role_in_project not in ROLE_IN_PROJECT:
        raise invalid("项目内角色只能是负责人、成员或复核人")
    user = await session.get(User, body.user_id)
    if user is None:
        raise not_found("用户", body.user_id)
    if user.disabled:
        raise conflict("该账号已停用，不能加入项目")
    existing = await session.get(ProjectMember, (project_id, body.user_id))
    if existing is not None:
        raise conflict("该用户已经是项目成员", detail="如需调整角色，请先移除再添加")
    member = ProjectMember(project_id=project_id, user_id=body.user_id, role_in_project=body.role_in_project)
    session.add(member)
    if body.role_in_project == "owner":
        project.owner_id = body.user_id  # 负责人同时写进项目表，数据范围与成员表保持一致
    await session.flush()
    await record(
        session,
        current,
        "project.member_add",
        "project",
        project_id,
        after={"user_id": body.user_id, "username": user.username, "role_in_project": body.role_in_project},
        ip=_client_ip(request),
    )
    await session.commit()
    return MemberOut(
        user_id=member.user_id,
        username=user.username,
        display_name=user.display_name,
        role_in_project=member.role_in_project,
        role_in_project_name=ROLE_IN_PROJECT[member.role_in_project],
    )


@router.delete("/projects/{project_id}/members/{user_id}", status_code=204)
async def remove_member(
    project_id: str, user_id: str, request: Request, session: AsyncSession = Depends(get_session)
) -> None:
    current = _current(request)
    project = await ensure_project_access(session, current, project_id)
    if project is None:
        raise not_found("项目", project_id)
    member = await session.get(ProjectMember, (project_id, user_id))
    if member is None:
        raise not_found("项目成员", user_id)
    if member.role_in_project == "owner":
        owners = int(
            (
                await session.execute(
                    select(func.count())
                    .select_from(ProjectMember)
                    .where(ProjectMember.project_id == project_id, ProjectMember.role_in_project == "owner")
                )
            ).scalar_one()
        )
        if owners <= 1:
            raise conflict("不能移除唯一的负责人", detail="先指定另一位负责人，再移除这一位")
    await session.delete(member)
    if project.owner_id == user_id:
        project.owner_id = None
    if project.reviewer_id == user_id:
        project.reviewer_id = None
    await session.flush()
    await record(
        session,
        current,
        "project.member_remove",
        "project",
        project_id,
        before={"user_id": user_id, "role_in_project": member.role_in_project},
        ip=_client_ip(request),
    )
    await session.commit()


# ---------- 双人复核申请 ----------

_STATUS_NAME = {"pending": "待确认", "approved": "已确认", "rejected": "已拒绝", "applied": "已生效"}


async def _approval_out(session: AsyncSession, approval: Approval) -> ApprovalOut:
    ids = [i for i in (approval.requested_by, approval.decided_by) if i]
    names = dict((await session.execute(select(User.id, User.display_name).where(User.id.in_(ids)))).all()) if ids else {}
    return ApprovalOut(
        id=approval.id,
        action_type=approval.action_type,
        action_name=approvals.ACTION_LABEL.get(approval.action_type, approval.action_type),
        object_type=approval.object_type,
        object_id=approval.object_id,
        payload=approval.payload or {},
        status=approval.status,
        status_name=_STATUS_NAME.get(approval.status, approval.status),
        requested_by=approval.requested_by,
        requested_by_name=names.get(approval.requested_by, ""),
        decided_by=approval.decided_by,
        decided_by_name=names.get(approval.decided_by or "", ""),
        decided_at=approval.decided_at,
        note=approval.note or "",
        created_at=approval.created_at,
    )


async def _project_of(session: AsyncSession, approval: Approval) -> str | None:
    """申请关联的项目：线索、运行、项目本身都能定位到；全局规则与联网策略没有项目。"""
    if approval.object_type == "project":
        return approval.object_id
    if approval.object_type == "finding":
        finding = await session.get(Finding, approval.object_id)
        return finding.project_id if finding else None
    if approval.object_type == "run":
        run = await session.get(Run, approval.object_id)
        return run.project_id if run else None
    return None


@router.get("/approvals")
async def list_approvals(
    request: Request,
    status: str | None = Query(default=None),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """待确认与已处理的申请。只看与自己项目相关的；全局规则与联网策略的申请只给有对应权限的人看。"""
    current = _current(request)
    if status is not None and status not in _STATUS_NAME:
        raise invalid("状态只能是待确认、已确认、已拒绝或已生效")
    rows = await approvals.list_approvals(session, status)
    visible_ids = await project_ids_for(session, current)
    items: list[dict] = []
    for approval in rows:
        if approval.requested_by == current.id or approval.decided_by == current.id:
            items.append((await _approval_out(session, approval)).model_dump())
            continue
        project_id = await _project_of(session, approval)
        if project_id is not None:
            if visible_ids is None or project_id in visible_ids:
                items.append((await _approval_out(session, approval)).model_dump())
            continue
        # 没有项目归属的申请（全局规则、联网策略）：要有对应权限点才看得到
        if current.has(approvals.action_permission(approval.action_type)):
            items.append((await _approval_out(session, approval)).model_dump())
    return {"items": items, "total": len(items)}


@router.post("/approvals", status_code=201)
async def create_approval(
    body: ApprovalCreate, request: Request, session: AsyncSession = Depends(get_session)
) -> ApprovalOut:
    """发起一条双人复核申请。具体权限点由操作类型决定，见 app/auth/approvals.py。"""
    current = _current(request)
    approval = await approvals.submit(
        session,
        current,
        body.action_type,
        body.object_type,
        body.object_id,
        body.payload,
        ip=_client_ip(request),
    )
    await session.commit()
    return await _approval_out(session, approval)


@router.post("/approvals/{approval_id}/approve")
async def decide_approval(
    approval_id: str, body: ApprovalDecision, request: Request, session: AsyncSession = Depends(get_session)
) -> dict:
    """第二人确认或拒绝。确认后系统执行申请里的操作；申请人不能确认自己的申请。"""
    current = _current(request)
    approval, result = await approvals.decide(
        session, current, approval_id, body.decision, body.note, ip=_client_ip(request)
    )
    await session.commit()
    return {"approval": (await _approval_out(session, approval)).model_dump(), "result": result}
