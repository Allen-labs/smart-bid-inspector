"""招标要求之间的冲突检查（确定性，只做字面比对，不调用模型）。

五类冲突与《接口与数据契约》§3.4 一致，标签是产品用语，界面与接口原样展示：
- score_sum            评分项的分值加起来不等于 100；
- value_inconsistent   同一条要求在不同条款里数值写得不一致；
- no_consequence       带实质性标记的要求没有写违反后果，评审时无从执行；
- qualification_overlap 资格条件里的用词又出现在评分项里，资格与评分可能重复设置；
- unmeasurable         评分项只有“先进”“合理”这类形容词，没有数值，评不了分。

标记符号、义务词、类别关键词全部来自领域包（与抽取共用同一份词典）；
数据不够时如实不报：没有评分类要求就不报分值合计，没有实质性标记就不报后果缺失。
判定结果只是线索，是否真的要改招标文件由人决定（解决冲突是人工动作）。
"""

from __future__ import annotations

import re

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Requirement, RequirementConflict
from app.pipeline import requirements as req

# 冲突类别 → 界面展示的标签（契约 §3.4 的固定说法，不得改动）
KIND_LABELS: dict[str, str] = {
    "score_sum": "分值合计不等于 100",
    "value_inconsistent": "同一要求的数值前后不一致",
    "no_consequence": "实质性要求未写明后果",
    "qualification_overlap": "资格条件与评分项重叠",
    "unmeasurable": "评分标准不可量化",
}

# 评分项里常见的“拍脑袋”形容词：没有客观标准、评不了分。领域包词典不管评分措辞，
# 这一小份清单是唯一不得已写死的地方，新增措辞时加在这里。
QUALITATIVE_WORDS: tuple[str, ...] = (
    "先进",
    "合理",
    "完善",
    "优良",
    "优秀",
    "良好",
    "成熟",
    "可靠",
    "科学",
    "美观",
)

TOTAL_SCORE = 100.0
# 浮点相加会有 0.1 之类的尾差，合计在这之内都算等于 100
SCORE_TOLERANCE = 0.01

_STRIP_RE = re.compile(r"[\d\s.．,，、;；]")


def _scoring_kinds(lex: req.Lexicon) -> set[str]:
    """评分类要求的类别名：以领域包里含“评分”二字的类别为准，不在代码里写死类别清单。"""
    return {kind for kind in lex.kinds if "评分" in kind}


def _substantive_markers(lex: req.Lexicon) -> set[str]:
    """实质性条款的标记符号：领域包里含义带“实质性”的标记（如 ★）。"""
    return {m for m, meaning in lex.markers.items() if meaning and "实质性" in meaning}


def _qualification_words(lex: req.Lexicon) -> tuple[str, ...]:
    """资格条件类的关键词：领域包里含“资格”二字的类别所配的词（资质、业绩、社保…）。"""
    words: list[str] = []
    for kind, items in lex.kinds.items():
        if "资格" in kind:
            words.extend(items)
    return tuple(dict.fromkeys(words))


def _unit_numbers(text: str) -> list[float]:
    """带单位的数值（“40 分”“3 年”“1%”）。没有单位的数字（条款号、年份）不参与比对，
    否则“3.1 投标人须…”里的 3.1 会被当成要求值。"""
    return [float(m.group(2)) for m in req.VALUE_RE.finditer(text) if (m.group(3) or "").strip()]


def _score_points(text: str) -> list[float]:
    """分值：带“分”单位的数值。评分项的合计只看分，不看年限与百分比。"""
    return [float(m.group(2)) for m in req.VALUE_RE.finditer(text) if (m.group(3) or "").strip() == "分"]


def _normalize(text: str) -> str:
    """数值归一后的文本：去掉数字、小数点、空白与标点，剩下的字面相同即视为同一条要求。"""
    return _STRIP_RE.sub("", text)


