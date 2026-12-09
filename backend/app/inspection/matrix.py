"""响应矩阵：招标要求与投标响应逐条对照。

只做字面比对，不调用模型：把招标文件里带标记、义务词或数值的要求逐条列出，
在这家投标人的投标文件里找主题最相近的段落，再在段落里核对数值。

判定取五值：满足、正偏离、负偏离、未响应、无法判断。
- 主题相关（实词有重合）的段落里才核对数值，不拿别处的数字顶替；
- 对不上的一律“无法判断”，找不到相关段落的记“未响应”；
- 是否实质性满足由人判断，这里只给线索。
"""

from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import replace

import jieba
from sqlalchemy import select

from app.core import db
from app.core.config import PACKS_DIR, get_settings
from app.core.errors import invalid
from app.inspection.mid import _norm
from app.inspection.units import split_units
from app.models import Bidder, Document, Project
from app.pipeline import requirements as req
from app.pipeline.parsing import parse

jieba.setLogLevel(logging.WARNING)  # jieba 默认往标准错误打日志

LEXICON = PACKS_DIR / "lighting-maintenance" / "lexicon" / "requirements.yaml"
DEFAULT_LIMIT = 80
MAX_LIMIT = 200
VERDICTS = ("满足", "正偏离", "负偏离", "未响应", "无法判断")

LOWER = ("不低于", "不少于", "以上", "≥", ">=")  # 下限：投标值不低于要求值才算满足
UPPER = ("不高于", "不超过", "以下", "≤", "<=")  # 上限：投标值不高于要求值才算满足

VALUE_SPLIT = re.compile(r"^(不低于|不高于|不少于|不超过|以上|以下|≥|≤|>=|<=)?\s*(\d+(?:\.\d+)?)\s*(.*)$")
NUMBER_RE = re.compile(
    r"(?<![\d.])(\d+(?:\.\d+)?)\s*"
    r"(%|元|万元|台|套|人|天|小时|个月|年|GB|MB|英寸|kg|米|㎡|分|次|个|项|页|张|件|V|W|kW|Hz|℃|lm)"
)
FULLWIDTH = str.maketrans("０１２３４５６７８９％．", "0123456789%.")
# 虚词、比较词、通用套话：不算主题词，否则任何两句话都“相关”
STOP = {
    "必须",
    "应当",
    "应该",
    "不得",
    "不低于",
    "不高于",
    "不少于",
    "不超过",
    "以上",
    "以下",
    "投标人",
    "投标文件",
    "供应商",
    "本项目",
    "要求",
    "提供",
    "满足",
    "响应",
    "具有",
    "具备",
    "有效",
    "相关",
    "否则",
    "视为",
    "按照",
    "根据",
    "以及",
    "或者",
    "并且",
    "其中",
    "情况",
    # 下面这些词在招标、投标文件里到处都是，谁跟谁都“相关”，同样不算主题词
    "保证",
    "负责",
    "人员",
    "单位",
    "需要",
    "进行",
    "工作",
    "时间",
    "公司",
    "服务",
    "承诺",
    "投标",
    "招标",
    "采购",
    "项目",
    "建设",
    "管理",
    "设立",
    "部分",
    "证明",
    "文件",
    "说明",
    "包括",
    "有关",
    "符合",
    "内容",
    "方式",
    "能力",
    "中标",
    "承包",
}

# 页眉、标题行：常和要求粘在同一块里，如“××工程 招标文件”
HEADER_LINE = re.compile(r"^.{0,40}(?:招标文件|采购文件|投标文件|磋商文件|谈判文件)\s*$")


def _plain(text: str) -> str:
    return text.translate(FULLWIDTH).replace("平方米", "㎡")


def _words(text: str) -> set[str]:
    """主题词：两字以上的实词，去掉数字、虚词与套话。"""
    return {word for word in jieba.cut(_norm(_plain(text))) if len(word) >= 2 and not word.isdigit() and word not in STOP}


def _split_value(raw: str) -> tuple[str, float, str] | None:
    """“不低于 3 年” → (“不低于”, 3.0, “年”)。没有单位的数值不做比对，单位不同没有可比性。"""
    found = VALUE_SPLIT.match(_plain(raw).strip())
    if not found:
        return None
    unit = found.group(3).strip()
    return (found.group(1) or "", float(found.group(2)), unit) if unit else None


