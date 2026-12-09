"""审计留痕：自己名下的路由有副作用的动作全部记一笔。

平台组的 app/audit/service.py 还没交付时，这里的调用按“功能暂不可用”处理：
只写日志，不抛错，接口照常返回。审计内容里不放密钥、不放敏感原文。
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

log = logging.getLogger("inspector")


async def record(
    session: AsyncSession,
    user: Any,
    action: str,
    object_type: str,
    object_id: str | None = None,
    before: dict | None = None,
    after: dict | None = None,
    result: str = "success",
    ip: str | None = None,
) -> bool:
    """记一条审计。成功返回 True；平台组未交付或写入失败返回 False，不影响业务。"""
    try:
        from app.audit.service import record as platform_record  # 平台组交付后自动生效
    except ImportError:
        log.info("审计未接入：%s %s %s", action, object_type, object_id)
        return False
    try:
        await platform_record(session, user, action, object_type, object_id, before, after, result, ip)
    except Exception as exc:  # noqa: BLE001 - 审计写不进去也不能让业务操作失败
        log.warning("写审计失败 %s %s：%s %s", action, object_type, type(exc).__name__, exc)
        return False
    return True
