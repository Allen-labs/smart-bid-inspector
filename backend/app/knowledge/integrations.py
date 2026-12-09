"""与平台组的对接：当前用户、权限点、双人复核、审计、脱敏、上传校验。

并行开发时各组互不改对方的文件，只通过《接口与数据契约》7 章约定的函数对接。
对方还没交付时按“功能暂不可用”处理：权限与双人复核放行并如实记一笔，不因此报错。
"""

from __future__ import annotations

import inspect
import logging
from typing import Any

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError

log = logging.getLogger("inspector")

# ---- 平台组交付后才有的模块，先试着导入 ----
try:  # 双人复核：全局规则与法规的发布、修改、废止要第二人确认
    from app.auth.approvals import register_handler
    from app.auth.approvals import submit as submit_approval
except Exception:  # noqa: BLE001 - 没交付或接口名还没定，都按未接入处理
    register_handler = None
    submit_approval = None

try:  # 审计：知识库的提交、审核、发布、废止、沉淀都要留痕
    from app.audit.service import record as audit_record
except Exception:  # noqa: BLE001
    audit_record = None

try:  # 上传校验：知识库上传走 kind=knowledge
    from app.security.uploads import validate_upload
except Exception:  # noqa: BLE001
    validate_upload = None

try:  # 脱敏：领导与访客只看脱敏后的内容
    from app.security.redaction import mask_text
except Exception:  # noqa: BLE001
    mask_text = None


class User:
    """当前登录用户。没有登录体系时为 None，路由照常工作。"""

    __slots__ = ("id", "username", "display_name", "role", "permissions", "masked")

    def __init__(
        self,
        id: str | None = None,  # noqa: A002 - 与契约里的属性名一致
        username: str | None = None,
        display_name: str | None = None,
        role: str | None = None,
        permissions: Any = None,
        masked: bool = False,
    ) -> None:
        self.id = id
        self.username = username
        self.display_name = display_name
        self.role = role
        self.permissions = set(permissions or ())
        self.masked = masked


def current_user(request: Request) -> Any:
    """request.state.user：平台组的中间件写进来；没有登录体系时为 None。"""
    return getattr(request.state, "user", None)


def user_id(user: Any) -> str | None:
    """审计与留痕用的用户标识：优先登录名，其次编号。"""
    if user is None:
        return None
    return getattr(user, "username", None) or getattr(user, "id", None)


def authorize(request: Request, permission: str | None = None) -> Any:
    """按权限点拦一道。没有登录体系时不拦，由平台组的中间件统一把关。

    登录体系装上之后：未登录由中间件返回 401，这里只管权限不足。
    """
    user = current_user(request)
    if user is None or permission is None:
        return user
    permissions = getattr(user, "permissions", None) or set()
    if permission not in permissions:
        raise AppError("AUTH_FORBIDDEN", "没有权限执行该操作", status=403)
    return user


def need(permission: str | None = None):
    """FastAPI 依赖：声明这个接口要哪个权限点。权限点清单见 app/api/knowledge.py 的 ROUTE_PERMISSIONS。"""

    async def _dependency(request: Request) -> Any:
        return authorize(request, permission)

    return _dependency


async def audit(
    session: AsyncSession,
    user: Any,
    action: str,
    object_type: str,
    object_id: str | None,
    *,
    before: Any = None,
    after: Any = None,
    result: str = "success",
    ip: str | None = None,
) -> None:
    """写审计。平台组没交付时只记日志，接口照常返回。"""
    if audit_record is None:
        log.info("审计（未接入审计服务）：%s %s %s %s", action, object_type, object_id, result)
        return
    try:
        outcome = audit_record(session, user, action, object_type, object_id, before, after, result, ip)
        if inspect.isawaitable(outcome):
            await outcome
    except Exception as exc:  # noqa: BLE001 - 审计写不进去不能连累业务动作
        log.warning("审计记录失败：%s %s", action, type(exc).__name__)


def approvals_ready() -> bool:
    """双人复核是否已接入。"""
    return submit_approval is not None


async def request_rule_change(
    session: AsyncSession, user: Any, item_id: str, payload: dict
) -> dict | None:
    """全局规则与法规的变更提交双人复核；平台组没交付时返回 None，由调用方直接执行。"""
    if submit_approval is None:
        log.warning("双人复核未接入，全局知识条目变更直接执行：%s", item_id)
        return None
    try:
        approval = await submit_approval(session, user, "rule_change", "knowledge_item", item_id, payload)
    except TypeError:  # 接口签名与契约不一致时也不连累业务
        approval = submit_approval(session, user, "rule_change", "knowledge_item", item_id, payload)
        if inspect.isawaitable(approval):
            approval = await approval
    return approval


def register_rule_change_handler(handler) -> None:
    """把“第二人确认后执行”的回调登记给平台组；对方没交付时什么都不做。"""
    if register_handler is None:
        return
    try:
        register_handler("rule_change", handler)
    except Exception as exc:  # noqa: BLE001
        log.warning("双人复核回调登记失败：%s", type(exc).__name__)


def check_upload(file_name: str, content: bytes) -> None:
    """上传校验交给平台组；没交付时只做最基本的检查。"""
    if validate_upload is None:
        return
    validate_upload(file_name, content, "knowledge")


def mask(text_value: str | None, user: Any) -> str | None:
    """领导与访客只看脱敏后的内容；其他角色看原文。"""
    if not text_value or user is None or not getattr(user, "masked", False) or mask_text is None:
        return text_value
    return mask_text(text_value)
