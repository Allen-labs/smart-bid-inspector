"""系统管理：用户、角色权限、审计记录。

权限点都是 user.manage / audit.view，由 app/auth/middleware.py 按 route_permissions.py 校验。
这里的每个写接口都写审计；读接口不记（《错误码、状态机与审计设计》4.3：只读不记）。
"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.models import AuditLog
from app.audit.service import record
from app.auth import service
from app.auth.models import Role, RolePermission, User
from app.auth.passwords import password_problem
from app.auth.permissions import (
    PERMISSION_NAMES,
    ROLE_DESCRIPTIONS,
    ROLE_NAMES,
    ROLE_ORDER,
    is_known_permission,
    is_known_role,
    permission_name,
    role_name,
)
from app.auth.schemas import (
    AuditOut,
    AuditPage,
    PermissionOut,
    RoleOut,
    RolePermissionsIn,
    UserCreate,
    UserOut,
    UserUpdate,
)
from app.core.db import get_session
from app.core.errors import AppError, conflict, invalid, not_found

router = APIRouter(tags=["admin"])


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def _current(request: Request) -> service.CurrentUser:
    """当前登录用户。中间件已经拦过未登录的请求，这里再兜一次：直接调函数的单测也不会漏。"""
    user: service.CurrentUser | None = getattr(request.state, "user", None)
    if user is None:
        raise AppError("AUTH_REQUIRED", "请先登录", status=401)
    return user


def _to_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        username=user.username,
        display_name=user.display_name,
        role=user.role,
        role_name=role_name(user.role),
        disabled=user.disabled,
        created_at=user.created_at,
        last_login_at=user.last_login_at,
    )


# ---------- 用户 ----------


@router.get("/users")
async def list_users(session: AsyncSession = Depends(get_session)) -> dict:
    rows = list((await session.execute(select(User).order_by(User.created_at, User.username))).scalars())
    return {"items": [_to_out(row).model_dump() for row in rows], "total": len(rows)}


@router.post("/users", status_code=201)
async def create_user(body: UserCreate, request: Request, session: AsyncSession = Depends(get_session)) -> UserOut:
    if not is_known_role(body.role):
        raise invalid("未知的角色", detail="可选角色：" + "、".join(ROLE_NAMES[code] for code in ROLE_ORDER))
    problem = password_problem(body.password)
    if problem:
        raise invalid(problem)
    if await service.find_by_username(session, body.username.strip()):
        raise conflict("用户名已经存在", detail="请换一个用户名")
    actor = _current(request)
    user = await service.create_user(
        session,
        body.username,
        body.display_name,
        body.password,
        body.role,
        created_by=actor.id,
    )
    await record(
        session,
        actor,
        "user.create",
        "user",
        user.id,
        after={"username": user.username, "display_name": user.display_name, "role": user.role},
        ip=_client_ip(request),
    )
    await session.commit()
    return _to_out(user)


@router.put("/users/{user_id}")
async def update_user(
    user_id: str, body: UserUpdate, request: Request, session: AsyncSession = Depends(get_session)
) -> UserOut:
    actor = _current(request)
    user = await session.get(User, user_id)
    if user is None:
        raise not_found("用户", user_id)
    if body.disabled and user.id == actor.id:
        raise conflict("不能停用自己", detail="换一个管理员账号来停用这个账号")
    if body.role is not None and not is_known_role(body.role):
        raise invalid("未知的角色", detail="可选角色：" + "、".join(ROLE_NAMES[code] for code in ROLE_ORDER))

    before = {
        "display_name": user.display_name,
        "role": user.role,
        "disabled": user.disabled,
    }
    if body.display_name is not None:
        user.display_name = body.display_name.strip()[:100]
    if body.role is not None:
        user.role = body.role
    if body.disabled is not None:
        user.disabled = body.disabled
        if body.disabled:
            await service.revoke_sessions(session, user.id)  # 停用后已登录的会话立即失效
    if body.password is not None:
        problem = password_problem(body.password)
        if problem:
            raise invalid(problem)
        await service.set_password(session, user, body.password)
        await service.revoke_sessions(session, user.id)
    await record(
        session,
        actor,
        "user.update",
        "user",
        user.id,
        before=before,
        # 密码只记“改过”，不记内容
        after={
            "display_name": user.display_name,
            "role": user.role,
            "disabled": user.disabled,
            "password_changed": body.password is not None,
        },
        ip=_client_ip(request),
    )
    await session.commit()
    return _to_out(user)


# ---------- 角色与权限 ----------


@router.get("/roles")
async def list_roles(session: AsyncSession = Depends(get_session)) -> dict:
    """八个角色与各自的权限点、权限点中文名。内置角色不可删除，界面上不提供删除入口。"""
    await service.seed_builtin_roles(session)
    await session.commit()
    rows = list((await session.execute(select(Role))).scalars())
    by_code = {row.code: row for row in rows}
    grants = list((await session.execute(select(RolePermission))).scalars())
    grouped: dict[str, list[str]] = {}
    for grant in grants:
        grouped.setdefault(grant.role_code, []).append(grant.permission)
    items: list[RoleOut] = []
    for code in list(ROLE_ORDER) + [c for c in by_code if c not in ROLE_ORDER]:
        row = by_code.get(code)
        permissions = sorted(grouped.get(code, []), key=lambda p: list(PERMISSION_NAMES).index(p) if p in PERMISSION_NAMES else 999)
        items.append(
            RoleOut(
                code=code,
                name=row.name if row else role_name(code),
                description=row.description if row else ROLE_DESCRIPTIONS.get(code, ""),
                built_in=row.built_in if row else True,
                permissions=[PermissionOut(code=p, name=permission_name(p)) for p in permissions],
            )
        )
    return {"items": [item.model_dump() for item in items], "total": len(items)}


@router.put("/roles/{code}/permissions")
async def update_role_permissions(
    code: str, body: RolePermissionsIn, request: Request, session: AsyncSession = Depends(get_session)
) -> RoleOut:
    """改一个角色的权限点。写审计：前后各有哪些权限点要能对照出来。"""
    actor = _current(request)
    role = await session.get(Role, code)
    if role is None:
        raise not_found("角色", code)
    unknown = [p for p in body.permissions if not is_known_permission(p)]
    if unknown:
        raise invalid("有未知的权限点", detail="可选权限点：" + "、".join(PERMISSION_NAMES.values()))
    before = sorted(
        (await session.execute(select(RolePermission.permission).where(RolePermission.role_code == code))).scalars()
    )
    wanted = sorted(set(body.permissions))
    # 内置角色不能被清空成一个权限都没有：那样管理员自己也进不来，救不回来
    if role.built_in and not wanted:
        raise conflict("内置角色至少要保留一个权限点")
    for permission in [p for p in before if p not in wanted]:
        row = await session.get(RolePermission, (code, permission))
        if row is not None:
            await session.delete(row)
    for permission in [p for p in wanted if p not in before]:
        session.add(RolePermission(role_code=code, permission=permission))
    await session.flush()
    await record(
        session,
        actor,
        "role.permissions_update",
        "role",
        code,
        before={"permissions": before},
        after={"permissions": wanted},
        ip=_client_ip(request),
    )
    await session.commit()
    return RoleOut(
        code=code,
        name=role.name,
        description=role.description,
        built_in=role.built_in,
        permissions=[PermissionOut(code=p, name=permission_name(p)) for p in wanted],
    )


# ---------- 审计 ----------


@router.get("/audit")
async def list_audit(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user_id: str | None = None,
    action: str | None = None,
    object_type: str | None = None,
    object_id: str | None = None,
    from_: datetime | None = Query(default=None, alias="from"),
    to: datetime | None = Query(default=None),
    session: AsyncSession = Depends(get_session),
) -> AuditPage:
    """按人、按动作、按对象、按时间查审计记录。分页，页大小最大 100。"""
    stmt = select(AuditLog)
    if user_id:
        stmt = stmt.where(AuditLog.user_id == user_id)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if object_type:
        stmt = stmt.where(AuditLog.object_type == object_type)
    if object_id:
        stmt = stmt.where(AuditLog.object_id == object_id)
    if from_ is not None:
        stmt = stmt.where(AuditLog.at >= from_)
    if to is not None:
        stmt = stmt.where(AuditLog.at <= to)
    total = int((await session.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one())
    rows = list(
        (
            await session.execute(
                stmt.order_by(AuditLog.at.desc(), AuditLog.id.desc()).offset((page - 1) * page_size).limit(page_size)
            )
        ).scalars()
    )
    return AuditPage(items=[AuditOut.model_validate(row, from_attributes=True) for row in rows], total=total, page=page, page_size=page_size)
