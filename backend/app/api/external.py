"""外部数据的 HTTP 层：核验源、一键核验、凭据、刷新计划、联网策略、待补充事项、通知。

这一层只做三件事：解析请求、调用 app/external/* 里已有业务函数、把真实字段补齐成前端契约的形状。
业务规则（降级链、出网判断、审计、九类受阻原因）一律留在业务模块里，这里不重写。

几点如实说明：
- 一键核验建任务后立即返回 job_id，任务在后台跑；进度接口按任务行读，不依赖事实表最新状态。
- 刷新计划没有定时器：“run” 是手动立即刷新一次，next_run_at 只是按间隔算出的预计时间。
- 凭据原值只在创建请求里出现一次；任何响应只有掩码。
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record
from app.auth.models import Approval
from app.core import db
from app.core.errors import AppError, invalid, not_found
from app.external import (
    access,
    assistance,
    credentials,
    jobs,
    network,
    notifications,
    reasons,
    registry,
    verifiers,
)
from app.external.clock import now_utc
from app.external.models import (
    AssistanceRequest,
    Credential,
    RefreshPlan,
    RefreshRun,
)
from app.models import Bidder, Project
from app.providers import registry as snapshot_store
from app.schemas.external import (
    AssistanceDismiss,
    AssistanceProvide,
    AssistanceResolve,
    CredentialCreate,
    NetworkPolicyUpdate,
    NotificationChannelUpdate,
    NotificationRead,
    NotificationTest,
    RefreshPlanCreate,
    RefreshPlanUpdate,
    VerificationStart,
    VerifierUpdate,
)

log = logging.getLogger("inspector")

router = APIRouter(tags=["external"])

MAX_SNAPSHOT_BYTES = 50 * 1024 * 1024  # 单份快照 50 MB，与数据源配置页一致

RUN_RUNNING = "running"
RUN_SUCCEEDED = "succeeded"
RUN_FAILED = "failed"

# 后台核验任务要保留引用，否则可能被垃圾回收；跑完自动移除
_background: set[asyncio.Task] = set()


# ---------- 小工具 ----------


def _user(request: Request):
    """当前登录用户（CurrentUser 或 None）；审计与业务函数都认这个对象。"""
    return getattr(request.state, "user", None)


def _user_name(request: Request) -> str | None:
    user = _user(request)
    return getattr(user, "display_name", None) or getattr(user, "username", None)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


async def _read_limited(upload: UploadFile, limit: int, label: str) -> bytes:
    chunks: list[bytes] = []
    size = 0
    while chunk := await upload.read(1 << 20):
        size += len(chunk)
        if size > limit:
            raise AppError("SYS_INVALID_INPUT", f"{label}超过 {limit // (1024 * 1024)} MB，请拆分后再上传")
        chunks.append(chunk)
    if size == 0:
        raise invalid(f"{label}是空的")
    return b"".join(chunks)


async def _verifier_payload(session: AsyncSession, setting: registry.VerifierSetting) -> dict:
    """一条核验源：注册表默认值叠上库里的运行配置，再加凭据与快照的当前状态。"""
    spec = setting.spec
    return {
        "id": spec.code,
        "code": spec.code,
        "name": spec.name,
        "kind": spec.kind,
        "kind_label": registry.KIND_LABEL.get(spec.kind, spec.kind),
        "description": spec.description,
        "access": spec.access,
        "access_label": registry.ACCESS_LABEL.get(spec.access, spec.access),
        "official_url": spec.official_url,
        # 实际调用的接口地址：配过就用配的，没配就是官方地址
        "base_url": getattr(setting, "base_url", None) or spec.official_url or None,
        "enabled": setting.enabled,
        "mode": setting.mode,
        "mode_label": registry.MODE_LABEL.get(setting.mode, setting.mode),
        "fields": list(spec.fields),
        "blocked_reasons": list(spec.blocked_reasons),
        "default_blocked_reason": spec.default_blocked_reason,
        "refresh_interval_days": setting.refresh_interval_days,
        # 后端没有“实时数据截至”这个字段：最近的快照日期是能拿出的最接近的真实值，没有快照就是 null
        "data_as_of": registry.latest_snapshot_date(spec.code),
        "has_credential": await credentials.active_for(session, spec.code) is not None,
        "has_official_api": spec.has_official_api,
        "column_map": dict(setting.column_map or {}),
        "cache_ttl_hours": spec.cache_ttl_hours,
        "domain": spec.domain or None,
        "updated_at": setting.updated_at,
        "updated_by": setting.updated_by,
    }


def _snapshot_payload(info) -> dict:
    return {"snapshot_date": info.snapshot_date, "count": info.count, "created_at": info.created_at.isoformat()}


async def _assistance_payload(session: AsyncSession, row: AssistanceRequest) -> dict:
    project = await session.get(Project, row.project_id)
    data = assistance.as_dict(row, project_name=project.name if project else None)
    spec = registry.get_spec(row.verifier_id or "")
    data["verifier_name"] = spec.name if spec else row.verifier_id
    # 前端类型里叫 reason_label，业务模块叫 reason_name：补一个同值字段，避免界面丢标签
    data["reason_label"] = data.get("reason_name")
    return data


def _channel_payload(channel) -> dict:
    data = notifications.as_dict(channel)
    sensitive = {
        key: value
        for key, value in (data.get("config") or {}).items()
        if key not in notifications.CONFIG_PLAIN_KEYS and value
    }
    # 前端 NotificationChannel 只声明了一个 masked 字符串；没有敏感配置时给 null
    data["masked"] = "；".join(f"{key}={value}" for key, value in sensitive.items()) or None
    return data


def _plan_payload(plan: RefreshPlan, verifier_name: str | None, project_name: str | None) -> dict:
    return {
        "id": plan.id,
        "verifier_id": plan.verifier_id,
        "verifier_name": verifier_name,
        "project_id": plan.project_id,
        "project_name": project_name,
        "interval_days": plan.interval_days,
        "enabled": plan.enabled,
        "last_run_at": _iso(plan.last_run_at),
        "next_run_at": _iso(plan.next_run_at),
        # 没有定时器：next_run_at 只是按间隔算的预计时间，真正刷新只由 /run 触发
        "scheduled": False,
    }


def _run_payload(run: RefreshRun) -> dict:
    return {
        "id": run.id,
        "plan_id": run.plan_id,
        "status": run.status,
        "started_at": run.started_at.isoformat() if run.started_at else None,
        "finished_at": _iso(run.finished_at),
        "stats": dict(run.stats or {}),
        "error": run.error,
    }


def _next_run_at(plan: RefreshPlan, now: datetime) -> datetime | None:
    """按间隔算下一次预计时间；计划停用则不再预计。"""
    if not plan.enabled:
        return None
    base = plan.last_run_at or now
    return base + timedelta(days=max(1, plan.interval_days))


async def _pending_global_relax(session: AsyncSession) -> dict | None:
    """等第二人确认的全局放宽申请；没有就是 None。"""
    pending = await network.pending_relax_approval(session)
    if not pending:
        return None
    payload = pending.get("payload") or {}
    if payload.get("scope") != "global":
        return None
    approval = await session.get(Approval, pending["id"])
    return {
        "id": pending["id"],
        "mode": payload.get("mode"),
        "requested_by": getattr(approval, "requested_by", None),
        "requested_at": pending.get("created_at"),
        "note": payload.get("note"),
    }


# ---------- 核验源 ----------


@router.get("/verifiers")
async def list_verifiers(session: AsyncSession = Depends(db.get_session)) -> list[dict]:
    """核验源列表：注册表里的顺序，每条的启用、模式、刷新间隔都是当前生效值。"""
    settings = await registry.settings_for(session)
    return [await _verifier_payload(session, setting) for setting in settings]


@router.put("/verifiers/{verifier_id}")
async def update_verifier(
    verifier_id: str,
    body: VerifierUpdate,
    request: Request,
    session: AsyncSession = Depends(db.get_session),
) -> dict:
    """启用/停用、改模式、改刷新间隔、改字段映射。

    硬约束（官方无接口不出网）由 registry.update_setting 判断，违反时 422。
    """
    try:
        setting = await registry.update_setting(
            session,
            verifier_id,
            enabled=body.enabled,
            mode=body.mode,
            refresh_interval_days=body.refresh_interval_days,
            column_map=body.column_map,
            base_url=body.base_url,
            updated_by=_user_name(request),
        )
    except KeyError:
        raise not_found("核验源", verifier_id) from None
    except registry.VerifierUpdateError as exc:
        raise invalid(str(exc)) from None
    await record(
        session,
        _user(request),
        "external.verifier_update",
        "verifier",
        verifier_id,
        None,
        {
            "enabled": setting.enabled,
            "mode": setting.mode,
            "refresh_interval_days": setting.refresh_interval_days,
            "column_map": setting.column_map,
        },
        ip=access.client_ip(request),
    )
    await session.commit()
    return await _verifier_payload(session, setting)


@router.post("/verifiers/{verifier_id}/dry-run")
async def dry_run_verifier(
    verifier_id: str,
    request: Request,
    subject: str = Query(..., min_length=1, max_length=200),
    session: AsyncSession = Depends(db.get_session),
) -> dict:
    """按当前配置查询一次：走完整的降级链，但演练不落外部事实、不派人工任务。

    可能出网的核验源仍受全局联网策略与白名单约束；出网查询由 _live_call 留痕。
    """
    setting = await registry.setting_for(session, verifier_id)
    if setting is None:
        raise not_found("核验源", verifier_id)
    policy_mode = await network.effective_mode(session, None)
    outcome = await verifiers.verify_pair(
        session,
        project_id="",
        bidder_id="",
        bidder_name=subject.strip(),
        setting=setting,
        policy_mode=policy_mode,
        dry_run=True,
        user=_user(request),
    )
    await session.commit()  # 出网查询的审计要落库；演练本身不写外部事实
    data = outcome.as_dict()
    message = str((outcome.facts or {}).get("notice") or "")
    if not message:
        message = "；".join(outcome.notes) or reasons.label_of(outcome.blocked_reason)
    return {
        **data,
        "message": message,
        "notes": list(outcome.notes),
        "egress": outcome.egress,
    }


@router.get("/verifiers/{verifier_id}/snapshots")
async def list_verifier_snapshots(
    verifier_id: str,
    session: AsyncSession = Depends(db.get_session),
) -> list[dict]:
    """某个核验源已导入的快照，按日期倒序。"""
    if registry.get_spec(verifier_id) is None:
        raise not_found("核验源", verifier_id)
    return [_snapshot_payload(info) for info in snapshot_store.list_snapshots(verifier_id)]


@router.post("/verifiers/{verifier_id}/snapshots", status_code=201)
async def import_verifier_snapshot(
    verifier_id: str,
    request: Request,
    file: UploadFile = File(...),
    snapshot_date: str = Form(...),
    session: AsyncSession = Depends(db.get_session),
) -> dict:
    """导入一份离线快照（JSON 或 CSV），存到 data/snapshots/{核验源}/{日期}.json。"""
    if registry.get_spec(verifier_id) is None:
        raise not_found("核验源", verifier_id)
    file_name = Path(file.filename or "").name[:255]
    data = await _read_limited(file, MAX_SNAPSHOT_BYTES, "快照文件")
    try:
        date = snapshot_store.validate_snapshot_date(snapshot_date)
        records = snapshot_store.parse_snapshot(file_name, data)
    except snapshot_store.SnapshotError as exc:
        raise invalid(str(exc)) from None
    info = snapshot_store.write_snapshot(verifier_id, date, records, source_file=file_name)
    await record(
        session,
        _user(request),
        "external.snapshot_import",
        "verifier",
        verifier_id,
        None,
        {"snapshot_date": info.snapshot_date, "count": info.count, "file_name": file_name},
        ip=access.client_ip(request),
    )
    await session.commit()
    return _snapshot_payload(info)


# ---------- 一键核验与进度 ----------


async def _run_job_quietly(job_id: str, bidder_ids: list[str] | None, verifier_ids: list[str] | None, user) -> None:
    """后台跑一键核验；失败原因由 jobs.run_job 写进任务行，这里只留日志。"""
    try:
        await jobs.run_job(job_id, bidder_ids=bidder_ids, verifier_ids=verifier_ids, user=user)
    except Exception:  # noqa: BLE001 - 任务行已标记失败，后台任务不能再把异常抛到事件循环
        log.exception("一键核验失败 job=%s", job_id)


@router.post("/verifications", status_code=202)
async def start_verification(
    body: VerificationStart,
    request: Request,
    session: AsyncSession = Depends(db.get_session),
) -> dict:
    """建一次一键核验任务并立即返回 job_id；真正的查询在后台逐条走降级链。"""
    await access.ensure_project(session, access.actor_of(request), body.project_id)
    try:
        job = await jobs.create_job(
            session,
            project_id=body.project_id,
            bidder_ids=body.bidder_ids,
            verifier_ids=body.verifier_ids,
            dry_run=body.dry_run,
            created_by=_user_name(request),
        )
    except KeyError:
        raise not_found("项目", body.project_id) from None
    await record(
        session,
        _user(request),
        "verification.create",
        "verification_job",
        job.id,
        None,
        {
            "project_id": job.project_id,
            "total": job.total,
            "dry_run": job.dry_run,
            "bidder_ids": body.bidder_ids,
            "verifier_ids": body.verifier_ids,
        },
        ip=access.client_ip(request),
    )
    await session.commit()
    task = asyncio.create_task(_run_job_quietly(job.id, body.bidder_ids, body.verifier_ids, _user(request)))
    _background.add(task)
    task.add_done_callback(_background.discard)
    return {"job_id": job.id, "status": job.status, "total": job.total, "dry_run": job.dry_run}


@router.get("/jobs/{job_id}")
async def get_verification_job(job_id: str, session: AsyncSession = Depends(db.get_session)) -> dict:
    """核验进度：状态、进度条数字、每条结果快照。"""
    detail = await jobs.job_detail(session, job_id)
    if detail is None:
        raise not_found("核验任务", job_id)
    # 结果快照由 jobs 模块产出；把前端 ExternalFact 里声明但快照没带的字段显式给 null
    for item in detail.get("results") or []:
        item.setdefault("id", item.get("fact_id"))
        item.setdefault("project_id", detail.get("project_id"))
        item.setdefault("job_id", detail.get("id"))
        item.setdefault("assistance_id", None)
    return detail


@router.get("/projects/{project_id}/external/facts")
async def project_external_facts(
    project_id: str,
    request: Request,
    verifier_id: str | None = None,
    bidder_id: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    session: AsyncSession = Depends(db.get_session),
) -> dict:
    """项目下已核验的事实：来源、查询时间、数据截至、当前层级。"""
    await access.ensure_project(session, access.actor_of(request), project_id)
    if await session.get(Project, project_id) is None:
        raise not_found("项目", project_id)
    result = await jobs.project_facts(
        session, project_id, verifier_id=verifier_id, bidder_id=bidder_id, page=page, page_size=page_size
    )
    items = result.get("items") or []
    # 事实表不存待补充事项编号：按“同项目、同核验源、同原因、且该投标人在受影响名单里”关联当前未处理项
    open_rows = list(
        (
            await session.execute(
                select(AssistanceRequest).where(
                    AssistanceRequest.project_id == project_id,
                    AssistanceRequest.status == assistance.STATUS_OPEN,
                )
            )
        ).scalars()
    )
    for item in items:
        item["assistance_id"] = None
        for row in open_rows:
            if row.verifier_id != item.get("verifier_id") or row.reason_code != item.get("blocked_reason"):
                continue
            if not row.subjects or item.get("bidder_id") in (row.subjects or []):
                item["assistance_id"] = row.id
                break
    return result


# ---------- 凭据 ----------


@router.get("/credentials")
async def list_credentials(
    verifier_id: str | None = None,
    session: AsyncSession = Depends(db.get_session),
) -> list[dict]:
    """凭据列表：只有掩码、有效期与状态，没有任何原文。"""
    specs = {spec.code: spec for spec in registry.load_specs()}
    rows = await credentials.list_for(session, verifier_id)
    out: list[dict] = []
    for row in rows:
        data = credentials.as_dict(row)
        spec = specs.get(row.verifier_id)
        data["verifier_name"] = spec.name if spec else row.verifier_id
        out.append(data)
    return out


@router.post("/credentials", status_code=201)
async def create_credential(
    body: CredentialCreate,
    request: Request,
    session: AsyncSession = Depends(db.get_session),
) -> dict:
    """新增凭据：原值只在这一步用一次，库里有密文与掩码，响应与日志都没有原文。"""
    spec = registry.get_spec(body.verifier_id)
    if spec is None:
        raise not_found("核验源", body.verifier_id)
    expires_at = body.expires_at
    if expires_at is not None and expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)  # 不带时区按 UTC 处理，与库里一致
    try:
        credential = await credentials.create(
            session,
            verifier_id=spec.code,
            label=body.label,
            secret=body.secret,
            expires_at=expires_at,
            created_by=_user_name(request),
            kind=body.kind,
            username=body.username,
        )
    except ValueError as exc:
        raise invalid(str(exc)) from None
    await record(
        session,
        _user(request),
        "credential.create",
        "credential",
        credential.id,
        None,
        {
            "verifier_id": credential.verifier_id,
            "label": credential.label,
            "masked": credential.masked,
            "expires_at": _iso(credential.expires_at),
        },
        ip=access.client_ip(request),
    )
    await session.commit()
    data = credentials.as_dict(credential)
    data["verifier_name"] = spec.name
    return data


@router.delete("/credentials/{credential_id}", status_code=204)
async def revoke_credential(
    credential_id: str,
    request: Request,
    session: AsyncSession = Depends(db.get_session),
) -> None:
    """吊销凭据：立即失效，记录保留可追溯。"""
    credential = await credentials.revoke(session, credential_id)
    if credential is None:
        raise not_found("凭据", credential_id)
    await record(
        session,
        _user(request),
        "credential.revoke",
        "credential",
        credential.id,
        {"verifier_id": credential.verifier_id, "revoked_at": None},
        {"verifier_id": credential.verifier_id, "revoked_at": _iso(credential.revoked_at)},
        ip=access.client_ip(request),
    )
    await session.commit()


# ---------- 刷新计划 ----------


@router.get("/refresh-plans")
async def list_refresh_plans(session: AsyncSession = Depends(db.get_session)) -> list[dict]:
    """自动更新计划。没有定时器：这里只是计划本身，run 为手动立即刷新。"""
    rows = list(
        (
            await session.execute(
                select(RefreshPlan).order_by(RefreshPlan.verifier_id, RefreshPlan.project_id, RefreshPlan.id)
            )
        ).scalars()
    )
    specs = {spec.code: spec for spec in registry.load_specs()}
    project_ids = [row.project_id for row in rows if row.project_id]
    names = (
        {
            pid: name
            for pid, name in (
                await session.execute(select(Project.id, Project.name).where(Project.id.in_(project_ids)))
            ).all()
        }
        if project_ids
        else {}
    )
    return [
        _plan_payload(
            row,
            specs[row.verifier_id].name if row.verifier_id in specs else row.verifier_id,
            names.get(row.project_id) if row.project_id else None,
        )
        for row in rows
    ]


@router.post("/refresh-plans", status_code=201)
async def create_refresh_plan(
    body: RefreshPlanCreate,
    request: Request,
    session: AsyncSession = Depends(db.get_session),
) -> dict:
    spec = registry.get_spec(body.verifier_id)
    if spec is None:
        raise not_found("核验源", body.verifier_id)
    project = None
    if body.project_id:
        project = await session.get(Project, body.project_id)
        if project is None:
            raise not_found("项目", body.project_id)
    now = now_utc()
    plan = RefreshPlan(
        verifier_id=spec.code,
        project_id=body.project_id,
        interval_days=body.interval_days,
        enabled=body.enabled,
        next_run_at=(now + timedelta(days=body.interval_days)) if body.enabled else None,
    )
    session.add(plan)
    await session.flush()
    await record(
        session,
        _user(request),
        "refresh_plan.create",
        "refresh_plan",
        plan.id,
        None,
        {
            "verifier_id": plan.verifier_id,
            "project_id": plan.project_id,
            "interval_days": plan.interval_days,
            "enabled": plan.enabled,
        },
        ip=access.client_ip(request),
    )
    await session.commit()
    return _plan_payload(plan, spec.name, project.name if project else None)


@router.put("/refresh-plans/{plan_id}")
async def update_refresh_plan(
    plan_id: str,
    body: RefreshPlanUpdate,
    request: Request,
    session: AsyncSession = Depends(db.get_session),
) -> dict:
    plan = await session.get(RefreshPlan, plan_id)
    if plan is None:
        raise not_found("刷新计划", plan_id)
    before = {"interval_days": plan.interval_days, "enabled": plan.enabled, "next_run_at": _iso(plan.next_run_at)}
    if body.interval_days is not None:
        plan.interval_days = body.interval_days
    if body.enabled is not None:
        plan.enabled = body.enabled
    plan.next_run_at = _next_run_at(plan, now_utc())
    await session.flush()
    await record(
        session,
        _user(request),
        "refresh_plan.update",
        "refresh_plan",
        plan.id,
        before,
        {"interval_days": plan.interval_days, "enabled": plan.enabled, "next_run_at": _iso(plan.next_run_at)},
        ip=access.client_ip(request),
    )
    await session.commit()
    spec = registry.get_spec(plan.verifier_id)
    project = await session.get(Project, plan.project_id) if plan.project_id else None
    return _plan_payload(plan, spec.name if spec else plan.verifier_id, project.name if project else None)


@router.delete("/refresh-plans/{plan_id}", status_code=204)
async def delete_refresh_plan(
    plan_id: str,
    request: Request,
    session: AsyncSession = Depends(db.get_session),
) -> Response:
    """删除一个刷新计划；已经跑过的执行记录一并删除，不留孤儿记录。"""
    plan = await session.get(RefreshPlan, plan_id)
    if plan is None:
        raise not_found("刷新计划", plan_id)
    before = {"verifier_id": plan.verifier_id, "project_id": plan.project_id, "interval_days": plan.interval_days}
    await session.execute(delete(RefreshRun).where(RefreshRun.plan_id == plan.id))
    await session.delete(plan)
    await record(session, _user(request), "refresh_plan.delete", "refresh_plan", plan_id, before, None, ip=access.client_ip(request))
    await session.commit()
    return Response(status_code=204)


@router.post("/refresh-plans/{plan_id}/run")
async def run_refresh_plan(
    plan_id: str,
    request: Request,
    session: AsyncSession = Depends(db.get_session),
) -> dict:
    """手动立即刷新一次：对计划覆盖的项目逐家投标人重新核验并落外部事实。

    没有定时器；这个接口就是当前能提供的全部“自动更新”能力。失败会如实写进执行记录。
    """
    plan = await session.get(RefreshPlan, plan_id)
    if plan is None:
        raise not_found("刷新计划", plan_id)
    setting = await registry.setting_for(session, plan.verifier_id)
    if setting is None:
        raise invalid(f"核验源已不在注册表里：{plan.verifier_id}")

    user = _user(request)
    now = now_utc()
    run = RefreshRun(plan_id=plan.id, status=RUN_RUNNING, started_at=now, stats={})
    session.add(run)
    await session.commit()  # 先落执行记录，跑的过程中进度接口能查到
    run_id = run.id

    stats: dict = {"trigger": "manual", "projects": 0, "pairs": 0, "blocked": 0, "needs_assistance": 0, "levels": {}}
    try:
        if plan.project_id:
            project_ids = [plan.project_id]
        else:
            project_ids = list((await session.execute(select(Project.id))).scalars())
        for project_id in project_ids:
            if await session.get(Project, project_id) is None:
                continue
            stats["projects"] += 1
            policy_mode = await network.effective_mode(session, project_id)
            bidders = list(
                (
                    await session.execute(
                        select(Bidder).where(Bidder.project_id == project_id).order_by(Bidder.created_at, Bidder.id)
                    )
                ).scalars()
            )
            outcomes = []
            for bidder in bidders:
                outcome = await verifiers.verify_pair(
                    session,
                    project_id=project_id,
                    bidder_id=bidder.id,
                    bidder_name=bidder.name,
                    setting=setting,
                    policy_mode=policy_mode,
                    now=now,
                    user=user,
                )
                outcomes.append(outcome)
                stats["pairs"] += 1
                levels = stats["levels"]
                levels[outcome.level] = levels.get(outcome.level, 0) + 1
                if outcome.blocked_reason:
                    stats["blocked"] += 1
                if outcome.needs_assistance:
                    stats["needs_assistance"] += 1
            mapping = await assistance.link_outcomes(session, project_id, outcomes, now)
            if mapping:
                stats["assistance_requests"] = stats.get("assistance_requests", 0) + len(mapping)
        run.status = RUN_SUCCEEDED
        run.finished_at = now_utc()
        run.stats = stats
        plan.last_run_at = now
        plan.next_run_at = _next_run_at(plan, now)
        await session.flush()
        await record(
            session,
            user,
            "refresh_plan.run",
            "refresh_plan",
            plan.id,
            None,
            {"run_id": run.id, "status": run.status, "stats": stats},
            ip=access.client_ip(request),
        )
        await session.commit()
    except Exception as exc:  # noqa: BLE001 - 执行失败要如实记为失败，接口不 500
        log.exception("刷新计划执行失败 plan=%s", plan_id)
        await session.rollback()
        run = await session.get(RefreshRun, run_id)
        plan = await session.get(RefreshPlan, plan_id)
        if run is not None:
            run.status = RUN_FAILED
            run.error = f"{type(exc).__name__}: {exc}"[:500]
            run.finished_at = now_utc()
            run.stats = stats
        if plan is not None:
            plan.last_run_at = now
            plan.next_run_at = _next_run_at(plan, now)
        await session.flush()
        await record(
            session,
            user,
            "refresh_plan.run",
            "refresh_plan",
            plan_id,
            None,
            {"run_id": run_id, "status": RUN_FAILED, "error": getattr(run, "error", None)},
            result="failed",
            ip=access.client_ip(request),
        )
        await session.commit()
    return _run_payload(run)


@router.get("/refresh-runs")
async def list_refresh_runs(
    plan_id: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    session: AsyncSession = Depends(db.get_session),
) -> dict:
    """刷新执行历史，按开始时间倒序。"""
    stmt = select(RefreshRun)
    if plan_id:
        stmt = stmt.where(RefreshRun.plan_id == plan_id)
    total = (await session.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = list(
        (
            await session.execute(
                stmt.order_by(RefreshRun.started_at.desc(), RefreshRun.id).offset((page - 1) * page_size).limit(page_size)
            )
        ).scalars()
    )
    return {"items": [_run_payload(row) for row in rows], "total": total, "page": page, "page_size": page_size}


# ---------- 联网策略 ----------


@router.get("/network/policy")
async def get_network_policy(session: AsyncSession = Depends(db.get_session)) -> dict:
    """全局联网策略；放宽申请还没确认时在 pending_approval 里如实给出。"""
    row = await network.global_policy(session)
    pending = await _pending_global_relax(session)
    await session.commit()  # 第一次访问会建默认的“受限”策略，落库后下次读到同一条
    data = network.as_dict(row)
    data["pending_approval"] = pending
    data["pending_approvals"] = [pending] if pending else []
    return data


@router.put("/network/policy")
async def update_network_policy(
    body: NetworkPolicyUpdate,
    request: Request,
    session: AsyncSession = Depends(db.get_session),
) -> dict:
    """改全局联网策略：收紧直接生效；放宽要第二人确认（平台组审批未交付时直接生效并说明）。"""
    try:
        outcome = await network.set_global(session, body.mode, _user(request), body.note or "")
    except ValueError as exc:
        raise invalid(str(exc)) from None
    await session.commit()
    row = await network.global_policy(session)
    pending = await _pending_global_relax(session)
    data = network.as_dict(row)
    data["pending_approval"] = pending
    data["pending_approvals"] = [pending] if pending else []
    data["applied"] = outcome.get("applied")
    data["approval_note"] = outcome.get("approval_note")
    return data


@router.get("/projects/{project_id}/network-policy")
async def get_project_network_policy(
    project_id: str,
    request: Request,
    session: AsyncSession = Depends(db.get_session),
) -> dict:
    """项目级联网策略：项目没单独设过就继承全局，inherited 标出这一点。"""
    await access.ensure_project(session, access.actor_of(request), project_id)
    project = await session.get(Project, project_id)
    if project is None:
        raise not_found("项目", project_id)
    row = await network.project_policy(session, project_id)
    global_row = await network.global_policy(session)
    await session.commit()
    mode = row.mode if row is not None else global_row.mode
    return {
        "id": row.id if row is not None else f"project:{project_id}",
        "scope": "project",
        "project_id": project_id,
        "mode": mode,
        "mode_name": network.mode_label(mode),
        "updated_at": _iso(row.updated_at) if row is not None else None,
        "updated_by": row.updated_by if row is not None else None,
        "pending_approval": None,
        "pending_approvals": [],
        "inherited": row is None,
    }


@router.put("/projects/{project_id}/network-policy")
async def update_project_network_policy(
    project_id: str,
    body: NetworkPolicyUpdate,
    request: Request,
    session: AsyncSession = Depends(db.get_session),
) -> dict:
    """改项目级策略：只能比全局更严，更宽会被业务层拒绝（422）。"""
    await access.ensure_project(session, access.actor_of(request), project_id)
    if await session.get(Project, project_id) is None:
        raise not_found("项目", project_id)
    try:
        outcome = await network.set_project(session, project_id, body.mode, _user(request), body.note or "")
    except ValueError as exc:
        raise invalid(str(exc)) from None
    await session.commit()
    row = await network.project_policy(session, project_id)
    global_row = await network.global_policy(session)
    mode = row.mode if row is not None else global_row.mode
    return {
        "id": row.id if row is not None else f"project:{project_id}",
        "scope": "project",
        "project_id": project_id,
        "mode": mode,
        "mode_name": network.mode_label(mode),
        "updated_at": _iso(row.updated_at) if row is not None else None,
        "updated_by": row.updated_by if row is not None else None,
        "pending_approval": None,
        "pending_approvals": [],
        "inherited": row is None,
        "applied": outcome.get("applied"),
        "approval_note": outcome.get("approval_note"),
    }


# ---------- 待补充事项（问题看板） ----------


@router.get("/assistance-requests")
async def list_assistance_requests(
    request: Request,
    status: str | None = None,
    project_id: str | None = None,
    sort: str = "impact",
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    session: AsyncSession = Depends(db.get_session),
) -> dict:
    """跨项目看板：默认按影响排序；operator/reviewer 只看自己参与的项目。"""
    actor = access.actor_of(request)
    if project_id:
        await access.ensure_project(session, actor, project_id)
    project_ids = await access.visible_project_ids(session, actor)
    data = await assistance.board(
        session,
        status=status,
        project_id=project_id,
        project_ids=None if project_id else project_ids,
        sort=sort,
        page=page,
        page_size=page_size,
    )
    specs = {spec.code: spec for spec in registry.load_specs()}
    for item in data.get("items") or []:
        spec = specs.get(item.get("verifier_id") or "")
        item["verifier_name"] = spec.name if spec else item.get("verifier_id")
        item["reason_label"] = item.get("reason_name")
    return data


@router.post("/assistance-requests/{request_id}/provide")
async def provide_assistance(
    request_id: str,
    body: AssistanceProvide,
    request: Request,
    session: AsyncSession = Depends(db.get_session),
) -> dict:
    """提供凭据或材料：凭据只存引用，处理后由人再发起重试。"""
    row = await assistance.get(session, request_id)
    if row is None:
        raise not_found("待补充事项", request_id)
    if body.credential_id and await session.get(Credential, body.credential_id) is None:
        raise not_found("凭据", body.credential_id)
    await assistance.provide(
        session, row, credential_id=body.credential_id, note=body.note or "", user=_user(request)
    )
    await session.commit()
    return await _assistance_payload(session, row)


@router.post("/assistance-requests/{request_id}/resolve")
async def resolve_assistance(
    request_id: str,
    body: AssistanceResolve,
    request: Request,
    session: AsyncSession = Depends(db.get_session),
) -> dict:
    """改用快照或转人工核验并标记已解决；具体切换由业务层写回核验源配置。"""
    row = await assistance.get(session, request_id)
    if row is None:
        raise not_found("待补充事项", request_id)
    try:
        await assistance.resolve(session, row, mode=body.action, note=body.note or "", user=_user(request))
    except ValueError as exc:
        raise invalid(str(exc)) from None
    await session.commit()
    return await _assistance_payload(session, row)


@router.post("/assistance-requests/{request_id}/dismiss")
async def dismiss_assistance(
    request_id: str,
    body: AssistanceDismiss,
    request: Request,
    session: AsyncSession = Depends(db.get_session),
) -> dict:
    """跳过并记为未核：受影响的事实一律标成未核，进报告的未核事项。"""
    row = await assistance.get(session, request_id)
    if row is None:
        raise not_found("待补充事项", request_id)
    await assistance.dismiss(session, row, note=body.note or "", user=_user(request))
    await session.commit()
    return await _assistance_payload(session, row)


# ---------- 通知 ----------


@router.get("/notifications")
async def list_notifications(
    request: Request,
    unread_only: bool = False,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    session: AsyncSession = Depends(db.get_session),
) -> dict:
    """当前用户的站内通知；user_id 为空的行是全员可见的。"""
    user = _user(request)
    return await notifications.list_notifications(
        session,
        user_id=getattr(user, "id", None),
        unread_only=unread_only,
        page=page,
        page_size=page_size,
    )


@router.post("/notifications/read")
async def mark_notifications_read(
    body: NotificationRead,
    request: Request,
    session: AsyncSession = Depends(db.get_session),
) -> dict:
    """标记已读：按编号列表，或 all=true 清空当前用户的未读。"""
    user = _user(request)
    updated = await notifications.mark_read(
        session,
        user_id=getattr(user, "id", None),
        ids=body.ids,
        everything=body.all,
    )
    await session.commit()
    return {"updated": updated}


@router.get("/notifications/channels")
async def list_notification_channels(session: AsyncSession = Depends(db.get_session)) -> list[dict]:
    """通知渠道：配置里的密钥类字段只回掩码；站内渠道始终存在且不可关闭。"""
    rows = await notifications.list_channels(session)
    await session.commit()  # 第一次访问会补建站内渠道
    return [_channel_payload(row) for row in rows]


@router.put("/notifications/channels/{channel_id}")
async def update_notification_channel(
    channel_id: str,
    body: NotificationChannelUpdate,
    request: Request,
    session: AsyncSession = Depends(db.get_session),
) -> dict:
    try:
        channel = await notifications.update_channel(
            session, channel_id, enabled=body.enabled, config=body.config, user=_user(request)
        )
    except KeyError:
        raise not_found("通知渠道", channel_id) from None
    except ValueError as exc:
        raise invalid(str(exc)) from None
    await session.commit()
    return _channel_payload(channel)


@router.post("/notifications/test")
async def test_notification_channel(
    body: NotificationTest,
    request: Request,
    session: AsyncSession = Depends(db.get_session),
) -> dict:
    """测试发送一次；站内渠道直接返回可用，不伪造业务事件。"""
    try:
        result = await notifications.send_test(session, body.channel_id, user=_user(request))
    except KeyError:
        raise not_found("通知渠道", body.channel_id) from None
    await session.commit()
    return result