def _numbers(text: str) -> dict[str, list[float]]:
    numbers: dict[str, list[float]] = {}
    for number, unit in NUMBER_RE.findall(text):
        numbers.setdefault(unit, []).append(float(number))
    return numbers


def _judge(comparator: str, required: float, found: float) -> str:
    if comparator in LOWER:
        return "负偏离" if found < required else "满足" if found == required else "正偏离"
    if comparator in UPPER:
        return "负偏离" if found > required else "满足" if found == required else "正偏离"
    return "满足" if found == required else "无法判断"


def _related(words: set[str], passage_words: set[str]) -> bool:
    """两个以上主题词重合才算同一主题；只重合一个时，要求本身最多两个主题词才算。"""
    shared = len(words & passage_words)
    return shared >= 2 or (shared == 1 and len(words) <= 2)


def _tidy(text: str) -> str:
    """要求原文去掉页眉、标题行，行与行之间不留硬换行。"""
    lines = [line.strip() for line in text.splitlines() if line.strip() and not HEADER_LINE.match(line.strip())]
    return " ".join(lines) if lines else text


def _combine(verdicts: list[str]) -> str:
    if "负偏离" in verdicts:
        return "负偏离"
    if all(verdict == "满足" for verdict in verdicts):
        return "满足"
    if "正偏离" in verdicts and "无法判断" not in verdicts:
        return "正偏离"
    return "无法判断"


def _priority(requirement: req.Requirement) -> tuple[int, int]:
    """带标记的实质性要求排前面，其次是有后果词的，再次是带比较词的数值要求；同档短的在前。"""
    rank = 0
    if requirement.marker:
        rank -= 4
    if requirement.consequence:
        rank -= 2
    if requirement.values and any(word in requirement.text for word in req.COMPARATORS):
        rank -= 1
    return rank, len(requirement.text)


def _pick(items: list[tuple], limit: int) -> list[tuple]:
    seen: set[str] = set()
    unique: list[tuple] = []
    for requirement, file_name, document_id in items:
        if requirement.text not in seen:
            seen.add(requirement.text)
            unique.append((requirement, file_name, document_id))
    return sorted(unique, key=lambda item: _priority(item[0]))[:limit]


def _row(requirement: req.Requirement, file_name: str, passages: list[dict], document_id: str = "") -> dict:
    words = _words(requirement.text)
    values = [item for item in (_split_value(raw) for raw in requirement.values) if item]

    # 最相近的段落：主题词重合多的在前；一样多时长度接近的在前
    best, best_key = None, (0, 0.0)
    for passage in passages:
        shared = len(words & passage["words"])
        if not shared:
            continue
        closeness = 1 - min(1.0, abs(len(passage["text"]) - len(requirement.text)) / max(len(requirement.text), 1))
        if (shared, closeness) > best_key:
            best, best_key = passage, (shared, closeness)
    related = best is not None and _related(words, best["words"])

    checks: list[dict] = []
    for comparator, number, unit in values:
        label = f"{comparator} {number:g} {unit}".strip()
        found = _numbers(best["text"]).get(unit, []) if related else []
        if not found:
            checks.append({"value": label, "verdict": "无法判断", "found": ""})
            continue
        verdict = min((_judge(comparator, number, value) for value in found), key=VERDICTS.index)
        checks.append({"value": label, "verdict": verdict, "found": "、".join(f"{value:g}" for value in sorted(set(found))[:4]) + f" {unit}"})

    if checks:
        verdict = _combine([check["verdict"] for check in checks])
        if verdict == "无法判断" and not related:
            verdict = "未响应"
    else:
        # 没有可核对的数值：只判断有没有找到相关段落，是否满足要人读
        verdict = "无法判断" if related else "未响应"

    if verdict == "未响应":
        note = "没有在投标文件里找到与这条要求同一主题的段落。可能是未响应，也可能写法差别太大，请人工确认。"
    elif verdict == "无法判断":
        note = "找到了相关段落，但给不出结论：需要人读原文判断是否满足。"
    else:
        note = "按相关段落里的数值做字面核对；偏离是否有利、是否影响评审，由评标人判断。"
    match = None
    if best is not None and related:
        match = {
            "text": best["text"][:400],
            "page_no": best["page_no"],
            "bbox": list(best["bbox"]),
            "document_id": best["document_id"],
            "file_name": best["file_name"],
            "shared_words": "".join(sorted(words & best["words"])[:6]),
        }
    return {
        "kind": requirement.kind,
        "text": requirement.text,
        "clause_no": requirement.clause_no,
        "marker": requirement.marker,
        "marker_meaning": requirement.marker_meaning,
        "consequence": requirement.consequence,
        "page_no": requirement.page_no,
        "bbox": list(requirement.bbox) if requirement.bbox else None,
        "file_name": file_name,
        "document_id": document_id,
        "checks": checks,
        "verdict": verdict,
        "note": note,
        "match": match,
    }


