"""进程内状态入库：原来放在进程里的限速窗口、缓存、取消标记，重启后不能丢。

原来的写法是 `app/providers/registry.py` 的 `_hits`、`_cache` 与 `app/inspection/engine.py` 的
`CANCELLED`，两个文件都不归平台组改，接入片段见交付说明。平台组提供这里的读写函数。

约定：
- 键名用 `域:标识` 的形式（如 `login_fail:zhangsan`），避免不同功能撞键；
- value 必须是能序列化成 JSON 的结构；
- 带有效期的键在过期后读不到，删除是幂等的；
- 不 commit：调用方在自己的事务里一起提交，状态与业务动作同生共死。
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete as sa_delete
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.models import AppState


def _aware(value: datetime | None) -> datetime | None:
    """从库里读出来的时间可能没有时区信息，统一按 UTC 解释。"""
    if value is None:
        return None
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


async def get(session: AsyncSession, key: str, default: Any = None) -> Any:
    """读一个键；不存在或已过期返回 default。"""
    row = await session.get(AppState, key)
    if row is None:
        return default
    expires_at = _aware(row.expires_at)
    if expires_at is not None and expires_at <= datetime.now(UTC):
        return default
    return row.value


async def set_state(session: AsyncSession, key: str, value: Any, ttl_seconds: int | None = None) -> None:
    """写一个键。ttl_seconds 为空表示不过期。"""
    row = await session.get(AppState, key)
    now = datetime.now(UTC)
    expires_at = now + timedelta(seconds=ttl_seconds) if ttl_seconds is not None else None
    if row is None:
        session.add(AppState(key=key, value=value, updated_at=now, expires_at=expires_at))
    else:
        row.value = value
        row.updated_at = now
        row.expires_at = expires_at
    await session.flush()


async def delete(session: AsyncSession, key: str) -> None:
    """删一个键；不存在也不报错。"""
    await session.execute(sa_delete(AppState).where(AppState.key == key))
    await session.flush()


async def purge_expired(session: AsyncSession) -> int:
    """清掉已过期的键，返回条数。状态表不会自己长大，可以定期调用。"""
    result = await session.execute(delete(AppState).where(AppState.expires_at.is_not(None), AppState.expires_at <= datetime.now(UTC)))
    await session.flush()
    return int(result.rowcount or 0)


async def keys(session: AsyncSession, prefix: str = "") -> list[str]:
    """列出一批键（按前缀），给排查问题用。"""
    stmt = select(AppState.key)
    if prefix:
        stmt = stmt.where(AppState.key.startswith(prefix))
    return list((await session.execute(stmt.order_by(AppState.key))).scalars())


# 契约里这三个函数叫 get、set、delete；本模块内部不用内置的 set，遮蔽它没有副作用
set = set_state  # noqa: A001 - 对外接口名按契约来
