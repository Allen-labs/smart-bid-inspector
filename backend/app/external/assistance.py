"""待补充事项与问题看板：把受阻显性化，并且能一键处理。

一条待补充事项回答四件事：卡在哪（受阻九类）、需要什么、有什么替代、不解决会少查什么。
同一项目同一核验源同一原因只留一条，标题写成人话，例如“缺少凭据，3 家投标人的企查查开放平台（工商与关联）未核”。

三个处理动作与《接口与数据契约》§3.7 一致：
- provide  提供凭据或材料，然后自动重试；
- resolve  改用快照或转人工核验，标记已解决并自动重试；
- dismiss  跳过并记为未核。
"""

from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.external import reasons, registry
from app.external.audit import record
from app.external.clock import now_utc
from app.external.models import (
    LEVEL_UNVERIFIED,
    MODE_MANUAL,
    MODE_SNAPSHOT,
    AssistanceRequest,
    ExternalFact,
)
from app.providers.models import VerificationTask

log = logging.getLogger("inspector")

KIND_BLOCKED = "blocked"
KIND_ASSISTANCE = "assistance"
STATUS_OPEN = "open"
STATUS_RESOLVED = "resolved"
STATUS_DISMISSED = "dismissed"
STATUS_LABEL = {STATUS_OPEN: "待处理", STATUS_RESOLVED: "已解决", STATUS_DISMISSED: "已放弃"}

# 这两类是“要人补东西”，其余是“被卡住”
ASSISTANCE_REASONS = {reasons.MATERIAL_MISSING, reasons.NEEDS_CONFIRMATION}


def kind_for(reason_code: str) -> str:
    return KIND_ASSISTANCE if reasons.normalize(reason_code) in ASSISTANCE_REASONS else KIND_BLOCKED


def as_dict(row: AssistanceRequest, *, project_name: str | None = None) -> dict:
    reason = reasons.reason_of(row.reason_code)
    return {
        "id": row.id,
        "project_id": row.project_id,
        "project_name": project_name,
        "kind": row.kind,
        "kind_name": "受阻" if row.kind == KIND_BLOCKED else "待补充",
        "reason_code": row.reason_code,
        "reason_name": reason.name,
        "title": row.title,
        "detail": row.detail,
        "what_is_needed": row.what_is_needed or reason.what_is_needed,
        "alternatives": list(row.alternatives or reason.alternatives),
        "blocked_item": row.blocked_item,
        "verifier_id": row.verifier_id,
        "subjects": list(row.subjects or []),
        "impact": row.impact,
        "status": row.status,
        "status_name": STATUS_LABEL.get(row.status, row.status),
        "assignee": row.assignee,
        "resolution": row.resolution,
        "secret_ref": row.secret_ref,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "resolved_at": row.resolved_at.isoformat() if row.resolved_at else None,
    }


async def upsert(
    session: AsyncSession,
    *,
    project_id: str,
    verifier_code: str,
    reason_code: str,
    bidder_ids: list[str],
    now: datetime | None = None,
) -> AssistanceRequest:
    """同一项目、同一核验源、同一原因合并成一条；已解决或已放弃的不再合并，重新开一条。"""
    now = now or now_utc()
    reason = reasons.reason_of(reason_code)
    spec = registry.get_spec(verifier_code)
    name = spec.name if spec else verifier_code
    fields = "、".join(spec.fields) if spec and spec.fields else "该核验源的全部字段"
    count = len(bidder_ids)
    title = f"{reason.name}，{count} 家投标人的{name}未核"
    detail = (
        f"卡住的是{name}。不解决会少查：{fields}。"
        f"需要：{reason.what_is_needed}。替代方案：{'、'.join(reason.alternatives) or '转人工核验'}。"
    )
    row = (
        await session.execute(
            select(AssistanceRequest).where(
                AssistanceRequest.project_id == project_id,
                AssistanceRequest.verifier_id == verifier_code,
                AssistanceRequest.reason_code == reason.code,
                AssistanceRequest.status == STATUS_OPEN,
            )
        )
    ).scalars().first()
    if row is None:
        row = AssistanceRequest(
            project_id=project_id,
            kind=kind_for(reason.code),
            reason_code=reason.code,
            title=title,
            detail=detail,
            what_is_needed=reason.what_is_needed,
            alternatives=list(reason.alternatives),
            blocked_item=name,
            verifier_id=verifier_code,
            subjects=list(dict.fromkeys(bidder_ids)),
            impact=count,
            status=STATUS_OPEN,
            created_at=now,
        )
        session.add(row)
    else:
        subjects = list(dict.fromkeys([*(row.subjects or []), *bidder_ids]))
        row.subjects = subjects
        row.impact = len(subjects)
        row.title = f"{reason.name}，{len(subjects)} 家投标人的{name}未核"
        row.detail = detail
    await session.flush()
    return row


async def link_outcomes(
    session: AsyncSession,
    project_id: str,
    outcomes: list,
    now: datetime | None = None,
) -> dict[tuple[str, str], str]:
    """把这一轮核验里需要人处理的结果汇总成待补充事项，并回填到核验任务与结果上。

    返回 {(核验源代码, 受阻原因): 事项编号}，供结果里的 assistance_id 使用。
    """
    now = now or now_utc()
    grouped: dict[tuple[str, str], list] = {}
    for outcome in outcomes:
        if not getattr(outcome, "needs_assistance", False):
            continue
        code = reasons.normalize(outcome.blocked_reason) or reasons.NEEDS_CONFIRMATION
        grouped.setdefault((outcome.verifier_id, code), []).append(outcome)
    mapping: dict[tuple[str, str], str] = {}
    for (verifier_code, code), items in grouped.items():
        row = await upsert(
            session,
            project_id=project_id,
            verifier_code=verifier_code,
            reason_code=code,
            bidder_ids=[item.bidder_id for item in items if item.bidder_id],
            now=now,
        )
        mapping[(verifier_code, code)] = row.id
        for item in items:
            item.assistance_id = row.id
            if item.task_id:
                task = await session.get(VerificationTask, item.task_id)
                if task is not None:
                    task.assistance_id = row.id
                    task.reason_code = code
    await session.flush()
    return mapping


