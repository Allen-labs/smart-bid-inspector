"""认证：初始化、登录、登出、当前用户、统一身份配置位。

公开接口（契约 §1）：GET /auth/state、POST /auth/setup（仅未初始化时）、POST /auth/login。
其余接口要登录。会话 Cookie 名 inspector_session，HttpOnly、SameSite=Strict，12 小时滑动续期。
"""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import RESULT_DENIED, RESULT_FAILED, record
from app.auth import service
from app.auth.app_state import get as state_get
from app.auth.app_state import set_state
from app.auth.models import Session, User
from app.auth.passwords import password_problem, verify_password
from app.auth.permissions import MEMBER_SCOPED_ROLES, PERMISSION_NAMES, SAMPLE_SCOPED_ROLES, permission_name, role_name
from app.auth.schemas import LoginIn, MeUpdate, SetupIn, SsoConfig
from app.core.config import get_settings
from app.core.db import get_session
from app.core.errors import AppError, invalid, not_found

router = APIRouter(prefix="/auth", tags=["auth"])

SSO_KEY = "sso:config"


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def _set_cookie(request: Request, response: Response, token: str) -> None:
    ttl = int(service.session_ttl().total_seconds())
    settings = get_settings()
    # 站点走 https 时带上 Secure：浏览器不会在明文连接上发送它。
    # 不填 cookie_secure 时按请求协议判断（反代已还原 X-Forwarded-Proto），本机 http 调试仍可用
    secure = settings.cookie_secure if settings.cookie_secure is not None else request.url.scheme == "https"
    response.set_cookie(
        service.SESSION_COOKIE,
        token,
        max_age=ttl,
        httponly=True,  # 前端脚本读不到，XSS 也偷不走
        samesite="strict",  # 别的网站不能带着这个 Cookie 发请求
        secure=secure,
        path="/",
    )


def _user_payload(user: User, current: service.CurrentUser) -> dict:
    return {
        "id": user.id,
        "username": user.username,
        "display_name": user.display_name,
        "role": user.role,
        "role_name": role_name(user.role),
        "permissions": sorted(current.permissions),
        "permission_names": {code: permission_name(code) for code in sorted(current.permissions)},
        "masked": current.masked,
        "scope": _scope_text(current),
    }


def _scope_text(current: service.CurrentUser) -> str:
    if current.role in SAMPLE_SCOPED_ROLES:
        return "只看示例项目"
    if current.role in MEMBER_SCOPED_ROLES:
        return "只看自己参与的项目"
    return "全部项目"


async def _demo_accounts(session: AsyncSession) -> list[dict]:
    """演示账号列表：只给用户名、姓名、角色，不给密码。"""
    rows = (
        await session.execute(select(User).where(User.demo.is_(True), User.disabled.is_(False)).order_by(User.username))
    ).scalars()
    return [
        {"username": row.username, "display_name": row.display_name, "role": row.role, "role_name": role_name(row.role)}
        for row in rows
    ]


@router.get("/state")
async def auth_state(request: Request, session: AsyncSession = Depends(get_session)) -> dict:
    """是否已初始化、当前用户、角色与权限、演示账号。登录页与外壳都读它。"""
    current: service.CurrentUser | None = getattr(request.state, "user", None)
    payload: dict = {
        "initialized": await service.user_count(session) > 0,
        "user": None,
        "role": None,
        "role_name": "",
        "permissions": [],
        "permission_names": {},
        "masked": False,
        "demo_accounts": await _demo_accounts(session),
        "all_permissions": [{"code": code, "name": name} for code, name in PERMISSION_NAMES.items()],
    }
    if current is not None:
        user = await session.get(User, current.id)
        if user is not None:
            payload["user"] = _user_payload(user, current)
            payload["role"] = current.role
            payload["role_name"] = role_name(current.role)
            payload["permissions"] = sorted(current.permissions)
            payload["permission_names"] = {code: permission_name(code) for code in sorted(current.permissions)}
            payload["masked"] = current.masked
    return payload


