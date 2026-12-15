"""以「竞赛前提示事项.pptx」为母版，制作路演版产品介绍（第二轮）。

做法：
- 直接用母版文件：封面与封底保留母版原页（原地改字，保住 INESA 标志与蓝色背景），
  内容页克隆母版第 2 页（标题 + 左侧竖线 + 右上角水印），清掉示例表格后按页填充。
- 每页一个核心观点，图文结合：真实系统截图（docs/ppt/assets）、原生图表、流程与对照表。
- 配色沿用模板蓝：主色 #1E5BA3，深蓝 #143A66，正文 #1F2A37，弱化 #5A6B80，浅底 #F2F5F9。
"""

from __future__ import annotations

import copy
from pathlib import Path

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

REPO = Path(__file__).resolve().parents[2]
TEMPLATE = REPO.parent.parent / "竞赛前提示事项.pptx"
OUT = REPO / "docs" / "慧眼识标-产品介绍-路演版.pptx"
ASSETS = REPO / "docs" / "ppt" / "assets"

PRIMARY = RGBColor(0x1E, 0x5B, 0xA3)
DEEP = RGBColor(0x14, 0x3A, 0x66)
INK = RGBColor(0x1F, 0x2A, 0x37)
MUTED = RGBColor(0x5A, 0x6B, 0x80)
SOFT = RGBColor(0xF2, 0xF5, 0xF9)
LINE = RGBColor(0xDD, 0xE4, 0xEC)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
GOLD = RGBColor(0x8A, 0x5A, 0x0C)
FONT = "微软雅黑"
M = 0.6
CONTENT_W = 12.1


def set_title(slide, text: str) -> None:
    for shape in slide.shapes:
        if shape.has_text_frame and shape.name == "文本框 41":
            tf = shape.text_frame
            tf.text = text
            for para in tf.paragraphs:
                para.alignment = PP_ALIGN.LEFT
                for run in para.runs:
                    run.font.size = Pt(25)
                    run.font.bold = True
                    run.font.name = FONT
                    run.font.color.rgb = PRIMARY
            shape.width = Inches(10.4)
            return
    raise RuntimeError("title placeholder not found")


def textbox(slide, x, y, w, h, text, size=16, color=INK, bold=False, align=PP_ALIGN.LEFT, spacing=1.3):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = 0
    tf.margin_right = 0
    tf.margin_top = 0
    tf.margin_bottom = 0
    tf.vertical_anchor = MSO_ANCHOR.TOP
    for index, line in enumerate(text.split("\n")):
        para = tf.paragraphs[0] if index == 0 else tf.add_paragraph()
        para.alignment = align
        para.line_spacing = spacing
        run = para.add_run()
        run.text = line
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.name = FONT
        run.font.color.rgb = color
    return box


def rect(slide, x, y, w, h, fill=None, line=None, radius=0.08, shape=MSO_SHAPE.ROUNDED_RECTANGLE):
    s = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        s.adjustments[0] = radius
    if fill is None:
        s.fill.background()
    else:
        s.fill.solid()
        s.fill.fore_color.rgb = fill
    if line is None:
        s.line.fill.background()
    else:
        s.line.color.rgb = line
        s.line.width = Pt(1)
    s.shadow.inherit = False
    if s.has_text_frame:
        s.text_frame.text = ""
    return s


def rule(slide, x, y, w, color=LINE, weight=1.0):
    s = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Pt(weight))
    s.fill.solid()
    s.fill.fore_color.rgb = color
    s.line.fill.background()
    s.shadow.inherit = False


def picture(slide, name: str, x: float, y: float, w: float, caption: str | None = None):
    """16:10 截图，按宽定高，带细边框与说明文字。返回 (右边界, 下边界)。"""
    path = ASSETS / name
    h = w * 10 / 16
    pic = slide.shapes.add_picture(str(path), Inches(x), Inches(y), Inches(w), Inches(h))
    pic.line.color.rgb = LINE
    pic.line.width = Pt(0.75)
    bottom = y + h
    if caption:
        textbox(slide, x, bottom + 0.08, w, 0.3, caption, size=11, color=MUTED)
        bottom += 0.34
    return x + w, bottom


