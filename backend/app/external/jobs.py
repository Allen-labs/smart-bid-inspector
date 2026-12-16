"""一键核验的编排：全部投标人 × 全部启用的核验源，逐条走降级链。

任务在库里建一行，进度接口按行读；每条结果都落到 external_facts（演练除外），
同时在任务行里留一份结果快照，进度接口不依赖事实表的最新状态。
"""

from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import db
from app.external import assistance, network, notifications, registry, relations, verifiers
from app.external.audit import record
from app.external.clock import now_utc
from app.external.models import LEVEL_LABEL, ExternalFact, VerificationJob
from app.models import Bidder, Project

log = logging.getLogger("inspector")

STATUS_QUEUED = "queued"
STATUS_RUNNING = "running"
STATUS_SUCCEEDED = "succeeded"
STATUS_FAILED = "failed"


async def create_job(
    session: AsyncSession,
    *,
    project_id: str,
    bidder_ids: list[str] | None = None,
    verifier_ids: list[str] | None = None,
    dry_run: bool = False,
    created_by: str | None = None,
    now: datetime | None = None,
) -> VerificationJob:
    """建一次核验任务。total 先按“投标人 × 核验源”估出来，真正跑的时候再校正。"""
    now = now or now_utc()
    if await session.get(Project, project_id) is None:
        raise KeyError(project_id)
    bidders = await _bidders(session, project_id, bidder_ids)
    settings = await _settings(session, verifier_ids)
    job = VerificationJob(
        project_id=project_id,
        status=STATUS_QUEUED,
        total=len(bidders) * len(settings),
        done=0,
        dry_run=dry_run,
        created_by=created_by,
        results=[],
    )
    session.add(job)
    await session.flush()
    return job


async def _bidders(session: AsyncSession, project_id: str, bidder_ids: list[str] | None) -> list[Bidder]:
    stmt = select(Bidder).where(Bidder.project_id == project_id).order_by(Bidder.created_at, Bidder.id)
    if bidder_ids:
        stmt = stmt.where(Bidder.id.in_(bidder_ids))
    return list((await session.execute(stmt)).scalars())


async def _settings(session: AsyncSession, verifier_ids: list[str] | None) -> list[registry.VerifierSetting]:
    """默认取全部启用的核验源；点名时按点名的来（点名的核验源已关闭也照跑，结果记为未核）。"""
    settings = await registry.settings_for(session)
    if verifier_ids:
        wanted = {str(item) for item in verifier_ids}
        return [item for item in settings if item.code in wanted]
    return [item for item in settings if item.enabled]


async def run_job(
    job_id: str,
    *,
    bidder_ids: list[str] | None = None,
    verifier_ids: list[str] | None = None,
    user=None,
    now: datetime | None = None,
) -> dict:
    """跑完一次核验任务。自己开数据库会话：既能在请求里等它跑完，也能放后台跑。"""
    now = now or now_utc()
    factory = db.session_factory()
    async with factory() as session:
        job = await session.get(VerificationJob, job_id)
        if job is None:
            raise KeyError(job_id)
        job.status = STATUS_RUNNING
        job.started_at = now
        await session.commit()
        outcomes: list[verifiers.PairOutcome] = []
        try:
            bidders = await _bidders(session, job.project_id, bidder_ids)
            settings = await _settings(session, verifier_ids)
            job.total = len(bidders) * len(settings)
            policy_mode = await network.effective_mode(session, job.project_id)
            for setting in settings:
                for bidder in bidders:
                    outcome = await verifiers.verify_pair(
                        session,
                        project_id=job.project_id,
                        bidder_id=bidder.id,
                        bidder_name=bidder.name,
                        setting=setting,
                        policy_mode=policy_mode,
                        now=now,
                        dry_run=job.dry_run,
                        job_id=job.id,
                        user=user,
                    )
                    outcomes.append(outcome)
                    job.done = len(outcomes)
                    job.results = [item.as_dict() for item in outcomes]
                    await session.commit()
            mapping = await assistance.link_outcomes(session, job.project_id, outcomes, now)
            if mapping:
                job.results = [item.as_dict() for item in outcomes]
            job.status = STATUS_SUCCEEDED
            job.finished_at = now_utc()
            await session.commit()
            await record(
                session,
                user,
                "verification.run",
                "verification_job",
                job.id,
                None,
                {
                    "project_id": job.project_id,
                    "total": job.total,
                    "dry_run": job.dry_run,
                    "blocked": len(mapping),
                },
            )
            await session.commit()
            if mapping:
                await notifications.notify(
                    "verification.blocked",
                    {
                        "title": f"有 {len(mapping)} 项外部核验受阻",
                        "body": "核验受阻：打开问题看板查看卡在哪、需要什么、有哪些替代方案。",
                        "link": "/external/board",
                        "project_id": job.project_id,
                        "object_type": "verification_job",
                        "object_id": job.id,
                    },
                    session=session,
                )
                await session.commit()
        except Exception as exc:  # noqa: BLE001 - 任务失败要如实写进任务行，接口不 500
            log.exception("一键核验失败 job=%s", job_id)
            await session.rollback()
            job = await session.get(VerificationJob, job_id)
            if job is not None:
                job.status = STATUS_FAILED
                job.error = f"{type(exc).__name__}: {exc}"[:500]
                job.finished_at = now_utc()
                await session.commit()
            raise
        return job_detail_dict(job)


