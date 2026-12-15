"""总览指挥台与智能体研判记录：跨项目看全局。

两个只读接口。数字都从库里的项目、运行与线索里算出来，当前用户看不到的项目不进任何统计；
能力状态（模型配没配、检索通不通）问的是真实配置，不是写死的一句话。
"""

from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.utils import counts_by
from app.auth.access import project_ids_for
from app.core import db
from app.external import websearch
from app.industries import industry_name
from app.inspection.rules import load_mid_config, load_pre_rules
from app.kb.models import KBDocument
from app.llm import client
from app.models import Bidder, Document, Finding, Project, Run, RunStep

router = APIRouter(tags=["workbench"])

GRADES = ("重点核查", "疑似异常", "一般关注", "暂无法评级", "未发现异常")
# 标前七项特征，与招标文件规则的七个类别一一对应
PRE_CATEGORIES = {
    "A1": "设置市场壁垒",
    "A2": "限定行业范围",
    "A3": "排斥中小企业",
    "A4": "限定企业形式",
    "A5": "指定特定对象",
    "A6": "无关评审标准",
    "A7": "其他不合理限制",
}
OPINIONS = ("支持", "推翻", "存疑")
STAGE_NAME = {"pre": "招标文件体检", "mid": "投标文件分析"}
ACTIVE = ("queued", "running")
ACTIVITY_DAYS = 7
RECENT_RUNS = 8
TOP_RULES = 5
MAX_JUDGED_ROWS = 400


def _coverage(run: Run) -> list[dict]:
    rows = (run.summary or {}).get("coverage")
    return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []


def _rating(run: Run) -> str | None:
    value = (run.summary or {}).get("rating")
    return value if isinstance(value, str) and value else None


async def _latest_runs(session: AsyncSession, visible: list[str] | None, stage: str = "mid") -> list[Run]:
    """每个项目最近一次完成的某一阶段的分析（默认投标文件分析），按完成时间倒序。"""
    order = (Run.finished_at.desc().nullslast(), Run.created_at.desc(), Run.id.desc())
    ranked = select(
        Run.id, func.row_number().over(partition_by=Run.project_id, order_by=order).label("rn")
    ).where(Run.stage == stage, Run.status == "succeeded")
    if visible is not None:
        ranked = ranked.where(Run.project_id.in_(visible or [""]))
    window = ranked.subquery()
    ids = (await session.execute(select(window.c.id).where(window.c.rn == 1))).scalars().all()
    runs = list((await session.execute(select(Run).where(Run.id.in_(ids)))).scalars())
    return sorted(runs, key=lambda run: (run.finished_at or run.created_at, run.id), reverse=True)


async def _run_findings(session: AsyncSession, run_ids: list[str]) -> dict[str, list[Finding]]:
    if not run_ids:
        return {}
    rows = await session.execute(select(Finding).where(Finding.run_id.in_(run_ids), Finding.channel == "finding"))
    grouped: dict[str, list[Finding]] = {}
    for finding in rows.scalars():
        grouped.setdefault(finding.run_id, []).append(finding)
    return grouped


async def _project_names(session: AsyncSession, ids: list[str]) -> dict[str, str]:
    if not ids:
        return {}
    return dict((await session.execute(select(Project.id, Project.name).where(Project.id.in_(ids)))).all())


def _activity(steps: list[tuple[RunStep, dict, str, str]]) -> dict:
    """近几天智能体做了多少事：从每一步留下的调用记录里数出来。"""
    runs: set[str] = set()
    with_model: set[str] = set()
    synthesised: set[str] = set()
    calls = 0
    retrievals = 0
    for step, summary, mode, run_id in steps:
        runs.add(run_id)
        if mode == "rule+model":
            with_model.add(run_id)
        if _synthesised_run(summary):
            synthesised.add(run_id)
        for event in (step.detail or {}).get("events") or []:
            if not isinstance(event, dict):
                continue
            if event.get("kind") == "llm_call" and event.get("status") != "skipped":
                calls += 1
            elif event.get("kind") in ("retrieve", "tool_call"):
                retrievals += 1
    return {
        "runs": len(runs),
        "runs_with_model": len(with_model),
        "synthesised": len(synthesised),
        "model_calls": calls,
        "retrievals": retrievals,
    }


