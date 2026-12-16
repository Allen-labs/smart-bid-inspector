"""项目级智能研判：规则出完线索之后，由模型把线索讲成一件事。

逐条研判回答的是“这一条有没有别的解释”；项目级研判回答的是评审人员真正要问的三个问题——
这些线索合起来说明了什么、每一组投标人身上有哪些事实相互印证、下一步该核实什么。

输出是结构化的（见 run 的返回值），而且每一条推理都要用方括号写明依据的线索序号。
模型给出的序号对不上、或者整条推理找不到任何依据，这一条就不采用并计数——不让没有出处的话进结论。
模型不可用、调用失败、输出不合规时如实记下原因，风险等级仍是规则评出来的那一个，不受影响。
"""

from __future__ import annotations

import json
import re
from typing import Any

from app.inspection.common import Draft
from app.inspection.recorder import Recorder
from app.inspection.tools import ToolRunner
from app.llm import client

TASK = "rating_explainer"
MAX_TOKENS = 1800
MAX_POINTS = 6
MAX_STEPS = 6
MAX_CLUE_CHARS = 110  # 每条线索给模型看的事实摘要上限
REF = re.compile(r"\[(\d{1,3})\]")

_INTRO = """你是招投标围标串标风险分析的研判助手。下面是一次分析的线索清单、项目风险等级与已查范围。
你的任务是把线索讲成评审人员看得懂的结论：不是重新定级，也不是下法律结论。

规矩：
1. 只用给出的线索和已查范围作答，不编造线索里没有的事实、数字、法规与公司名称。
2. 每一条推理要点都要用方括号写明依据的线索序号，如 [2][5]；找不到依据的话不要写。
3. 被削弱的线索（等级下调、另有合理解释）和相互矛盾的地方要如实指出。
4. 未核的事项要写明还缺什么材料，不要把“未核”说成“没有问题”。
5. 用业务语言，短句，不用 Markdown。
6. 如果消息里给出了“知识库法规依据”，可以在相关推理要点末尾用《法规名》标注依据；没有给出的法规不要编造。
"""
_MID_RULE = "6. 同一组投标人身上的线索要合起来看，说明它们怎样相互印证；没有线索的投标人不评述。\n"
_PRE_RULE = "6. 多项条件会叠加起作用（合成隐性门槛），要指出它们共同排除了哪类供应商。\n"
_OUTPUT = "\n只输出一个 JSON 对象，不要输出其他内容：\n"
_MID_SCHEMA = (
    '{"headline": "一句话结论，50字以内",\n'
    ' "points": [{"text": "推理要点，80字以内", "clues": [序号]}],\n'
    ' "groups": [{"parties": ["投标人名称"], "chain": "这一组身上的线索怎样连起来，100字以内",\n'
    '             "assessment": "支持的与不支持的解释各一句", "next": "下一步核实什么，60字以内"}],\n'
    ' "next_steps": ["按优先级排列的核实动作，每条60字以内"],\n'
    ' "search_suggestions": [{"target": "投标人名称", "query": "建议的检索词", "why": "为什么查"}]}'
)
_PRE_SCHEMA = (
    '{"headline": "一句话结论，50字以内",\n'
    ' "points": [{"text": "推理要点，80字以内", "clues": [序号]}],\n'
    ' "groups": [],\n'
    ' "next_steps": ["修改建议或需向采购人核实的问题，每条60字以内"],\n'
    ' "search_suggestions": []}'
)
SYSTEM_MID = _INTRO + _MID_RULE + _OUTPUT + _MID_SCHEMA
SYSTEM_PRE = _INTRO + _PRE_RULE + _OUTPUT + _PRE_SCHEMA


def _text(value: Any, limit: int) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def _parties(draft: Draft) -> list[str]:
    """线索涉及的投标人，按证据里出现的先后。"""
    return list(dict.fromkeys(item.bidder_name for item in draft.evidence if item.bidder_name))


def describe(drafts: list[Draft]) -> list[dict]:
    """给模型与界面看的线索索引：展示序号从 1 起，新运行同时携带稳定的 Finding.id。"""
    rows: list[dict] = []
    for index, draft in enumerate(drafts, 1):
        row = {
            "n": index,
            "rule_id": draft.rule_id,
            "title": _text(draft.title, 60),
            "grade": draft.grade,
            "parties": _parties(draft),
            "fact": _text(draft.fact or draft.reason, MAX_CLUE_CHARS),
        }
        finding_id = draft.finding_id
        if finding_id:
            row["finding_id"] = str(finding_id)
        rows.append(row)
    return rows


