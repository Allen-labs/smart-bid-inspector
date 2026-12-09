"""评标打分表分析：识别专家打分离群与客观项口径不一致。

原始需求说明里「专家供应商串通」一项要求：
「已有评审材料中，是否存在异常评分与具体利益联系相互印证」「单次高分不足以推断串通」
「缺少评审资料时注明该项未核」。

所以这里只做两件确定性的事，不做利益关系推断：
1. **专家打分离群**：同一专家对某一家投标人的打分，相对该专家给其他家的打分
   偏离过大——说明这位专家对这一家有异常倾向，提示复核，不认定串通。
2. **客观项口径不一致**：同一投标人的分项得分之和不等于合计，或合计不等于
   各专家给分之和——说明表本身算错了，属于可核对的事实。

结论一律落在“疑似异常”这一级，并且理由里写明“单次偏离不足以认定串通”。
没有评标资料时由调用方记入“未核事项”，不在这里编造。
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass, field
from pathlib import Path

# 专家给某家打分与该专家给其他家打分的中位数偏离阈值：以中位数绝对偏差（MAD）
# 为尺度，超过 2.5 倍才判为离群。用 MAD 而不是标准差，是因为标准差会被离群点本身
# 拉大——5 个评委里 1 个异常，标准差会大到把异常盖住。
OUTLIER_FACTOR = 2.5
# 偏离至少要有这么多分，避免总分 5 分制的细微差异被误报
MIN_DELTA = 5.0
# 偏离达到这个分数才算"疑似异常"，介于 MIN_DELTA 与它之间只记"一般关注"：
# 100 分制上 10 分是约一个档位的差距，5–10 分更像宽严尺度差异，报但要降级。
SERIOUS_DELTA = 10.0
# MAD 到正态标准差的换算常数
MAD_TO_SIGMA = 1.4826


@dataclass
class ScoreTable:
    """一张评标打分表。"""

    file_name: str
    document_id: str
    headers: list[str]
    rows: list[list[str]]


@dataclass
class ScoringFinding:
    """一条评分异常。"""

    kind: str  # expert_outlier | total_mismatch
    grade: str  # 疑似异常 | 一般关注
    title: str
    fact: str
    reason: str
    suggestion: str
    evidence: list[tuple[str, str]] = field(default_factory=list)  # (条文式描述, 原文片段)


def read_score_tables(path: Path) -> list[ScoreTable]:
    """读一个 Excel 的全部工作表，一张表一条 ScoreTable。列名按首行取。"""
    from openpyxl import load_workbook

    book = load_workbook(path, read_only=True, data_only=True)
    try:
        tables: list[ScoreTable] = []
        for sheet in book.worksheets:
            rows = [list(row) for row in sheet.iter_rows(values_only=True)]
            if not rows:
                continue
            headers = [str(cell).strip() if cell is not None else "" for cell in rows[0]]
            body: list[list[str]] = []
            for row in rows[1:]:
                cells = ["" if cell is None else str(cell).strip() for cell in row]
                if any(cells):
                    body.append(cells)
            tables.append(ScoreTable(file_name=path.name, document_id="", headers=headers, rows=body))
        return tables
    finally:
        book.close()


def _number(text: str) -> float | None:
    try:
        return float(str(text).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def _columns(headers: list[str]) -> tuple[int, list[int], int | None]:
    """返回（投标人列号, 专家列号列表, 合计列号）。按表头找，不写死列位置。"""
    name_index = -1
    total_index: int | None = None
    experts: list[int] = []
    for index, header in enumerate(headers):
        label = header.strip()
        if not label:
            continue
        if name_index < 0 and any(word in label for word in ("投标人", "供应商", "单位名称", "投标单位")):
            name_index = index
        elif any(word in label for word in ("合计", "总分", "汇总")):
            total_index = index
        elif "专家" in label or "评委" in label:
            experts.append(index)
    return name_index, experts, total_index


def analyse(tables: list[ScoreTable], bidders: dict[str, str]) -> list[ScoringFinding]:
    """分析所有评标打分表。bidders 是投标人名称 → bidder_id（用于把证据挂到主体）。"""
    findings: list[ScoringFinding] = []
    for table in tables:
        name_index, expert_indexes, total_index = _columns(table.headers)
        if name_index < 0 or len(expert_indexes) < 3:
            continue  # 找不到投标人列，或专家不足 3 位，无法判断离群

        entries: list[tuple[str, list[float], float | None]] = []
        for row in table.rows:
            if name_index >= len(row):
                continue
            name = row[name_index].strip()
            scores = []
            for index in expert_indexes:
                value = _number(row[index]) if index < len(row) else None
                if value is not None:
                    scores.append(value)
            if not name or len(scores) < 3:
                continue
            total = _number(row[total_index]) if total_index is not None and total_index < len(row) else None
            entries.append((name, scores, total))
        if len(entries) < 2:
            continue

        # 1) 专家打分离群：逐个专家看他对各家的打分分布
        for position, expert_pos in enumerate(expert_indexes):
            column = [scores[position] for _, scores, _ in entries if position < len(scores)]
            if len(column) < 3:
                continue
            median = statistics.median(column)
            deviations = [abs(value - median) for value in column]
            mad = statistics.median(deviations)
            # MAD 为 0（多数打分完全相同）时退回用平均绝对偏差，避免除零
            scale = mad * MAD_TO_SIGMA if mad > 0 else (statistics.fmean(deviations) or 0.0)
            if scale <= 0:
                continue
            for name, scores, _ in entries:
                if position >= len(scores):
                    continue
                value = scores[position]
                delta = value - median
                if abs(delta) < MIN_DELTA or abs(delta) < OUTLIER_FACTOR * scale:
                    continue
                direction = "偏高" if delta > 0 else "偏低"
                header = table.headers[expert_pos]
                grade = "疑似异常" if abs(delta) >= SERIOUS_DELTA else "一般关注"
                others = "、".join(f"{n}：{s[position]:g}" for n, s, _ in entries if position < len(s) and n != name)
                findings.append(
                    ScoringFinding(
                        kind="expert_outlier",
                        grade=grade,
                        title=f"{header}对「{name}」打分异常{direction}",
                        fact=(
                            f"「{header}」给「{name}」打分 {value:g}，"
                            f"该专家给本表其他投标人的中位分为 {median:g} 分，"
                            f"偏离 {delta:+.1f} 分。"
                        ),
                        reason=(
                            f"同一位专家对本表各家的打分通常在同一区间内，对单独一家出现 {abs(delta):.0f} 分的"
                            f"系统性{direction}，属于评分倾向异常。单次偏离不足以认定串通，需结合该专家的"
                            "评分明细与是否存在利益关系核实。"
                        ),
                        suggestion=(
                            "调取该专家的分项评分表，核对是否存在客观项给分不一致；"
                            "如确实偏高（偏低），在评标报告中记录并由评标委员会复核。"
                        ),
                        evidence=[
                            (f"{header} · 本方得分", f"{name}：{value:g}"),
                            (f"{header} · 对其他投标人", others),
                        ],
                    )
                )

        # 2) 合计不等于各位专家之和：可核对的事实，直接指出算错
        if total_index is not None:
            for name, scores, total in entries:
                if total is None:
                    continue
                expected = sum(scores)
                if abs(total - expected) > 0.01:
                    findings.append(
                        ScoringFinding(
                            kind="total_mismatch",
                            grade="疑似异常",
                            title=f"「{name}」合计与各专家给分之和不一致",
                            fact=f"表中合计为 {total:g}，各专家给分之和为 {expected:g}，相差 {total - expected:+.1f} 分。",
                            reason="合计与分项之和不一致属于计算错误，会直接影响排序与中标结果。",
                            suggestion="核对原始评分表，更正合计值后重新确认排序。",
                            evidence=[("合计", f"{total:g}"), ("各专家之和", f"{expected:g}")],
                        )
                    )
    return findings