def job_detail_dict(job: VerificationJob) -> dict:
    return {
        "id": job.id,
        "project_id": job.project_id,
        "status": job.status,
        "total": job.total,
        "done": job.done,
        "dry_run": job.dry_run,
        "results": list(job.results or []),
        "error": job.error,
        "started_at": job.started_at.isoformat() if job.started_at else None,
        "finished_at": job.finished_at.isoformat() if job.finished_at else None,
    }


async def job_detail(session: AsyncSession, job_id: str) -> dict | None:
    job = await session.get(VerificationJob, job_id)
    return job_detail_dict(job) if job is not None else None


async def project_facts(
    session: AsyncSession,
    project_id: str,
    *,
    verifier_id: str | None = None,
    bidder_id: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict:
    """项目下已有的外部事实（缓存结果）：每条都带来源、查询时间、数据截至、当前层级。"""
    # 列表仍展示真实未核/受阻记录，但演示事实与评级入口使用同一个数据库过滤条件。
    stmt = relations.non_demo_facts_query(project_id)
    if verifier_id:
        stmt = stmt.where(ExternalFact.verifier_id == verifier_id)
    if bidder_id:
        stmt = stmt.where(ExternalFact.bidder_id == bidder_id)
    total = (await session.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = [
        row
        for row in (
            await session.execute(
                stmt.order_by(ExternalFact.queried_at.desc(), ExternalFact.id).offset((page - 1) * page_size).limit(page_size)
            )
        ).scalars()
        if not relations.is_demo_fact(row)
    ]
    bidder_ids = list({row.bidder_id for row in rows})
    names = {}
    if bidder_ids:
        names = {
            bid: name
            for bid, name in (await session.execute(select(Bidder.id, Bidder.name).where(Bidder.id.in_(bidder_ids)))).all()
        }
    specs = {spec.code: spec for spec in registry.load_specs()}
    from app.external import reasons

    return {
        "items": [
            {
                "id": row.id,
                "project_id": row.project_id,
                "bidder_id": row.bidder_id,
                "bidder_name": names.get(row.bidder_id),
                "verifier_id": row.verifier_id,
                "verifier_name": specs[row.verifier_id].name if row.verifier_id in specs else row.verifier_id,
                "level": row.level,
                "level_name": LEVEL_LABEL.get(row.level, row.level),
                "source": row.source,
                "queried_at": row.queried_at.isoformat() if row.queried_at else None,
                "data_as_of": row.data_as_of,
                "facts": row.facts or {},
                "blocked_reason": row.blocked_reason,
                "blocked_reason_name": reasons.label_of(row.blocked_reason),
                "job_id": row.job_id,
            }
            for row in rows
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
    }
