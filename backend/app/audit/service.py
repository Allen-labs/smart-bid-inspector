"""审计：副作用动作全部留痕。

规则（《错误码、状态机与审计设计》第 4 章）：
- 追加写，只新增，不修改不删除；
- 浏览、筛选、查看原文不记；
- 凭据、原文摘录不记内容：before 与 after 写入前统一脱敏；
- 与业务动作在同一个事务里提交：动作成功审计才落库，动作回滚审计也不留半条。

动作名用小写下划线，如 `auth.login`、`finding.review`、`credential.create`。
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.models import AuditLog
from app.security.redaction import redact

log = logging.getLogger("inspector")

RESULT_SUCCESS = "success"
RESULT_DENIED = "denied"
RESULT_FAILED = "failed"


def _user_fields(user: Any) -> tuple[str | None, str | None]:
    """user 可以是 request.state.user、用户模型，也可以是 None（系统自动动作）。"""
    if user is None:
        return None, None
    if isinstance(user, str):
        return None, user
    return getattr(user, "id", None), getattr(user, "username", None)


async def record(
    session: AsyncSession,
    user: Any,
    action: str,
    object_type: str | None = None,
    object_id: str | None = None,
    before: Any = None,
    after: Any = None,
    result: str = RESULT_SUCCESS,
    ip: str | None = None,
) -> AuditLog:
    """写一条审计记录。不 commit：调用方与业务动作一起提交。"""
    user_id, username = _user_fields(user)
    entry = AuditLog(
        user_id=user_id,
        username=username,
        action=action,
        object_type=object_type,
        object_id=object_id,
        # 审计里也不能出现手机号、身份证号、邮箱、银行账号与任何凭据原文
        before=redact(before) if before is not None else None,
        after=redact(after) if after is not None else None,
        result=result,
        ip=ip,
    )
    session.add(entry)
    await session.flush()
    return entry