def _synthesised_run(summary: dict) -> bool:
    judgement = summary.get("judgement") if isinstance(summary, dict) else None
    return isinstance(judgement, dict) and judgement.get("available") is True


@router.get("/overview")
async def overview(request: Request, session: AsyncSession = Depends(db.get_session)) -> dict:
    """总览：风险分布、标前与标中的特征命中、正在分析什么、还有什么待办。"""
    visible = await project_ids_for(session, getattr(request.state, "user", None))
    scope = () if visible is None else (Project.id.in_(visible or [""]),)
    run_scope = () if visible is None else (Run.project_id.in_(visible or [""]),)

    projects = list((await session.execute(select(Project).where(*scope).order_by(Project.created_at.desc()))).scalars())
    project_ids = [project.id for project in projects]
    documents = await counts_by(session, Document.project_id, project_ids)
    bidders = await counts_by(session, Bidder.project_id, project_ids)
    latest = await _latest_runs(session, visible)
    latest_by_project = {run.project_id: run for run in latest}
    by_run = await _run_findings(session, [run.id for run in latest])
    # 标前：每个项目最近一次招标文件分析
    pre_latest = await _latest_runs(session, visible, "pre")
    pre_by_project = {run.project_id: run for run in pre_latest}
    pre_by_run = await _run_findings(session, [run.id for run in pre_latest])
    active = list((await session.execute(select(Run).where(Run.status.in_(ACTIVE), *run_scope).order_by(Run.created_at))).scalars())

    # 项目一行：状态按“在跑 → 没分析过 → 有待复核 → 已完成”推
    active_by_project = {run.project_id: run for run in active}
    rows = []
    for project in projects:
        run = latest_by_project.get(project.id)
        findings = by_run.get(run.id, []) if run else []
        pre_run = pre_by_project.get(project.id)
        pending = sum(1 for finding in findings if finding.review_status == "pending")
        gaps = [str(item.get("name") or item.get("category")) for item in _coverage(run) if item.get("status") != "已核"] if run else []
        if project.id in active_by_project:
            status = "running"
        elif run is None:
            status = "preparing"
        else:
            status = "reviewing" if pending else "done"
        rows.append(
            {
                "id": project.id,
                "name": project.name,
                "industry": project.industry,
                "industry_name": industry_name(project.industry),
                "jurisdiction": project.jurisdiction,
                "group_name": project.group_name,
                "owner_id": project.owner_id,
                "status": status,
                "grade": _rating(run) if run else None,
                "clue_count": len(findings),
                "pending_count": pending,
                "gaps": gaps,
                "analysis_count": 0,
                "last_analysis_at": (run.finished_at or run.created_at).isoformat() if run else None,
                "bidder_count": bidders.get(project.id, 0),
                "document_count": documents.get(project.id, 0),
                # 标前：招标文件分析的结论与问题条款数
                "pre_grade": _rating(pre_run) if pre_run else None,
                "pre_finding_count": len(pre_by_run.get(pre_run.id, [])) if pre_run else 0,
                # 各特征类别的命中线索数：总览的项目与特征矩阵按它上色
                "trait_counts": dict(Counter(finding.category_name for finding in findings if finding.category_name)),
            }
        )
    if rows:
        totals = dict(
            (
                await session.execute(
                    select(Run.project_id, func.count()).where(Run.project_id.in_(project_ids)).group_by(Run.project_id)
                )
            ).all()
        )
        for row in rows:
            row["analysis_count"] = int(totals.get(row["id"], 0))

    # 风险分布：每个项目最近一次分析的等级各算一次
    grades = Counter(_rating(run) for run in latest if _rating(run))
    # 哪几类线索最多：按每个项目最近一次分析的已查范围汇总
    hits: Counter = Counter()
    unchecked: Counter = Counter()
    for run in latest:
        for item in _coverage(run):
            key = str(item.get("category") or "")
            if not key:
                continue
            hits[key] += int(item.get("findings") or 0)
            if item.get("status") != "已核":
                unchecked[key] += 1
    # 还没有做过投标文件分析的项目，每一类都算没分析
    not_analysed = len(projects) - len(latest)
    categories = sorted(
        (
            {
                "key": key,
                "name": next((str(item.get("name")) for run in latest for item in _coverage(run) if item.get("category") == key), key),
                "hits": count,
                "unanalysed_projects": unchecked[key] + not_analysed,
            }
            for key, count in hits.items()
        ),
        key=lambda item: (-item["hits"], item["key"]),
    )

    # 标前七项特征：按每个项目最近一次招标文件分析的问题条款汇总
    pre_hits = Counter(finding.category for findings in pre_by_run.values() for finding in findings)
    pre_categories = [
        {"key": key, "name": name, "hits": pre_hits[key], "unanalysed_projects": len(projects) - len(pre_latest)}
        for key, name in PRE_CATEGORIES.items()
    ]

    rules = Counter(finding.rule_id for findings in by_run.values() for finding in findings)
    titles = {finding.rule_id: finding.title for findings in by_run.values() for finding in findings}
    top_rules = [{"rule_id": rule_id, "title": titles[rule_id], "count": count} for rule_id, count in rules.most_common(TOP_RULES)]

    # 正在分析：走到第几步
    steps_by_run: dict[str, list[RunStep]] = {}
    if active:
        for step in (await session.execute(select(RunStep).where(RunStep.run_id.in_([run.id for run in active])).order_by(RunStep.seq))).scalars():
            steps_by_run.setdefault(step.run_id, []).append(step)
    names = await _project_names(session, sorted({run.project_id for run in active}))
    now = datetime.now(UTC)
    running = [
        {
            "run_id": run.id,
            "project_id": run.project_id,
            "project_name": names.get(run.project_id, ""),
            "stage": run.stage,
            "stage_name": STAGE_NAME.get(run.stage, run.stage),
            "started_at": run.started_at.isoformat() if run.started_at else None,
            "done": sum(1 for step in steps_by_run.get(run.id, []) if step.status == "done"),
            "total": await _expected_steps(session, run.stage),
            "step_name": next((step.name for step in reversed(steps_by_run.get(run.id, [])) if step.status == "running"), None)
            or (steps_by_run[run.id][-1].name if steps_by_run.get(run.id) else ""),
            "elapsed": int((now - run.started_at).total_seconds()) if run.started_at else 0,
        }
        for run in active
    ]

    # 最近完成
    recent_runs = list(
        (
            await session.execute(
                select(Run)
                .where(Run.status == "succeeded", *run_scope)
                .order_by(Run.finished_at.desc().nullslast(), Run.created_at.desc())
                .limit(RECENT_RUNS)
            )
        ).scalars()
    )
    recent_findings = await _run_findings(session, [run.id for run in recent_runs])
    recent_names = await _project_names(session, sorted({run.project_id for run in recent_runs}))
    recent = [
        {
            "run_id": run.id,
            "project_id": run.project_id,
            "project_name": recent_names.get(run.project_id, ""),
            "stage": run.stage,
            "stage_name": STAGE_NAME.get(run.stage, run.stage),
            "grade": _rating(run),
            "mode": run.mode,
            "with_model": run.mode == "rule+model",
            "synthesised": _synthesised_run(run.summary or {}),
            "clue_count": len(recent_findings.get(run.id, [])),
            "finished_at": (run.finished_at or run.created_at).isoformat(),
        }
        for run in recent_runs
    ]

    pending_total = sum(row["pending_count"] for row in rows)
    no_materials = sum(1 for row in rows if row["document_count"] == 0 and row["status"] != "running")
    unanalysed = sum(1 for row in rows if row["status"] == "preparing")
    missing = sum(1 for row in rows if row["gaps"])
    todo = [
        {"key": "review", "label": "待复核线索", "value": pending_total, "to": "/projects?status=reviewing"},
        {"key": "unanalysed", "label": "未分析的项目", "value": unanalysed, "to": "/projects?status=preparing"},
        {"key": "missing", "label": "有待补数据的项目", "value": missing, "to": "/retrieval"},
        {"key": "materials", "label": "未上传材料的项目", "value": no_materials, "to": "/projects?status=preparing"},
    ]
    todo = [item for item in todo if item["value"]]

    # 智能体近几天的活动
    since = datetime.now(UTC) - timedelta(days=ACTIVITY_DAYS)
    steps = (
        await session.execute(
            select(RunStep, Run.summary, Run.mode, Run.id).join(Run, Run.id == RunStep.run_id).where(Run.created_at >= since, *run_scope)
        )
    ).all()
    model_status = client.status()
    search = await websearch.status(session)

    return {
        "generated_at": now.isoformat(),
        "metrics": [
            {"key": "projects", "label": "项目", "value": len(rows), "how": "当前账号可见的全部项目", "to": "/projects"},
            {"key": "analysed", "label": "已分析", "value": len(latest), "how": "完成过投标文件分析的项目", "to": "/projects"},
            {"key": "clues", "label": "线索", "value": sum(row["clue_count"] for row in rows), "how": "各项目最近一次分析的线索，不含已排除", "to": None},
            {"key": "pending", "label": "待复核", "value": pending_total, "how": "还没有复核结论的线索", "to": "/projects?status=reviewing"},
            {"key": "running", "label": "分析中", "value": len(active), "how": "正在进行的分析", "to": None},
        ],
        "grades": [{"grade": grade, "count": grades[grade]} for grade in GRADES],
        "categories": categories,
        "pre_categories": pre_categories,
        "top_rules": top_rules,
        "running": running,
        "recent": recent,
        "todo": todo,
        "projects": rows,
        "agent": {
            "period_days": ACTIVITY_DAYS,
            **_activity(steps),
            "model_configured": bool(model_status["configured"]),
            "model": model_status.get("model"),
            "model_label": _model_label(),
            "web_search_available": bool(search["available"]),
        },
    }


