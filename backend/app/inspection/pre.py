"""标前：采购文件排他性审查。

规则初筛 → 模型研判 → 引文校验 → 融合定级。模型不可用时只出规则结论，并如实标注。

模型研判挂在一次运行的上下文里：预算、缓存、暂停调用与只读工具（取条款上下文、检索已发布的法规）
与标中分析用同一套。此前标前没有开上下文，知识库写好的检索工具从未被这一阶段用上。
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from app.inspection import fusion
from app.inspection import judge as judge_module
from app.inspection import rule_state as rule_state_module
from app.inspection.common import Draft, Loaded
from app.inspection.recorder import Recorder
from app.inspection.rules import Hit, load_pre_rules, match
from app.inspection.tools import Clause, ToolRunner
from app.inspection.units import Unit, split_units
from app.llm import client
from app.pipeline.parsing import parse

MAX_CANDIDATES = 60  # 单次运行送模型的候选上限；超出的只给规则结论
JUDGE_CONCURRENCY = 2  # 集团网关实测有效并发约 2 路
MAX_FAILURES = 3  # 连续失败这么多次就停用模型，剩下的按规则出结论
MAX_CALL_RECORDS = 20  # 逐次调用留痕的条数上限；只记摘要，不记原文全文与报文

PRE_ORDER = {"重点关注": 2, "疑似风险": 1}


@dataclass
class Candidate:
    doc: Loaded
    unit: Unit
    hit: Hit


# 投标/招标文件解析是最慢的一段（PDF 要逐页提取、扫描件还要 OCR）。
# 文件之间互不依赖，并发解析；同时限制并发数，避免多份大 PDF 把内存打满。
PARSE_CONCURRENCY = 3


async def _parse_all(docs: list[Loaded]) -> None:
    sem = asyncio.Semaphore(PARSE_CONCURRENCY)

    async def one(doc: Loaded) -> None:
        async with sem:
            try:
                doc.parsed = await asyncio.to_thread(parse, doc.path)
            except Exception as exc:  # noqa: BLE001 - 单份失败不影响其余文件
                doc.error = f"{type(exc).__name__}: {exc}"[:200]

    await asyncio.gather(*(one(doc) for doc in docs))


async def inspect_pre(
    docs: list[Loaded],
    recorder: Recorder,
    provider: dict | None,
    tools: ToolRunner | None = None,
    rule_state: dict[str, dict] | None = None,
) -> tuple[list[Draft], dict]:
    step = await recorder.start("parse", "解析招标资料")
    await _parse_all(docs)
    parsed = [doc for doc in docs if doc.parsed is not None]
    await recorder.finish(
        step,
        {
            "文件数": len(docs),
            "解析成功": len(parsed),
            "失败": [{"文件": doc.file_name, "原因": doc.error} for doc in docs if doc.error],
            "页数": sum(doc.parsed.page_count for doc in parsed),
        },
        status="done" if parsed else "failed",
    )
    if not parsed:
        return [], {"mode": "rule", "files": len(docs), "parsed": 0, "error": "招标资料全部解析失败"}

    # 扫描页如实区分：已自动识别的与没识别的分开报，识别结果可能有误，要人复核
    blank = [page for doc in parsed for page in doc.parsed.pages if not page.has_text_layer]
    scanned = len(blank)
    ocr_done = sum(1 for page in blank if page.ocr_used)
    step = await recorder.start("units", "切分条款")
    units: list[tuple[Loaded, Unit]] = []
    for doc in parsed:
        units.extend((doc, unit) for unit in split_units(doc.parsed))
    if tools is not None:
        # 模型判断一条限制性条款时要看它的前后文（是否只约束中标后的履约、有没有等效方案）
        tools.clauses = [Clause(doc.file_name, unit.page_no, unit.text) for doc, unit in units]
    await recorder.finish(step, {"条款": len(units), "无文本层的页（扫描件）": scanned})

    step = await recorder.start("rules", "规则初筛")
    # 规则库里停用的规则不参与匹配，强度以规则库为准
    rules, applied = rule_state_module.apply_pre(load_pre_rules(), rule_state_module.load(rule_state))
    candidates: list[Candidate] = []
    seen: set[tuple[str, str, str]] = set()
    for doc, unit in units:
        for hit in match(unit.text, rules):
            key = (doc.document_id, hit.rule.id, unit.text[:60])
            if key in seen:
                continue
            seen.add(key)
            candidates.append(Candidate(doc, unit, hit))
    # 先送等级高的；超出上限的留在规则层
    candidates.sort(key=lambda c: -PRE_ORDER.get(c.hit.rule.grade, 0))
    judged = candidates[:MAX_CANDIDATES]
    overflow = candidates[MAX_CANDIDATES:]
    await recorder.finish(
        step,
        {
            "规则条数": len(rules),
            "停用的规则": applied["disabled"],
            "待研判条款": len(candidates),
            "送模型研判": len(judged),
            "超上限只出规则结论": len(overflow),
        },
    )

    step = await recorder.start("judge", "模型研判")
    judgements: dict[int, judge_module.Judgement] = {}
    if provider and judged:
        model = (provider.get("models") or [{}])[0]
        model_name = model.get("remote_name") or model.get("id")
        semaphore = asyncio.Semaphore(JUDGE_CONCURRENCY)
        failures = 0

        async def one(index: int, candidate: Candidate) -> None:
            nonlocal failures
            if failures >= MAX_FAILURES:
                return
            async with semaphore:
                await recorder.check()  # 用户取消时不再发起新的调用
                result = await judge_module.judge(candidate.hit.rule, candidate.unit.text, provider, model_name)
            failures = 0 if result.ok else failures + 1
            judgements[index] = result

        # 预算、缓存、暂停调用与只读工具在这一次运行的上下文里生效
        with client.run_context(events=getattr(recorder, "event", None), tools=tools):
            await asyncio.gather(*(one(i, c) for i, c in enumerate(judged)))
        # 逐次调用留痕：每条只记条款开头、模型给的等级、耗时、摘录是否逐字校验通过、是否失败与原因；
        # 不记条款全文、密钥与完整报文。按候选顺序排列，便于对照。
        calls = []
        for index in sorted(judgements):
            candidate, result = judged[index], judgements[index]
            calls.append(
                {
                    "条款": " ".join(candidate.unit.text.split())[:30],
                    "模型等级": result.grade or "—",
                    "耗时毫秒": result.latency_ms,
                    "摘录逐字校验": "通过" if result.quote_verified else "未通过",
                    "失败": not result.ok,
                    "失败原因": result.error or "",
                }
            )
        detail = {
            "模型": model_name,
            "并发": JUDGE_CONCURRENCY,
            "已研判": len(judgements),
            "未研判": len(judged) - len(judgements),
            "失败": sum(1 for j in judgements.values() if not j.ok),
            "平均耗时毫秒": round(sum(j.latency_ms for j in judgements.values()) / max(1, len(judgements))),
            "调用明细条数": len(calls),
            "调用明细": calls[:MAX_CALL_RECORDS],
        }
        await recorder.finish(step, detail, status="done" if judgements else "failed")
    else:
        reason = "未配置模型网关" if not provider else "没有需要研判的候选"
        await recorder.finish(step, {"说明": reason}, status="skipped")

    step = await recorder.start("fuse", "引文校验与融合定级")
    drafts: list[Draft] = []
    rejected_by_model = 0
    for index, candidate in enumerate(judged):
        rule, unit = candidate.hit.rule, candidate.unit
        result = judgements.get(index)
        draft = Draft(
            rule_id=rule.id,
            category=rule.category,
            category_name=rule.category_name,
            title=rule.name,
            grade=rule.grade,
            basis=rule.basis,
            reason=f"条款命中规则“{rule.name}”的信号。",
            evidence=[candidate.doc.evidence(unit.page_no, unit.bbox, candidate.hit.snippet)],
            document_id=candidate.doc.document_id,
            fact=candidate.hit.snippet,
            other_explanations="未经模型研判。",
            suggestion="请结合项目特点人工确认该条款的必要性。",
            confidence=0.6,
        )
        if result is None:
            draft.other_explanations = (
                "未配置模型网关，本次只执行规则检查。"
                if provider is None
                else "模型未参与研判（连续失败后停用或超出上限），以上为规则结论。"
            )
        elif not result.ok:
            draft.other_explanations = f"模型研判失败（{result.error}），以上为规则结论。"
        elif not result.quote_verified:
            # 摘录不是原文逐字：按验收标准丢弃模型结论，只留规则结论
            draft.other_explanations = (
                f"模型给出的摘录未通过逐字校验（{result.quote[:20]}…），模型结论已丢弃，以上为规则结论。"
            )
            draft.confidence = 0.55
            draft.citation_passed = False
            draft.citation_note = "模型摘录不是原文子串，结论已丢弃"
            draft.fusion_decision = "规则结论（引文未逐字校验，模型结论丢弃）"
        else:
            draft.judged_by = "rule+model"
            # 模型意见落到结构化字段：界面上“模型意见”一栏读的是这三项，
            # 只写在 other_explanations 里会显示成“没有送模型”。
            draft.model_grade = result.grade
            draft.model_confidence = result.confidence
            draft.model_reason = result.reason
            draft.citation_passed = True
            draft.citation_note = "摘录逐字出自原文"
            draft.fact = result.fact or draft.fact
            draft.evidence = [candidate.doc.evidence(unit.page_no, unit.bbox, result.quote)]
            # 融合决策只有一份：fusion.fuse_pre（规则等级 × 模型等级 → 最终等级）
            outcome = fusion.fuse_pre(rule_grade=rule.grade, model_grade=result.grade)
            if outcome.rejected:
                rejected_by_model += 1
                draft.grade = outcome.grade
                draft.reason = f"规则命中，但模型认为不构成风险：{result.reason}"
                draft.other_explanations = draft.other_explanations or result.other or "无"
                draft.suggestion = "建议保留原条款，并在复核时说明理由。"
                draft.confidence = 0.5
            else:
                draft.grade = outcome.grade  # 等级以规则库为准，模型不抬高等级
                disagreement = ""
                if outcome.disagreement == "higher":
                    disagreement = (
                        f"模型认为应属{result.grade}：{result.reason}；规则库定为{rule.grade}，以规则库为准。"
                    )
                draft.reason = result.reason or draft.reason
                draft.other_explanations = disagreement or result.other or "无"
                draft.suggestion = result.suggestion or draft.suggestion
                draft.confidence = 0.85
        drafts.append(draft)

    for candidate in overflow:
        rule, unit = candidate.hit.rule, candidate.unit
        drafts.append(
            Draft(
                rule_id=rule.id,
                category=rule.category,
                category_name=rule.category_name,
                title=rule.name,
                grade=rule.grade,
                basis=rule.basis,
                reason=f"条款命中规则“{rule.name}”的信号。",
                evidence=[candidate.doc.evidence(unit.page_no, unit.bbox, candidate.hit.snippet)],
                document_id=candidate.doc.document_id,
                fact=candidate.hit.snippet,
                other_explanations="候选超过单次研判上限，未送模型。",
                suggestion="请结合项目特点人工确认该条款的必要性。",
            )
        )
    await recorder.finish(step, {"线索": len(drafts), "模型反对后降级": rejected_by_model})

    # 同一事实的多个副本只留一条：规则、页码与摘录开头都相同的线索合并
    unique: dict[tuple[str, int, str], Draft] = {}
    for draft in drafts:
        first = draft.evidence[0] if draft.evidence else None
        key = (draft.rule_id, first.page_no if first else 0, (first.quote[:40] if first else ""))
        unique.setdefault(key, draft)
    drafts = list(unique.values())

    grades: dict[str, int] = {}
    categories: dict[str, int] = {}
    for draft in drafts:
        grades[draft.grade] = grades.get(draft.grade, 0) + 1
        categories[draft.category_name] = categories.get(draft.category_name, 0) + 1
    summary = {
        "mode": "rule+model" if provider and judgements else "rule",
        "files": len(docs),
        "parsed": len(parsed),
        "units": len(units),
        "candidates": len(candidates),
        "judged": len(judgements),
        "model_rejected": rejected_by_model,
        "notes": (
            ([f"有 {ocr_done} 页扫描件已自动做文字识别（OCR），识别结果可能有误，相关线索请对照原件复核。"] if ocr_done else [])
            + (
                [f"有 {scanned - ocr_done} 页没有文本层且未做识别，这些页不在本次检查范围内。"]
                if scanned - ocr_done
                else []
            )
        )
        + ["附件中的外链未自动下载，如需核对外链内容请人工补件。"]
        + ([rule_state_module.note(applied)] if rule_state_module.note(applied) else []),
        "findings": len(drafts),
        "rule_state": applied,
        "rating": "重点关注"
        if any(d.grade == "重点关注" for d in drafts)
        else ("疑似风险" if drafts else "未发现异常"),
        "rating_reason": (
            f"已查 {len(units)} 条条款，命中 {len(drafts)} 条线索。"
            if drafts
            else f"已查 {len(units)} 条条款，未发现排他性线索；这不等于文件没有问题，只代表本次规则与模型研判覆盖到的范围内没有命中。"
        ),
        "grades": grades,
        "categories": categories,
    }
    return drafts, summary
