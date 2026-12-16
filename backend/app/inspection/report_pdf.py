"""风险分析报告 PDF 导出。

与 Word/Excel 同源：共用 report 的取数函数，版式单独用 reportlab 排。
面向阅读：封面、分析摘要与问题大类归纳、按大类分组的线索、关联关系、未分析事项、复核记录、附录。
中文字体：优先系统里的微软雅黑 / 黑体；找不到时退回 reportlab 自带的 STSong-Light，保证能出文件。
"""

from __future__ import annotations

import io
import os
from datetime import datetime
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.inspection import report as base
from app.models import Finding, FindingReview, Project, Run, RunStep
from app.schemas.inspection import STAGE_LABEL

FONT = "ReportCN"
FONT_BOLD = "ReportCN-Bold"

PRIMARY = colors.HexColor("#1E5BA3")
DEEP = colors.HexColor("#143A66")
INK = colors.HexColor("#1F2A37")
MUTED = colors.HexColor("#5A6B80")
SOFT = colors.HexColor("#F2F5F9")
LINE = colors.HexColor("#DDE4EC")

GRADE_COLOR = {
    "重点核查": colors.HexColor("#B02A23"),
    "重点关注": colors.HexColor("#B02A23"),
    "疑似异常": colors.HexColor("#A05A05"),
    "疑似风险": colors.HexColor("#A05A05"),
    "一般关注": colors.HexColor("#0E6D85"),
    "未发现异常": colors.HexColor("#0A7950"),
    "暂无法评级": colors.HexColor("#4C596B"),
}


def _font_files() -> tuple[Path | None, Path | None]:
    """返回本机可用的中文正文字体与粗体路径；没有就返回 None。"""
    windows = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    candidates = [
        (windows / "msyh.ttc", windows / "msyhbd.ttc"),
        (windows / "simhei.ttf", None),
        (Path("/usr/share/fonts/truetype/wqy/wqy-microhei.ttc"), None),
    ]
    for regular, bold in candidates:
        if regular.exists():
            return regular, bold if bold and bold.exists() else None
    return None, None


def _register_fonts() -> tuple[str, str]:
    """注册中文字体；同一进程只注册一次。"""
    names = pdfmetrics.getRegisteredFontNames()
    if FONT in names and FONT_BOLD in names:
        return FONT, FONT_BOLD
    regular, bold = _font_files()
    if regular is not None:
        try:
            pdfmetrics.registerFont(TTFont(FONT, str(regular), subfontIndex=0))
            if bold is not None:
                pdfmetrics.registerFont(TTFont(FONT_BOLD, str(bold), subfontIndex=0))
            else:
                pdfmetrics.registerFont(TTFont(FONT_BOLD, str(regular), subfontIndex=0))
            return FONT, FONT_BOLD
        except Exception:  # noqa: BLE001 - 字体文件损坏时退回内置
            pass
    if "STSong-Light" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    return "STSong-Light", "STSong-Light"


def _styles(regular: str, bold: str) -> dict[str, ParagraphStyle]:
    return {
        "title": ParagraphStyle("t", fontName=bold, fontSize=24, leading=32, alignment=TA_CENTER, textColor=DEEP),
        "subtitle": ParagraphStyle("st", fontName=regular, fontSize=11, leading=18, alignment=TA_CENTER, textColor=MUTED),
        "h1": ParagraphStyle("h1", fontName=bold, fontSize=15, leading=24, textColor=DEEP, spaceBefore=10, spaceAfter=6),
        "h2": ParagraphStyle("h2", fontName=bold, fontSize=11.5, leading=18, textColor=INK, spaceBefore=7, spaceAfter=3),
        "body": ParagraphStyle("b", fontName=regular, fontSize=9.5, leading=16, textColor=INK),
        "small": ParagraphStyle("s", fontName=regular, fontSize=8, leading=12, textColor=MUTED),
        "cell": ParagraphStyle("c", fontName=regular, fontSize=8.5, leading=13, textColor=INK),
        "cellhead": ParagraphStyle("ch", fontName=bold, fontSize=8.8, leading=13, textColor=colors.white),
    }


def _p(text: str, style: ParagraphStyle) -> Paragraph:
    """把纯文本转成 Paragraph；文本里的尖括号、& 必须转义。"""
    safe = str(text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return Paragraph(safe.replace("\n", "<br/>"), style)


def _table(headers: tuple[str, ...] | list[str], rows: list[list[str]], widths: list[float], styles: dict[str, ParagraphStyle]) -> Table:
    data = [[_p(h, styles["cellhead"]) for h in headers]]
    for row in rows:
        data.append([_p(cell, styles["cell"]) for cell in row])
    table = Table(data, colWidths=widths, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), PRIMARY),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("GRID", (0, 0), (-1, -1), 0.4, LINE),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, SOFT]),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return table