def _user(stage: str, rows: list[dict], drafts: list[Draft], summary: dict) -> str:
    lines = [f"分析阶段：{'招标文件体检（标前）' if stage == 'pre' else '投标文件分析（标中）'}"]
    if stage == "mid":
        lines.append(f"投标人数量：{summary.get('bidders', '—')}")
    lines.append(f"项目风险等级：{summary.get('rating', '—')}")
    lines.append(f"评级理由：{summary.get('rating_reason', '')}")
    lines.append("")
    lines.append("线索清单：")
    for row, draft in zip(rows, drafts, strict=True):
        quotes = [quote for quote in (_text(item.quote, 50) for item in draft.evidence[:2]) if quote]
        line = f"[{row['n']}] {row['title']}（{row['grade']}；{row['rule_id']}）"
        if row["parties"]:
            line += f"｜涉及：{'、'.join(row['parties'])}"
        line += f"｜事实：{row['fact']}"
        if quotes:
            line += f"｜原文摘录：{' / '.join(quotes)}"
        if draft.model_reason:
            line += f"｜逐条研判：{_text(draft.model_reason, 60)}"
        lines.append(line)
    lines.append("")
    lines.append("已查范围：")
    for row in summary.get("coverage") or []:
        state = "已核" if row.get("status") == "已核" else f"未核（{row.get('missing', '')}）"
        lines.append(f"- {row.get('name', row.get('category'))}：{state}，线索 {row.get('findings', 0)} 条")
    notes = [_text(note, 60) for note in (summary.get("notes") or []) if note][:8]
    if notes:
        lines.append("未核事项：" + "；".join(notes))
    # 规则命中后按依据从知识库召回的法规原文：给模型当作引用依据，不改变定级
    knowledge = summary.get("knowledge") or {}
    recalled = []
    for hit in (knowledge.get("queries") or [])[:12]:
        items = hit.get("items") or []
        if not items:
            continue
        titles = []
        for item in items[:2]:
            title = _text(item.get("title"), 60)
            clause = _text(item.get("clause_no"), 20)
            text = _text(item.get("text"), 90)
            if title:
                titles.append(f"{title}{(' ' + clause) if clause else ''}：{text}")
        if titles:
            recalled.append(f"- 依据「{_text(hit.get('query'), 60)}」→ " + "；".join(titles))
    if recalled:
        lines.append("")
        lines.append("知识库法规依据（来自已发布法规原文，可信引用）：")
        lines.extend(recalled[:10])
    return "\n".join(lines)


def _clean(data: dict, drafts: list[Draft], stage: str) -> tuple[dict, int]:
    """把模型输出收成可用的结构：截断、去重，丢掉没有依据的推理与对不上号的引用。"""
    dropped = 0
    known = list(dict.fromkeys(name for draft in drafts for name in _parties(draft)))  # 按线索里出现的先后
    bidders = set(known)
    total = len(drafts)
    # 只有整批草稿都有真实 ID 时才输出新字段；历史或过渡期数据保持旧结构，绝不按标题猜 ID。
    finding_ids = (
        {index: str(draft.finding_id) for index, draft in enumerate(drafts, 1)}
        if drafts and all(draft.finding_id for draft in drafts)
        else {}
    )

    def valid(number: Any) -> bool:
        return str(number).isdigit() and 1 <= int(number) <= total

    points: list[dict] = []
    for item in data.get("points") or []:
        if not isinstance(item, dict):
            continue
        text = _text(item.get("text"), 240)
        listed = item.get("clues") if isinstance(item.get("clues"), list) else []
        clues = sorted({int(n) for n in [*listed, *REF.findall(text)] if valid(n)})
        if not text or any(point["text"] == text for point in points):
            continue
        if stage == "mid" and not clues:
            dropped += 1  # 找不到任何依据的推理不进结论
            continue
        point = {"text": text, "clues": clues}
        if finding_ids:
            # 与 clues 同序、同长度；99 这类越界引用不会留下“错位”的 ID。
            point["finding_ids"] = [finding_ids[number] for number in clues]
        points.append(point)

    groups: list[dict] = []
    for item in data.get("groups") or []:
        if not isinstance(item, dict):
            continue
        parties = [name for name in known if name in set(item.get("parties") or [])]
        chain = _text(item.get("chain"), 300)
        if len(parties) < 2 or not chain:
            continue
        groups.append(
            {
                "parties": parties,
                "chain": chain,
                "assessment": _text(item.get("assessment"), 200),
                "next": _text(item.get("next"), 160),
            }
        )

    steps: list[str] = []
    for item in data.get("next_steps") or []:
        text = _text(item, 160)
        if text and text not in steps:
            steps.append(text)

    suggestions: list[dict] = []
    for item in data.get("search_suggestions") or []:
        if not isinstance(item, dict):
            continue
        target, query = _text(item.get("target"), 80), _text(item.get("query"), 80)
        if target in bidders and query:
            suggestions.append({"target": target, "query": query, "why": _text(item.get("why"), 120)})

    return (
        {
            "headline": _text(data.get("headline"), 120),
            "points": points[:MAX_POINTS],
            "groups": groups[:MAX_POINTS],
            "next_steps": steps[:MAX_STEPS],
            "search_suggestions": suggestions[:MAX_STEPS],
        },
        dropped,
    )


def _steps_of(summary: dict) -> list[str]:
    return [_text(note, 160) for note in (summary.get("notes") or []) if note][:MAX_STEPS]