async def build(project_id: str, bidder_id: str, limit: int = DEFAULT_LIMIT) -> dict:
    """生成某一家投标人的响应矩阵。解析在调用时做，大文件需要几秒。"""
    factory = db.session_factory()
    async with factory() as session:
        if await session.get(Project, project_id) is None:
            raise invalid("项目不存在", detail="可能刚被删除")
        bidder = await session.get(Bidder, bidder_id)
        if bidder is None or bidder.project_id != project_id:
            raise invalid("投标人不属于这个项目", detail="回到项目页重新选择投标人")
        rows = list(
            (
                await session.execute(
                    select(Document).where(Document.project_id == project_id, Document.role.in_(["tender", "bid"]))
                )
            ).scalars()
        )
    tender_rows = [row for row in rows if row.role == "tender"]
    bid_rows = [row for row in rows if row.role == "bid" and row.bidder_id == bidder_id]
    if not tender_rows:
        raise invalid("项目里还没有招标资料", detail="响应对照要先有招标文件")
    if not bid_rows:
        raise invalid(f"「{bidder.name}」名下还没有投标文件", detail="回到项目页给它上传投标文件")

    data_dir = get_settings().data_dir
    lexicon = req.Lexicon.load(LEXICON)
    limit = max(1, min(limit, MAX_LIMIT))

    parsed: dict[str, object] = {}
    errors: list[str] = []
    for row in [*tender_rows, *bid_rows]:
        try:
            parsed[row.id] = await asyncio.to_thread(parse, data_dir / row.storage_path)
        except Exception as exc:  # noqa: BLE001 - 单份失败如实列出，其余照常
            errors.append(f"{row.file_name}：{type(exc).__name__}")

    requirements: list[tuple[req.Requirement, str, str]] = []
    for row in tender_rows:
        doc = parsed.get(row.id)
        if doc is not None:
            requirements.extend(
                (replace(requirement, text=_tidy(requirement.text)), row.file_name, row.id) for requirement in req.extract(doc, lexicon)
            )

    passages: list[dict] = []
    for row in bid_rows:
        doc = parsed.get(row.id)
        if doc is None:
            continue
        for unit in split_units(doc, min_length=10):
            text = _plain(unit.text)
            words = _words(text)
            if words:  # 没有主题词的段落（纯数字、页码）对不上任何要求
                passages.append(
                    {
                        "text": text,
                        "page_no": unit.page_no,
                        "bbox": unit.bbox,
                        "document_id": row.id,
                        "file_name": row.file_name,
                        "words": words,
                        "numbers": _numbers(text),
                    }
                )

    matrix = [_row(requirement, file_name, passages, document_id) for requirement, file_name, document_id in _pick(requirements, limit)]
    counts = {verdict: 0 for verdict in VERDICTS}
    for row in matrix:
        counts[row["verdict"]] += 1
    return {
        "project_id": project_id,
        "bidder": {"id": bidder.id, "name": bidder.name},
        "tender_files": len(tender_rows),
        "bid_files": len(bid_rows),
        "total": len({requirement.text for requirement, _, _ in requirements}),
        "shown": len(matrix),
        "limit": limit,
        "counts": counts,
        "errors": errors,
        "rows": matrix,
    }