async def _expected_steps(session: AsyncSession, stage: str) -> int | None:
    """一次这种阶段的分析一般有多少步：取最近完成的同阶段运行里步数最多的一次。
    还没有完成的运行时为空，界面只说已完成几步，不编一个总数。"""
    rows = (
        await session.execute(
            select(RunStep.run_id, func.count(RunStep.id))
            .join(Run, Run.id == RunStep.run_id)
            .where(Run.stage == stage, Run.status == "succeed")
            .group_by(RunStep.run_id)
            .order_by(func.max(Run.started_at).desc())
            .limit(20)
        )
    ).all()
    return max((int(count) for _run_id, count in rows), default=None)


def _model_label() -> str | None:
    """模型配置组的人读名称（如“DeepSeek 官方”）；读不到配置时为空。"""
    try:
        from app.llm import settings as llm_settings

        return str(llm_settings.describe().get("label") or "") or None
    except Exception:  # noqa: BLE001 - 只是显示用的名称，读不到就不显示
        return None


def _opinion(stance: str | None) -> str | None:
    """模型给的态度 → 界面的说法：支持 / 推翻 / 存疑。没有态度就是没送模型。"""
    if not stance:
        return None
    return {"支持": "支持", "削弱": "推翻"}.get(stance, "存疑")


