"""认证与用户：建用户、核对密码、会话、登录限速、内置角色种子。

对外的四个函数（契约 §7）：
- create_user(session, username, display_name, password, role)：样例组建演示账号用，用户名已存在时返回已有用户
- seed_builtin_roles(session)：首次启动幂等写入八个内置角色与权限矩阵
- login / logout / resolve_session：登录路由与中间件用
"""

from __future__ import annotations

import hashlib
import logging
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import app_state
from app.auth.models import Role, RolePermission, Session, User
from app.auth.passwords import hash_password, verify_password
from app.auth.permissions import (
    MATRIX,
    ROLE_DESCRIPTIONS,
    ROLE_NAMES,
    ROLE_ORDER,
    default_permissions,
    is_known_role,
    is_masked_role,
)
from app.core.config import get_settings
from app.core.errors import AppError, conflict, invalid, not_found

log = logging.getLogger("inspector")

SESSION_COOKIE = "inspector_session"
# 同一账号 5 分钟内失败 5 次锁定 5 分钟（契约 §3.1）
LOGIN_WINDOW_SECONDS = 300
LOGIN_MAX_FAILURES = 5
LOGIN_LOCK_SECONDS = 300
# 一次性下载凭证 10 分钟内有效（契约 §2.3）
EXPORT_TOKEN_TTL_SECONDS = 600


@dataclass
class CurrentUser:
    """request.state.user：所有路由读它判断“是谁、能做什么、能不能看原文”。"""

    id: str
    username: str
    display_name: str
    role: str
    permissions: frozenset[str] = field(default_factory=frozenset)
    masked: bool = False
    session_id: str | None = None

    def has(self, permission: str) -> bool:
        return permission in self.permissions


def token_hash(token: str) -> str:
    """会话令牌只存哈希：库里即使被读走，也换不出能用的 Cookie。"""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def session_ttl() -> timedelta:
    return timedelta(hours=get_settings().session_ttl_hours)


# ---------- 内置角色种子 ----------


async def seed_builtin_roles(session: AsyncSession) -> None:
    """幂等写入八个内置角色与各自的权限点。

    只补缺失的角色：管理员在界面上改过的权限矩阵不会被启动流程覆盖回去。
    """
    existing = set((await session.execute(select(Role.code))).scalars())
    created = False
    for code in ROLE_ORDER:
        if code in existing:
            continue
        session.add(
            Role(code=code, name=ROLE_NAMES[code], description=ROLE_DESCRIPTIONS[code], built_in=True)
        )
        for permission in sorted(MATRIX[code]):
            session.add(RolePermission(role_code=code, permission=permission))
        created = True
    if created:
        await session.flush()


async def permissions_of(session: AsyncSession, role: str) -> frozenset[str]:
    """角色当前的权限点。库里没有这个角色（种子还没跑）时退回内置矩阵。"""
    rows = (
        await session.execute(select(RolePermission.permission).where(RolePermission.role_code == role))
    ).scalars()
    found = frozenset(rows)
    return found if found else default_permissions(role)


async def to_current_user(session: AsyncSession, user: User, session_id: str | None = None) -> CurrentUser:
    return CurrentUser(
        id=user.id,
        username=user.username,
        display_name=user.display_name,
        role=user.role,
        permissions=await permissions_of(session, user.role),
        masked=is_masked_role(user.role),
        session_id=session_id,
    )


# ---------- 用户 ----------


async def get_user(session: AsyncSession, user_id: str) -> User | None:
    return await session.get(User, user_id)


async def find_by_username(session: AsyncSession, username: str) -> User | None:
    return (await session.execute(select(User).where(User.username == username))).scalars().first()


async def user_count(session: AsyncSession) -> int:
    return int((await session.execute(select(func.count()).select_from(User))).scalar_one())


async def create_user(
    session: AsyncSession,
    username: str,
    display_name: str,
    password: str,
    role: str,
    *,
    created_by: str | None = None,
    demo: bool = False,
) -> User:
    """建用户；用户名已存在时返回已有用户（样例组重复载入示例时不会报错）。

    不在这里校验密码强度：演示账号的密码由样例组决定，接口层的校验见 app/api/auth.py 与 admin.py。
    """
    name = (username or "").strip()
    if not name:
        raise invalid("用户名不能为空")
    if not is_known_role(role):
        raise invalid("未知的角色", detail="可选角色：" + "、".join(ROLE_NAMES[code] for code in ROLE_ORDER))
    existing = await find_by_username(session, name)
    if existing is not None:
        return existing
    user = User(
        username=name,
        display_name=(display_name or name).strip()[:100],
        password_hash=hash_password(password),
        role=role,
        created_by=created_by,
        demo=demo,
    )
    session.add(user)
    await session.flush()
    return user


async def set_password(session: AsyncSession, user: User, password: str) -> None:
    user.password_hash = hash_password(password)
    await session.flush()


async def revoke_sessions(session: AsyncSession, user_id: str) -> None:
    """停用用户、改密码时把已登录的会话一并作废。"""
    await session.execute(delete(Session).where(Session.user_id == user_id))
    await session.flush()


# ---------- 登录限速（存 app_state，重启后不丢） ----------


def _rate_key(username: str) -> str:
    return f"login_fail:{username.strip().lower()}"


async def login_locked_until(session: AsyncSession, username: str) -> datetime | None:
    """还在锁定期内时返回解锁时间，否则 None。"""
    state = await app_state.get(session, _rate_key(username))
    if not isinstance(state, dict):
        return None
    until = state.get("locked_until")
    if not until:
        return None
    try:
        moment = datetime.fromisoformat(until)
    except (TypeError, ValueError):
        return None
    return moment if moment > datetime.now(UTC) else None


