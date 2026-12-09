"""审查运行：按步骤执行，把过程与线索写进库里。

一次运行对应一个后台任务。步骤、线索、汇总都落库，页面刷新或进程重启后仍能看到完整过程。
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from sqlalchemy import select, update

from app.core import db
from app.core.config import get_settings
from app.inspection import mid, pre, self_check
from app.inspection import policy as policy_module
from app.inspection.common import Draft, Loaded
from app.inspection.recorder import Recorder, RunCancelled
from app.llm.client import first_provider
from app.models import Bidder, Document, Finding, Project, Run, RunStep

log = logging.getLogger("inspector")

CANCEL_MESSAGE = "已被用户取消：已完成的步骤保留，没有写入线索。"
INTERRUPTED_MESSAGE = "服务重启时这次运行被中断，没有跑完。可以点“重新运行”再跑一次。"

# 本进程里正在执行与被请求取消的运行。只对当前进程有效；重启后由 mark_interrupted 收尾。
ACTIVE: set[str] = set()
CANCELLED: set[str] = set()


def request_cancel(run_id: str) -> bool:
    """请求取消。返回 True 表示运行还在本进程里跑，会在下一个检查点停下；
    返回 False 表示本进程没有这次运行（例如服务重启过），由调用方直接把它标成已取消。"""
    if run_id not in ACTIVE:
        return False
    CANCELLED.add(run_id)
    return True


def _should_cancel(run_id: str) -> bool:
    return run_id in CANCELLED


async def mark_interrupted() -> int:
    """启动时收尾：上次进程被强杀或退出时没跑完的运行，如实标成失败，不留在“运行中”。"""
    factory = db.session_factory()
    async with factory() as session:
        result = await session.execute(
            update(Run)
            .where(Run.status.in_(["queued", "running"]))
            .values(status="failed", error=INTERRUPTED_MESSAGE, finished_at=datetime.now(UTC))
            .returning(Run.id)
        )
        stuck = list(result.scalars())
        if stuck:
            await session.execute(
                update(RunStep)
                .where(RunStep.run_id.in_(stuck), RunStep.status == "running")
                .values(status="skipped", detail={"说明": "服务重启，这一步没有跑完"}, finished_at=datetime.now(UTC))
            )
        await session.commit()
        return len(stuck)


def _loaded(document: Document, bidders: dict[str, str]) -> Loaded:
    return Loaded(
        document_id=document.id,
        file_name=document.file_name,
        title=document.title,
        role=document.role,
        path=get_settings().data_dir / document.storage_path,
        bidder_id=document.bidder_id,
        bidder_name=bidders.get(document.bidder_id or ""),
    )


async def execute_run(run_id: str) -> None:
    factory = db.session_factory()
    ACTIVE.add(run_id)
    CANCELLED.discard(run_id)
    recorder: Recorder | None = None
    try:
        async with factory() as session:
            run = await session.get(Run, run_id)
            if run is None:
                return
            # 竞态：用户在后台任务启动前就点了“取消”，状态已是 cancelled。
            # 这里若无条件改回 running，用户看到的“已取消”会自己跑完。
            if run.status == "cancelled":
                ACTIVE.discard(run_id)
                return
            project_id, stage = run.project_id, run.stage
            # 项目级开关：关掉模型研判时只跑规则，报告里注明“未送模型”
            project_row = await session.get(Project, project_id)
            model_on = bool(getattr(project_row, "model_judgement_enabled", True))
            documents = list(
                (await session.execute(select(Document).where(Document.project_id == project_id))).scalars()
            )
            bidders = {
                b.id: b.name
                for b in (await session.execute(select(Bidder).where(Bidder.project_id == project_id))).scalars()
            }
            run.status = "running"
            run.started_at = datetime.now(UTC)
            await session.commit()

        loaded = [_loaded(document, bidders) for document in documents]
        recorder = Recorder(factory, run_id, _should_cancel)
        if stage == "pre":
            drafts, summary = await pre.inspect_pre(
                [d for d in loaded if d.role == "tender"], recorder, first_provider()
            )
        else:
            # 分析策略：哪些线索送模型、送几条、判断的稳定程度。没配置过时用默认值。
            active_policy = policy_module.DEFAULT
            try:
                async with factory() as policy_session:
                    active_policy = await policy_module.load(policy_session)
            except Exception:  # noqa: BLE001 - 读不到策略不拦分析，按默认值执行
                log.warning("读取分析策略失败，按默认策略执行")
            drafts, summary = await mid.inspect_mid(
                [d for d in loaded if d.role == "bid"],
                [d for d in loaded if d.role == "tender"],
                [d for d in loaded if d.role == "platform"],
                recorder,
                first_provider() if model_on else None,
                [d for d in loaded if d.role == "evaluation"],
                policy=active_policy,
                temperature=active_policy.temperature,
            )

        # 输出前自查：核对每条线索能否回到原件、跨投标人是否列齐双方出处、
        # 线索数与摘要是否一致。自查不过不阻断（线索可能仍成立），但结论必须如实带上问题。
        check_step = await recorder.start("self_check", "输出前自查")
        page_counts = {
            document.id: int(getattr(document, "page_count", 0) or 0) for document in documents
        }
        report = self_check.check(drafts, page_counts, summary)
        summary["self_check"] = report.as_dict()
        await recorder.finish(
            check_step,
            {
                "核对线索": report.checked,
                "问题": len(report.issues),
                "问题明细": [issue.as_dict() for issue in report.issues[:20]],
            },
            status="done" if not report.issues else "failed",
        )

        async with factory() as session:
            for draft in drafts:
                session.add(_finding(run_id, project_id, stage, draft))
            parsed_ids = {doc.document_id: doc.parsed is not None for doc in loaded}
            loaded_by_id = {doc.document_id: doc for doc in loaded}
            for document in documents:
                row = await session.get(Document, document.id)
                if row is None or document.role == "platform":
                    continue
                if document.role == "evaluation":
                    # 评标打分表不走统一解析器，由打分分析模块单独读取（读取失败记在 Loaded.error，
                    # 见 mid.inspect_mid）；document 是数据库行，没有 error 属性，也不能用 doc.parsed
                    # 判断——评标资料不进统一解析，parsed 一律是 None，会把已分析的表标成“解析失败”。
                    source = loaded_by_id.get(document.id)
                    row.parse_status = "failed" if (source is not None and source.error) else "parsed"
                    continue
                row.parse_status = "parsed" if parsed_ids.get(document.id) else "failed"
            run = await session.get(Run, run_id)
            if run is not None:
                # 摘要里带 error 说明这次什么都没查成（例如投标文件全部解析失败）。
                # 不能记 succeeded：那是前端按钮状态、重跑判断、通知触发的唯一依据，
                # 记成功会让用户看到“已完成、0 条线索”，以为真的查过了。
                failure = str(summary.get("error") or "").strip()
                run.status = "failed" if failure else "succeeded"
                if failure:
                    run.error = failure
                run.mode = str(summary.get("mode", "rule"))
                run.mode_reason = summary.get("mode_reason")
                run.summary = summary
                run.finished_at = datetime.now(UTC)
            await session.commit()
    except RunCancelled:
        # 用户取消：当前步骤标成跳过，这次运行记为已取消，不写线索
        if recorder is not None:
            await recorder.abort("用户取消")
        async with factory() as session:
            run = await session.get(Run, run_id)
            if run is not None:
                run.status = "cancelled"
                run.error = CANCEL_MESSAGE
                run.finished_at = datetime.now(UTC)
                await session.commit()
    except Exception as exc:  # noqa: BLE001 - 运行失败要落库，不能让后台任务静默消失
        log.exception("审查运行失败 run=%s", run_id)
        if recorder is not None:
            await recorder.abort(f"运行失败：{type(exc).__name__}")
        async with factory() as session:
            run = await session.get(Run, run_id)
            if run is not None:
                run.status = "failed"
                run.error = f"{type(exc).__name__}: {exc}"[:300]
                run.finished_at = datetime.now(UTC)
                await session.commit()
    finally:
        ACTIVE.discard(run_id)
        CANCELLED.discard(run_id)


def _finding(run_id: str, project_id: str, stage: str, draft: Draft) -> Finding:
    return Finding(
        run_id=run_id,
        project_id=project_id,
        stage=stage,
        rule_id=draft.rule_id,
        category=draft.category,
        category_name=draft.category_name,
        title=draft.title,
        grade=draft.grade,
        confidence=draft.confidence,
        fact=draft.fact,
        reason=draft.reason,
        other_explanations=draft.other_explanations,
        suggestion=draft.suggestion,
        basis=draft.basis,
        judged_by=draft.judged_by,
        evidence=[item.as_dict() for item in draft.evidence],
        document_id=draft.document_id,
        bidder_id=draft.bidder_id,
        rule_strength=draft.rule_strength,
        model_grade=draft.model_grade,
        model_confidence=draft.model_confidence,
        model_reason=draft.model_reason,
        citation_passed=draft.citation_passed,
        citation_note=draft.citation_note,
        fusion_decision=draft.fusion_decision,
    )