@router.get("/assistant/judgements")
async def judgements(
    request: Request,
    opinion: str | None = Query(None, description="只看一种意见：支持 / 推翻 / 存疑"),
    limit: int = Query(60, ge=1, le=200),
    session: AsyncSession = Depends(db.get_session),
) -> dict:
    """智能体研判记录：模型对哪些线索给过意见、给了什么、最终等级怎么定的。没有送过模型的不出现。"""
    visible = await project_ids_for(session, getattr(request.state, "user", None))
    scope = () if visible is None else (Finding.project_id.in_(visible or [""]),)
    rows = list(
        (
            await session.execute(
                select(Finding)
                .where(Finding.model_grade.is_not(None), *scope)
                .order_by(Finding.created_at.desc(), Finding.id.desc())
                .limit(MAX_JUDGED_ROWS)
            )
        ).scalars()
    )
    counts = Counter(_opinion(finding.model_grade) for finding in rows)
    manual = sum(1 for finding in rows if finding.channel == "needs_human")
    names = await _project_names(session, sorted({finding.project_id for finding in rows}))

    def record(finding: Finding) -> dict:
        return {
            "id": finding.id,
            "at": finding.created_at.isoformat(),
            "project_id": finding.project_id,
            "project_name": names.get(finding.project_id, ""),
            "run_id": finding.run_id,
            "stage": finding.stage,
            "stage_name": STAGE_NAME.get(finding.stage, finding.stage),
            "rule_id": finding.rule_id,
            "title": finding.title,
            "category": finding.category,
            "category_name": finding.category_name,
            "rule_strength": finding.rule_strength,
            "model_opinion": _opinion(finding.model_grade),
            "model_confidence": finding.model_confidence,
            "final_grade": finding.grade,
            "reason": finding.model_reason or "",
            "decision": finding.fusion_decision or "",
            "consistent": finding.channel != "needs_human" and finding.citation_passed is not False,
            "review_status": finding.review_status,
        }

    wanted = opinion if opinion in OPINIONS else None
    records = [record(finding) for finding in rows if wanted is None or _opinion(finding.model_grade) == wanted][:limit]

    pre = load_pre_rules()
    mid = load_mid_config().rules
    kb = (await session.execute(select(func.count()).select_from(KBDocument).where(KBDocument.status == "published"))).scalar_one()
    search = await websearch.status(session)
    model_status = client.status()
    model_ready = bool(model_status["configured"]) and not model_status["circuit_paused"]
    layers = [
        {
            "key": "offline",
            "name": "规则库与知识库",
            "description": "不用模型也能跑的部分：规则比对与依据检索",
            "status": "available",
            "detail": f"招标文件规则 {len(pre)} 条、投标文件规则 {len(mid)} 条，知识库已发布 {kb} 篇",
        },
        {
            "key": "model",
            "name": "模型研判",
            "description": "逐条判断线索有没有别的解释，再把线索讲成结论",
            "status": "available" if model_ready else "unavailable",
            "detail": f"已接通 {model_status['model']}" if model_ready else ("模型连续失败，已暂停调用" if model_status["circuit_paused"] else "未配置模型服务，分析只执行规则比对"),
        },
        {
            "key": "retrieval",
            "name": "全网检索",
            "description": "公开网页里补查中标记录与股权关系",
            "status": "available" if search["available"] else "unavailable",
            "detail": "；".join(f"{item['name']}：{item['reason']}" for item in search["backends"] if not item["enabled"])
            or "检索源可用",
        },
    ]
    return {
        "stats": {
            "total": len(rows),
            "supported": counts["支持"],
            "overruled": counts["推翻"],
            "doubtful": counts["存疑"],
            "manual": manual,
        },
        "records": records,
        "layers": layers,
        "boundary": {
            "can": [
                "读项目线索、材料清单与它们对应的原文位置",
                "检索知识库里已发布的法规、规则与案例",
                "查规则编号对应的条款与适用范围",
                "看投标人之间的实体关系与历史投标",
                "联网检索公开网页、读取网页正文（检索源可用时）",
            ],
            "cannot": ["不修改线索、等级与复核结论", "不发起或取消分析", "不写入任何业务数据", "不下法律结论，结论要回到原件由人复核"],
        },
    }