@router.post("/setup", status_code=201)
async def setup(body: SetupIn, request: Request, response: Response, session: AsyncSession = Depends(get_session)) -> dict:
    """初始化第一个管理员。只有库里还没有任何用户时可用；成功后直接登录。"""
    problem = password_problem(body.password)
    if problem:
        raise invalid(problem)
    user = await service.setup_admin(session, body.username, body.display_name, body.password)
    token, _ = await service.open_session(
        session, user, ip=_client_ip(request), user_agent=request.headers.get("user-agent", "")
    )
    await record(session, user, "auth.setup", "user", user.id, after={"username": user.username, "role": user.role}, ip=_client_ip(request))
    await session.commit()
    _set_cookie(request, response, token)
    current = await service.to_current_user(session, user)
    return {"user": _user_payload(user, current), "message": "已初始化管理员，可以开始使用了"}


@router.post("/login")
async def login(body: LoginIn, request: Request, response: Response, session: AsyncSession = Depends(get_session)) -> dict:
    ip = _client_ip(request)
    try:
        user = await service.authenticate(session, body.username, body.password)
    except AppError as exc:
        # 失败也要留痕：谁在试、试了几次，是排查账号被猜密码的唯一线索
        await record(
            session,
            None,
            "auth.login_failed",
            "user",
            None,
            after={"username": body.username.strip()},
            result=RESULT_DENIED if exc.code == "AUTH_LOCKED" else RESULT_FAILED,
            ip=ip,
        )
        await session.commit()
        raise
    token, _ = await service.open_session(session, user, ip=ip, user_agent=request.headers.get("user-agent", ""))
    await record(session, user, "auth.login", "user", user.id, ip=ip)
    await session.commit()
    _set_cookie(request, response, token)
    current = await service.to_current_user(session, user)
    return {"user": _user_payload(user, current)}


@router.post("/logout")
async def logout(request: Request, response: Response, session: AsyncSession = Depends(get_session)) -> dict:
    token = request.cookies.get(service.SESSION_COOKIE)
    current: service.CurrentUser | None = getattr(request.state, "user", None)
    if token:
        await service.close_session(session, token)
    if current is not None:
        await record(session, current, "auth.logout", "user", current.id, ip=_client_ip(request))
        await session.commit()
    response.delete_cookie(service.SESSION_COOKIE, path="/")
    return {"message": "已退出登录"}


@router.get("/me")
async def me(request: Request, session: AsyncSession = Depends(get_session)) -> dict:
    current: service.CurrentUser | None = getattr(request.state, "user", None)
    if current is None:
        raise AppError("AUTH_REQUIRED", "请先登录", status=401)
    user = await service.require_user(session, current.id)
    return _user_payload(user, current)


@router.put("/me")
async def update_me(
    body: MeUpdate, request: Request, response: Response, session: AsyncSession = Depends(get_session)
) -> dict:
    """改自己的显示名或密码。改密码要验旧密码，改完把其它会话一并作废。"""
    current: service.CurrentUser | None = getattr(request.state, "user", None)
    if current is None:
        raise AppError("AUTH_REQUIRED", "请先登录", status=401)
    user = await service.require_user(session, current.id)
    before = {"display_name": user.display_name}
    if body.display_name is not None:
        user.display_name = body.display_name.strip()[:100]
    if body.new_password is not None:
        if not body.old_password or not verify_password(body.old_password, user.password_hash):
            raise AppError("AUTH_FAILED", "原密码不正确", status=401)
        problem = password_problem(body.new_password)
        if problem:
            raise invalid(problem)
        await service.set_password(session, user, body.new_password)
        await service.revoke_sessions(session, user.id)
    await record(
        session,
        current,
        "auth.me_update",
        "user",
        user.id,
        before=before,
        after={"display_name": user.display_name, "password_changed": body.new_password is not None},
        ip=_client_ip(request),
    )
    await session.commit()
    if body.new_password is not None:
        # 改密码后当前会话也作废了：重新发一个，让用户不用再登一次
        token, _ = await service.open_session(session, user, ip=_client_ip(request))
        await session.commit()
        _set_cookie(request, response, token)
    return _user_payload(user, await service.to_current_user(session, user))