def new_slide(prs, template_slide, title):
    s = prs.slides.add_slide(template_slide.slide_layout)
    for shape in template_slide.shapes:
        if shape.name in {"文本框 41", "矩形 11"}:
            s.shapes._spTree.append(copy.deepcopy(shape._element))
    set_title(s, title)
    return s


def clone_slide(prs, source):
    s = prs.slides.add_slide(source.slide_layout)
    for shape in source.shapes:
        s.shapes._spTree.append(copy.deepcopy(shape._element))
    return s


def drop_slides(prs, indices):
    ns = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
    for idx in sorted(indices, reverse=True):
        sld = list(prs.slides._sldIdLst)[idx]
        prs.part.drop_rel(sld.get(ns))
        prs.slides._sldIdLst.remove(sld)


def set_cover_text(slide, title: str, subtitle: str, date: str) -> None:
    for shape in slide.shapes:
        if not shape.has_text_frame:
            continue
        text = shape.text_frame.text
        if "智启未来" in text:
            tf = shape.text_frame
            tf.clear()
            p1 = tf.paragraphs[0]
            p1.alignment = PP_ALIGN.CENTER
            r1 = p1.add_run()
            r1.text = title
            r1.font.size = Pt(46 if len(title) > 8 else 54)
            r1.font.bold = True
            r1.font.name = FONT
            r1.font.color.rgb = WHITE
            p2 = tf.add_paragraph()
            p2.alignment = PP_ALIGN.CENTER
            pPr = p2._pPr if p2._pPr is not None else p2._p.get_or_add_pPr()
            for child in list(pPr):
                if child.tag.endswith(("buChar", "buAutoNum", "buBlip", "buNone", "buFont", "buSzPct", "buClr")):
                    pPr.remove(child)
            from lxml import etree as _etree
            pPr.append(_etree.SubElement(pPr, "{http://schemas.openxmlformats.org/drawingml/2006/main}buNone"))
            r2 = p2.add_run()
            r2.text = subtitle
            r2.font.size = Pt(24)
            r2.font.name = FONT
            r2.font.color.rgb = WHITE
        elif "2026" in text:
            tf = shape.text_frame
            tf.clear()
            para = tf.paragraphs[0]
            para.alignment = PP_ALIGN.CENTER
            run = para.add_run()
            run.text = date
            run.font.size = Pt(18)
            run.font.name = FONT
            run.font.color.rgb = WHITE


def feature_bars(slide, x, y, w, h, rows):
    """原生横向条形图：特征命中线索数（可编辑）。"""
    data = CategoryChartData()
    data.categories = [name for name, _ in rows]
    data.add_series("线索数", [value for _, value in rows])
    frame = slide.shapes.add_chart(
        XL_CHART_TYPE.BAR_CLUSTERED, Inches(x), Inches(y), Inches(w), Inches(h), data
    )
    chart = frame.chart
    chart.has_legend = False
    chart.has_title = True
    chart.chart_title.text_frame.text = "各特征命中线索数"
    for para in chart.chart_title.text_frame.paragraphs:
        for run in para.runs:
            run.font.size = Pt(13)
            run.font.bold = True
            run.font.name = FONT
            run.font.color.rgb = DEEP
    plot = chart.plots[0]
    plot.gap_width = 55
    plot.has_data_labels = True
    labels = plot.data_labels
    labels.position = XL_LABEL_POSITION.OUTSIDE_END
    labels.font.size = Pt(11)
    labels.font.name = FONT
    labels.font.color.rgb = INK
    series = plot.series[0]
    series.format.fill.solid()
    series.format.fill.fore_color.rgb = PRIMARY
    for i in range(len(rows)):
        point = series.points[i]
        point.format.fill.solid()
        point.format.fill.fore_color.rgb = PRIMARY if i < len(rows) - 1 else GOLD
    cat_axis = chart.category_axis
    cat_axis.tick_labels.font.size = Pt(11)
    cat_axis.tick_labels.font.name = FONT
    cat_axis.tick_labels.font.color.rgb = MUTED
    cat_axis.format.line.color.rgb = LINE
    val_axis = chart.value_axis
    val_axis.has_major_gridlines = False
    val_axis.visible = False
    return frame