async def record_login_failure(session: AsyncSession, username: str) -> int:
    """记一次失败，返回窗口内的失败次数；达到上限就写锁定时间。"""
    now = datetime.now(UTC)
    state = await app_state.get(session, _rate_key(username))
    if not isinstance(state, dict):
        state = {}
    first = state.get("first_at")
    try:
        first_at = datetime.fromisoformat(first) if first else now
    except (TypeError, ValueError):
        first_at = now
    if (now - first_at).total_seconds() > LOGIN_WINDOW_SECONDS:
        first_at, count = now, 0  # 窗口过了重新计数
    else:
        count = int(state.get("count") or 0)
    count += 1
    value: dict = {"count": count, "first_at": first_at.isoformat()}
    ttl = LOGIN_WINDOW_SECONDS
    if count >= LOGIN_MAX_FAILURES:
        locked_until = now + timedelta(seconds=LOGIN_LOCK_SECONDS)
        value["locked_until"] = locked_until.isoformat()
        ttl = LOGIN_LOCK_SECONDS
    await app_state.set(session, _rate_key(username), value, ttl_seconds=ttl)
    return count


async def clear_login_failures(session: AsyncSession, username: str) -> None:
    await app_state.delete(session, _rate_key(username))


# ---------- 会话 ----------


async def open_session(
    session: AsyncSession, user: User, *, ip: str | None = None, user_agent: str | None = None
) -> tuple[str, Session]:
    """新建会话，返回（Cookie 里的令牌, 会话行）。令牌只在这一次出现，之后库里只有它的哈希。"""
    token = secrets.token_urlsafe(32)
    now = datetime.now(UTC)
    # 顺手清掉过期会话：列表按 expires_at 过滤，但行会一直留着，一年下来积几千行
    await session.execute(delete(Session).where(Session.expires_at <= now))
    row = Session(
        user_id=user.id,
        token_hash=token_hash(token),
        created_at=now,
        expires_at=now + session_ttl(),
        last_seen_at=now,
        ip=(ip or "")[:64] or None,
        user_agent=(user_agent or "")[:300] or None,
    )
    session.add(row)
    user.last_login_at = now
    await session.flush()
    return token, row


async def resolve_session(session: AsyncSession, token: str) -> tuple[User, Session] | None:
    """按令牌找会话；不存在、已过期、用户已停用都返回 None。顺带做滑动续期。"""
    if not token:
        return None
    row = (await session.execute(select(Session).where(Session.token_hash == token_hash(token)))).scalars().first()
    if row is None:
        return None
    now = datetime.now(UTC)
    expires_at = row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=UTC)
    if expires_at <= now:
        await session.delete(row)
        await session.commit()
        return None
    user = await session.get(User, row.user_id)
    if user is None or user.disabled:
        return None
    # 滑动续期：只要还在操作，有效期就往后推一个周期
    row.last_seen_at = now
    row.expires_at = now + session_ttl()
    await session.commit()
    return user, row


async def close_session(session: AsyncSession, token: str) -> None:
    await session.execute(delete(Session).where(Session.token_hash == token_hash(token)))
    await session.commit()


async def purge_expired_sessions(session: AsyncSession) -> int:
    result = await session.execute(delete(Session).where(Session.expires_at <= datetime.now(UTC)))
    await session.commit()
    return int(result.rowcount or 0)


# ---------- 登录 ----------


def login_failed() -> AppError:
    # 不说清是用户名不对还是密码不对：账号是否存在不能被试出来
    return AppError("AUTH_FAILED", "用户名或密码不正确", status=401)


def account_locked(seconds: int) -> AppError:
    minutes = max(1, round(seconds / 60))
    return AppError(
        "AUTH_LOCKED",
        f"登录失败次数过多，账号已锁定，请 {minutes} 分钟后再试",
        status=429,
        retryable=True,
    )


async def authenticate(session: AsyncSession, username: str, password: str) -> User:
    """核对账号密码；限速、停用、密码错误都在这里拦下。调用方负责写审计。"""
    name = (username or "").strip()
    locked_until = await login_locked_until(session, name)
    if locked_until is not None:
        raise account_locked(int((locked_until - datetime.now(UTC)).total_seconds()))
    user = await find_by_username(session, name)
    if user is None or user.disabled or not verify_password(password or "", user.password_hash):
        await record_login_failure(session, name)
        raise login_failed()
    await clear_login_failures(session, name)
    return user


async def require_user(session: AsyncSession, user_id: str) -> User:
    user = await session.get(User, user_id)
    if user is None:
        raise not_found("用户", user_id)
    return user


async def setup_admin(session: AsyncSession, username: str, display_name: str, password: str) -> User:
    """初始化第一个管理员；已经有用户时拒绝（契约 §3.1：仅在尚未初始化时可用）。

    并发下两个请求可能同时看到“还没有用户”，各建一个管理员。公网首次部署时这个窗口
    正好暴露在外的，所以用一把数据库级 advisory lock 把判断与写入串起来：
    拿不到锁的那一个会等前面提交完，然后看到已有用户、按冲突返回。
    """
    # 事务级 advisory lock：数字随便取一个本站专用常量，提交/回滚时自动释放
    await session.execute(text("SELECT pg_advisory_xact_lock(917_031_547)"))
    if await user_count(session):
        raise conflict("系统已经初始化，不能再创建初始管理员", detail="请用现有账号登录后到「用户」里新增用户")
    return await create_user(session, username, display_name, password, "admin")