def _bar_chart(category_rows: list[dict[str, str]], styles: dict[str, ParagraphStyle]) -> Table:
    """问题大类的相对条数：一条一行，最多一类的满格为 10 格；统一品牌蓝，不用大面积红色。"""
    max_count = max(int(row["线索数"]) for row in category_rows)
    # 列：大类(1) + 10 格条 + 条数(1) = 12 列
    head = [_p("问题大类", styles["small"])] + [""] * 10 + [_p("条数", styles["small"])]
    data: list[list] = [head]
    style = [
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 2.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
        ("LINEBELOW", (0, 0), (-1, 0), 0.4, LINE),
        ("LEFTPADDING", (0, 0), (-1, -1), 2),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2),
    ]
    for idx, row in enumerate(category_rows):
        count = int(row["线索数"])
        lit = max(1, min(10, round(count * 10 / max_count)))
        cells: list = [_p(row["问题大类"], styles["small"])]
        cells.extend([""] * 10)
        cells.append(_p(f"{count} 条", styles["small"]))
        data.append(cells)
        for col in range(1, 1 + lit):
            style.append(("BACKGROUND", (col, idx + 1), (col, idx + 1), PRIMARY))
        for col in range(1 + lit, 11):
            style.append(("BACKGROUND", (col, idx + 1), (col, idx + 1), SOFT))
    widths = [32 * mm] + [9.5 * mm] * 10 + [16 * mm]
    table = Table(data, colWidths=widths)
    table.setStyle(TableStyle(style))
    return table


