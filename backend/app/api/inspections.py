"""审查运行、线索复核、审查过程事件与导出；取消与重新运行；关联图谱；响应对照。"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from urllib.parse import quote

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request
from fastapi.responses import Response, StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.utils import guard_finding, guard_project, guard_run
from app.audit.service import record
from app.auth import service as auth_service
from app.auth.permissions import FINDING_REGRADE
from app.core import db
from app.core.errors import AppError, conflict, invalid, not_found
from app.inspection import graph as graph_module
from app.inspection import issues as issues_module
from app.inspection import matrix as matrix_module
from app.inspection import report
from app.inspection import trace as trace_module
from app.inspection.engine import INTERRUPTED_MESSAGE, execute_run, request_cancel
from app.models import Bidder, Document, Finding, FindingReview, Project, Run, RunStep
from app.schemas.inspection import (
    STAGE_GRADES,
    FindingOut,
    ReviewCreate,
    ReviewOut,
    RunBrief,
    RunCreate,
    RunOut,
    StepOut,
)

router = APIRouter(tags=["inspections"])


async def _history_rows(session: AsyncSession, finding_ids: list[str]) -> list[FindingReview]:
    """一批线索的全部复核历史，按时间倒序（同一条毫秒内多次复核时按编号倒序）。"""
    if not finding_ids:
        return []
    return list(
        (
            await session.execute(
                select(FindingReview)
                .where(FindingReview.finding_id.in_(finding_ids))
                .order_by(FindingReview.created_at.desc(), FindingReview.id.desc())
            )
        ).scalars()
    )


async def _histories(session: AsyncSession, finding_ids: list[str]) -> dict[str, list[ReviewOut]]:
    grouped: dict[str, list[ReviewOut]] = {}
    for row in await _history_rows(session, finding_ids):
        grouped.setdefault(row.finding_id, []).append(ReviewOut.model_validate(row, from_attributes=True))
    return grouped


def _finding_out(finding: Finding, history: list[ReviewOut]) -> FindingOut:
    return FindingOut.model_validate(finding, from_attributes=True).model_copy(update={"review_history": history})


def _current_user(request: Request) -> auth_service.CurrentUser | None:
    return getattr(request.state, "user", None)


@router.get("/runs/{run_id}/process")
async def run_process(run: Run = Depends(guard_run), session: AsyncSession = Depends(db.get_session)) -> dict:
    run_id = run.id
    """审查过程：运行信息、每一步的输入输出摘要、逐次模型调用明细。

    明细只存摘要（条款前若干字、模型等级、耗时、引文是否逐字通过），不存原文与密钥。
    """
    steps = list(
        (await session.execute(select(RunStep).where(RunStep.run_id == run_id).order_by(RunStep.seq))).scalars()
    )
    events: list[dict] = []
    for step in steps:
        detail = step.detail or {}
        calls = detail.get("调用明细") or detail.get("calls") or []
        for index, call in enumerate(calls, start=1):
            events.append(
                {
                    "seq": step.seq,
                    "kind": "model",
                    "title": step.name,
                    "summary": "",
                    "at": step.started_at,
                    "duration_ms": call.get("耗时毫秒"),
                    "model": detail.get("模型"),
                    "has_payload": True,
                    "call_index": index,
                    "call": call,
                }
            )
    return {
        "run_id": run.id,
        "stage": run.stage,
        "status": run.status,
        "mode": run.mode,
        "mode_reason": run.mode_reason,
        "created_at": run.created_at,
        "started_at": run.started_at,
        "finished_at": run.finished_at,
        "steps": [StepOut.model_validate(step, from_attributes=True).model_dump() for step in steps],
        "events": events,
        "event_count": len(events),
    }


@router.get("/runs/{run_id}/trace")
async def run_trace(run: Run = Depends(guard_run), session: AsyncSession = Depends(db.get_session)) -> dict:
    """全链路追踪：材料、规则比对、企业关联、智能研判、知识检索、人工复核，以及每条线索的证据。

    回答“这个结论是怎么来的”。只读，内容都是已经落库的步骤、事件与线索，不另算一套。
    """
    return await trace_module.build(session, run)


@router.get("/runs/{run_id}/excluded")
async def run_excluded(run: Run = Depends(guard_run), session: AsyncSession = Depends(db.get_session)) -> list[FindingOut]:
    """排除日志：被规则命中、但经研判判定不报的条款。用于回答“为什么这几条没报”。"""
    run_id = run.id
    rows = list(
        (
            await session.execute(
                select(Finding).where(Finding.run_id == run_id, Finding.channel == "excluded")
            )
        ).scalars()
    )
    histories = await _histories(session, [row.id for row in rows])
    return [_finding_out(row, histories.get(row.id, [])) for row in rows]


async def _briefs(session: AsyncSession, runs: list[Run]) -> list[RunBrief]:
    if not runs:
        return []
    counts = dict(
        (
            await session.execute(
                select(Finding.run_id, func.count())
                .where(Finding.run_id.in_([r.id for r in runs]))
                .group_by(Finding.run_id)
            )
        ).all()
    )
    return [
        RunBrief.model_validate(run, from_attributes=True).model_copy(update={"finding_count": counts.get(run.id, 0)})
        for run in runs
    ]


async def _require_run(session: AsyncSession, run_id: str) -> Run:
    run = await session.get(Run, run_id)
    if run is None:
        raise not_found("审查运行", run_id)
    return run


async def _create_run(session: AsyncSession, background: BackgroundTasks, project_id: str, stage: str) -> RunBrief:
    # 对项目行加锁：两个并发请求都通过"没有运行"检查、各插一条 queued 是真实竞态，
    # 会造成同一项目同时跑两次审查、线索重复。锁住项目行后第二个请求会看到第一条。
    await session.execute(select(Project.id).where(Project.id == project_id).with_for_update())
    running = (
        (await session.execute(select(Run).where(Run.project_id == project_id, Run.status.in_(["queued", "running"]))))
        .scalars()
        .first()
    )
    if running is not None:
        raise conflict("该项目已有审查在运行", detail=f"运行编号 {running.id}")

    roles = dict(
        (
            await session.execute(
                select(Document.role, func.count()).where(Document.project_id == project_id).group_by(Document.role)
            )
        ).all()
    )
    if stage == "pre" and not roles.get("tender"):
        raise invalid("招标文件分析需要先上传招标资料", detail="在“招标资料”区上传招标文件后再开始")
    if stage == "mid" and not roles.get("bid"):
        # 只有一家投标文件也允许发起：mid 会给“暂无法评级”，只做信息提取，不做跨主体判断
        raise invalid(
            "至少需要一份投标文件；只有一家时只做信息提取，不做跨主体判断",
            detail="先登记投标人并上传该家的投标文件",
        )

    run = Run(project_id=project_id, stage=stage, status="queued")
    session.add(run)
    await session.flush()
    await record(session, None, "run.start", "run", run.id, after={"project_id": project_id, "stage": stage})
    await session.commit()
    background.add_task(execute_run, run.id)
    return (await _briefs(session, [run]))[0]


@router.post("/projects/{project_id}/runs", response_model=RunBrief, status_code=201)
async def start_run(
    body: RunCreate,
    background: BackgroundTasks,
    project: Project = Depends(guard_project),
    session: AsyncSession = Depends(db.get_session),
) -> RunBrief:
    return await _create_run(session, background, project.id, body.stage)


@router.get("/projects/{project_id}/runs", response_model=list[RunBrief])
async def list_runs(project: Project = Depends(guard_project), session: AsyncSession = Depends(db.get_session)) -> list[RunBrief]:
    project_id = project.id
    if await session.get(Project, project_id) is None:
        raise not_found("项目", project_id)
    runs = list(
        (
            await session.execute(select(Run).where(Run.project_id == project_id).order_by(Run.created_at.desc()))
        ).scalars()
    )
    return await _briefs(session, runs)


@router.get("/runs/{run_id}", response_model=RunOut)
async def get_run(run: Run = Depends(guard_run), session: AsyncSession = Depends(db.get_session)) -> RunOut:
    run_id = run.id
    steps = list(
        (await session.execute(select(RunStep).where(RunStep.run_id == run_id).order_by(RunStep.seq))).scalars()
    )
    findings = list((await session.execute(select(Finding).where(Finding.run_id == run_id))).scalars())
    histories = await _histories(session, [finding.id for finding in findings])
    brief = (await _briefs(session, [run]))[0]
    return RunOut(
        **brief.model_dump(),
        steps=[StepOut.model_validate(step, from_attributes=True) for step in steps],
        findings=[_finding_out(finding, histories.get(finding.id, [])) for finding in findings],
        issues=issues_module.build(run, run.summary or {}, steps),
    )


@router.get("/runs/{run_id}/graph")
async def run_graph(run: Run = Depends(guard_run), session: AsyncSession = Depends(db.get_session)) -> dict:
    """关联图谱：节点是投标人，边是两家之间的线索，每条边带线索编号。标前运行返回空图。"""
    run_id = run.id
    if run.stage != "mid":
        return {"nodes": [], "edges": []}
    findings = list((await session.execute(select(Finding).where(Finding.run_id == run_id))).scalars())
    bidders = dict(
        (await session.execute(select(Bidder.name, Bidder.id).where(Bidder.project_id == run.project_id))).all()
    )
    return graph_module.build(findings, bidders)


@router.post("/runs/{run_id}/cancel", response_model=RunBrief)
async def cancel_run(
    request: Request,
    run: Run = Depends(guard_run),
    session: AsyncSession = Depends(db.get_session),
) -> RunBrief:
    """取消运行。还在跑的会在下一个检查点停下；服务重启后残留的“运行中”在这里直接收尾。"""
    run_id = run.id
    if run.status not in {"queued", "running"}:
        raise conflict("这次运行已经结束，不能再取消", detail=f"当前状态：{run.status}")
    before = {"status": run.status}
    if not request_cancel(run_id):
        run.status = "cancelled"
        run.error = INTERRUPTED_MESSAGE
        run.finished_at = datetime.now(UTC)
        await session.execute(
            RunStep.__table__.update()
            .where(RunStep.run_id == run_id, RunStep.status == "running")
            .values(status="skipped", detail={"说明": "运行被中断，这一步没有跑完"}, finished_at=run.finished_at)
        )
    # 取消是审计敏感动作：谁、什么时候、取消了哪次审查，要能查到
    await record(
        session,
        _current_user(request),
        "run.cancel",
        "run",
        run_id,
        before=before,
        ip=request.client.host if request.client else None,
    )
    await session.commit()
    if run.status == "cancelled":
        await session.refresh(run)
    return (await _briefs(session, [run]))[0]


@router.post("/runs/{run_id}/retry", response_model=RunBrief, status_code=201)
async def retry_run(
    background: BackgroundTasks,
    original: Run = Depends(guard_run),
    session: AsyncSession = Depends(db.get_session),
) -> RunBrief:
    """用同一项目、同一阶段重新跑一次；原来的记录保留，方便对照。"""
    return await _create_run(session, background, original.project_id, original.stage)


@router.get("/projects/{project_id}/matrix")
async def response_matrix(
    project: Project = Depends(guard_project),
    bidder: str = Query(..., description="投标人编号"),
    limit: int = Query(matrix_module.DEFAULT_LIMIT, ge=1, le=matrix_module.MAX_LIMIT),
) -> dict:
    project_id = project.id
    """响应对照：招标要求与这家投标人的投标响应逐条对照。解析在调用时做，大文件要等几秒。"""
    return await matrix_module.build(project_id, bidder, limit)


@router.get("/runs/{run_id}/events")
async def run_events(request: Request, run: Run = Depends(guard_run)) -> StreamingResponse:
    """过程事件：每 0.5 秒比对一次，有变化就推一条；运行结束即关闭。"""
    run_id = run.id

    async def stream():
        last = None
        while not await request.is_disconnected():
            # session_factory 是 async_sessionmaker，要先调用再进上下文；
            # 少一层括号会让每条连接一打开就报 TypeError，浏览器只好一直重连。
            async with db.session_factory()() as session:
                run = await session.get(Run, run_id)
                if run is None:
                    break
                steps = list(
                    (
                        await session.execute(select(RunStep).where(RunStep.run_id == run_id).order_by(RunStep.seq))
                    ).scalars()
                )
                payload = {
                    "status": run.status,
                    "error": run.error,
                    "steps": [
                        {"seq": s.seq, "key": s.key, "name": s.name, "status": s.status, "detail": s.detail}
                        for s in steps
                    ],
                }
            if payload != last:
                yield f"event: progress\ndata: {json.dumps(payload, ensure_ascii=False, default=str)}\n\n"
                last = payload
            # cancelled 也是终态：漏了它，用户点取消后浏览器会永远保持这个长连接，
            # 每 0.5 秒查一次库，页面按钮也一直转圈。
            if payload["status"] in {"succeeded", "failed", "cancelled"}:
                break
            await asyncio.sleep(0.5)

    return StreamingResponse(
        stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    )


@router.post("/findings/{finding_id}/review", response_model=FindingOut)
async def review_finding(
    body: ReviewCreate,
    request: Request,
    finding: Finding = Depends(guard_finding),
    session: AsyncSession = Depends(db.get_session),
) -> FindingOut:
    """采纳、驳回或改判。每次都往 finding_reviews 追加一条，再刷新线索上的“最近一次”快照。

    改判（regrade）额外要求 finding.regrade 权限点：权限表里 review 与 regrade 是“任一即可”，
    但把重点核查降档是审计系统里最敏感的动作，不能只凭 review 权限单人完成。
    """
    if body.action == "regrade":
        current = _current_user(request)
        if current is not None and not current.has(FINDING_REGRADE):
            raise AppError(
                "AUTH_FORBIDDEN",
                "没有改判权限",
                status=403,
                detail="改判需要「改判线索等级」权限；仅有复核权限时可以采纳或驳回。",
            )
    note = body.note.strip()
    if body.action in {"reject", "regrade"} and not note:
        raise invalid("驳回与改判必须填写理由", detail="写清为什么不采纳这条线索，便于复核与追溯")

    # 审计要记“改之前是什么”，必须在修改前取
    before_state = {"grade": finding.grade, "review_status": finding.review_status}
    new_grade: str | None = None
    if body.action == "regrade":
        allowed = STAGE_GRADES.get(finding.stage, ())
        choices = "、".join(allowed) or "无"
        new_grade = (body.new_grade or "").strip()
        if not new_grade:
            raise invalid("改判必须给出新的等级", detail=f"该阶段可选等级：{choices}")
        if new_grade not in allowed:
            raise invalid("改判后的等级不在该阶段的允许范围内", detail=f"该阶段可选等级：{choices}")

    # 复核人一律取当前登录用户：以前允许请求体指定 reviewer，
    # 任何人都能把“张某把重点核查降为一般关注”写成别人的名字，审计链因此可伪造。
    current = _current_user(request)
    reviewer = (current.display_name if current else "") or (current.username if current else "") or "未记录"
    session.add(
        FindingReview(
            finding_id=finding.id,
            action=body.action,
            old_grade=finding.grade,
            new_grade=new_grade,
            note=note,
            reviewer=reviewer,
        )
    )
    # 改判后线索仍然成立，只是等级变了；驳回才是不采纳
    finding.review_status = "rejected" if body.action == "reject" else "accepted"
    finding.review_note = note
    finding.reviewer = reviewer
    finding.reviewed_at = datetime.now(UTC)
    if new_grade:
        finding.grade = new_grade
    await session.flush()
    # 复核（尤其改判）是审计产品里最敏感的动作，必须留痕：谁、改了什么、为什么
    await record(
        session,
        current,
        "finding.review",
        "finding",
        finding.id,
        before=before_state,
        after={
            "action": body.action,
            "grade": finding.grade,
            "review_status": finding.review_status,
            "note": note,
            "reviewer": reviewer,
        },
        ip=request.client.host if request.client else None,
    )
    await session.commit()
    return _finding_out(finding, (await _histories(session, [finding.id])).get(finding.id, []))


@router.get("/runs/{run_id}/report")
async def export_report(
    run: Run = Depends(guard_run),
    format: str = Query("docx", pattern="^(docx|xlsx|json|pdf)$"),
    session: AsyncSession = Depends(db.get_session),
) -> Response:
    # 所有格式共用同一道门禁，并且必须早于任何报告生成器：未完成的数据不能伪装成正式文件。
    if run.status != "succeeded":
        raise conflict("只有审查成功的运行才能导出报告", detail=f"当前状态：{run.status}")
    run_id = run.id
    project = await session.get(Project, run.project_id)
    steps = list(
        (await session.execute(select(RunStep).where(RunStep.run_id == run_id).order_by(RunStep.seq))).scalars()
    )
    findings = list((await session.execute(select(Finding).where(Finding.run_id == run_id))).scalars())
    reviews = await _history_rows(session, [finding.id for finding in findings])
    stem = f"{project.name if project else '项目'}-{'招标文件' if run.stage == 'pre' else '投标文件'}风险分析报告"
    encoded = quote(stem)

    if format == "json":
        body = json.dumps(
            report.build_json(project, run, findings, steps, reviews), ensure_ascii=False, indent=2, default=str
        )
        return Response(
            body,
            media_type="application/json",
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{encoded}.json"},
        )
    if format == "xlsx":
        data = report.build_xlsx(project, run, findings, steps, reviews)
        media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    elif format == "pdf":
        from app.inspection import report_pdf

        data = report_pdf.build_pdf(project, run, findings, steps, reviews)
        media = "application/pdf"
    else:
        data = report.build_docx(project, run, findings, steps, reviews)
        media = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    return Response(
        data, media_type=media, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{encoded}.{format}"}
    )