@router.put("/sso")
async def put_sso(
    body: SsoConfig, request: Request, session: AsyncSession = Depends(get_session)
) -> dict:
    """统一身份只留配置位：启用开关、入口地址、公钥。本版不实现登录流程。"""
    current: service.CurrentUser | None = getattr(request.state, "user", None)
    config = body.model_dump()
    await set_state(session, SSO_KEY, config)
    await record(session, current, "auth.sso_update", "sso", None, after={"enabled": config["enabled"]}, ip=_client_ip(request))
    await session.commit()
    return {"sso": config, "message": "已保存统一身份配置；本版仍使用本地账号登录"}


@router.get("/sso")
async def get_sso(session: AsyncSession = Depends(get_session)) -> dict:
    config = await state_get(session, SSO_KEY, default={}) or {}
    return {"sso": config, "implemented": False}


# ---------- 会话管理：谁在线、踢掉某一个 ----------


class SessionOut(BaseModel):
    id: str
    user_id: str
    display_name: str
    username: str
    role: str
    ip: str | None
    user_agent: str | None
    created_at: str
    last_seen_at: str
    expires_at: str
    current: bool


def _session_dict(row: Session, user: User | None, current_id: str | None) -> dict:
    def iso(value: object) -> str:
        return value.isoformat() if hasattr(value, "isoformat") else str(value or "")

    return {
        "id": row.id,
        "user_id": row.user_id,
        "display_name": (user.display_name if user else "") or (user.username if user else ""),
        "username": user.username if user else "",
        "role": user.role if user else "",
        "ip": row.ip,
        "user_agent": row.user_agent,
        "created_at": iso(row.created_at),
        "last_seen_at": iso(row.last_seen_at),
        "expires_at": iso(row.expires_at),
        "current": row.id == current_id,
    }


@router.get("/sessions")
async def list_sessions(request: Request, session: AsyncSession = Depends(get_session)) -> dict:
    """在线会话。

    管理员看全部（可按用户过滤），其他人只看自己——避免看到别人的登录地址与设备。
    """
    current_user = getattr(request.state, "user", None)
    cookie_token = request.cookies.get(service.SESSION_COOKIE)
    resolved = await service.resolve_session(session, cookie_token) if cookie_token else None
    current_id = resolved[1].id if resolved else None

    now = datetime.now(UTC)
    stmt = select(Session).where(Session.expires_at > now).order_by(Session.last_seen_at.desc())
    is_admin = bool(current_user and current_user.role == "admin")
    if not is_admin:
        if current_user is None:
            return {"items": [], "total": 0, "scope": "self"}
        stmt = stmt.where(Session.user_id == current_user.id)

    rows = list((await session.execute(stmt.limit(200))).scalars())
    user_ids = {row.user_id for row in rows}
    users = {
        row.id: row
        for row in (await session.execute(select(User).where(User.id.in_(user_ids)))).scalars()
    } if user_ids else {}
    items = [_session_dict(row, users.get(row.user_id), current_id) for row in rows]
    return {"items": items, "total": len(items), "scope": "all" if is_admin else "self"}


@router.delete("/sessions/{session_id}", status_code=204)
async def revoke_session(
    session_id: str, request: Request, session: AsyncSession = Depends(get_session)
) -> None:
    """踢掉一个会话。管理员可以踢任何人的，其他人只能踢自己的。"""
    current_user = getattr(request.state, "user", None)
    row = await session.get(Session, session_id)
    if row is None:
        raise not_found("会话", session_id)
    if current_user is None or (current_user.role != "admin" and row.user_id != current_user.id):
        raise AppError("AUTH_FORBIDDEN", "只能结束自己的会话", status=403)
    await session.delete(row)
    await record(
        session,
        current_user,
        "auth.session_revoke",
        "session",
        session_id,
        {"user_id": row.user_id},
        None,
        ip=request.client.host if request.client else None,
    )
    await session.commit()
