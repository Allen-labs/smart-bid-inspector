"""风险分析报告与导出：Word、Excel、JSON。

导出件带封面（项目名称、阶段、编制人、复核人、日期）、分析摘要、线索清单、
关联关系（不能绘图时降级为“主体、关系、对象、证据”四列表格）、未分析事项、
复核记录（每一次复核都留痕）与附录（证据索引、规则版本、法规版本）。
没有复核的线索如实标注“待复核”。
"""

from __future__ import annotations

import io
import re
from datetime import datetime

import yaml
from docx import Document as DocxDocument
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt
from openpyxl import Workbook

from app.core.config import PACKS_DIR
from app.models import Finding, FindingReview, Project, Run, RunStep
from app.schemas.inspection import REVIEW_ACTION_LABEL, STAGE_LABEL

GRADE_ORDER = {"重点关注": 0, "重点核查": 0, "疑似风险": 1, "疑似异常": 1, "一般关注": 2}
REVIEW_LABEL = {"pending": "待复核", "accepted": "已采纳", "rejected": "已驳回"}

COVER_HEADERS = ("项目名称", "分析阶段", "编制人", "复核人", "报告日期")
RELATION_HEADERS = ("主体", "关系", "对象", "证据", "关系类型")
REVIEW_HEADERS = ("时间", "线索", "动作", "原等级", "新等级", "复核人", "理由")
EVIDENCE_HEADERS = ("文件", "页码", "摘录")
CATEGORY_HEADERS = ("问题大类", "线索数", "最高等级", "占比", "涉及规则")

NO_RELATIONS = "已查范围内未发现关联关系"
RELATION_NOTE = "关联图谱未绘制，降级为关系表格；企业登记关联与文件/行为证据分别标注。"
NO_REVIEWS = "本次运行尚未复核。"
NO_EVIDENCE = "没有线索，无证据可索引。"

PRE_RULES_FILE = PACKS_DIR / "lighting-maintenance" / "rules" / "pre_tender.yaml"
MID_RULES_VERSION = "投标文件分析规则（代码内置，随程序版本发布）"


def _sorted(findings: list[Finding]) -> list[Finding]:
    return sorted(findings, key=lambda f: (GRADE_ORDER.get(f.grade, 9), f.category, f.rule_id))


GRADE_RANK = {"重点关注": 0, "重点核查": 0, "疑似风险": 1, "疑似异常": 1, "一般关注": 2, "暂无法评级": 3, "未发现异常": 4}


def _category_summary(findings: list[Finding]) -> list[dict[str, str]]:
    """按问题大类归纳：条数、最高等级、占比、涉及的规则编号。按条数从多到少。"""
    if not findings:
        return []
    grouped: dict[str, list[Finding]] = {}
    for finding in findings:
        grouped.setdefault(finding.category_name or finding.category or "未分类", []).append(finding)
    total = len(findings)
    rows: list[dict[str, str]] = []
    for name, items in grouped.items():
        grades = sorted({item.grade for item in items}, key=lambda g: GRADE_RANK.get(g, 9))
        rules: list[str] = []
        for item in sorted(items, key=lambda f: f.rule_id):
            if item.rule_id and item.rule_id not in rules:
                rules.append(item.rule_id)
        rows.append(
            {
                "问题大类": name,
                "线索数": str(len(items)),
                "最高等级": grades[0] if grades else "—",
                "占比": f"{round(len(items) * 100 / total)}%",
                "涉及规则": "、".join(rules) or "—",
            }
        )
    rows.sort(key=lambda row: -int(row["线索数"]))
    return rows


def _where(item: dict) -> str:
    """证据的出处：文件 + 页码。页码为 0 表示不是页面上的文字，而是文档属性或平台数据。"""
    name = item.get("file_name") or item.get("bidder_name") or "材料"
    page = item.get("page_no") or 0
    return f"{name} 第 {page} 页" if page else f"{name}（文档属性）"


def _evidence_text(finding: Finding) -> str:
    parts = []
    for item in finding.evidence or []:
        who = item.get("bidder_name") or item.get("file_name") or "材料"
        page = item.get("page_no") or 0
        where = f"{who} 第 {page} 页" if page else f"{who}（文档属性）"
        parts.append(f"{where}：“{(item.get('quote') or '')[:80]}”")
    return "；".join(parts) or "—"