def build_pdf(
    project: Project, run: Run, findings: list[Finding], steps: list[RunStep], reviews: list[FindingReview]
) -> bytes:
    regular, bold = _register_fonts()
    styles = _styles(regular, bold)
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=18 * mm,
        bottomMargin=16 * mm,
        title=f"{project.name} · 风险分析报告",
        author=project.created_by or "慧眼识标",
    )

    def footer(canvas, doc_obj):  # noqa: ANN001 - reportlab 回调签名
        canvas.saveState()
        canvas.setFont(regular, 7.5)
        canvas.setFillColor(MUTED)
        canvas.drawString(18 * mm, 10 * mm, "线索不是认定结论。是否构成围标串标，由招标人与监管部门认定。")
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"第 {doc_obj.page} 页")
        canvas.restoreState()

    story: list = []
    cover = base._cover(project, run, findings, reviews)
    summary = run.summary or {}
    stage_label = STAGE_LABEL.get(run.stage, run.stage)
    sorted_findings = base._sorted(findings)
    finding_numbers, judgement_points = base._citation_view(run, findings)

    # ---------- 封面 ----------
    story.append(Spacer(1, 50 * mm))
    story.append(_p("风险分析报告", styles["title"]))
    story.append(Spacer(1, 8 * mm))
    story.append(_p(project.name, styles["subtitle"]))
    story.append(Spacer(1, 4 * mm))
    story.append(_p(f"{stage_label} · 报告日期 {cover['报告日期']}", styles["subtitle"]))
    story.append(Spacer(1, 26 * mm))
    cover_rows = [[cover[h] for h in base.COVER_HEADERS]]
    story.append(_table(list(base.COVER_HEADERS), cover_rows, [42 * mm, 38 * mm, 34 * mm, 34 * mm, 28 * mm], styles))
    if run.stage == "mid" and summary.get("rating"):
        story.append(Spacer(1, 8 * mm))
        story.append(_p(f"项目风险等级：{summary.get('rating')}", styles["h2"]))
        if summary.get("rating_reason"):
            story.append(_p(f"定级依据：{summary.get('rating_reason')}", styles["body"]))
    story.append(PageBreak())

    # ---------- 一、分析摘要 ----------
    story.append(_p("一、分析摘要", styles["h1"]))
    story.append(
        _table(["项目", "内容"], [[k, v] for k, v in base._overview(project, run, findings)], [42 * mm, 136 * mm], styles)
    )
    for point in judgement_points:
        if point["headline"]:
            story.append(_p(f"项目级研判：{point['headline']}", styles["body"]))
        if point["text"]:
            story.append(_p(point["text"], styles["body"]))
        if point["references"]:
            story.append(_p("依据：线索 " + "、".join(str(number) for number in point["references"]), styles["small"]))
    story.append(Spacer(1, 4 * mm))
    story.append(_p("问题大类归纳", styles["h2"]))
    category_rows = base._category_summary(findings)
    if category_rows:
        story.append(_p("按线索数从多到少排列；占比为该类线索占全部线索的比例。", styles["small"]))
        story.append(Spacer(1, 1.5 * mm))
        rows = [[row["问题大类"], row["线索数"], row["最高等级"], row["占比"], row["涉及规则"]] for row in category_rows]
        story.append(_table(list(base.CATEGORY_HEADERS), rows, [32 * mm, 14 * mm, 20 * mm, 12 * mm, 100 * mm], styles))
        story.append(Spacer(1, 3 * mm))
        story.append(_bar_chart(category_rows, styles))
    else:
        story.append(_p("本次分析没有形成线索，无问题大类可归纳。", styles["body"]))

    # ---------- 二、线索清单（按大类分组） ----------
    story.append(Spacer(1, 4 * mm))
    story.append(_p("二、线索清单", styles["h1"]))
    if not sorted_findings:
        story.append(_p("已查范围内未发现异常。", styles["body"]))
    else:
        grouped: dict[str, list[Finding]] = {}
        for finding in sorted_findings:
            grouped.setdefault(finding.category_name or "未分类", []).append(finding)
        for category, items in grouped.items():
            story.append(_p(f"{category}（{len(items)} 条）", styles["h2"]))
            for finding in items:
                block = [
                    _p(f"{finding_numbers[finding.id]}. {finding.rule_id} · [{finding.grade}] {finding.title}", styles["body"]),
                    _p(f"事实：{finding.fact or '—'}", styles["small"]),
                    _p(f"判断理由：{finding.reason or '—'}", styles["small"]),
                    _p(f"证据：{base._evidence_text(finding)}", styles["small"]),
                    _p(f"依据：{finding.basis or '—'}", styles["small"]),
                    _p(f"建议：{finding.suggestion or '—'}", styles["small"]),
                    Spacer(1, 1.5 * mm),
                ]
                story.append(KeepTogether(block))

    # ---------- 三、关联关系 ----------
    story.append(PageBreak())
    story.append(_p("三、关联关系", styles["h1"]))
    relations = base._relations(findings)
    if relations:
        story.append(_p(base.RELATION_NOTE, styles["small"]))
        story.append(Spacer(1, 1.5 * mm))
        rows = [[r[h] for h in base.RELATION_HEADERS] for r in relations]
        story.append(_table(list(base.RELATION_HEADERS), rows, [29 * mm, 42 * mm, 37 * mm, 48 * mm, 22 * mm], styles))
    else:
        story.append(_p(base.NO_RELATIONS, styles["body"]))

    # ---------- 四、未分析事项 ----------
    story.append(_p("四、未分析事项", styles["h1"]))
    notes = summary.get("notes") or []
    if notes:
        for item in notes:
            story.append(_p(f"· {item}", styles["body"]))
    else:
        story.append(_p("无。", styles["body"]))

    # ---------- 五、复核记录 ----------
    story.append(_p("五、复核记录", styles["h1"]))
    review_rows = base._review_rows(findings, reviews)
    if review_rows:
        rows = [[r[h] for h in base.REVIEW_HEADERS] for r in review_rows]
        story.append(
            _table(list(base.REVIEW_HEADERS), rows, [24 * mm, 36 * mm, 12 * mm, 16 * mm, 16 * mm, 18 * mm, 56 * mm], styles)
        )
    else:
        story.append(_p(base.NO_REVIEWS, styles["body"]))

    # ---------- 六、分析过程 ----------
    story.append(_p("六、分析过程", styles["h1"]))
    steps_rows = [[str(s.seq), s.name, s.status, str(s.detail)[:200]] for s in steps]
    if steps_rows:
        story.append(_table(["序号", "步骤", "状态", "明细"], steps_rows, [12 * mm, 42 * mm, 18 * mm, 106 * mm], styles))

    # ---------- 附录 ----------
    story.append(_p("附录", styles["h1"]))
    story.append(_p("证据索引", styles["h2"]))
    evidence_rows = base._evidence_index(findings)
    if evidence_rows:
        rows = [[r[h] for h in base.EVIDENCE_HEADERS] for r in evidence_rows]
        story.append(_table(list(base.EVIDENCE_HEADERS), rows, [50 * mm, 22 * mm, 106 * mm], styles))
    else:
        story.append(_p(base.NO_EVIDENCE, styles["body"]))
    story.append(Spacer(1, 3 * mm))
    story.append(_p(f"规则版本：{base._rules_version(run.stage)}", styles["small"]))
    story.append(_p(f"法规版本：{'、'.join(base._law_versions(findings)) or '—'}", styles["small"]))
    story.append(Spacer(1, 2 * mm))
    story.append(_p(f"生成时间：{datetime.now():%Y-%m-%d %H:%M}", styles["small"]))

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()
