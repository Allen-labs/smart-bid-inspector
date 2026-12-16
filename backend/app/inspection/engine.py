"""审查运行：按步骤执行，把过程与线索写进库里。

一次运行对应一个后台任务。步骤、线索、汇总都落库，页面刷新或进程重启后仍能看到完整过程。
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from sqlalchemy import select, update

from app.core import db
from app.core.config import get_settings
from app.external import network as network_policy
from app.inspection import external_clues, mid, pre, self_check, synthesis
from app.inspection import policy as policy_module
from app.inspection import rule_templates as template_service
from app.inspection.common import Draft, Loaded
from app.inspection.recorder import Recorder, RunCancelled
from app.inspection.tools import ToolRunner
from app.knowledge.rules import rule_states
from app.llm.client import first_provider
from app.models import Bidder, Document, Finding, Project, RuleTemplate, Run, RunStep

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


def _latest_versions(documents: list[Document]) -> list[Document]:
    """同一份材料的多个版本只留最新一版；不同材料全部保留。

    “同一份”不能只看 角色 + 投标人 + 标题：没传标题时后端会填一个默认名（如“评标资料”），
    两份不同的评标表会撞成同一个标题。只有在**标题相同且文件名也相同**时，才认为是同一份材料的
    不同版本——重新上传答疑版、更正版时标题与文件名本来就该一致；文件名不同就是两份材料。
    """
    latest: dict[tuple[str, str, str, str], Document] = {}
    for document in documents:
        key = (document.role, document.bidder_id or "", document.title, document.file_name)
        current = latest.get(key)
        # 先比版本号，版本号相同再比上传时间：版本号是用户明确指定的“第几版”，
        # 上传时间可能因为补传、迁移而顺序错乱，不能拿它推翻版本号
        if current is None or (document.version, document.created_at) > (current.version, current.created_at):
            latest[key] = document
    keep = {document.id for document in latest.values()}
    return [document for document in documents if document.id in keep]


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
            project_row = await session.get(Project, project_id)
            # 四个开关在运行开始时冻结。运行中再改设置只影响下一次，不回写本次或历史摘要。
            rule_on = bool(getattr(project_row, "rule_analysis_enabled", True))
            model_on = bool(getattr(project_row, "model_judgement_enabled", True))
            knowledge_on = bool(getattr(project_row, "knowledge_recall_enabled", True))
            network_mode = await network_policy.effective_mode(session, project_id)
            network_on = network_mode != network_policy.NET_OFFLINE
            switches = {
                "rule_analysis_enabled": rule_on,
                "model_judgement_enabled": model_on,
                "knowledge_recall_enabled": knowledge_on,
                "network_enabled": network_on,
            }
            if not rule_on and model_on:
                message = "规则分析已关闭，不能单独开启模型研判；请先开启规则分析或关闭模型研判"
                now = datetime.now(UTC)
                run.status = "failed"
                run.error = message
                run.mode_reason = message
                run.summary = {"error": message, "switches": switches, "network_mode": network_mode}
                run.started_at = now
                run.finished_at = now
                await session.commit()
                return
            # 同一份材料可能有多版（答疑、更正后重新上传）：分析只用每一类的最新一版。
            # 旧版留在库里可以回看，但不参与这一次比对，否则同一份文件的两个版本会被当成两份材料。
            documents = _latest_versions(
                list((await session.execute(select(Document).where(Document.project_id == project_id))).scalars())
            )
            bidders = {
                b.id: b.name
                for b in (await session.execute(select(Bidder).where(Bidder.project_id == project_id))).scalars()
            }
            run.status = "running"
            run.started_at = datetime.now(UTC)
            # 即使后续步骤失败或被取消，这次运行实际采用的开关也有据可查。
            run.summary = {"switches": switches, "network_mode": network_mode}
            await session.commit()

        loaded = [_loaded(document, bidders) for document in documents]
        recorder = Recorder(factory, run_id, _should_cancel)
        # 这一次运行的只读工具：检索已发布的法规、取招标文件条款的上下文。标前、标中、项目级研判共用，
        # 所以预算、缓存与调用留痕都是同一份。模型据此能查到知识库里已发布的依据，而不是只凭规则包里的一行字。
        runner_kwargs = {
            "session_factory": factory,
            "domain": getattr(project_row, "industry", None),
            "project_id": project_id,
        }
        try:
            # 新版 ToolRunner 必须显式收到 False，模型的 search_regulation 工具也随项目开关关闭。
            runner = ToolRunner(**runner_kwargs, knowledge_enabled=knowledge_on)
        except TypeError as exc:
            # 合并窗口内旧版还没有该 dataclass 字段；保留构造兼容，并写入同名属性供新版方法读取。
            if "knowledge_enabled" not in str(exc):
                raise
            runner = ToolRunner(**runner_kwargs)
            runner.knowledge_enabled = knowledge_on
        # 规则库里的启停与强度：这一次分析照此执行。读不到就按规则包的默认设置走，不拦分析。
        # 不按项目行业筛：规则条目都登记在领域包名下，项目上的行业只用于项目知识检索，两者不是一回事
        rule_state: dict[str, dict] = {}
        try:
            async with factory() as rule_session:
                rule_state = await rule_states(rule_session)
        except Exception as exc:  # noqa: BLE001 - 规则库读不出来不影响分析，按规则包默认值执行
            log.warning("读取规则库的启停与强度失败，按规则包默认设置分析：%s: %s", type(exc).__name__, str(exc)[:160])
        # 项目加载的规则模板：在标准规则状态之上覆盖，只影响本项目的新运行。
        try:
            async with factory() as tpl_session:
                tpl_project = await tpl_session.get(Project, project_id)
                tpl_id = getattr(tpl_project, "rule_template_id", None) if tpl_project is not None else None
                if tpl_id:
                    tpl = await tpl_session.get(RuleTemplate, tpl_id)
                    if tpl is not None:
                        rule_state = template_service.merge_rule_state(rule_state, tpl.rules or {})
        except Exception as exc:  # noqa: BLE001 - 模板读取失败不拦分析
            log.warning("读取规则模板失败，按规则库状态执行：%s: %s", type(exc).__name__, str(exc)[:160])
        if not rule_on:
            # 关闭规则且关闭模型是合法的“本次不自动分析”：不偷偷退回规则，也不把空结果写成未发现异常。
            drafts = []
            summary = {
                "mode": "rule",
                "mode_reason": "规则分析已关闭，本次未执行自动规则分析",
                "files": len(loaded),
                "parsed": 0,
                "findings": 0,
                "grades": {},
                "rating": "暂无法评级",
                "rating_reason": "规则分析已关闭，本次没有自动分析结果。",
                "coverage": [],
                "notes": ["规则分析已关闭；如需自动分析，请在项目设置中开启后重新运行。"],
            }
        elif stage == "pre":
            drafts, summary = await pre.inspect_pre(
                [d for d in loaded if d.role == "tender"],
                recorder,
                first_provider() if model_on else None,
                runner,
                rule_state,
            )
        else:
            # 分析策略：哪些线索送模型、送几条、判断的稳定程度。没配置过时用默认值。
            active_policy = policy_module.DEFAULT
            try:
                async with factory() as policy_session:
                    active_policy = await policy_module.load(policy_session)
            except Exception:  # noqa: BLE001 - 读不到策略不拦分析，按默认值执行
                log.warning("读取分析策略失败，按默认策略执行")
            # 企业登记信息与历史投标记录有没有，决定“供应商关联关系”“陪标”两类是已核还是未核
            try:
                async with factory() as fact_session:
                    external = await external_clues.fact_coverage(fact_session, project_id)
            except Exception as exc:  # noqa: BLE001 - 读不到外部事实不拦分析，按“未核”处理
                log.warning("读取外部事实失败：%s: %s", type(exc).__name__, str(exc)[:160])
                external = {}

            async def extra(doc_drafts: list[Draft]) -> tuple[list[Draft], dict[str, int]]:
                async with factory() as fact_session:
                    return await external_clues.external_drafts(fact_session, project_id, bidders, doc_drafts)

            drafts, summary = await mid.inspect_mid(
                [d for d in loaded if d.role == "bid"],
                [d for d in loaded if d.role == "tender"],
                [d for d in loaded if d.role == "platform"],
                recorder,
                first_provider() if model_on else None,
                [d for d in loaded if d.role == "evaluation"],
                policy=active_policy,
                temperature=active_policy.temperature,
                extra_drafts=extra,
                external=external,
                tools=runner,
                rule_state=rule_state,
            )

        if rule_on and not model_on:
            summary["mode_reason"] = "项目已关闭模型研判，本次逐条复核与项目归纳均未调用模型"
        # 运行摘要只保存开始时的快照，领域包返回的同名字段也不能覆盖它。
        summary["switches"] = dict(switches)
        summary["network_mode"] = network_mode

        # 输出前自查：核对每条线索能否回到原件、跨投标人是否列齐双方出处、
        # 线索数与摘要是否一致。自查不过不阻断（线索可能仍成立），但结论必须如实带上问题。
        check_step = await recorder.start("self_check", "输出前自查")
        page_counts = {
            document.id: int(getattr(document, "page_count", 0) or 0) for document in documents
        }
        # 外部事实来的线索，证据指向企业信息快照之类的来源，不在材料清单里；自查要认得它们
        page_counts.update({str(key): 0 for key in (summary.get("evidence_sources") or {})})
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

        # 规则命中后的确定性知识召回：按线索的法规依据 / 类别名检索已发布法规原文。
        # 这一步不依赖模型是否愿意调用工具——只要规则出了线索，就主动去库里找对应法条，
        # 把命中的条文与出处记进摘要和追踪；检索失败只记跳过，不拦分析。
        knowledge_step = await recorder.start("knowledge", "知识检索（按规则依据召回）")
        knowledge_hits: list[dict] = []
        queries: list[str] = []
        if not knowledge_on:
            summary["knowledge"] = {
                "enabled": False,
                "queries": [],
                "hit_queries": 0,
                "note": "项目已关闭知识召回，本次未检索法规知识",
            }
            await recorder.finish(knowledge_step, {"说明": "项目已关闭知识召回"}, status="skipped")
        else:
            try:
                from app.knowledge.recall import recall as knowledge_recall

                for draft in drafts:
                    query = (draft.basis or draft.category_name or draft.title or "").strip()
                    if query and query not in queries:
                        queries.append(query)
                # 同一类线索通常共享法规依据：去重后最多查 12 条，避免把一次分析变成大批量检索
                queries = queries[:12]
                async with factory() as knowledge_session:
                    for query in queries:
                        try:
                            rows = await knowledge_recall(
                                knowledge_session,
                                query,
                                collections=["regulation"],
                                project_id=project_id,
                                top_k=3,
                                exact_basis=True,
                            )
                        except Exception:  # noqa: BLE001 - 单条查询失败不影响其余
                            rows = []
                        items = [
                            {
                                "title": row.get("title"),
                                "clause_no": row.get("clause_no"),
                                "score": row.get("score"),
                                "text": str(row.get("text") or "")[:200],
                            }
                            for row in (rows or [])[:3]
                        ]
                        knowledge_hits.append({"query": query[:120], "items": items})
                        await recorder.event(
                            {
                                "kind": "retrieve",
                                "title": "知识检索",
                                "summary": (
                                    f"「{query[:40]}」命中 {len(items)} 条法规原文"
                                    if items
                                    else f"「{query[:40]}」未命中已发布法规"
                                ),
                                "status": "ok" if items else "skipped",
                                "tool": "knowledge.recall",
                            }
                        )
                hit_count = sum(1 for hit in knowledge_hits if hit["items"])
                summary["knowledge"] = {"enabled": True, "queries": knowledge_hits, "hit_queries": hit_count}
                await recorder.finish(
                    knowledge_step,
                    {"查询": len(queries), "命中查询": hit_count, "线索数": len(drafts)},
                    status="done",
                )
            except Exception as exc:  # noqa: BLE001 - 知识检索不可用不能影响已得出的规则结论
                log.warning("规则命中后的知识召回失败：%s: %s", type(exc).__name__, str(exc)[:160])
                summary["knowledge"] = {
                    "enabled": True,
                    "queries": knowledge_hits,
                    "hit_queries": 0,
                    "note": f"知识检索不可用：{type(exc).__name__}",
                }
                await recorder.finish(knowledge_step, {"说明": f"知识检索不可用：{type(exc).__name__}"}, status="skipped")

        # 公开信息补证：项目允许联网且检索源可用时，按投标人名称做一次公开检索。
        # 检索结果只作未核实线索写入摘要与追踪，不进入评分与定级；没有检索源或策略离线时如实记为跳过。
        web_step = await recorder.start("web_supplement", "公开信息补证（全网检索）")
        web_results: list[dict] = []
        try:
            from app.external import websearch

            if stage != "mid":
                await recorder.finish(web_step, {"说明": "招标文件分析不涉及投标人公开检索"}, status="skipped")
            elif not network_on:
                # 离线项目连公开检索状态探测都不做，确保整个补证阶段零公开请求。
                summary["web_supplement"] = {
                    "note": "项目联网策略为离线，本次未发起任何公开网页请求",
                    "bidders": [],
                }
                await recorder.finish(web_step, {"说明": "项目为离线策略，跳过公开网页检索"}, status="skipped")
            else:
                web_note = ""
                async with factory() as web_session:
                    web_available = bool((await websearch.status(web_session)).get("available"))
                if not web_available:
                    web_note = "未配置可用的公开检索源或联网网关关闭，本次未做公开信息补证"
                else:
                    for bidder_name in list(bidders.values())[:5]:
                        async with factory() as web_session:
                            outcome = await websearch.web_search(
                                bidder_name, session=web_session, project_id=project_id, count=5
                            )
                        hits = [
                            {
                                "title": str(hit.title or "")[:120],
                                "url": str(hit.url or "")[:300],
                                "snippet": str(hit.snippet or "")[:200],
                                "backend": outcome.backend,
                            }
                            for hit in outcome.hits[:5]
                        ]
                        web_results.append({"bidder": bidder_name, "ok": bool(outcome.ok), "hits": hits, "error": outcome.error if not outcome.ok else ""})
                        await recorder.event(
                            {
                                "kind": "retrieve",
                                "title": "公开信息补证",
                                "summary": (
                                    f"「{bidder_name}」公开网页候选（未核实）{len(hits)} 条（{outcome.backend}）"
                                    if outcome.ok
                                    else f"「{bidder_name}」公开检索未完成：{outcome.error[:60]}"
                                ),
                                "status": "ok" if outcome.ok else "skipped",
                                "tool": "web.search",
                            }
                        )
                    summary["web_supplement"] = {
                        "note": "公开网页候选（未核实），不参与评级，需人工核实",
                        "bidders": web_results,
                    }
                    hit_total = sum(len(item["hits"]) for item in web_results if item["ok"])
                    await recorder.finish(
                        web_step,
                        {"查询": len(web_results), "命中": hit_total, "说明": f"对 {len(web_results)} 家投标人做了公开检索，得到 {hit_total} 条公开网页候选（未核实）；不参与评级"},
                        status="done",
                    )
                if web_note:
                    summary["web_supplement"] = {"note": web_note, "bidders": []}
                    await recorder.finish(web_step, {"说明": web_note}, status="skipped")
        except Exception as exc:  # noqa: BLE001 - 公开检索不可用不能影响已得出的结论
            log.warning("公开信息补证失败：%s: %s", type(exc).__name__, str(exc)[:160])
            summary["web_supplement"] = {"note": f"公开信息补证不可用：{type(exc).__name__}", "bidders": []}
            await recorder.finish(web_step, {"说明": f"公开信息补证不可用：{type(exc).__name__}"}, status="skipped")

        # 项目级研判：把线索讲成评审人员看得懂的结论，每条推理都落到线索序号上。
        # 没有模型、或模型的推理都找不到依据时，如实写原因并退回评级理由；风险等级不受这一步影响。
        summary["judgement"] = await synthesis.run(
            stage,
            drafts,
            summary,
            recorder,
            first_provider() if model_on else None,
            runner,
        )

        async with factory() as session:
            for draft in drafts:
                session.add(_finding(run_id, project_id, stage, draft))
            parsed_ids = {doc.document_id: doc.parsed is not None for doc in loaded}
            loaded_by_id = {doc.document_id: doc for doc in loaded}
            # 只回写本次分析真正解析过的材料：招标文件分析只解析招标资料，投标文件分析会同时解析
            # 招标资料（用于排除照录的模板段落）与投标、评标、平台材料。否则招标分析会把上一次投标分析
            # 解析好的材料一律标成“解析失败”，追踪里出现“5 份投标文件解析失败、却有 13 条文本线索”。
            touched = {"tender"} if stage == "pre" else {"tender", "bid", "evaluation", "platform"}
            for document in documents:
                row = await session.get(Document, document.id)
                if row is None or not rule_on or document.role not in touched:
                    continue
                if document.role in {"evaluation", "platform"}:
                    # 评标打分表与平台导出表不走统一解析器，由各自的模块单独读取（读取失败记在 Loaded.error，
                    # 见 mid.inspect_mid）；document 是数据库行，没有 error 属性，也不能用 doc.parsed
                    # 判断——这两类不进统一解析，parsed 一律是 None，会把已分析的表标成“待解析”。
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

        # 材料沉淀：这次分析真正读过的招标、投标材料，写成知识库的项目文档。
        # 失败不影响分析结论——分析已经落库，沉淀只是把材料留一份可检索的底稿。
        await _ingest_materials(factory, project_id, documents, stage)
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


async def _ingest_materials(factory, project_id: str, documents: list[Document], stage: str) -> None:
    """把这次分析读过的、解析成功的材料沉淀进知识库的项目文档。

    限量的部分留给知识库页的“沉淀材料”补齐：一次分析最多补 12 份，材料多时先把最重要的补上。
    幂等：同一份材料只沉淀一次；失败只记日志，不改变分析结论。
    """
    from app.knowledge import ingest as ingest_service
    from app.models import Project

    try:
        async with factory() as session:
            project = await session.get(Project, project_id)
            if project is None:
                return
            report = await ingest_service.ingest_project(session, project, limit=12)
            await session.commit()
            if report["ingested"]:
                log.info("材料沉淀：项目 %s 新增 %s 份", project_id, report["ingested"])
    except Exception as exc:  # noqa: BLE001 - 沉淀失败不影响已完成的分析
        log.warning("材料沉淀失败 project=%s：%s: %s", project_id, type(exc).__name__, str(exc)[:160])


def _finding(run_id: str, project_id: str, stage: str, draft: Draft) -> Finding:
    return Finding(
        id=draft.finding_id,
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