def _overview(project: Project, run: Run, findings: list[Finding]) -> list[tuple[str, str]]:
    summary = run.summary or {}
    rows = [
        ("项目", project.name),
        ("分析阶段", STAGE_LABEL.get(run.stage, run.stage)),
        ("运行编号", run.id),
        ("完成时间", run.finished_at.strftime("%Y-%m-%d %H:%M") if run.finished_at else "—"),
        ("分析方式", "规则初筛 + 智能研判" if run.mode == "rule+model" else "规则命中（未启用模型研判）"),
        ("线索总数", str(len(findings))),
    ]
    if run.stage == "mid":
        rows.append(("项目等级", str(summary.get("rating", "—"))))
        rows.append(("评级理由", str(summary.get("rating_reason", "—"))))
    else:
        rows.append(("已查条款", str(summary.get("units", "—"))))
        rows.append(("规则初筛候选", str(summary.get("candidates", "—"))))
    return rows


def _cover(project: Project, run: Run, findings: list[Finding], reviews: list[FindingReview]) -> dict[str, str]:
    """封面：项目名称、阶段、编制人、复核人、日期。复核人取历次复核里出现过的人。"""
    reviewers: list[str] = []
    for review in reviews:
        if review.reviewer and review.reviewer not in reviewers:
            reviewers.append(review.reviewer)
    for finding in findings:
        if finding.reviewer and finding.reviewer not in reviewers:
            reviewers.append(finding.reviewer)
    return {
        "项目名称": project.name,
        "分析阶段": STAGE_LABEL.get(run.stage, run.stage),
        "编制人": project.created_by or "系统自动生成",
        "复核人": "、".join(reviewers) or "尚未复核",
        "报告日期": (run.finished_at.astimezone().date() if run.finished_at else datetime.now().date()).strftime("%Y-%m-%d"),
    }


def _review_rows(findings: list[Finding], reviews: list[FindingReview]) -> list[dict[str, str]]:
    """复核记录：每一次复核一行，按时间倒序，早先的复核不会被后一次抹掉。"""
    by_id = {finding.id: finding for finding in findings}
    rows: list[dict[str, str]] = []
    for review in reviews:
        finding = by_id.get(review.finding_id)
        rows.append(
            {
                "时间": review.created_at.strftime("%Y-%m-%d %H:%M:%S"),
                "线索": f"{finding.rule_id} {finding.title}" if finding else review.finding_id,
                "动作": REVIEW_ACTION_LABEL.get(review.action, review.action),
                "原等级": review.old_grade or "—",
                "新等级": review.new_grade or "—",
                "复核人": review.reviewer,
                "理由": review.note or "—",
            }
        )
    return rows


def _evidence_index(findings: list[Finding]) -> list[dict[str, str]]:
    """附录里的证据索引：文件、页码、摘录。摘录来自解析层，不是模型编的。"""
    rows: list[dict[str, str]] = []
    for finding in _sorted(findings):
        for item in finding.evidence or []:
            page = item.get("page_no") or 0
            rows.append(
                {
                    "文件": item.get("file_name") or item.get("bidder_name") or "材料",
                    "页码": f"第 {page} 页" if page else "文档属性",
                    "摘录": (item.get("quote") or "")[:120],
                }
            )
    return rows


def _relations(findings: list[Finding]) -> list[dict[str, str]]:
    """关联关系四列表格：主体=投标人或材料，关系=规则名称，对象=证据里的另一方或条款，证据=文件+页码。"""
    rows: list[dict[str, str]] = []
    seen: set[tuple[str, str, str, str]] = set()
    for finding in _sorted(findings):
        evidence = finding.evidence or []
        if not evidence:
            continue
        parties: list[str] = []
        places: list[str] = []
        for item in evidence:
            who = str(item.get("bidder_name") or item.get("file_name") or "").strip()
            if who and who not in parties:
                parties.append(who)
            where = _where(item)
            if where not in places:
                places.append(where)
        relation = finding.title or finding.category_name or finding.rule_id
        where_text = "；".join(places)
        if len(parties) >= 2:
            targets = [(parties[0], other) for other in parties[1:]]
        else:
            quote = " ".join(str(evidence[0].get("quote") or "").split())[:40]
            targets = [(parties[0] if parties else "材料", f"条款：{quote}" if quote else "条款")]
        for subject, target in targets:
            row = (subject, relation, target, where_text)
            if row in seen:
                continue
            seen.add(row)
            rows.append(
                {
                    "主体": subject,
                    "关系": relation,
                    "对象": target,
                    "证据": where_text,
                    "关系类型": "企业登记关联" if finding.category == "B6" or finding.rule_id.startswith("B6-") else "文件/行为证据",
                }
            )
    return rows