def _fallback(summary: dict, base: dict, reason: str, *, available: bool, headline: str = "") -> dict:
    """没有研判时的结论：写明原因，评级理由与未核事项照给，不让结论区空着。"""
    return {
        "available": available,
        "reason": reason,
        "headline": headline or _text(summary.get("rating_reason"), 120),
        "points": [],
        "groups": [],
        "next_steps": _steps_of(summary),
        "search_suggestions": [],
        **base,
    }


def _scope_only(summary: dict, base: dict) -> dict:
    """没有线索时不劳烦模型：把已查范围如实写成结论。"""
    coverage = summary.get("coverage") or []
    checked = [str(row.get("name")) for row in coverage if row.get("status") == "已核"]
    missed = [f"{row.get('name')}（{row.get('missing')}）" for row in coverage if row.get("status") != "已核"]
    points = [{"text": "已核：" + "、".join(checked), "clues": []}] if checked else []
    if missed:
        points.append({"text": "未核：" + "；".join(missed), "clues": []})
    units = summary.get("units")
    if not coverage and units:
        # 招标文件体检没有“已查范围”这张表：写明查了多少条条款
        points.append({"text": f"已查 {units} 条条款。", "clues": []})
    return {
        "available": False,
        "reason": "已查范围内没有线索，不需要项目级研判",
        # 结论用评级理由里的那句话：招标文件体检与投标文件分析各说各的
        "headline": _text(summary.get("rating_reason"), 120) or "已查范围内未发现围标串标线索。",
        "points": points,
        "groups": [],
        "next_steps": _steps_of(summary),
        "search_suggestions": [],
        **base,
    }


async def run(
    stage: str,
    drafts: list[Draft],
    summary: dict,
    recorder: Recorder,
    provider: dict | None,
    tools: ToolRunner | None = None,
) -> dict:
    """对一次分析做项目级研判，结果放进 summary["judgement"]。

    没有线索时直接按已查范围成文；没有模型、调用失败或输出不合规时如实写原因，
    结论退回评级理由与未核事项。
    """
    rows = describe(drafts)
    base = {"stage": stage, "clues": rows, "model": None, "latency_ms": 0, "dropped": 0}
    if not drafts:
        return _scope_only(summary, base)
    if provider is None:
        return _fallback(summary, base, "未配置模型网关，本次只做了规则分析，没有项目级研判", available=False)

    step = await recorder.start("synthesize", "项目级研判")
    model = (provider.get("models") or [{}])[0]
    model_name = model.get("remote_name") or model.get("id")
    # 预算、缓存、暂停调用与只读工具同样生效：研判时可以检索已发布的法规作为依据，调用过程留痕
    with client.run_context(events=getattr(recorder, "event", None), tools=tools):
        result = await client.complete(
            TASK,
            [
                {"role": "system", "content": SYSTEM_PRE if stage == "pre" else SYSTEM_MID},
                {"role": "user", "content": _user(stage, rows, drafts, summary)},
            ],
            provider=provider,
            model=model_name,
            timeout=90.0,
            temperature=0.2,
            max_tokens=MAX_TOKENS,
            response_format={"type": "json_object"},
            tools=tools.schemas() if tools is not None else None,
        )
    if not result.ok or not (result.content or "").strip():
        reason = "模型连续失败后被停用" if result.paused else f"模型调用失败（{_text(result.error, 60) or '没有返回内容'}）"
        await recorder.finish(step, {"说明": reason, "模型": model_name}, status="failed")
        return _fallback(summary, base, f"{reason}，本次只做了规则分析，没有项目级研判", available=False)
    try:
        content = result.content or ""
        start, end = content.find("{"), content.rfind("}")
        data = json.loads(content[start : end + 1]) if 0 <= start < end else None
        if not isinstance(data, dict):
            raise ValueError("输出不是 JSON 对象")
        cleaned, dropped = _clean(data, drafts, stage)
    except (ValueError, json.JSONDecodeError) as exc:
        await recorder.finish(step, {"说明": f"输出不合规：{exc}"[:120], "模型": model_name}, status="failed")
        return _fallback(summary, base, "模型输出不合规，本次只做了规则分析，没有项目级研判", available=False)

    await recorder.finish(
        step,
        {
            "模型": model_name,
            "结论": cleaned["headline"],
            "推理要点": len(cleaned["points"]),
            "关联组": len(cleaned["groups"]),
            "下一步": len(cleaned["next_steps"]),
            "无依据未采用": dropped,
            "耗时毫秒": result.latency_ms,
        },
        status="done",
    )
    if not cleaned["headline"] and not cleaned["points"]:
        # 模型答了，但一条都站不住：按不合规处理，不把空结论当成“已研判”
        return _fallback(summary, base, "模型的推理都没有找到线索依据，未采用；本次只做了规则分析", available=False)
    return {
        "available": True,
        "reason": "",
        **cleaned,
        **{**base, "model": model_name, "latency_ms": result.latency_ms, "dropped": dropped},
    }