async def get(session: AsyncSession, request_id: str) -> AssistanceRequest | None:
    return await session.get(AssistanceRequest, request_id)


async def board(
    session: AsyncSession,
    *,
    status: str | None = None,
    project_id: str | None = None,
    project_ids: list[str] | None = None,
    sort: str = "impact",
    page: int = 1,
    page_size: int = 20,
) -> dict:
    """跨项目看板：默认按影响排序，卡住的检查项多的排前面。"""
    stmt = select(AssistanceRequest)
    if status:
        stmt = stmt.where(AssistanceRequest.status == status)
    if project_id:
        stmt = stmt.where(AssistanceRequest.project_id == project_id)
    if project_ids is not None:
        stmt = stmt.where(AssistanceRequest.project_id.in_(project_ids or [""]))
    total = (await session.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    if sort == "impact":
        stmt = stmt.order_by(AssistanceRequest.impact.desc(), AssistanceRequest.created_at.desc())
    else:
        stmt = stmt.order_by(AssistanceRequest.created_at.desc())
    rows = list((await session.execute(stmt.offset((page - 1) * page_size).limit(page_size))).scalars())
    from app.models import Project

    names = {}
    if rows:
        ids = list({row.project_id for row in rows})
        names = {
            pid: name
            for pid, name in (
                await session.execute(select(Project.id, Project.name).where(Project.id.in_(ids)))
            ).all()
        }
    open_rows = (
        await session.execute(
            select(AssistanceRequest.impact).where(AssistanceRequest.status == STATUS_OPEN)
        )
    ).scalars()
    impacts = list(open_rows)
    return {
        "items": [as_dict(row, project_name=names.get(row.project_id)) for row in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "summary": {
            "open_count": len(impacts),
            "impact_total": sum(int(item or 0) for item in impacts),
            "text": f"本次有 {len(impacts)} 项受阻，影响 {sum(int(item or 0) for item in impacts)} 个检查项",
        },
    }


async def provide(
    session: AsyncSession,
    row: AssistanceRequest,
    *,
    credential_id: str | None,
    note: str,
    user,
    now: datetime | None = None,
) -> AssistanceRequest:
    """提供凭据或材料：凭据只存引用，不存内容。处理后自动重试。"""
    now = now or now_utc()
    if credential_id:
        row.secret_ref = credential_id
    row.resolution = (note or "已提供凭据或材料").strip()[:2000]
    row.assignee = getattr(user, "display_name", None) or getattr(user, "username", None)
    await session.flush()
    await record(
        session,
        user,
        "assistance.provide",
        "assistance_request",
        row.id,
        None,
        {"verifier_id": row.verifier_id, "credential_id": credential_id, "note": row.resolution},
    )
    return row


async def resolve(
    session: AsyncSession,
    row: AssistanceRequest,
    *,
    mode: str | None,
    note: str,
    user,
    now: datetime | None = None,
) -> AssistanceRequest:
    """改用快照或转人工核验：标记已解决。处理后自动重试。"""
    now = now or now_utc()
    if mode:
        if mode not in {MODE_SNAPSHOT, MODE_MANUAL}:
            raise ValueError("处理方式只能是改用快照或转人工核验")
        if row.verifier_id:
            try:
                await registry.update_setting(
                    session,
                    row.verifier_id,
                    mode=mode,
                    updated_by=getattr(user, "display_name", None) or getattr(user, "username", None),
                )
            except registry.VerifierUpdateError as exc:
                raise ValueError(str(exc)) from exc
    row.status = STATUS_RESOLVED
    row.resolved_at = now
    row.resolution = (note or "已处理").strip()[:2000]
    row.assignee = getattr(user, "display_name", None) or getattr(user, "username", None)
    await session.flush()
    await record(
        session,
        user,
        "assistance.resolve",
        "assistance_request",
        row.id,
        {"status": STATUS_OPEN},
        {"status": row.status, "mode": mode, "note": row.resolution},
    )
    return row


async def dismiss(
    session: AsyncSession,
    row: AssistanceRequest,
    *,
    note: str,
    user,
    now: datetime | None = None,
) -> AssistanceRequest:
    """跳过并记为未核：受影响的事实一律标成未核，进报告的未核事项。"""
    now = now or now_utc()
    row.status = STATUS_DISMISSED
    row.resolved_at = now
    row.resolution = (note or "跳过并记为未核").strip()[:2000]
    row.assignee = getattr(user, "display_name", None) or getattr(user, "username", None)
    for bidder_id in row.subjects or []:
        facts = (
            await session.execute(
                select(ExternalFact).where(
                    ExternalFact.project_id == row.project_id,
                    ExternalFact.bidder_id == bidder_id,
                    ExternalFact.verifier_id == (row.verifier_id or ""),
                )
            )
        ).scalars()
        for fact in facts:
            fact.level = LEVEL_UNVERIFIED
            fact.blocked_reason = row.reason_code
            fact.facts = {
                "status": "未核",
                "notice": f"已跳过：{row.resolution}",
                "reason": row.reason_code,
            }
            fact.queried_at = now
    await session.flush()
    await record(
        session,
        user,
        "assistance.dismiss",
        "assistance_request",
        row.id,
        {"status": STATUS_OPEN},
        {"status": row.status, "note": row.resolution, "subjects": row.subjects},
    )
    return row