def _rules_version(stage: str) -> str:
    if stage != "pre":
        return MID_RULES_VERSION
    try:
        data = yaml.safe_load(PRE_RULES_FILE.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return "未知"
    return str(data.get("version") or "未知")


def _law_versions(findings: list[Finding]) -> list[str]:
    """法规版本：本次线索实际援引的依据条款，去重后按出现顺序列出。"""
    seen: list[str] = []
    for finding in _sorted(findings):
        for item in (finding.basis or "").split("、"):
            item = item.strip()
            if item and item not in seen:
                seen.append(item)
    return seen


def _history_by_finding(reviews: list[FindingReview]) -> dict[str, list[FindingReview]]:
    grouped: dict[str, list[FindingReview]] = {}
    for review in reviews:
        grouped.setdefault(review.finding_id, []).append(review)
    return grouped


def _review_dict(review: FindingReview) -> dict:
    return {
        "时间": review.created_at.strftime("%Y-%m-%d %H:%M:%S"),
        "动作": REVIEW_ACTION_LABEL.get(review.action, review.action),
        "原等级": review.old_grade,
        "新等级": review.new_grade,
        "复核人": review.reviewer,
        "理由": review.note,
    }


def _normalized_title(value: object) -> str:
    return " ".join(str(value or "").split())


def _citation_view(run: Run, findings: list[Finding]) -> tuple[dict[str, int], list[dict]]:
    """返回 Finding.id → 展示编号，以及已经按 ID 解析的研判要点。

    新运行只认 finding_id。历史运行没有 ID 时，仅在 rule_id + 标题（含 describe 的截断标题）
    唯一匹配时回退；重复标题不猜。未映射的线索也会编号，但那些编号绝不反向充当引用关系。
    """
    ordered = _sorted(findings)
    by_id = {finding.id: finding for finding in findings}
    summary = run.summary or {}
    judgement = summary.get("judgement") if isinstance(summary.get("judgement"), dict) else {}
    rows = judgement.get("clues") if isinstance(judgement.get("clues"), list) else []
    numbers: dict[str, int] = {}
    number_to_id: dict[int, str] = {}
    used_numbers: set[int] = set()
    for position, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            continue
        raw_n = row.get("n", position)
        n = int(raw_n) if isinstance(raw_n, int) and not isinstance(raw_n, bool) else 0
        if n < 1 or n in used_numbers:
            continue
        finding: Finding | None = None
        raw_id = row.get("finding_id")
        if raw_id:
            # 提供了 ID 就不能在 ID 失效时退回同规则的另一条。
            finding = by_id.get(str(raw_id))
        else:
            rule_id = str(row.get("rule_id") or "")
            title = _normalized_title(row.get("title"))
            candidates = [
                item
                for item in findings
                if item.rule_id == rule_id
                and title
                and (_normalized_title(item.title) == title or _normalized_title(item.title).startswith(title))
            ]
            if len(candidates) == 1:
                finding = candidates[0]
        if finding is None or finding.id in numbers:
            continue
        numbers[finding.id] = n
        number_to_id[n] = finding.id
        used_numbers.add(n)

    # 仅为未进入研判索引的线索补展示号；不写入 number_to_id，避免制造旧数据引用。
    next_number = 1
    for finding in ordered:
        if finding.id in numbers:
            continue
        while next_number in used_numbers:
            next_number += 1
        numbers[finding.id] = next_number
        used_numbers.add(next_number)

    points: list[dict] = []
    raw_points = judgement.get("points") if isinstance(judgement.get("points"), list) else []
    for point in raw_points:
        if not isinstance(point, dict) or not str(point.get("text") or "").strip():
            continue
        references: list[int] = []
        if "finding_ids" in point:
            raw_ids = point.get("finding_ids") if isinstance(point.get("finding_ids"), list) else []
            for finding_id in raw_ids:
                number = numbers.get(str(finding_id))
                if number is not None and number not in references:
                    references.append(number)
        else:
            raw_clues = point.get("clues") if isinstance(point.get("clues"), list) else []
            for raw_n in raw_clues:
                if not isinstance(raw_n, int) or isinstance(raw_n, bool):
                    continue
                finding_id = number_to_id.get(raw_n)
                number = numbers.get(finding_id or "")
                if number is not None and number not in references:
                    references.append(number)
        points.append(
            {
                "text": re.sub(r"\s*\[\d{1,3}\]", "", str(point.get("text") or "")).strip(),
                "references": references,
                "headline": "",
            }
        )
    if points:
        points[0]["headline"] = str(judgement.get("headline") or "")
    elif judgement.get("headline"):
        points.append({"text": "", "references": [], "headline": str(judgement.get("headline"))})
    return numbers, points


def build_json(
    project: Project, run: Run, findings: list[Finding], steps: list[RunStep], reviews: list[FindingReview]
) -> dict:
    relations = _relations(findings)
    history = _history_by_finding(reviews)
    return {
        "封面": _cover(project, run, findings, reviews),
        "项目": project.name,
        "阶段": STAGE_LABEL.get(run.stage, run.stage),
        "运行编号": run.id,
        "生成时间": datetime.now().isoformat(timespec="seconds"),
        "分析方式": run.mode,
        "汇总": run.summary or {},
        "问题大类": {"列": list(CATEGORY_HEADERS), "行": _category_summary(findings)},
        "分析过程": [{"步骤": s.name, "状态": s.status, "明细": s.detail} for s in steps],
        "线索": [
            {
                "finding_id": f.id,
                "编号": f.rule_id,
                "特征": f.category_name,
                "标题": f.title,
                "等级": f.grade,
                "事实": f.fact or "—",
                "判断理由": f.reason,
                "其他合理解释": f.other_explanations,
                "修改建议": f.suggestion,
                "依据": f.basis,
                "证据": f.evidence,
                "复核": REVIEW_LABEL.get(f.review_status, f.review_status),
                "复核意见": f.review_note,
                "复核历史": [_review_dict(r) for r in history.get(f.id, [])],
            }
            for f in _sorted(findings)
        ],
        "复核记录": _review_rows(findings, reviews),
        "关联关系": {
            "列": list(RELATION_HEADERS),
            "行": relations,
            "说明": NO_RELATIONS if not relations else RELATION_NOTE,
        },
        "附录": {
            "证据索引": _evidence_index(findings),
            "规则版本": _rules_version(run.stage),
            "法规版本": _law_versions(findings) or ["—"],
        },
    }


def _docx_table(doc, headers: tuple[str, ...], rows: list[dict[str, str]]):
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    for cell, header in zip(table.rows[0].cells, headers, strict=True):
        cell.text = header
    for row in rows:
        cells = table.add_row().cells
        for cell, header in zip(cells, headers, strict=True):
            cell.text = str(row.get(header, ""))
    return table


def _docx_pairs(doc, rows: list[tuple[str, str]]):
    table = doc.add_table(rows=0, cols=2)
    table.style = "Table Grid"
    for label, value in rows:
        cells = table.add_row().cells
        cells[0].text = label
        cells[1].text = value
    return table


def build_docx(
    project: Project, run: Run, findings: list[Finding], steps: list[RunStep], reviews: list[FindingReview]
) -> bytes:
    doc = DocxDocument()
    style = doc.styles["Normal"]
    style.font.name = "微软雅黑"
    style.font.size = Pt(10.5)
    sorted_findings = _sorted(findings)
    finding_numbers, judgement_points = _citation_view(run, findings)

    # 封面：项目名称、阶段、编制人、复核人、日期
    cover_title = doc.add_heading("封面", level=0)
    cover_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for text in (project.name, STAGE_LABEL.get(run.stage, run.stage)):
        paragraph = doc.add_paragraph(text)
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _docx_table(doc, COVER_HEADERS, [_cover(project, run, findings, reviews)])
    doc.add_page_break()

    title = doc.add_heading(f"{project.name} · 风险分析报告", level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    note = doc.add_paragraph(f"{STAGE_LABEL.get(run.stage, run.stage)}｜生成时间 {datetime.now():%Y-%m-%d %H:%M}")
    note.alignment = WD_ALIGN_PARAGRAPH.CENTER

    doc.add_heading("一、分析摘要", level=1)
    _docx_pairs(doc, _overview(project, run, findings))
    for point in judgement_points:
        if point["headline"]:
            paragraph = doc.add_paragraph()
            paragraph.add_run("项目级研判：").bold = True
            paragraph.add_run(point["headline"])
        if point["text"]:
            doc.add_paragraph(point["text"])
        if point["references"]:
            doc.add_paragraph("依据：线索 " + "、".join(str(number) for number in point["references"]))

    doc.add_heading("二、问题大类归纳", level=1)
    category_rows = _category_summary(findings)
    if category_rows:
        doc.add_paragraph("按问题大类汇总，条数从多到少；具体线索在下一节按大类展开。")
        _docx_table(doc, CATEGORY_HEADERS, category_rows)
    else:
        doc.add_paragraph("本次分析没有形成线索，无问题大类可归纳。")

    doc.add_heading("三、线索清单", level=1)
    if not findings:
        doc.add_paragraph("已查范围内未发现异常。")
    for finding in sorted_findings:
        doc.add_heading(f"{finding_numbers[finding.id]}. [{finding.grade}] {finding.title}", level=2)
        for label, value in (
            ("特征与规则", f"{finding.category_name}（{finding.rule_id}）"),
            ("事实", finding.fact or "—"),
            ("判断理由", finding.reason),
            ("其他合理解释", finding.other_explanations or "无"),
            ("证据", _evidence_text(finding)),
            ("依据", finding.basis or "—"),
            ("建议", finding.suggestion or "—"),
            (
                "复核",
                f"{REVIEW_LABEL.get(finding.review_status, finding.review_status)}"
                + (f"：{finding.review_note}" if finding.review_note else ""),
            ),
        ):
            paragraph = doc.add_paragraph()
            paragraph.add_run(f"{label}：").bold = True
            paragraph.add_run(value)

    doc.add_heading("四、关联关系", level=1)
    relations = _relations(findings)
    if relations:
        doc.add_paragraph(RELATION_NOTE)
        _docx_table(doc, RELATION_HEADERS, relations)
    else:
        doc.add_paragraph(NO_RELATIONS)

    doc.add_heading("五、未分析事项", level=1)
    notes = (run.summary or {}).get("notes") or []
    for item in notes or ["无"]:
        doc.add_paragraph(item, style="List Bullet")

    doc.add_heading("六、复核记录", level=1)
    review_rows = _review_rows(findings, reviews)
    if review_rows:
        doc.add_paragraph("按时间倒序，最新的复核在最前；每一次复核都保留，不覆盖。")
        _docx_table(doc, REVIEW_HEADERS, review_rows)
    else:
        doc.add_paragraph(NO_REVIEWS)

    doc.add_heading("七、分析过程", level=1)
    for step in steps:
        doc.add_paragraph(f"{step.seq}. {step.name}（{step.status}）", style="List Number")

    doc.add_heading("附录", level=1)
    doc.add_heading("证据索引", level=2)
    evidence_rows = _evidence_index(findings)
    if evidence_rows:
        _docx_table(doc, EVIDENCE_HEADERS, evidence_rows)
    else:
        doc.add_paragraph(NO_EVIDENCE)
    doc.add_heading("版本信息", level=2)
    _docx_pairs(
        doc,
        [
            ("规则版本", _rules_version(run.stage)),
            ("法规版本", "、".join(_law_versions(findings)) or "—"),
        ],
    )

    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


def build_xlsx(
    project: Project, run: Run, findings: list[Finding], steps: list[RunStep], reviews: list[FindingReview]
) -> bytes:
    book = Workbook()
    sorted_findings = _sorted(findings)
    finding_numbers, judgement_points = _citation_view(run, findings)

    cover = book.active
    cover.title = "封面"
    cover.append(list(COVER_HEADERS))
    cover_row = _cover(project, run, findings, reviews)
    cover.append([cover_row[header] for header in COVER_HEADERS])
    for column, width in zip("ABCDE", (30, 24, 16, 24, 14), strict=True):
        cover.column_dimensions[column].width = width

    sheet = book.create_sheet("线索清单")
    headers = [
        "序号",
        "等级",
        "特征",
        "规则",
        "标题",
        "事实",
        "判断理由",
        "其他合理解释",
        "证据",
        "依据",
        "建议",
        "复核",
        "复核意见",
    ]
    sheet.append(headers)
    for finding in sorted_findings:
        sheet.append(
            [
                finding_numbers[finding.id],
                finding.grade,
                finding.category_name,
                finding.rule_id,
                finding.title,
                finding.fact or "—",
                finding.reason,
                finding.other_explanations,
                _evidence_text(finding),
                finding.basis,
                finding.suggestion,
                REVIEW_LABEL.get(finding.review_status, finding.review_status),
                finding.review_note,
            ]
        )
    for column, width in zip("ABCDEFGHIJKLM", (6, 12, 16, 10, 34, 30, 46, 30, 60, 26, 40, 10, 30), strict=True):
        sheet.column_dimensions[column].width = width
    sheet.freeze_panes = "A2"

    meta = book.create_sheet("分析摘要")
    meta.append(["项目", project.name])
    for label, value in _overview(project, run, findings):
        meta.append([label, value])
    for point in judgement_points:
        if point["headline"]:
            meta.append(["项目级研判", point["headline"]])
        if point["text"]:
            meta.append(["研判要点", point["text"]])
        if point["references"]:
            meta.append(["依据", "线索 " + "、".join(str(number) for number in point["references"])])
    meta.append([])
    meta.append(["未分析事项"])
    for item in (run.summary or {}).get("notes") or ["无"]:
        meta.append([item])
    meta.column_dimensions["A"].width = 16
    meta.column_dimensions["B"].width = 80

    category_sheet = book.create_sheet("问题大类")
    category_sheet.append(list(CATEGORY_HEADERS))
    category_rows = _category_summary(findings)
    for row in category_rows:
        category_sheet.append([row[header] for header in CATEGORY_HEADERS])
    if not category_rows:
        category_sheet.append(["本次没有线索", "0", "—", "—", "—"])
    for column, width in zip("ABCDE", (24, 10, 12, 8, 30), strict=True):
        category_sheet.column_dimensions[column].width = width
    if category_rows:
        from openpyxl.chart import BarChart, Reference

        category_chart = BarChart()
        category_chart.type = "bar"
        category_chart.title = "问题大类分布（线索数）"
        category_chart.y_axis.title = "线索数"
        category_chart.legend = None
        data = Reference(category_sheet, min_col=2, min_row=1, max_row=1 + len(category_rows))
        cats = Reference(category_sheet, min_col=1, min_row=2, max_row=1 + len(category_rows))
        category_chart.add_data(data, titles_from_data=True)
        category_chart.set_categories(cats)
        category_chart.height = 7
        category_chart.width = 13
        category_sheet.add_chart(category_chart, "G2")

    relation_sheet = book.create_sheet("关联关系")
    relation_sheet.append(list(RELATION_HEADERS))
    relations = _relations(findings)
    for row in relations:
        relation_sheet.append([row[header] for header in RELATION_HEADERS])
    if not relations:
        relation_sheet.append([NO_RELATIONS, "", "", "", ""])
    for column, width in zip("ABCDE", (22, 34, 30, 46, 18), strict=True):
        relation_sheet.column_dimensions[column].width = width
    relation_sheet.freeze_panes = "A2"

    review_sheet = book.create_sheet("复核记录")
    review_sheet.append(list(REVIEW_HEADERS))
    review_rows = _review_rows(findings, reviews)
    for row in review_rows:
        review_sheet.append([row[header] for header in REVIEW_HEADERS])
    if not review_rows:
        review_sheet.append([NO_REVIEWS, "", "", "", "", "", ""])
    for column, width in zip("ABCDEFG", (20, 34, 10, 12, 12, 14, 40), strict=True):
        review_sheet.column_dimensions[column].width = width
    review_sheet.freeze_panes = "A2"

    steps_sheet = book.create_sheet("分析过程")
    steps_sheet.append(["序号", "步骤", "状态", "明细"])
    for step in steps:
        steps_sheet.append([step.seq, step.name, step.status, str(step.detail)])
    steps_sheet.column_dimensions["D"].width = 100

    appendix = book.create_sheet("附录")
    appendix.append(list(EVIDENCE_HEADERS))
    evidence_rows = _evidence_index(findings)
    for row in evidence_rows:
        appendix.append([row[header] for header in EVIDENCE_HEADERS])
    if not evidence_rows:
        appendix.append([NO_EVIDENCE, "", ""])
    appendix.append([])
    appendix.append(["规则版本", _rules_version(run.stage)])
    appendix.append(["法规版本", "、".join(_law_versions(findings)) or "—"])
    for column, width in zip("ABC", (30, 16, 80), strict=True):
        appendix.column_dimensions[column].width = width
    appendix.freeze_panes = "A2"

    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()