def detect(rows: list[Requirement], lex: req.Lexicon) -> list[dict]:
    """在一份要求清单里查冲突，返回 [{kind, requirement_ids, detail}]，顺序稳定。

    入参是任意带 id/kind/marker/text/consequence 属性的对象（库行或测试替身），
    不查库、不改库：真正的增删在 recompute 里。
    """
    scoring_kinds = _scoring_kinds(lex)
    substantive_markers = _substantive_markers(lex)
    qualification_words = _qualification_words(lex)

    found: list[dict] = []

    # 1) 分值合计：评分类要求的分值加起来应等于 100
    scoring_ids: list[str] = []
    total = 0.0
    for row in rows:
        if row.kind not in scoring_kinds:
            continue
        points = _score_points(row.text)
        if points:
            scoring_ids.append(row.id)
            total += sum(points)
    if scoring_ids and abs(total - TOTAL_SCORE) > SCORE_TOLERANCE:
        found.append(
            {
                "kind": "score_sum",
                "requirement_ids": scoring_ids,
                "detail": f"评分项分值合计 {round(total, 2):g} 分，总分应为 {TOTAL_SCORE:g} 分",
            }
        )

    # 2) 数值不一致：同类要求去掉数字后字面相同，数值却不同
    groups: dict[tuple[str, str], list[Requirement]] = {}
    for row in rows:
        plain = _normalize(row.text)
        if not plain:
            continue
        groups.setdefault((row.kind, plain), []).append(row)
    for (_kind, _plain), members in groups.items():
        if len(members) < 2:
            continue
        signatures = {tuple(_unit_numbers(row.text)) for row in members}
        if len(signatures) < 2:
            continue
        shown = "；".join(
            "、".join(f"{value:g}" for value in values) or "无数值" for values in sorted(signatures)
        )
        found.append(
            {
                "kind": "value_inconsistent",
                "requirement_ids": [row.id for row in members],
                "detail": f"「{_plain[:12]}…」这类要求在多处出现，数值却不一致：{shown}",
            }
        )

    # 3) 实质性要求未写明后果：带实质性标记，却没有任何后果词
    for row in rows:
        if row.marker in substantive_markers and not (row.consequence or "").strip():
            found.append(
                {
                    "kind": "no_consequence",
                    "requirement_ids": [row.id],
                    "detail": "这条要求带有实质性条款标记，但没有写明违反的后果（如否决投标、扣分），评审时无从执行",
                }
            )

    # 4) 资格条件与评分项重叠：评分项里出现资格条件的用词
    for row in rows:
        if row.kind not in scoring_kinds:
            continue
        hit = next((word for word in qualification_words if word in row.text), None)
        if hit:
            found.append(
                {
                    "kind": "qualification_overlap",
                    "requirement_ids": [row.id],
                    "detail": f"评分项里出现资格条件用词「{hit}」，资格条件与评分项可能重复设置",
                }
            )

    # 5) 评分标准不可量化：评分类要求没有任何数值，只有形容词
    for row in rows:
        if row.kind not in scoring_kinds or any(ch.isdigit() for ch in row.text):
            continue
        hit = next((word for word in QUALITATIVE_WORDS if word in row.text), None)
        if hit:
            found.append(
                {
                    "kind": "unmeasurable",
                    "requirement_ids": [row.id],
                    "detail": f"这条评分项只有「{hit}」这类形容词，没有可核对数值，评不了分",
                }
            )

    return found


async def recompute(session: AsyncSession, project_id: str, lex: req.Lexicon) -> int:
    """重算一个项目的 open 冲突，返回本次查出的条数。

    人工已标记 resolved 的记录保留（处理结论不因重新抽取而丢失）；open 的全部重来。
    """
    rows = list(
        (await session.execute(select(Requirement).where(Requirement.project_id == project_id))).scalars()
    )
    await session.execute(
        delete(RequirementConflict).where(
            RequirementConflict.project_id == project_id, RequirementConflict.status == "open"
        )
    )
    found = detect(rows, lex)
    for item in found:
        session.add(RequirementConflict(project_id=project_id, **item))
    await session.flush()
    return len(found)


async def drop_conflicts_of_missing_rows(session: AsyncSession, project_id: str) -> int:
    """删掉引用了已不存在的要求的冲突（包括人工已解决的：要求没了，冲突也就没有意义）。"""
    rows = list(
        (await session.execute(select(Requirement.id).where(Requirement.project_id == project_id))).all()
    )
    alive_ids = {row[0] for row in rows}
    removed = 0
    conflicts = list(
        (
            await session.execute(select(RequirementConflict).where(RequirementConflict.project_id == project_id))
        ).scalars()
    )
    for row in conflicts:
        if any(requirement_id not in alive_ids for requirement_id in (row.requirement_ids or [])):
            await session.delete(row)
            removed += 1
    return removed
