"""当前用户、权限点与数据范围。

平台组的登录中间件与权限表还没交付：没有 request.state.user 时按“功能暂不可用”处理，
不拦请求；中间件装上之后，同一份代码自动开始校验权限点与数据范围。
权限点的名字与《接口与数据契约》§2.2 一致。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError

log = logging.getLogger("inspector")

PERMISSION_EXTERNAL_CONFIGURE = "external.configure"
PERMISSION_FINDING_VIEW = "finding.view"
PERMISSION_NOTIFICATION_CONFIGURE = "notification.configure"


@dataclass
class Actor:
    """当前登录用户。没有登录体系时为 None。"""

    id: str | None = None
    username: str | None = None
    display_name: str | None = None
    role: str | None = None
    permissions: frozenset[str] = field(default_factory=frozenset)
    masked: bool = False
    raw: Any = None  # 平台组的用户对象，交给平台组的函数时原样传回

    @property
    def name(self) -> str:
        return self.display_name or self.username or ""


def actor_of(request: Request) -> Actor | None:
    user = getattr(request.state, "user", None)
    if user is None:
        return None
    permissions = getattr(user, "permissions", None) or ()
    return Actor(
        id=getattr(user, "id", None),
        username=getattr(user, "username", None),
        display_name=getattr(user, "display_name", None),
        role=getattr(user, "role", None),
        permissions=frozenset(str(item) for item in permissions),
        masked=bool(getattr(user, "masked", False)),
        raw=user,
    )


def require(permission: str):
    """路由依赖：声明这个接口需要哪个权限点。

    登录中间件装上之前放行（返回 None），装上之后缺权限点就 403。
    """

    async def dependency(request: Request) -> Actor | None:
        actor = actor_of(request)
        if actor is None:
            return None
        if permission and permission not in actor.permissions:
            raise AppError("AUTH_FORBIDDEN", "当前账号没有这个操作权限", status=403)
        return actor

    return dependency


async def ensure_project(session: AsyncSession, actor: Actor | None, project_id: str) -> None:
    """数据范围：operator、reviewer 只能看自己是成员的项目。

    平台组的 app/auth/access.py 没交付时跳过；交付后不在数据范围内抛 403。
    """
    if actor is None or actor.raw is None:
        return
    try:
        from app.auth.access import ensure_project_access
    except ImportError:
        return
    try:
        await ensure_project_access(session, actor.raw, project_id)
    except AppError:
        raise
    except Exception as exc:  # noqa: BLE001 - 平台组的函数签名变了也不能让接口 500
        log.warning("校验数据范围失败 project=%s：%s %s", project_id, type(exc).__name__, exc)


async def visible_project_ids(session: AsyncSession, actor: Actor | None) -> list[str] | None:
    """当前用户能看到的项目编号；None 表示不限（没有登录体系，或角色看全部）。"""
    if actor is None or actor.raw is None:
        return None
    try:
        from app.auth.access import project_ids_for
    except ImportError:
        return None
    try:
        ids = await project_ids_for(session, actor.raw)
    except Exception as exc:  # noqa: BLE001 - 取不到范围时按看全部处理，由平台组修
        log.warning("取可见项目范围失败：%s %s", type(exc).__name__, exc)
        return None
    return [str(item) for item in ids] if ids is not None else None


def client_ip(request: Request) -> str | None:
    client = request.client
    return client.host if client else None
