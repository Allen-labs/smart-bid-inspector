"""双人复核：改判线索等级、导出未脱敏报告、修改全局规则与法规、放宽联网限制。

契约 §7：引擎组（改判、未脱敏导出）、知识组（全局规则变更）、数据组（放宽联网）通过这里的函数对接：
- submit(session, user, action_type, object_type, object_id, payload)：建一条待确认的申请
- register_handler(action_type, handler)：登记“第二人确认后由平台组调用”的处理函数
- guard_raw_export(session, user, run_id, token)：校验并消耗一次性下载凭证，凭证无效抛 AUTH_FORBIDDEN

规矩：
- 申请人不能确认自己提交的申请；
- 确认人必须具备该操作对应的权限点；
- 处理函数没登记时明确报错（501），申请保持待确认，不会留下“已确认但没生效”的半截状态；
- 申请、确认、生效都写审计。
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record
from app.auth.models import Approval, ExportToken, User
from app.auth.permissions import (
    EXTERNAL_CONFIGURE,
    FINDING_REGRADE,
    REPORT_EXPORT_RAW,
    RULE_MAINTAIN,
    permission_name,
)
from app.auth.service import EXPORT_TOKEN_TTL_SECONDS, CurrentUser
from app.core.errors import AppError, conflict, invalid, not_found

log = logging.getLogger("inspector")

ACTION_REGRADE = "regrade"
ACTION_EXPORT_RAW = "export_raw"
ACTION_RULE_CHANGE = "rule_change"
ACTION_NETWORK_RELAX = "network_relax"

# 操作 -> 需要的权限点；操作的中文名给界面与报错用
ACTION_PERMISSION: dict[str, str] = {
    ACTION_REGRADE: FINDING_REGRADE,
    ACTION_EXPORT_RAW: REPORT_EXPORT_RAW,
    ACTION_RULE_CHANGE: RULE_MAINTAIN,
    ACTION_NETWORK_RELAX: EXTERNAL_CONFIGURE,
}
ACTION_LABEL: dict[str, str] = {
    ACTION_REGRADE: "改判线索等级",
    ACTION_EXPORT_RAW: "导出未脱敏报告",
    ACTION_RULE_CHANGE: "修改全局规则或法规",
    ACTION_NETWORK_RELAX: "关闭联网限制",
}

STATUS_PENDING = "pending"
STATUS_APPROVED = "approved"
STATUS_REJECTED = "rejected"
STATUS_APPLIED = "applied"

# handler(session, payload, approver) 在第二人确认后由平台组调用；返回值会带回给确认接口
Handler = Callable[[AsyncSession, dict, CurrentUser], Awaitable[Any]]
_HANDLERS: dict[str, Handler] = {}


def register_handler(action_type: str, handler: Handler) -> None:
    """登记某类操作在确认后的执行函数。重复登记以最后一次为准。"""
    if action_type not in ACTION_PERMISSION:
        raise invalid("未知的复核操作", detail="可选操作：" + "、".join(ACTION_LABEL))
    _HANDLERS[action_type] = handler


def registered_handlers() -> tuple[str, ...]:
    return tuple(_HANDLERS)


def clear_handlers() -> None:
    """测试之间清空登记，避免互相串。"""
    _HANDLERS.clear()


def action_permission(action_type: str) -> str:
    return ACTION_PERMISSION[action_type]


def _forbidden(message: str, detail: str | None = None) -> AppError:
    return AppError("AUTH_FORBIDDEN", message, status=403, detail=detail)


async def submit(
    session: AsyncSession,
    user: CurrentUser,
    action_type: str,
    object_type: str,
    object_id: str,
    payload: dict | None = None,
    *,
    ip: str | None = None,
) -> Approval:
    """建一条待确认的申请。调用方在自己的事务里提交。"""
    if action_type not in ACTION_PERMISSION:
        raise invalid("未知的复核操作", detail="可选操作：" + "、".join(ACTION_LABEL))
    if not user.has(ACTION_PERMISSION[action_type]):
        raise _forbidden(
            f"当前角色没有这项权限：{permission_name(ACTION_PERMISSION[action_type])}",
            detail="如需该权限，请联系系统管理员在「角色权限」里调整",
        )
    approval = Approval(
        action_type=action_type,
        object_type=object_type,
        object_id=object_id,
        payload=payload or {},
        status=STATUS_PENDING,
        requested_by=user.id,
    )
    session.add(approval)
    await session.flush()
    await record(
        session,
        user,
        f"approval.submit.{action_type}",
        object_type,
        object_id,
        after={"status": STATUS_PENDING, "payload": payload or {}},
        ip=ip,
    )
    return approval


async def get_approval(session: AsyncSession, approval_id: str) -> Approval:
    approval = await session.get(Approval, approval_id)
    if approval is None:
        raise not_found("复核申请", approval_id)
    return approval


async def decide(
    session: AsyncSession,
    user: CurrentUser,
    approval_id: str,
    decision: str,
    note: str = "",
    *,
    ip: str | None = None,
) -> tuple[Approval, Any]:
    """第二人确认或拒绝。确认后执行已登记的处理函数，返回（申请, 处理函数的返回值）。"""
    if decision not in {"approve", "reject"}:
        raise invalid("处理结论只能是确认或拒绝")
    approval = await get_approval(session, approval_id)
    if approval.status != STATUS_PENDING:
        raise conflict("这条申请已经处理过了", detail=f"当前状态：{_status_label(approval.status)}")
    if approval.requested_by == user.id:
        raise _forbidden(
            "申请人不能确认自己提交的申请",
            detail="需要另一位有权限的同事确认后才会生效",
        )
    permission = ACTION_PERMISSION.get(approval.action_type)
    if permission is None:
        raise invalid("未知的复核操作", detail="可选操作：" + "、".join(ACTION_LABEL))
    if not user.has(permission):
        raise _forbidden(
            f"当前角色没有这项权限：{permission_name(permission)}",
            detail="如需该权限，请联系系统管理员在「角色权限」里调整",
        )

    now = datetime.now(UTC)
    approval.decided_by = user.id
    approval.decided_at = now
    approval.note = (note or "").strip()[:2000]

    if decision == "reject":
        approval.status = STATUS_REJECTED
        await session.flush()
        await record(
            session,
            user,
            f"approval.reject.{approval.action_type}",
            approval.object_type,
            approval.object_id,
            before={"status": STATUS_PENDING},
            after={"status": STATUS_REJECTED, "note": approval.note},
            ip=ip,
        )
        return approval, None

    handler = _HANDLERS.get(approval.action_type)
    if handler is None:
        # 先查再改：处理函数没接上时，申请仍然是“待确认”，不会留下“已确认却没生效”的记录
        raise AppError(
            "SYS_NOT_IMPLEMENTED",
            f"「{ACTION_LABEL.get(approval.action_type, approval.action_type)}」的处理还没有接入，暂时不能生效",
            status=501,
            detail="申请保持待确认；接入处理函数后可以重新确认",
        )

    approval.status = STATUS_APPROVED
    await session.flush()
    # 处理函数除了申请里的 payload，还能拿到是谁申请的、是哪条申请：签发凭证、通知申请人都靠它
    payload = dict(approval.payload or {})
    payload.setdefault("requested_by", approval.requested_by)
    payload.setdefault("approval_id", approval.id)
    result = await handler(session, payload, user)
    approval.status = STATUS_APPLIED
    await session.flush()
    await record(
        session,
        user,
        f"approval.approve.{approval.action_type}",
        approval.object_type,
        approval.object_id,
        before={"status": STATUS_PENDING},
        after={"status": STATUS_APPLIED, "note": approval.note},
        ip=ip,
    )
    return approval, result


def _status_label(status: str) -> str:
    return {"pending": "待确认", "approved": "已确认", "rejected": "已拒绝", "applied": "已生效"}.get(status, status)


# ---------- 未脱敏导出的一次性凭证 ----------


async def issue_export_token(
    session: AsyncSession, user: CurrentUser, run_id: str, approval_id: str | None = None
) -> ExportToken:
    """签发一次性下载凭证，默认 10 分钟内有效。"""
    token = ExportToken(
        run_id=run_id,
        user_id=user.id,
        approval_id=approval_id,
        expires_at=datetime.now(UTC) + timedelta(seconds=EXPORT_TOKEN_TTL_SECONDS),
    )
    session.add(token)
    await session.flush()
    return token


async def export_token_handler(session: AsyncSession, payload: dict, approver: CurrentUser) -> dict:
    """export_raw 的现成处理函数：签发凭证给申请人。引擎组可以直接 register_handler("export_raw", ...)。"""
    requester = await session.get(User, payload.get("requested_by") or approver.id)
    holder = CurrentUser(
        id=requester.id if requester else approver.id,
        username=requester.username if requester else approver.username,
        display_name=requester.display_name if requester else approver.display_name,
        role=requester.role if requester else approver.role,
        permissions=approver.permissions,
        masked=approver.masked,
    )
    token = await issue_export_token(session, holder, str(payload.get("run_id") or ""), payload.get("approval_id"))
    return {"token": token.id, "expires_at": token.expires_at.isoformat()}


async def peek_export_token(session: AsyncSession, run_id: str, token: str) -> ExportToken | None:
    """只看凭证是否还有效，不消耗它。响应脱敏中间件用它判断这次请求要不要脱敏。"""
    if not token:
        return None
    row = await session.get(ExportToken, token)
    if row is None or row.used_at is not None:
        return None
    if row.run_id != run_id:
        return None
    expires_at = row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=UTC)
    return row if expires_at > datetime.now(UTC) else None


async def guard_raw_export(session: AsyncSession, user: CurrentUser, run_id: str, token: str) -> ExportToken:
    """校验并消耗一次性下载凭证；无效（不存在、过期、已用过、不属于这次运行）抛 403 AUTH_FORBIDDEN。"""
    row = await peek_export_token(session, run_id, token)
    if row is None:
        raise _forbidden(
            "下载凭证无效或已过期",
            detail="未脱敏报告需要第二人确认后重新申请；凭证 10 分钟内有效，只能用一次",
        )
    if row.user_id != user.id and not user.has(REPORT_EXPORT_RAW):
        raise _forbidden("这张下载凭证不是发给当前账号的")
    row.used_at = datetime.now(UTC)
    await session.flush()
    return row


async def list_approvals(session: AsyncSession, status: str | None = None) -> list[Approval]:
    stmt = select(Approval).order_by(Approval.created_at.desc())
    if status:
        stmt = stmt.where(Approval.status == status)
    return list((await session.execute(stmt)).scalars())
