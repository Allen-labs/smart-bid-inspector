"""联网策略：三模式、四级开关、合规硬约束。

四级开关：全局 → 项目 → 核验源 → 单次演练。越往下越具体，具体的一级只能收紧或继承，
不能比上一级更宽（项目不能比全局宽；核验源不能出网时永远不出网）。

硬约束写在本模块的 egress_decision() 里，路由与调度器都走这一个判断：
- 官方没有接口的核验源（access 不是 api）在任何模式下都不出网，只生成人工核验任务；
- 不抓取任何网站、不绕过验证码与登录：遇到这两类一律记为受阻并转人工；
- 每次出网都留痕：域名、参数摘要、响应摘要、时间。

放宽联网策略需要双人复核：调用平台组的 app.auth/approvals.py；平台组未交付时直接生效并在返回里说明。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from urllib.parse import urlparse

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.external import registry
from app.external.audit import record
from app.external.clock import now_utc
from app.external.models import (
    GLOBAL_POLICY_ID,
    MODE_LIVE,
    NET_MODES,
    NET_OFFLINE,
    NET_ONLINE,
    NET_RANK,
    NET_RESTRICTED,
    NetworkPolicy,
)

log = logging.getLogger("inspector")

NET_MODE_LABEL = {NET_OFFLINE: "离线", NET_RESTRICTED: "受限（白名单）", NET_ONLINE: "联网"}
DEFAULT_MODE = NET_RESTRICTED
ACTION_NETWORK_RELAX = "network_relax"

_handler_installed = False


@dataclass(frozen=True)
class EgressDecision:
    """能不能出网，以及为什么。"""

    allowed: bool
    reason: str
    domain: str = ""

    def as_dict(self) -> dict:
        return {"allowed": self.allowed, "reason": self.reason, "domain": self.domain}


def mode_label(mode: str) -> str:
    return NET_MODE_LABEL.get(mode, mode)


def is_relax(old: str, new: str) -> bool:
    return NET_RANK.get(new, 0) > NET_RANK.get(old, 0)


async def global_policy(session: AsyncSession) -> NetworkPolicy:
    """全局策略；第一次访问时建一条默认的受限（白名单）。"""
    row = await session.get(NetworkPolicy, GLOBAL_POLICY_ID)
    if row is None:
        row = NetworkPolicy(id=GLOBAL_POLICY_ID, scope="global", project_id=None, mode=DEFAULT_MODE)
        session.add(row)
        await session.flush()
    return row


async def project_policy(session: AsyncSession, project_id: str) -> NetworkPolicy | None:
    rows = (
        await session.execute(
            select(NetworkPolicy).where(NetworkPolicy.scope == "project", NetworkPolicy.project_id == project_id)
        )
    ).scalars()
    return rows.first()


async def effective_mode(session: AsyncSession, project_id: str | None = None) -> str:
    """项目有自己的策略就用项目的，否则继承全局。"""
    if project_id:
        row = await project_policy(session, project_id)
        if row is not None and row.mode in NET_MODES:
            return row.mode
    return (await global_policy(session)).mode


def egress_decision(setting: registry.VerifierSetting, policy_mode: str, *, dry_run: bool = False) -> EgressDecision:
    """这个核验源在当前策略下能不能出网。dry_run 只演练不保存，不放宽出网限制。"""
    spec = setting.spec
    domain = spec.domain or (urlparse(spec.base_url).hostname or "").lower()
    if not spec.egress_allowed:
        # 硬约束：官方没有接口的来源永远不出网
        return EgressDecision(False, "这个核验源官方没有接口，只生成人工核验任务，不出网", domain)
    if setting.mode != MODE_LIVE:
        return EgressDecision(False, f"核验源当前是「{registry.MODE_LABEL.get(setting.mode, setting.mode)}」，不出网", domain)
    if policy_mode == NET_OFFLINE:
        return EgressDecision(False, "联网策略为离线，只用本地数据与快照", domain)
    if policy_mode == NET_RESTRICTED and domain not in registry.egress_allowlist():
        return EgressDecision(False, "受限模式只允许白名单域名，这个核验源不在白名单里", domain)
    if not domain:
        return EgressDecision(False, "这个核验源没有登记接口域名", domain)
    return EgressDecision(True, "允许出网", domain)


async def pending_relax_approval(session: AsyncSession) -> dict | None:
    """还没确认的放宽申请；平台组的审批表还不存在时返回 None。"""
    try:
        row = (
            await session.execute(
                text(
                    "SELECT id, payload, created_at FROM approvals "
                    "WHERE action_type = :action AND status = 'pending' "
                    "ORDER BY created_at DESC LIMIT 1"
                ),
                {"action": ACTION_NETWORK_RELAX},
            )
        ).first()
    except Exception as exc:  # noqa: BLE001 - 平台组的表还没建好就没有待确认申请
        log.debug("查待确认的联网放宽申请失败：%s %s", type(exc).__name__, exc)
        return None
    if row is None:
        return None
    return {"id": row[0], "payload": row[1], "created_at": row[2].isoformat() if row[2] else None}


async def _apply_mode(session: AsyncSession, scope: str, project_id: str | None, mode: str, user, note: str) -> None:
    if scope == "global":
        row = await global_policy(session)
    else:
        row = await project_policy(session, project_id or "")
        if row is None:
            row = NetworkPolicy(scope="project", project_id=project_id)
            session.add(row)
    before = row.mode
    row.mode = mode
    row.updated_by = getattr(user, "display_name", None) or getattr(user, "username", None)
    row.updated_at = now_utc()
    await session.flush()
    await record(
        session,
        user,
        "network.policy",
        "network_policy",
        row.id,
        {"mode": before},
        {"mode": mode, "scope": scope, "project_id": project_id, "note": note},
    )


def install_approval_handler() -> bool:
    """把“放宽联网”的执行动作登记给平台组；平台组未交付时返回 False。"""
    global _handler_installed
    if _handler_installed:
        return True
    try:
        from app.auth.approvals import register_handler
    except ImportError:
        return False

    async def handler(session: AsyncSession, payload: dict, approver) -> None:
        await _apply_mode(
            session,
            str(payload.get("scope") or "global"),
            payload.get("project_id"),
            str(payload.get("mode")),
            approver,
            str(payload.get("note") or "双人复核通过"),
        )

    try:
        register_handler(ACTION_NETWORK_RELAX, handler)
    except Exception as exc:  # noqa: BLE001 - 登记不上就按未交付处理
        log.warning("登记联网放宽的处理动作失败：%s %s", type(exc).__name__, exc)
        return False
    _handler_installed = True
    return True


async def set_global(session: AsyncSession, mode: str, user, note: str = "") -> dict:
    """改全局联网策略。收紧直接生效；放宽要第二人确认。

    返回 {applied, pending_approval, approval_note}：平台组未交付时放宽直接生效，
    并在 approval_note 里说明这一点，界面上要如实显示。
    """
    if mode not in NET_MODES:
        raise ValueError(f"联网策略只能是 {'、'.join(NET_MODE_LABEL[item] for item in NET_MODES)}")
    current = await global_policy(session)
    if not is_relax(current.mode, mode):
        await _apply_mode(session, "global", None, mode, user, note)
        return {"applied": True, "pending_approval": None, "approval_note": ""}
    if not install_approval_handler():
        await _apply_mode(session, "global", None, mode, user, note)
        return {
            "applied": True,
            "pending_approval": None,
            "approval_note": "双人复核暂不可用，本次放宽已直接生效",
        }
    from app.auth.approvals import submit  # 上面 install_approval_handler 已确认可导入

    approval = await submit(
        session,
        user,
        ACTION_NETWORK_RELAX,
        "network_policy",
        GLOBAL_POLICY_ID,
        {"scope": "global", "project_id": None, "mode": mode, "note": note},
    )
    return {
        "applied": False,
        "pending_approval": getattr(approval, "id", None),
        "approval_note": "放宽联网需要第二人确认，确认后生效",
    }


async def set_project(session: AsyncSession, project_id: str, mode: str, user, note: str = "") -> dict:
    """改项目级联网策略：不能比全局更宽。"""
    if mode not in NET_MODES:
        raise ValueError(f"联网策略只能是 {'、'.join(NET_MODE_LABEL[item] for item in NET_MODES)}")
    # 上限始终跟全局比，不能跟项目当前值比：否则 offline -> restricted 会被误拒，
    # 而全局已是 offline 时又可能把项目当前值当成放宽上限。
    global_mode = (await global_policy(session)).mode
    if NET_RANK.get(mode, 0) > NET_RANK.get(global_mode, 0):
        raise ValueError("项目级策略不能比全局更宽")
    row = await project_policy(session, project_id)
    before = row.mode if row is not None else None
    if before == mode:
        return {"applied": True, "pending_approval": None, "approval_note": "", "mode": mode}
    await _apply_mode(session, "project", project_id, mode, user, note)
    return {"applied": True, "pending_approval": None, "approval_note": "", "mode": mode}


def as_dict(row: NetworkPolicy) -> dict:
    return {
        "id": row.id,
        "scope": row.scope,
        "project_id": row.project_id,
        "mode": row.mode,
        "mode_name": mode_label(row.mode),
        "updated_by": row.updated_by,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }
