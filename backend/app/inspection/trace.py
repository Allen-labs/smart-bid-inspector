"""全链路追踪：一次分析的结论是怎么来的，逐环可查。

材料 → 解析 → 规则比对 → 企业关联 → 智能研判（逐条、项目级）→ 知识检索 → 人工复核，
每一环给出做了什么、产出了什么；每条线索都能回到它的证据，以及它经历过的研判。
界面上回答“这个结论怎么来的”靠的是这一份数据，不是另写的一套说明文字。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Document, Finding, FindingReview, Run, RunStep

ROLE_NAME = {"tender": "招标文件", "bid": "投标文件", "platform": "平台导出表", "evaluation": "评标打分表"}
LINK_ORDER = ("materials", "rules", "entities", "model", "retrieval", "review")
LINK_NAME = {
    "materials": "材料与解析",
    "rules": "规则比对",
    "entities": "企业关联与历史投标",
    "model": "智能研判",
    "retrieval": "知识检索",
    "review": "人工复核",
}
EVIDENCE_CHARS = 240


def _count(detail: dict, key: str) -> int:
    value = detail.get(key)
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def _judge_summary(detail: dict) -> str:
    total = _count(detail, "应研判") or (_count(detail, "已研判") + _count(detail, "未研判"))
    parts = [f"模型研判 {_count(detail, '已研判')} / {total} 条，平均 {_count(detail, '平均耗时毫秒')} 毫秒"]
    if _count(detail, "失败"):
        parts.append(f"{_count(detail, '失败')} 条失败")
    if _count(detail, "超上限只出规则结论"):
        parts.append(f"{_count(detail, '超上限只出规则结论')} 条超出单次上限，只出规则结论")
    return "，".join(parts)


def _step_summary(step: RunStep) -> str:
    """一步做了什么，一句话：说明字段优先，没有就按这一步的明细拼。"""
    detail = step.detail or {}
    if step.status == "skipped":
        return str(detail.get("说明") or "这一步没有执行")
    if step.status == "failed":
        return str(detail.get("说明") or detail.get("error") or "这一步没有完成")
    if detail.get("说明"):
        return str(detail["说明"])
    n = lambda key: _count(detail, key)  # noqa: E731 - 只在这个函数里用
    disabled = detail.get("停用的规则") or []
    text = {
        # 投标文件分析与招标文件体检的解析步骤记的键不同
        "parse": f"{'投标文件' if '投标文件' in detail else '招标资料'} {_count(detail, '投标文件') or _count(detail, '文件数')} 份，"
        f"解析成功 {n('解析成功')} 份，共 {n('页数')} 页",
        "units": f"切分条款 {n('条款')} 条",
        "extract": f"{n('投标人')} 家投标人，可比对段落 {n('可比对段落')} 段，已排除招标模板 {n('模板段落（已排除）')} 段",
        "compare": f"两两比对 {n('两两比对')} 对文件，命中线索 {n('线索')} 条",
        "rules": f"规则 {n('规则条数')} 条，命中 {n('待研判条款')} 条条款，送模型研判 {n('送模型研判')} 条",
        "scoring": f"读取打分表 {n('打分表')} 份，评分异常 {n('评分异常')} 处",
        "entities": f"企业关联 {n('企业关联')} 条、历史共同投标 {n('历史共同投标')} 条",
        "judge": _judge_summary(detail),
        "fuse": f"输出线索 {n('线索')} 条，模型认为不构成风险 {n('模型反对后降级')} 条",
        "rate": f"项目风险等级 {detail.get('项目等级') or '—'}；未核事项 {len(detail.get('未核事项') or [])} 条",
        "self_check": f"核对 {n('核对线索')} 条线索能否回到原件，发现问题 {n('问题')} 处",
        "synthesize": f"推理要点 {n('推理要点')} 条、关联组 {n('关联组')} 组、下一步 {n('下一步')} 条",
    }.get(step.key, "")
    notes = []
    if step.key in ("rules", "judge") and _count(detail, "超上限只出规则结论"):
        notes.append(f"{_count(detail, '超上限只出规则结论')} 条超出单次上限，只出规则结论")
    if step.key == "rules" and disabled:
        notes.append(f"停用 {len(disabled)} 条（{'、'.join(str(item) for item in disabled)}）")
    if step.key == "synthesize" and _count(detail, "无依据未采用"):
        notes.append(f"{_count(detail, '无依据未采用')} 条推理没有线索依据，未采用")
    return text + ("；" + "；".join(notes) if notes else "")


def _clue_numbering(judgement: dict, findings: list[Finding]) -> dict[str, int]:
    """项目级研判里的线索序号 → 对应的线索。

    研判按线索在本次分析里的先后顺序编号（从 1 起），这里按规则编号与标题对回去；
    对不上的线索不编号，界面不会把它当成被某条推理引用。
    """
    numbering: dict[str, int] = {}
    for row in judgement.get("clues") or []:
        for finding in findings:
            if finding.rule_id == row.get("rule_id") and finding.title == row.get("title"):
                numbering.setdefault(finding.id, int(row.get("n") or 0))
    return numbering


def _model_block(steps: list[RunStep]) -> dict[str, Any]:
    events = [dict(event, step=step.name) for step in steps for event in (step.detail or {}).get("events") or []]
    calls = [event for event in events if event.get("kind") in ("llm_call", "fallback")]
    judge = next((step for step in steps if step.key == "judge"), None)
    synthesis = next((step for step in steps if step.key == "synthesize"), None)
    paused = sum(1 for event in calls if event.get("status") == "skipped")
    return {
        "judge": {
            "status": judge.status if judge else None,
            "detail": (judge.detail if judge else None) and {k: v for k, v in judge.detail.items() if k != "events"},
        },
        "synthesis": {
            "status": synthesis.status if synthesis else None,
            "detail": (synthesis.detail if synthesis else None) and {k: v for k, v in synthesis.detail.items() if k != "events"},
        },
        "calls": calls[-40:],
        "call_count": len(calls),
        "paused": paused,
    }


def _retrieval(steps: list[RunStep]) -> list[dict]:
    rows = []
    for step in steps:
        for event in (step.detail or {}).get("events") or []:
            if event.get("kind") in ("retrieve", "tool_call"):
                rows.append(dict(event, step=step.name))
    return rows[-60:]



def _retrieval_summary(retrieval: list[dict]) -> str:
    """知识检索与公开检索分开报数：公开检索只作补证，不参与评级。"""
    if not retrieval:
        return "规则依据已足够，本次没有触发知识检索"
    web = sum(1 for row in retrieval if row.get("tool") == "web.search")
    knowledge = len(retrieval) - web
    if web and knowledge:
        return f"知识检索 {knowledge} 次，公开信息补证 {web} 次（不参与评级）"
    if web:
        return f"公开信息补证 {web} 次（不参与评级）"
    return f"检索 {knowledge} 次"


def _links(
    documents: list[Document],
    findings: list[Finding],
    steps: list[RunStep],
    model: dict,
    retrieval: list[dict],
    reviews: list[FindingReview],
    stage: str,
) -> list[dict]:
    by_key = {step.key: step for step in steps}

    def state(step: RunStep | None) -> str:
        return step.status if step is not None else "skipped"

    # 只看这次分析解析过的材料：招标文件分析看招标资料，投标文件分析看招标资料、投标文件与评标资料。
    # 平台导出表不走统一解析器（由各自的读取器直接读），也不计入解析成败。
    roles = {"tender"} if stage == "pre" else {"tender", "bid", "evaluation"}
    parsed_docs = [document for document in documents if document.role in roles]
    parsed = sum(1 for document in parsed_docs if document.parse_status == "parsed")
    compared = by_key.get("compare") or by_key.get("rules")
    from_docs = sum(1 for finding in findings if finding.rule_id not in ("B6-01", "B8-01"))
    from_facts = len(findings) - from_docs
    reviewed = sum(1 for finding in findings if finding.review_status and finding.review_status != "pending")
    synthesised = model["synthesis"]["status"] == "done"
    links = [
        {
            "key": "materials",
            "name": LINK_NAME["materials"],
            "status": "done" if documents and parsed == len(parsed_docs) else "partial",
            "summary": f"{len(parsed_docs)} 份材料，全部解析成功"
            if parsed == len(parsed_docs)
            else f"{len(parsed_docs)} 份材料，{len(parsed_docs) - parsed} 份没有解析成功",
            "count": len(parsed_docs),
        },
        {
            "key": "rules",
            "name": LINK_NAME["rules"],
            "status": state(compared),
            "summary": f"文档比对命中 {from_docs} 条线索" + (f"，外部事实命中 {from_facts} 条" if from_facts else ""),
            "count": from_docs,
        },
        {
            "key": "entities",
            "name": LINK_NAME["entities"],
            "status": state(by_key.get("entities")),
            "summary": _step_summary(by_key["entities"]) if by_key.get("entities") else "这一阶段不涉及",
            "count": from_facts,
        },
        {
            "key": "model",
            "name": LINK_NAME["model"],
            "status": state(by_key.get("synthesize") or by_key.get("judge")),
            "summary": f"模型调用 {model['call_count']} 次" + ("，项目级研判已完成" if synthesised else "，项目级研判未完成"),
            "count": model["call_count"],
        },
        {
            "key": "retrieval",
            "name": LINK_NAME["retrieval"],
            # 没有检索不等于检索不可用：规则给每条线索都带了法规依据，模型判断时不必再查。
            # 写清“按需检索、本次没用到”，别让人以为这一环失效了。
            "status": "done" if retrieval else "skipped",
            "summary": _retrieval_summary(retrieval),
            "count": len(retrieval),
        },
        {
            "key": "review",
            "name": LINK_NAME["review"],
            "status": "done" if findings and reviewed == len(findings) else ("partial" if reviewed else "pending"),
            "summary": f"已复核 {reviewed} / {len(findings)} 条，复核记录 {len(reviews)} 条",
            "count": reviewed,
        },
    ]
    return sorted(links, key=lambda link: LINK_ORDER.index(link["key"]))


def _rule_state(summary: dict) -> dict:
    """规则库在这一次分析里做的调整，按特征名给出。"""
    from app.inspection.rules import load_mid_config, load_pre_rules

    state = summary.get("rule_state") or {}
    names = {rule_id: rule.name for rule_id, rule in load_mid_config().rules.items()}
    names.update({rule.id: rule.name for rule in load_pre_rules()})
    return {
        "disabled": [{"code": code, "name": names.get(code, code)} for code in state.get("disabled") or []],
        "strength": [
            {"code": code, "name": names.get(code, code), "strength": strength}
            for code, strength in (state.get("strength") or {}).items()
        ],
    }


async def build(session: AsyncSession, run: Run) -> dict:
    """一次运行的全链路。只读；线索的原文摘录按长度截断，需要全文时走线索接口。"""
    run_id = run.id
    steps = list((await session.execute(select(RunStep).where(RunStep.run_id == run_id).order_by(RunStep.seq))).scalars())
    findings = list((await session.execute(select(Finding).where(Finding.run_id == run_id))).scalars())
    documents = list(
        (await session.execute(select(Document).where(Document.project_id == run.project_id))).scalars()
    )
    reviews = (
        await _reviews(session, [finding.id for finding in findings])
        if findings
        else []
    )
    summary = run.summary or {}
    judgement = summary.get("judgement") or {}
    numbering = _clue_numbering(judgement, findings)
    model = _model_block(steps)
    retrieval = _retrieval(steps)
    clues = [
        {
            "id": finding.id,
            "n": numbering.get(finding.id),
            "rule_id": finding.rule_id,
            "category_name": finding.category_name,
            "title": finding.title,
            "grade": finding.grade,
            "judged_by": finding.judged_by,
            "fusion_decision": finding.fusion_decision,
            "model_grade": finding.model_grade,
            "model_reason": finding.model_reason,
            "review_status": finding.review_status,
            "fact": finding.fact,
            "other_explanations": finding.other_explanations,
            "suggestion": finding.suggestion,
            "basis": finding.basis,
            "evidence": [
                {
                    "document_id": item.get("document_id"),
                    "file_name": item.get("file_name"),
                    "bidder_name": item.get("bidder_name"),
                    "page_no": item.get("page_no"),
                    "para_no": item.get("para_no"),
                    "quote": str(item.get("quote") or "")[:EVIDENCE_CHARS],
                }
                for item in (finding.evidence or [])
                if isinstance(item, dict)
            ],
        }
        for finding in findings
    ]
    return {
        "run_id": run_id,
        "stage": run.stage,
        "status": run.status,
        "mode": run.mode,
        "mode_reason": run.mode_reason,
        "rating": summary.get("rating"),
        "rating_reason": summary.get("rating_reason"),
        "started_at": run.started_at,
        "finished_at": run.finished_at,
        "links": _links(documents, findings, steps, model, retrieval, reviews, run.stage),
        "materials": [
            {
                "id": document.id,
                "file_name": document.file_name,
                "role": document.role,
                "role_name": ROLE_NAME.get(document.role, document.role),
                "bidder_id": document.bidder_id,
                "parse_status": document.parse_status,
                "page_count": int(getattr(document, "page_count", 0) or 0),
            }
            for document in documents
        ],
        "steps": [
            {
                "seq": step.seq,
                "key": step.key,
                "name": step.name,
                "status": step.status,
                "started_at": step.started_at,
                "finished_at": step.finished_at,
                "duration_ms": (
                    int((step.finished_at - step.started_at).total_seconds() * 1000)
                    if step.started_at and step.finished_at
                    else None
                ),
                "summary": _step_summary(step),
            }
            for step in steps
        ],
        "model": model,
        "retrieval": retrieval,
        "clues": clues,
        "judgement": judgement,
        "coverage": summary.get("coverage") or [],
        # 这一次按规则库做的调整：停用了哪些规则、调了哪些规则的强度（带特征名，界面不显示编号）
        "rule_state": _rule_state(summary),
        "reviews": {
            "total": len(reviews),
            "accept": sum(1 for row in reviews if row.action == "accept"),
            "reject": sum(1 for row in reviews if row.action == "reject"),
            "regrade": sum(1 for row in reviews if row.action == "regrade"),
        },
    }


async def _reviews(session: AsyncSession, finding_ids: list[str]) -> list[FindingReview]:
    rows = list(
        (
            await session.execute(
                select(FindingReview)
                .where(FindingReview.finding_id.in_(finding_ids))
                .order_by(FindingReview.created_at.desc(), FindingReview.id.desc())
            )
        ).scalars()
    )
    return rows