def main() -> None:
    prs = Presentation(TEMPLATE)
    cover = prs.slides[0]
    closing_shapes = [copy.deepcopy(sh._element) for sh in cover.shapes]
    template_content = prs.slides[1]

    # ---------- S01 封面：原地改字，保留母版背景与 INESA 标志 ----------
    set_cover_text(cover, "慧眼识标", "招投标围标串标智能风险分析系统", "2026 年 12 月")

    # ---------- S02 三个痛点 ----------
    s = new_slide(prs, template_content, "招标人核查投标人，难在这三件事")
    pains = [
        ("01", "翻不完", "几百页材料人工逐条比对，一个项目就要数天"),
        ("02", "看不出", "文件表面干净，股权、地址、设备的关联藏在材料之外"),
        ("03", "说不清", "即便发现疑点，也难说清依据在哪一页、哪一条规则"),
    ]
    y = 1.66
    for num, head, body in pains:
        textbox(s, M, y, 0.55, 0.42, num, size=18, color=PRIMARY, bold=True)
        textbox(s, M + 0.62, y - 0.04, 4.9, 0.45, head, size=21, color=DEEP, bold=True)
        textbox(s, M + 0.62, y + 0.42, 4.9, 0.6, body, size=13.5, color=MUTED)
        y += 1.22
    picture(s, "ov.png", 6.85, 1.62, 5.55, "总览：一屏看清风险分布、项目清单与特征命中")
    rect(s, M, 5.72, CONTENT_W, 0.72, fill=SOFT)
    textbox(s, M + 0.32, 5.9, CONTENT_W - 0.6, 0.4, "结果：核查依赖个人经验，结论难以复核，风险容易漏过。", size=16, color=DEEP, bold=True)

    # ---------- S03 难点 ----------
    s = new_slide(prs, template_content, "难点是让每条结论都能被复核")
    items = [
        ("规则要能执行", "规则不是清单，而是可比对的判定信号"),
        ("模型要能约束", "模型只提意见，不替人定级"),
        ("证据要能回查", "每条线索回到原件页码与原文"),
        ("过程要能复现", "每一步调用与检索都留痕"),
    ]
    y = 1.62
    for head, body in items:
        rule(s, M, y - 0.12, 6.1)
        textbox(s, M, y, 2.5, 0.42, head, size=17, color=DEEP, bold=True)
        textbox(s, M + 2.55, y + 0.04, 3.55, 0.62, body, size=13, color=MUTED)
        y += 1.16
    picture(s, "analysis.png", 6.95, 1.66, 5.75, "分析页：项目结论、六段链路与关联组证据")

    # ---------- S04 四类能力联动 ----------
    s = new_slide(prs, template_content, "四类能力联动，才跑得出可复核的结论")
    boxes = [
        ("材料解析", "8 类格式\nPDF / Word / Excel"),
        ("规则比对", "55 条规则\n命中即出线索"),
        ("智能研判", "逐条意见\n引文逐字校验"),
        ("知识检索", "19 部法规\n115 条原文"),
    ]
    x = M
    for i, (head, body) in enumerate(boxes):
        rect(s, x, 1.58, 2.78, 1.24, fill=SOFT)
        textbox(s, x + 0.22, 1.72, 2.4, 0.38, head, size=17, color=DEEP, bold=True)
        textbox(s, x + 0.22, 2.14, 2.4, 0.62, body, size=12, color=MUTED)
        if i < 3:
            textbox(s, x + 2.82, 1.98, 0.24, 0.35, "→", size=17, color=PRIMARY, bold=True)
        x += 3.04
    steps = ["解析", "规则比对", "外部事实", "智能研判", "知识召回", "定级自查", "项目归纳", "人工复核"]
    x = M
    for idx, label in enumerate(steps):
        rect(s, x, 3.05, 1.4, 0.52, fill=WHITE, line=LINE, radius=0.2)
        textbox(s, x, 3.17, 1.4, 0.3, label, size=11, color=DEEP, bold=True, align=PP_ALIGN.CENTER)
        if idx < len(steps) - 1:
            textbox(s, x + 1.4, 3.14, 0.18, 0.3, "›", size=13, color=PRIMARY, align=PP_ALIGN.CENTER)
        x += 1.52
    picture(s, "knowledge.png", 0.6, 3.76, 5.55)
    picture(s, "report.png", 6.85, 3.76, 5.55)
    textbox(s, M, 7.28, CONTENT_W, 0.18, "知识库按规则依据召回法规原文；风险分析报告汇总摘要、大类线索与成对证据。", size=9.5, color=MUTED)

    # ---------- S05 与通用 Agent 的区别 ----------
    s = new_slide(prs, template_content, "和直接让通用 Agent 读文件，差在哪")
    rows = [
        ("判定依据", "模型自由发挥", "规则先行，模型只做补充"),
        ("定级", "模型一次给出", "判定表计算，模型不评级"),
        ("证据", "引用可能编造", "引文逐字校验，不过即丢弃"),
        ("过程", "黑盒", "六环留痕，可逐步复现"),
        ("缺资料", "容易当成没问题", "如实标未分析，不编结论"),
    ]
    textbox(s, M, 1.62, 2.4, 0.36, "对比维度", size=13, color=MUTED, bold=True)
    textbox(s, M + 2.5, 1.62, 2.8, 0.36, "通用 Agent", size=13, color=MUTED, bold=True)
    textbox(s, M + 5.6, 1.62, 5.5, 0.36, "慧眼识标", size=13, color=PRIMARY, bold=True)
    y = 2.08
    for dim, a, b in rows:
        rule(s, M, y - 0.1, 11.0)
        textbox(s, M, y, 2.4, 0.36, dim, size=14, color=INK, bold=True)
        textbox(s, M + 2.5, y + 0.02, 2.9, 0.36, a, size=13, color=MUTED)
        textbox(s, M + 5.6, y + 0.02, 5.4, 0.36, b, size=13, color=DEEP, bold=True)
        y += 0.94
    rect(s, M, 6.82, 11.0, 0.56, fill=SOFT)
    textbox(s, M + 0.28, 6.94, 10.4, 0.34, "差的不只是模型：一个给答案，一个给能复核的证据链。", size=13.5, color=DEEP, bold=True)

    # ---------- S06 实测结论 ----------
    s = new_slide(prs, template_content, "实测：5 家投标人，15 条线索，3 个关联组")
    stats = [("5", "投标人"), ("15", "线索"), ("3", "关联组"), ("15", "待复核")]
    x = M
    for num, label in stats:
        rect(s, x, 1.62, 2.78, 1.14, fill=SOFT)
        textbox(s, x + 0.28, 1.72, 2.1, 0.62, num, size=34, color=PRIMARY, bold=True, spacing=1.0)
        textbox(s, x + 0.28, 2.36, 2.1, 0.32, label, size=12.5, color=MUTED, spacing=1.0)
        x += 3.04
    textbox(s, M, 3.0, 12.1, 0.5, "结论：重点核查。主体关联 2 项、行为线索 11 项并存，含法定“视为串通”的强证据。", size=16, color=DEEP, bold=True)
    feature_bars(s, M, 3.62, 5.85, 3.36, [("同人编制", 7), ("文件异常一致", 4), ("联系人一致", 2), ("文件相互混装", 1), ("保证金同源", 1)])
    textbox(s, M + 6.3, 3.68, 5.7, 0.35, "三项因缺资料未分析", size=14, color=DEEP, bold=True)
    textbox(s, M + 6.3, 4.12, 5.7, 0.95, "股东关联 · 约定特定中标 · 陪标\n页面与报告都如实标注，不当作“没问题”", size=13, color=MUTED, spacing=1.45)
    textbox(s, M + 6.3, 5.3, 5.7, 1.5, "规则 55 条全部执行\n模型逐条意见 12 条，引文逐字校验\n定级由判定表计算，不由模型给出", size=13, color=MUTED, spacing=1.5)

    # ---------- S07 一条线索的完整链路 ----------
    s = new_slide(prs, template_content, "一条线索，从规则命中走到人工复核")
    steps = [
        ("规则命中", "B1-01 文档作者相同"),
        ("模型意见", "支持，置信度 0.72"),
        ("引文校验", "两处原文逐字一致"),
        ("并入关联组", "与 11 条线索互证"),
        ("判定表定级", "重点核查"),
        ("人工复核", "待复核，留记录"),
    ]
    x = M
    for i, (head, body) in enumerate(steps):
        rect(s, x, 1.5, 1.86, 1.12, fill=SOFT)
        textbox(s, x + 0.14, 1.62, 1.6, 0.32, head, size=13, color=DEEP, bold=True)
        textbox(s, x + 0.14, 2.0, 1.6, 0.54, body, size=11, color=MUTED)
        if i < len(steps) - 1:
            textbox(s, x + 1.87, 1.9, 0.2, 0.3, "›", size=14, color=PRIMARY)
        x += 2.07
    picture(s, "compare.png", 0.6, 2.78, 6.55, "对照页：红框圈出对应段落，连线标出对齐关系，支持全屏")
    facts = [
        ("原文可回查", "每条证据带文件、页码与原文摘录，可打开原件。"),
        ("模型只提意见", "支持 / 削弱 / 不足以判断 + 置信度；引文不通过即丢弃。"),
        ("定级有依据", "融合决策与修正理由写进线索，复核结果写入报告。"),
        ("三家可并排", "文本、属性、响应三类对照，2–3 家投标文件并排对齐。"),
    ]
    y = 3.02
    for head, body in facts:
        textbox(s, M + 7.2, y, 5.4, 0.32, head, size=13.5, color=DEEP, bold=True)
        textbox(s, M + 7.2, y + 0.34, 5.4, 0.62, body, size=11.5, color=MUTED)
        y += 1.02

    # ---------- S08 六项能力 ----------
    s = new_slide(prs, template_content, "六项能力，共同支撑一条可复核的证据链")
    caps = [
        ("规则库", "55 条比对规则", "可执行、可启停、可调强度"),
        ("知识库", "19 部法规 · 115 条原文", "规则命中后按依据召回"),
        ("实体图谱", "股权、人员与地址", "导入企业快照与历史投标才生效"),
        ("智能体", "逐条意见与依据", "项目级归纳，每条推理带线索序号"),
        ("全网检索", "公开信息补证", "按项目开关，只作未核实线索"),
        ("全链路留痕", "每一步可追溯", "六环、步骤、调用与检索全记录"),
    ]
    y = 1.55
    for idx, (head, fact, body) in enumerate(caps):
        rule(s, M, y - 0.08, 7.1)
        textbox(s, M, y, 1.6, 0.32, head, size=14.5, color=DEEP, bold=True)
        textbox(s, M + 1.65, y + 0.02, 2.5, 0.32, fact, size=12, color=PRIMARY, bold=True)
        textbox(s, M + 4.15, y + 0.02, 2.95, 0.32, body, size=11.5, color=MUTED)
        y += 0.86
    picture(s, "login.png", 7.95, 1.58, 4.75, "登录页：双页对照主视觉与六项能力")

    # ---------- S09 顺序与冲突取舍 ----------
    s = new_slide(prs, template_content, "顺序不颠倒，冲突有取舍")
    order = [
        ("01 解析", "8 类格式，保留页码、段落坐标与文档属性"),
        ("02 规则比对", "55 条规则逐条执行；命中即出线索，停用与强度本次生效"),
        ("03 外部事实", "企业关联与历史投标；没有数据时标未分析"),
        ("04 逐条意见", "模型给支持 / 削弱 / 不足以判断与置信度，引文逐字校验"),
        ("05 融合定级", "判定表计算等级；模型不能直接升级或否决强规则"),
        ("06 知识召回", "按线索的法规依据召回已发布法规原文，写入记录并供归纳引用"),
        ("07 项目归纳", "每条推理必须引用线索序号，引不到即丢弃"),
        ("08 自检留痕", "证据可回查、双方出处齐全、条数一致；六环全程留痕"),
    ]
    y = 1.52
    for idx, (head, body) in enumerate(order):
        rect(s, M, y + 0.06, 0.16, 0.16, fill=PRIMARY, shape=MSO_SHAPE.OVAL)
        textbox(s, M + 0.3, y, 1.45, 0.32, head, size=12.5, color=DEEP, bold=True)
        textbox(s, M + 1.78, y + 0.01, 5.15, 0.34, body, size=11, color=MUTED)
        y += 0.66
    textbox(s, M + 7.3, 1.52, 5.4, 0.34, "冲突怎么取舍", size=14, color=DEEP, bold=True)
    rules_list = [
        ("升级", "模型不能凭空升级；规则未命中、模型新发现只进待人工确认。"),
        ("降级", "强规则被模型反对只降一级并留痕，不会不报。"),
        ("引文", "摘录找不到原文，模型结论一律丢弃。"),
        ("定级", "等级由判定表算，不由模型给；模型只解释与补证。"),
        ("缺资料", "标成未分析并写明缺什么，绝不当成“没问题”。"),
    ]
    y = 2.02
    for head, body in rules_list:
        rect(s, M + 7.3, y, 5.4, 0.76, fill=SOFT)
        textbox(s, M + 7.5, y + 0.1, 0.7, 0.3, head, size=12, color=PRIMARY, bold=True)
        textbox(s, M + 8.2, y + 0.1, 4.35, 0.6, body, size=11, color=INK)
        y += 0.88

    # ---------- S10 一份报告承载全部可复核内容 ----------
    s = new_slide(prs, template_content, "报告：图文表结合，每条线索回得到原件")
    picture(s, "report.png", 0.6, 1.55, 7.15, "风险分析报告（网页、Word、PDF 同源）")
    blocks = [
        ("项目风险等级与定级依据", "摘要、结论构成、按问题类型与投标人的分布"),
        ("按问题大类归纳", "同人编制、文件异常一致等大类，线索条数一目了然"),
        ("成对原文证据", "每条线索列出双方投标文件的页码与摘录，可展开判断理由"),
        ("关联图谱与复核记录", "关联组、未分析事项、复核记录与附录一并成稿"),
    ]
    y = 1.62
    for head, body in blocks:
        textbox(s, M + 8.0, y, 4.7, 0.32, head, size=13.5, color=DEEP, bold=True)
        textbox(s, M + 8.0, y + 0.34, 4.7, 0.6, body, size=11.5, color=MUTED)
        y += 1.05
    textbox(s, M + 8.0, 6.0, 4.7, 0.62, "导出 Word / Excel / PDF，打印按 A4 版式。", size=11.5, color=PRIMARY, bold=True)

    # ---------- S11 边界与下一步 ----------
    s = new_slide(prs, template_content, "不做什么，下一步补什么")
    rect(s, M, 1.6, 5.85, 2.55, fill=SOFT)
    textbox(s, M + 0.3, 1.78, 5.2, 0.4, "现在不做", size=17, color=MUTED, bold=True)
    textbox(s, M + 0.3, 2.3, 5.2, 1.6, "不替代招标人与监管部门的认定\n不给模型放权定级\n不在缺资料时编造结论", size=14, color=INK, spacing=1.6)
    rect(s, M + 6.25, 1.6, 5.85, 2.55, fill=SOFT)
    textbox(s, M + 6.55, 1.78, 5.2, 0.4, "下一步", size=17, color=PRIMARY, bold=True)
    textbox(s, M + 6.55, 2.3, 5.2, 1.6, "接入企业登记与历史投标数据\n扩展行业与地方规则包\n补齐平台级行为画像", size=14, color=INK, spacing=1.6)
    textbox(s, M, 4.55, 12.1, 0.4, "已落地能力（均为真实运行，不是演示开关）", size=15, color=DEEP, bold=True)
    facts = [
        ("8 类格式", "PDF / Word / Excel / CSV / 文本"),
        ("55 条规则", "标前 35 条 + 标中 20 条"),
        ("19 部法规", "115 条原文入库可召回"),
        ("6 环留痕", "材料→规则→实体→模型→检索→复核"),
    ]
    x = M
    for head, body in facts:
        rect(s, x, 5.12, 2.8, 1.18, fill=WHITE, line=LINE)
        textbox(s, x + 0.22, 5.26, 2.4, 0.36, head, size=16, color=PRIMARY, bold=True)
        textbox(s, x + 0.22, 5.7, 2.4, 0.42, body, size=11, color=MUTED)
        x += 3.04

    # ---------- S12 四组实测对照 ----------
    s = new_slide(prs, template_content, "四组实测：同一套系统，四种结论")
    rows = [
        ("照明养护", "5 家", "15 条", "3 个", "重点核查", "同人编制、保证金同源、报价等差"),
        ("园区物业", "4 家", "5 条", "—", "疑似异常", "报价严格等差、同 IP 上传"),
        ("办公终端", "3 家", "4 条", "2 个", "疑似异常", "文档无异常，靠股权与地址关联"),
        ("教学楼维修", "4 家", "0 条", "—", "未发现异常", "正确排除照录招标文件的公共条款"),
    ]
    heads = ["项目类型", "投标人", "线索", "关联组", "结论", "关键依据"]
    widths = [1.9, 1.2, 1.1, 1.1, 1.8, 4.9]
    x = M
    for head, w in zip(heads, widths):
        textbox(s, x, 1.55, w, 0.36, head, size=13, color=MUTED, bold=True)
        x += w
    y = 1.98
    for row in rows:
        rule(s, M, y - 0.08, 12.0)
        x = M
        for idx, (val, w) in enumerate(zip(row, widths)):
            textbox(s, x, y, w - 0.08, 0.4, val, size=14, color=DEEP if idx in (0, 4) else MUTED, bold=idx in (0, 4))
            x += w
        y += 0.92
    rect(s, M, 5.86, 12.0, 0.66, fill=SOFT)
    textbox(s, M + 0.3, 6.02, 11.4, 0.4, "干净项目同样跑完链路，结论是“未发现异常”，不是“没查到就不报”。", size=14.5, color=DEEP, bold=True)

    # ---------- S13 封底：克隆母版封面，保留 INESA 标志与背景 ----------
    closing = prs.slides.add_slide(cover.slide_layout)
    # 母版封面把蓝色背景（p:bg 图片）与 INESA 标志放在幻灯片自身；新页要把图片关系一并带过来
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    from pptx.oxml.ns import qn

    def carry_image(source_part, target_part, xml_element):
        for node in xml_element.iter():
            embed = node.get(qn("r:embed"))
            if not embed:
                continue
            try:
                image_part = source_part.related_part(embed)
            except KeyError:
                continue
            new_rid = target_part.relate_to(image_part, RT.IMAGE)
            node.set(qn("r:embed"), new_rid)

    cover_cSld = cover._element.find("{http://schemas.openxmlformats.org/presentationml/2006/main}cSld")
    close_cSld = closing._element.find("{http://schemas.openxmlformats.org/presentationml/2006/main}cSld")
    cover_bg = cover_cSld.find("{http://schemas.openxmlformats.org/presentationml/2006/main}bg")
    if cover_bg is not None:
        close_bg = close_cSld.find("{http://schemas.openxmlformats.org/presentationml/2006/main}bg")
        if close_bg is not None:
            close_cSld.remove(close_bg)
        copied_bg = copy.deepcopy(cover_bg)
        carry_image(cover.part, closing.part, copied_bg)
        close_cSld.insert(0, copied_bg)
    for element in closing_shapes:
        copied = copy.deepcopy(element)
        carry_image(cover.part, closing.part, copied)
        closing.shapes._spTree.append(copied)
    set_cover_text(closing, "让每条线索都回得到原件", "慧眼识标 · 上海仪电", "")

    # ---------- 删除母版残留的 2、3、4 页（索引 1、2、3） ----------
    drop_slides(prs, [1, 2, 3])

    # 演讲者备注：路演时照着讲，只放关键话术与承接，不重复页面文字
    NOTES = [
        "开场：招标人核查投标人，难在翻不完、看不出、说不清。慧眼识标给出一条可复核的证据链。",
        "痛点用一页讲完：材料多、关联藏在材料外、依据说不清。结果就是依赖个人经验、难以复核、风险易漏。",
        "四个难点决定系统怎么做：规则可执行、模型受约束、证据可回查、过程可复现。对应分析页的结论、链路与证据。",
        "四类能力不是并列展示，而是按顺序串联：解析→规则→外部事实→逐条模型意见→融合→知识召回→归纳→复核。下面两张真实页面分别是知识库与报告。",
        "与通用 Agent 的差别：不是模型自由发挥，而是规则先行、判定表定级、引文逐字校验、六环留痕；缺资料如实标未分析。",
        "照明项目实测：5 家投标人、15 条线索、3 个关联组，结论重点核查。左侧是特征命中分布，右侧说明三项缺资料未分析的如实标注。",
        "以一条线索为例走完整链路：规则命中→模型意见→引文校验→并入关联组→判定表定级→人工复核。左下是真实对照页：红框圈出对应段落、连线对齐，支持全屏。",
        "六项能力分别回答：按什么规则判、依据是什么、谁和谁有关、模型怎么说、外部怎么补证、每一步怎么追溯。右上为登录页。",
        "这一页讲两个问题：先后顺序不能颠倒；冲突时按五条规则取舍——模型不能凭空升级、强规则不能直接否决、引文不过即丢、定级由判定表算、缺资料不当没问题。",
        "报告不是日志导出：封面、评级依据、结论构成、按问题类型与投标人分布、按大类归纳线索、成对原文证据、关联图谱与复核记录，网页与 Word/PDF 同源。",
        "边界讲清楚：不替代认定、不给模型放权定级、缺资料不编结论。已落地能力全部来自真实运行；下一步接企业登记与历史投标、扩规则包、补平台画像。",
        "四组实测同一套系统四种结论：15 条/3 组/重点核查；5 条/疑似异常；4 条/2 组/疑似异常；0 条/未发现异常。干净项目同样跑完链路，不是没查到就不报。",
        "收束：让每条线索都回得到原件。谢谢。",
    ]
    for slide, note in zip(prs.slides, NOTES):
        slide.notes_slide.notes_text_frame.text = note

    OUT.parent.mkdir(parents=True, exist_ok=True)
    prs.save(OUT)
    print("saved", OUT, "slides:", len(prs.slides._sldIdLst))


if __name__ == "__main__":
    main()
