"""登录与权限中间件。

契约 §7：协调者在 main.py 里调用 `install_auth(app)`。它做三件事：
1. 解析会话 Cookie，把当前用户写进 `request.state.user`（属性见 app/auth/service.py 的 CurrentUser）；
2. 公开白名单之外的 /api 请求必须登录，否则 401 AUTH_REQUIRED；
3. 按 app/auth/route_permissions.py 校验权限点，不足 403 AUTH_FORBIDDEN。

用纯 ASGI 中间件而不是 BaseHTTPMiddleware：审查过程的事件流（SSE）要边产边发，
BaseHTTPMiddleware 会把响应体先攒起来，流式就断了。

数据范围（谁能看哪些项目）不在这里判断：中间件只知道路径与权限点，
项目范围要读库，由各路由调 app/auth/access.py。
"""

from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from starlette.requests import Request

from app.auth import route_permissions, service
from app.auth.permissions import permission_name, role_name
from app.core import db
from app.core.errors import error_body

log = logging.getLogger("inspector")

AUTH_REQUIRED = "AUTH_REQUIRED"
AUTH_FORBIDDEN = "AUTH_FORBIDDEN"

_seeded = False  # 内置角色只在第一次请求时补写一次，之后不再查库


async def _ensure_seeded() -> None:
    """内置角色与权限矩阵：协调者没有在启动流程里显式调用时，这里兜底补写一次。"""
    global _seeded
    if _seeded:
        return
    factory = db.session_factory()
    async with factory() as session:
        await service.seed_builtin_roles(session)
        await session.commit()
    _seeded = True


def _reset_seed_flag() -> None:
    """测试里换库时用：让下一次请求重新补写内置角色。"""
    global _seeded
    _seeded = False


async def _current_user(request: Request):
    """按 Cookie 找当前用户；没有 Cookie、令牌无效、数据库不可用都返回 None。"""
    token = request.cookies.get(service.SESSION_COOKIE)
    if not token:
        return None
    try:
        factory = db.session_factory()
        async with factory() as session:
            found = await service.resolve_session(session, token)
            if found is None:
                return None
            user, row = found
            return await service.to_current_user(session, user, row.id)
    except Exception as exc:  # noqa: BLE001 - 解析会话失败按未登录处理，不能让整站 500
        log.warning("解析登录会话失败：%s %s", type(exc).__name__, exc)
        return None


def _deny(code: str, message: str, detail: str | None = None, *, clear_cookie: bool = False) -> JSONResponse:
    response = JSONResponse(status_code=401 if code == AUTH_REQUIRED else 403, content=error_body(code, message, detail))
    if clear_cookie:
        response.delete_cookie(service.SESSION_COOKIE, path="/")
    return response


class AuthMiddleware:
    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path: str = scope.get("path", "")
        state = scope.setdefault("state", {})
        if not route_permissions.is_api_path(path):
            state["user"] = None
            await self.app(scope, receive, send)
            return

        request = Request(scope)
        try:
            await _ensure_seeded()
        except Exception as exc:  # noqa: BLE001 - 种子写不进去只记日志，后面按“无权限点”处理
            log.warning("写入内置角色失败：%s %s", type(exc).__name__, exc)

        user = await _current_user(request)
        state["user"] = user
        if route_permissions.is_public(scope.get("method", "GET"), path):
            await self.app(scope, receive, send)
            return

        if user is None:
            # 带着 Cookie 却解析不出用户：令牌过期或已被撤销，顺手把浏览器里的清掉
            response = _deny(AUTH_REQUIRED, "请先登录", clear_cookie=bool(request.cookies.get(service.SESSION_COOKIE)))
            await response(scope, receive, send)
            return

        method = scope.get("method", "GET")
        # 未登记的路由一律拒绝（fail-closed）。以前默认放行，新路由忘了登记就变成
        # “任何登录用户都能调”，这类漏洞不会报错、只会静默存在。
        if not route_permissions.is_registered(method, path):
            log.error("路由未在权限表登记，已拒绝：%s %s", method, path)
            response = _deny(
                AUTH_FORBIDDEN,
                "这个接口尚未授权登记，暂时不可用",
                detail="请联系系统管理员；技术原因：该接口未在权限表中声明所需权限",
            )
            await response(scope, receive, send)
            return

        required = route_permissions.required_permissions(method, path)
        if required and not any(user.has(permission) for permission in required):
            wanted = "、".join(permission_name(code) for code in required)
            response = _deny(
                AUTH_FORBIDDEN,
                f"当前角色（{role_name(user.role)}）没有这项权限：{wanted}",
                detail="如需该权限，请联系系统管理员在「角色权限」里调整",
            )
            await response(scope, receive, send)
            return

        await self.app(scope, receive, send)


def install_auth(app: FastAPI) -> None:
    """把登录与权限校验装到应用上。必须在路由注册之后调用也无妨：它按路径查表，不依赖路由表。"""
    app.add_middleware(AuthMiddleware)
