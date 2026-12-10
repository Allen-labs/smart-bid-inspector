"""生成《慧眼识标》产品介绍 PPT。

版式参照两份参考稿：13.33×7.5 英寸、深藏青页眉条、右上角章节编号、细发丝分隔线、
表格浅色隔行、页脚机构名与页码。截图取自实际运行的系统（data/tmp/ppt）。

用法：zcode-python docs/ppt/build_deck.py
"""

from __future__ import annotations

import sys
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Inches, Pt

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parents[2]
SHOTS = ROOT / "data" / "tmp" / "deck"
NL = chr(10)
OUT = ROOT / "docs" / "慧眼识标-产品介绍.pptx"

W, H = Inches(13.333), Inches(7.5)
NAVY = RGBColor(0x16, 0x30, 0x6E)
INK = RGBColor(0x0D, 0x1B, 0x3D)
NAVY_SOFT = RGBColor(0x1E, 0x3F, 0x86)
GOLD = RGBColor(0xA8, 0x6F, 0x14)
GOLD_BRIGHT = RGBColor(0xE6, 0xBD, 0x68)
CYAN = RGBColor(0x2A, 0x8C, 0xA8)
RED = RGBColor(0xC0, 0x39, 0x3B)
AMBER = RGBColor(0xC9, 0x7A, 0x10)
TEAL = RGBColor(0x2F, 0x7D, 0x6E)
GREEN = RGBColor(0x2E, 0x7D, 0x4F)
GRAY = RGBColor(0x6B, 0x74, 0x86)
LIGHT = RGBColor(0xF3, 0xF5, 0xF9)
LIGHT2 = RGBColor(0xE8, 0xEd, 0xF5)
LINE = RGBColor(0xD8, 0xDE, 0xE9)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)

FONT = "Microsoft YaHei"
FOOTER = "慧眼识标 · 招投标围标串标智能风险分析系统"


def new_deck() -> Presentation:
    deck = Presentation()
    deck.slide_width, deck.slide_height = W, H
    return deck


def blank(deck: Presentation, background: RGBColor = WHITE):
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = background
    return slide


def box(slide, x, y, w, h, text="", *, size=14, bold=False, color=INK, align=PP_ALIGN.LEFT,
        anchor=MSO_ANCHOR.TOP, font=FONT, spacing=None, line_spacing=None):
    shape = slide.shapes.add_textbox(x, y, w, h)
    frame = shape.text_frame
    frame.word_wrap = True
    frame.margin_left = frame.margin_right = 0
    frame.margin_top = frame.margin_bottom = 0
    frame.vertical_anchor = anchor
    lines = text.split("\n")
    for index, line in enumerate(lines):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        paragraph.alignment = align
        if line_spacing:
            paragraph.line_spacing = line_spacing
        if spacing:
            paragraph.space_after = Pt(spacing)
        run = paragraph.add_run()
        run.text = line
        run.font.name = font
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.color.rgb = color
    return shape


def rect(slide, x, y, w, h, fill: RGBColor | None = None, line: RGBColor | None = None, radius=None):
    shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE, x, y, w, h)
    if radius:
        shape.adjustments[0] = radius
    if fill is None:
        shape.fill.background()
    else:
        shape.fill.solid()
        shape.fill.fore_color.rgb = fill
    if line is None:
        shape.line.fill.background()
    else:
        shape.line.color.rgb = line
        shape.line.width = Pt(0.75)
    shape.shadow.inherit = False
    if shape.has_text_frame:
        shape.text_frame.text = ""
    return shape


def line(slide, x, y, w, color: RGBColor = LINE, weight=0.75):
    shape = slide.shapes.add_connector(1, x, y, x + w, y)
    shape.line.color.rgb = color
    shape.line.width = Pt(weight)
    return shape


def header(slide, title: str, section: str, *, subtitle: str | None = None):
    """页眉：左侧品牌小字标、主标题、右上角章节；下方一条深藏青提示条。"""
    box(slide, Inches(0.62), Inches(0.34), Inches(1.5), Inches(0.3), "慧眼识标", size=12, bold=True, color=NAVY)
    box(slide, Inches(0.62), Inches(0.62), Inches(1.5), Inches(0.25), "围标串标风险分析", size=7.5, color=GRAY)
    box(slide, Inches(2.15), Inches(0.4), Inches(8.6), Inches(0.62), title, size=25, bold=True, color=INK)
    box(slide, Inches(10.9), Inches(0.42), Inches(1.85), Inches(0.3), section, size=10, color=GRAY, align=PP_ALIGN.RIGHT)
    if subtitle:
        band = rect(slide, Inches(0.62), Inches(1.22), Inches(12.1), Inches(0.52), fill=NAVY)
        box(slide, Inches(0.86), Inches(1.31), Inches(11.6), Inches(0.34), subtitle, size=13, bold=True, color=WHITE)
    else:
        line(slide, Inches(0.62), Inches(1.16), Inches(12.1), NAVY, 1.5)


def footer(slide, page: int, total: int):
    line(slide, Inches(0.62), Inches(7.02), Inches(12.1), LINE)
    box(slide, Inches(0.62), Inches(7.1), Inches(7), Inches(0.24), FOOTER, size=8, color=GRAY)
    box(slide, Inches(11.7), Inches(7.1), Inches(1), Inches(0.24), f"P{page:02d} / {total}", size=8, color=GRAY, align=PP_ALIGN.RIGHT)


def screenshot(slide, path: Path, x, y, w, h, *, crop=None):
    """截图放进细边框里，按原图比例铺满给定区域（用裁剪而不是拉伸）。

    crop=(left, top, right, bottom) 按原图比例裁掉四边，用于只保留要讲的那一块。
    """
    rect(slide, x - Emu(9525), y - Emu(9525), w + Emu(19050), h + Emu(19050), fill=WHITE, line=LINE)
    picture = slide.shapes.add_picture(str(path), x, y, width=w, height=h)
    if crop:
        left, top, right, bottom = crop
        picture.crop_left, picture.crop_top, picture.crop_right, picture.crop_bottom = left, top, right, bottom
    return picture


def caption(slide, x, y, w, text, *, align=PP_ALIGN.LEFT, color=GRAY, size=9):
    box(slide, x, y, w, Inches(0.3), text, size=size, color=color, align=align)


def bullets(slide, x, y, w, items, *, size=13, gap=10, color=INK, bullet_color=NAVY):
    """一组要点：方点 + 加粗关键词 + 说明。每项是 (关键词, 说明)。"""
    top = y
    for keyword, detail in items:
        rect(slide, x, top + Inches(0.08), Inches(0.08), Inches(0.08), fill=bullet_color)
        box(slide, x + Inches(0.24), top, w - Inches(0.24), Inches(0.3), keyword, size=size, bold=True, color=color)
        if detail:
            box(slide, x + Inches(0.24), top + Inches(0.3), w - Inches(0.24), Inches(0.5), detail, size=size - 1.5, color=GRAY, line_spacing=1.25)
            top += Inches(0.3) + Inches(0.26) * max(1, (len(detail) // 30) + 1) + Pt(gap)
        else:
            top += Inches(0.42) + Pt(gap)
    return top


# ---------------------------------------------------------------- 封面与导读


def cover(deck):
    slide = blank(deck, NAVY)
    # 右上角的斜切亮面，与参考稿一致
    wedge = slide.shapes.add_shape(MSO_SHAPE.RIGHT_TRIANGLE, Inches(9.2), Inches(-1.2), Inches(6.2), Inches(10))
    wedge.rotation = 12
    wedge.fill.solid()
    wedge.fill.fore_color.rgb = NAVY_SOFT
    wedge.line.fill.background()
    wedge.shadow.inherit = False
    box(slide, Inches(0.85), Inches(0.55), Inches(2.2), Inches(0.34), "慧眼识标", size=17, bold=True, color=WHITE)
    box(slide, Inches(0.85), Inches(0.95), Inches(3.2), Inches(0.3), "招投标围标串标智能风险分析系统", size=9.5, color=RGBColor(0xC9, 0xD4, 0xE8))
    box(slide, Inches(0.85), Inches(2.35), Inches(9.6), Inches(1.1), "慧眼识标", size=62, bold=True, color=WHITE)
    box(slide, Inches(0.87), Inches(3.5), Inches(9.6), Inches(0.5), "招投标围标串标智能风险分析系统", size=21, color=RGBColor(0xDD, 0xE5, 0xF2))
    line(slide, Inches(0.87), Inches(4.18), Inches(4.6), GOLD_BRIGHT, 1.75)
    box(slide, Inches(0.87), Inches(4.30), Inches(9.9), Inches(0.98),
        "通过规则库、知识库、实体图谱与智能体协同分析，" + NL + "全链路追踪异常和风险", size=20, bold=True, color=GOLD_BRIGHT, line_spacing=1.35)
    box(slide, Inches(0.88), Inches(5.35), Inches(9.8), Inches(0.9),
        "从招标文件与投标文件里找出围标串标线索；每条线索回到原件页码与版面坐标，\n每条推理标注依据，结论交人复核。", size=12.5, color=RGBColor(0xC9, 0xD4, 0xE8), line_spacing=1.5)
    box(slide, Inches(0.88), Inches(6.55), Inches(5), Inches(0.3), "v1.0 · 2026-12", size=10, color=RGBColor(0x9F, 0xB0, 0xCC))
    box(slide, Inches(9.2), Inches(6.55), Inches(3.5), Inches(0.3), "规则库 · 知识库 · 实体图谱 · 智能体", size=9, color=RGBColor(0x9F, 0xB0, 0xCC), align=PP_ALIGN.RIGHT)
    return slide


def contents(deck, page, total):
    slide = blank(deck)
    header(slide, "六个部分看懂慧眼识标", "导读")
    items = [
        ("01  为什么", "围标串标难在证据与解释：算个分容易，说清“为什么”难", "04"),
        ("02  是什么", "一条从六份材料到一组可复核线索的链路", "05–06"),
        ("03  看什么", "总览、智能研判、证据回原文、全链路、规则库、知识库、智能体、全网检索", "07–14"),
        ("04  比什么", "与国内外同类做法的逐维对比", "15"),
        ("05  实测", "四组真实文档项目的结果", "16"),
        ("06  边界与路线", "系统不做什么、下一步补什么", "17"),
    ]
    y = Inches(1.62)
    for index, (title, detail, page_no) in enumerate(items):
        rect(slide, Inches(0.62), y, Inches(0.06), Inches(0.74), fill=GOLD if index == 2 else NAVY)
        box(slide, Inches(0.86), y - Inches(0.02), Inches(2.4), Inches(0.36), title, size=15, bold=True, color=INK)
        box(slide, Inches(3.3), y - Inches(0.02), Inches(8.3), Inches(0.36), detail, size=12, color=GRAY)
        box(slide, Inches(11.9), y - Inches(0.02), Inches(0.8), Inches(0.3), page_no, size=10, color=GRAY, align=PP_ALIGN.RIGHT)
        y += Inches(0.82)
    caption(slide, Inches(0.62), Inches(6.52), Inches(12), "每一页展示的界面截图都取自实际运行的系统；数字来自接口，不写没有依据的数字。")
    footer(slide, page, total)
    return slide


# ---------------------------------------------------------------- 一页看懂（亮点前置）


def hero(deck, page, total):
    """对外汇报的前几页：三个数 + 四条差异，把“我们解决了什么”说透，不铺垫。"""
    slide = blank(deck)
    header(slide, "一页看懂慧眼识标", "导读", subtitle="把围标串标的线索从材料里找出来，每条都能回到原文、经得起复核")

    # 三个大数：规模、可信、可查
    numbers = [
        ("55", "条分析规则", "标前 35 条查限制竞争，标中 20 条查串标线索", NAVY),
        ("115", "条法规原文", "19 部法规逐条取自官方页面，带来源链接与生效期", CYAN),
        ("6", "环全链路留痕", "材料、规则、关联、研判、检索、复核，每环可查", GOLD),
    ]
    x = Inches(0.62)
    for value, label, detail, color in numbers:
        rect(slide, x, Inches(1.95), Inches(3.9), Inches(1.42), fill=LIGHT)
        rect(slide, x, Inches(1.95), Inches(0.05), Inches(1.42), fill=color)
        box(slide, x + Inches(0.26), Inches(2.04), Inches(1.5), Inches(0.6), value, size=36, bold=True, color=color)
        box(slide, x + Inches(1.8), Inches(2.12), Inches(1.95), Inches(0.3), label, size=12, bold=True, color=INK)
        box(slide, x + Inches(0.26), Inches(2.7), Inches(3.42), Inches(0.56), detail, size=9.5, color=GRAY, line_spacing=1.3)
        x += Inches(4.05)

    # 四条差异：左侧序号与主张，右侧一句机制
    box(slide, Inches(0.62), Inches(3.62), Inches(4), Inches(0.3), "四条别人不容易做到的事", size=12, bold=True, color=INK)
    items = [
        ("证据回到原文", "每条线索带文件、页码、版面坐标与逐字摘录；点击即在阅读器定位到该页该处。"),
        ("引文逐字校验", "模型说的每一句都要在原文里逐字找到，找不到就不采用；不是“看起来像”就算。"),
        ("推理必须引用线索", "项目级研判逐条标出依据的线索编号；引用不到线索的推理由程序丢弃并计数。"),
        ("规则改动可追溯", "规则库的启停与强度真实参与分析，每次分析在追踪里写明改了哪条、调了哪条。"),
    ]
    y = Inches(4.02)
    for index, (title, detail) in enumerate(items):
        top = y + Inches(0.62) * index
        box(slide, Inches(0.62), top, Inches(0.42), Inches(0.3), f"0{index + 1}", size=13, bold=True, color=GOLD if index >= 2 else NAVY)
        box(slide, Inches(1.12), top - Inches(0.02), Inches(2.0), Inches(0.3), title, size=12, bold=True, color=INK)
        box(slide, Inches(3.2), top, Inches(9.45), Inches(0.5), detail, size=10.5, color=GRAY, line_spacing=1.3)

    # 底部一句边界，避免过度承诺
    rect(slide, Inches(0.62), Inches(6.62), Inches(12.1), Inches(0.4), fill=RGBColor(0xFD, 0xF6, 0xE6))
    box(slide, Inches(0.86), Inches(6.7), Inches(11.6), Inches(0.26),
        "系统输出的是线索，不是认定结论；是否串通由招标人、评标委员会或行政监督部门依法认定。", size=10, color=RGBColor(0x6B, 0x48, 0x0C))
    footer(slide, page, total)
    return slide


# ---------------------------------------------------------------- 一条链路（机制图）


def chain(deck, page, total):
    """一张机制图：材料进来，经过六环，出去的是可复核的线索。每一环都写清做了什么。"""
    slide = blank(deck)
    header(slide, "一条链路：从六份材料到一组可复核的线索", "02  是什么", subtitle="规则负责“有没有”，模型负责“为什么”，人负责“算不算”")

    stages = [
        ("01", "材料与解析", "PDF / Word / 表格" + NL + "保留页码与版面坐标", NAVY),
        ("02", "规则比对", "55 条规则逐条执行" + NL + "两两比对全部文件", NAVY),
        ("03", "企业关联", "股东、高管、地址" + NL + "历史共同投标", TEAL),
        ("04", "逐条模型意见", "支持 / 推翻 / 存疑" + NL + "引文逐字校验", GOLD),
        ("05", "项目级研判", "连成推理链" + NL + "每条标线索编号", GOLD),
        ("06", "人工复核", "确认 / 排除 / 待核实" + NL + "写明理由", NAVY),
    ]
    positions = [(0.62, 2.0), (4.72, 2.0), (8.82, 2.0), (0.62, 3.44), (4.72, 3.44), (8.82, 3.44)]
    for (x_in, y_in), (num, name, detail, color) in zip(positions, stages):
        x, y = Inches(x_in), Inches(y_in)
        rect(slide, x, y, Inches(3.9), Inches(1.14), fill=RGBColor(0xFD, 0xF6, 0xE6) if color == GOLD else LIGHT)
        rect(slide, x, y, Inches(0.05), Inches(1.14), fill=color)
        box(slide, x + Inches(0.22), y + Inches(0.1), Inches(0.5), Inches(0.28), num, size=11, bold=True, color=color)
        box(slide, x + Inches(0.72), y + Inches(0.08), Inches(3.0), Inches(0.3), name, size=13, bold=True, color=INK)
        box(slide, x + Inches(0.22), y + Inches(0.5), Inches(3.45), Inches(0.56), detail, size=9.5, color=GRAY, line_spacing=1.3)

    for x_in, y_in in ((4.5, 2.5), (8.6, 2.5), (4.5, 3.94), (8.6, 3.94)):
        box(slide, Inches(x_in), Inches(y_in), Inches(0.24), Inches(0.26), "›", size=15, color=RGBColor(0xB8, 0xC2, 0xD4), align=PP_ALIGN.CENTER)

    line(slide, Inches(0.62), Inches(4.92), Inches(12.1), LINE, 1)
    roles = [
        ("规则判断", "有没有", "确定性的比对：字段、正则、文本相似度、报价分布；可复现、可解释。", NAVY),
        ("模型判断", "为什么", "对每条线索给意见并说明理由；引用必须逐字出自原文，否则不采用。", GOLD),
        ("人的判断", "算不算", "复核后确认或排除；线索不是认定结论，系统不替人下结论。", NAVY),
    ]
    x = Inches(0.62)
    for name, question, detail, color in roles:
        box(slide, x, Inches(5.08), Inches(3.8), Inches(0.3), name, size=11, bold=True, color=INK)
        box(slide, x, Inches(5.4), Inches(3.8), Inches(0.36), question, size=18, bold=True, color=color)
        box(slide, x, Inches(5.86), Inches(3.8), Inches(0.8), detail, size=9.5, color=GRAY, line_spacing=1.3)
        x += Inches(4.05)
    footer(slide, page, total)
    return slide


# ---------------------------------------------------------------- 证据回原文（机制 + 截图）


def evidence(deck, page, total):
    """证据链：一条线索的三段结构 + 真实截图。这是本产品最难被替代的一环。"""
    slide = blank(deck)
    header(slide, "每条线索都能回到那一页、那一块", "03  看什么 · 证据", subtitle="不是“模型说有风险”，而是“这份文件第 3 页这一段，请你自己看”")

    parts = [
        ("原文在哪里", "文件、页码、版面坐标与逐字摘录；点击即在阅读器中定位并高亮。"),
        ("为什么值得关注", "事实与推断分开写：哪些是查到的，哪些是我们的判断。"),
        ("下一步核实什么", "调什么材料、问清什么事实；复核时照着做即可。"),
    ]
    y = Inches(1.95)
    for index, (title, detail) in enumerate(parts):
        top = y + Inches(1.16) * index
        rect(slide, Inches(0.62), top, Inches(4.5), Inches(1.0), fill=LIGHT)
        box(slide, Inches(0.82), top + Inches(0.1), Inches(0.4), Inches(0.28), f"{index + 1}", size=12, bold=True, color=GOLD if index == 1 else NAVY)
        box(slide, Inches(1.18), top + Inches(0.08), Inches(3.7), Inches(0.3), title, size=12, bold=True, color=INK)
        box(slide, Inches(0.82), top + Inches(0.44), Inches(4.05), Inches(0.5), detail, size=9.5, color=GRAY, line_spacing=1.3)

    rect(slide, Inches(0.62), Inches(5.48), Inches(4.5), Inches(1.14), fill=RGBColor(0xFD, 0xF6, 0xE6))
    box(slide, Inches(0.82), Inches(5.58), Inches(4.1), Inches(0.28), "引文校验：程序逐字比对", size=10.5, bold=True, color=RGBColor(0x6B, 0x48, 0x0C))
    box(slide, Inches(0.82), Inches(5.9), Inches(4.1), Inches(0.6),
        "模型给出的摘录必须是原文的子串；空白差异不算差异，其他任何改动都退回规则摘录。",
        size=9.5, color=GRAY, line_spacing=1.3)

    screenshot(slide, SHOTS / "analysis-1920x1080.png", Inches(5.3), Inches(1.88), Inches(7.42), Inches(4.3))
    caption(slide, Inches(5.3), Inches(6.28), Inches(7.4),
            "截图：一份照明养护项目的智能研判面板；每条推理末尾的方框数字，就是它引用的线索。")
    footer(slide, page, total)
    return slide

# ---------------------------------------------------------------- 01 为什么


def why(deck, page, total):
    slide = blank(deck)
    header(slide, "围标串标的难点不在“评分”，在“说清为什么”", "01  为什么", subtitle="评一条风险容易；说清依据、回到原文、让人复核，才是一套能用的系统")
    bullets(slide, Inches(0.62), Inches(2.0), Inches(5.6), [
        ("线索散在材料里", "文档属性、联系人、文本、图片、报价、保证金、股东关系，单看都不致命，叠在一起才是问题。"),
        ("评分给不出证据", "只给一个分数或预警名单，评审人员还要从头取证；取不到证，结论就落不了地。"),
        ("模型容易“编”", "模型说得头头是道，引用的条文却可能不在原文里；没有校验，解释反而增加风险。"),
        ("过程难以复盘", "为什么是这一档、模型看了什么、规则改过没有——事后说不清，报告就过不了复核。"),
    ], size=13)
    # 右侧：政策依据卡片
    card = rect(slide, Inches(6.6), Inches(1.98), Inches(6.12), Inches(4.55), fill=LIGHT)
    rect(slide, Inches(6.6), Inches(1.98), Inches(0.08), Inches(4.55), fill=GOLD)
    box(slide, Inches(6.95), Inches(2.2), Inches(5.4), Inches(0.32), "政策已经把方向写清楚", size=14, bold=True, color=INK)
    box(slide, Inches(6.95), Inches(2.62), Inches(5.5), Inches(1.5),
        "《关于加快招标投标领域人工智能推广应用的实施意见》\n（发改法规〔2026〕195 号）提出“招标文件检测”“围串标识别”，\n同时明确：提示判断依据，坚持技术的辅助性定位，\n模型结论不替代招标人、评标专家等的自主判断。",
        size=11.5, color=INK, line_spacing=1.45)
    line(slide, Inches(6.95), Inches(4.12), Inches(5.4), LINE, 1)
    box(slide, Inches(6.95), Inches(4.26), Inches(5.4), Inches(0.32), "系统因此定下三条硬规矩", size=12, bold=True, color=NAVY)
    for index, text in enumerate([
        "证据逐字回原文：页码、坐标与摘录，点击即定位",
        "模型意见与系统评级分开：等级由判定表算，不由模型随口给",
        "全程留痕：规则改动、模型调用、人工复核都记进全链路",
    ]):
        top = Inches(4.66) + Inches(0.56) * index
        box(slide, Inches(6.95), top, Inches(0.3), Inches(0.3), f"{index + 1}", size=12, bold=True, color=GOLD)
        box(slide, Inches(7.3), top - Inches(0.02), Inches(5.1), Inches(0.5), text, size=11.5, color=INK)

    # 左下：一句底线，把这一栏收住，也提前说清系统不做什么
    rect(slide, Inches(0.62), Inches(5.98), Inches(5.7), Inches(0.62), fill=RGBColor(0xFD, 0xF6, 0xE6))
    rect(slide, Inches(0.62), Inches(5.98), Inches(0.05), Inches(0.62), fill=GOLD)
    box(slide, Inches(0.86), Inches(6.04), Inches(5.2), Inches(0.24), "系统不做的事", size=10, bold=True, color=RGBColor(0x6B, 0x48, 0x0C))
    box(slide, Inches(0.86), Inches(6.26), Inches(5.2), Inches(0.28),
        "不下认定结论、不替人判断、不公布没有评测过的准确率。", size=9.5, color=GRAY)
    footer(slide, page, total)
    return slide


# ---------------------------------------------------------------- 02 是什么


def what(deck, page, total):
    slide = blank(deck)
    header(slide, "三库一体 + 智能体：各自管什么", "02  是什么", subtitle="规则库管“有没有”，知识库管“依据是什么”，实体图谱管“谁和谁有关系”，智能体把这些串起来")
    # 四个能力块
    blocks = [
        ("规则库", "55 条规则", "标前 35 条、标中 20 条；启停与强度真实参与分析", NAVY),
        ("知识库", "19 部法规 · 115 条", "逐条取自官方页面，检索到条文就知道出自哪一条", CYAN),
        ("实体图谱", "关系与关联组", "从企业登记与历史投标里连出“谁和谁是一伙”", TEAL),
        ("智能体", "流式问答 + 工具", "查项目线索、规则、法规、实体关系，全程留痕", GOLD),
    ]
    x = Inches(0.62)
    for name, headline, detail, color in blocks:
        rect(slide, x, Inches(2.02), Inches(2.9), Inches(1.72), fill=LIGHT)
        rect(slide, x, Inches(2.02), Inches(2.9), Inches(0.05), fill=color)
        box(slide, x + Inches(0.22), Inches(2.2), Inches(2.4), Inches(0.3), name, size=11, bold=True, color=color)
        box(slide, x + Inches(0.22), Inches(2.54), Inches(2.5), Inches(0.36), headline, size=16, bold=True, color=INK)
        box(slide, x + Inches(0.22), Inches(2.98), Inches(2.46), Inches(0.66), detail, size=9.5, color=GRAY, line_spacing=1.3)
        x += Inches(3.07)
    # 流程带
    box(slide, Inches(0.62), Inches(4.02), Inches(5), Inches(0.3), "一次分析里，这四样东西这样配合", size=12, bold=True, color=INK)
    steps = ["材料与解析", "规则比对", "企业关联", "智能研判", "知识检索", "人工复核"]
    x = Inches(0.62)
    for index, step in enumerate(steps):
        width = Inches(1.86)
        color = GOLD if step == "智能研判" else NAVY
        rect(slide, x, Inches(4.42), width, Inches(0.62), fill=color if step == "智能研判" else LIGHT2)
        box(slide, x, Inches(4.56), width, Inches(0.34), step, size=11.5, bold=True,
            color=WHITE if step == "智能研判" else INK, align=PP_ALIGN.CENTER)
        if index < len(steps) - 1:
            box(slide, x + width, Inches(4.56), Inches(0.16), Inches(0.3), "›", size=16, color=GRAY, align=PP_ALIGN.CENTER)
        x += width + Inches(0.16)
    # 底部三条边界
    line(slide, Inches(0.62), Inches(5.32), Inches(12.1), LINE, 1)
    box(slide, Inches(0.62), Inches(5.5), Inches(3.9), Inches(0.32), "系统输出的是线索，不是认定结论", size=11.5, bold=True, color=INK)
    box(slide, Inches(0.62), Inches(5.84), Inches(3.9), Inches(0.9), "是否构成串通，由招标人、评标委员会或行政监督部门依法认定。", size=10, color=GRAY, line_spacing=1.3)
    box(slide, Inches(4.72), Inches(5.5), Inches(3.9), Inches(0.32), "模型不替人判断，等级由判定表算", size=11.5, bold=True, color=INK)
    box(slide, Inches(4.72), Inches(5.84), Inches(3.9), Inches(0.9), "模型先对每条线索给意见，再在项目层面研判；引用不到线索的推理被丢弃。", size=10, color=GRAY, line_spacing=1.3)
    box(slide, Inches(8.82), Inches(5.5), Inches(3.9), Inches(0.32), "没查的地方如实写“未核”", size=11.5, bold=True, color=INK)
    box(slide, Inches(8.82), Inches(5.84), Inches(3.9), Inches(0.9), "缺平台导出表时，上传 IP、机器码、加密锁号标为未核，不当作没问题。", size=10, color=GRAY, line_spacing=1.3)
    footer(slide, page, total)
    return slide



# ---------------------------------------------------------------- 总览（领导第一眼）


def overview(deck, page, total):
    """总览：领导打开系统第一眼看的页。讲清这一屏怎么读，以及数字从哪来。"""
    slide = blank(deck)
    header(slide, "总览：最先要看的几件事", "03  看什么 · 总览", subtitle="需要优先处理几个、风险怎么分布、哪几类线索最多、还有什么待办")

    screenshot(slide, SHOTS / "overview-1920x1080.png", Inches(0.62), Inches(1.86), Inches(8.55), Inches(4.28))
    caption(slide, Inches(0.62), Inches(6.28), Inches(8.55),
            "截图：系统的总览页；数字来自各项目最近一次分析，有分析在跑时每两秒刷新。")

    x = Inches(9.42)
    box(slide, x, Inches(1.9), Inches(3.3), Inches(0.3), "这一屏怎么读", size=12, bold=True, color=INK)
    for index, (title, detail) in enumerate([
        ("先看左上角", "需要优先处理的项目数；有重点核查时用红色，并标出其中几个。"),
        ("再看环图", "风险是否集中在最高档一目了然；点选一档可筛选下方项目。"),
        ("最后看九类命中", "哪几类问题出得最多；条形上方有一句现成的结论。"),
    ]):
        top = Inches(2.32) + Inches(1.0) * index
        box(slide, x, top, Inches(0.34), Inches(0.3), f"{index + 1}", size=12, bold=True, color=GOLD)
        box(slide, x + Inches(0.36), top - Inches(0.02), Inches(2.9), Inches(0.3), title, size=11, bold=True, color=INK)
        box(slide, x + Inches(0.36), top + Inches(0.3), Inches(2.9), Inches(0.62), detail, size=9.5, color=GRAY, line_spacing=1.3)

    rect(slide, x, Inches(5.28), Inches(3.3), Inches(1.28), fill=LIGHT)
    box(slide, x + Inches(0.18), Inches(5.4), Inches(3.0), Inches(0.28), "数字都是真的", size=10.5, bold=True, color=NAVY)
    box(slide, x + Inches(0.18), Inches(5.7), Inches(3.0), Inches(0.8),
        "每张卡、每根条都来自接口；没有数据的项目显示“未分析”，不拿估算值凑数。",
        size=9.5, color=GRAY, line_spacing=1.3)
    footer(slide, page, total)
    return slide


# ---------------------------------------------------------------- 03 流程


def flow(deck, page, total):
    slide = blank(deck)
    header(slide, "一次投标文件分析，系统做了什么", "03  看什么 · 流程", subtitle="两两比对不是终点：线索要分级、要有模型意见、要能回答“这个结论怎么来的”")
    stages = [
        ("01", "解析材料", "6 份材料按版面解析，保留页码与坐标；平台导出表由专门读取器直接读"),
        ("02", "规则比对", "20 条标中规则 + 文本 / 元数据 / 报价比对，两两比对全部文件"),
        ("03", "企业关联", "企业登记信息与历史投标记录连出主体关联；缺数据时标为未核"),
        ("04", "逐条模型意见", "按策略送模型：支持/推翻/存疑 + 理由；引文逐字校验"),
        ("05", "项目级研判", "把同组线索连成推理链，给关联组、下一步核实、建议检索"),
        ("06", "定级与复核", "判定表定级；每条线索可确认、排除、转待核实并写理由"),
    ]
    y = Inches(1.95)
    for index, (num, name, detail) in enumerate(stages):
        color = GOLD if index >= 3 else NAVY
        box(slide, Inches(0.62), y, Inches(0.5), Inches(0.34), num, size=12, bold=True, color=color)
        box(slide, Inches(1.16), y - Inches(0.02), Inches(2.2), Inches(0.34), name, size=13, bold=True, color=INK)
        box(slide, Inches(3.4), y, Inches(9.3), Inches(0.62), detail, size=11, color=GRAY, line_spacing=1.3)
        if index < len(stages) - 1:
            line(slide, Inches(1.16), y + Inches(0.5), Inches(11.4), LINE, 0.5)
        y += Inches(0.7)
    # 结论条
    band = rect(slide, Inches(0.62), Inches(6.3), Inches(12.1), Inches(0.52), fill=RGBColor(0xFD, 0xF6, 0xE6))
    rect(slide, Inches(0.62), Inches(6.3), Inches(0.06), Inches(0.52), fill=GOLD)
    box(slide, Inches(0.88), Inches(6.41), Inches(11.6), Inches(0.32),
        "模型不给项目定级：等级由判定表算（主体关联 + 行为线索 + 法定强证据），模型只解释线索。", size=11.5, color=RGBColor(0x6B, 0x48, 0x0C))
    footer(slide, page, total)
    return slide


# ---------------------------------------------------------------- 04 智能研判


def judgement(deck, page, total):
    slide = blank(deck)
    header(slide, "智能研判：把线索讲成评审人员看得懂的结论", "03  看什么 · 智能研判", subtitle="每条推理都标着它依据的线索；没有依据的推理，系统会自己丢掉并写明")
    image = SHOTS / "analysis-1920x1080.png"
    screenshot(slide, image, Inches(0.62), Inches(1.86), Inches(8.55), Inches(4.3))
    caption(slide, Inches(0.62), Inches(6.28), Inches(8.55), "截图：照明养护项目的智能研判；顶部是等级与理由，三栏分别是推理与依据、关联组、下一步核实。")
    x = Inches(9.42)
    box(slide, x, Inches(1.9), Inches(3.3), Inches(0.3), "这一屏回答三件事", size=12, bold=True, color=INK)
    for index, (title, detail) in enumerate([
        ("风险等级怎么定的", "判定表按关联组数“独立事实”，等级旁写明理由"),
        ("推理与依据", "每条推理编号，末尾方框是引用的线索序号"),
        ("下一步核实什么", "按关联组给出要调取的材料、要问清的事实"),
    ]):
        top = Inches(2.32) + Inches(1.0) * index
        box(slide, x, top, Inches(0.34), Inches(0.3), f"{index + 1}", size=12, bold=True, color=GOLD)
        box(slide, x + Inches(0.36), top - Inches(0.02), Inches(2.9), Inches(0.3), title, size=11, bold=True, color=INK)
        box(slide, x + Inches(0.36), top + Inches(0.3), Inches(2.9), Inches(0.6), detail, size=9.5, color=GRAY, line_spacing=1.3)
    rect(slide, x, Inches(5.28), Inches(3.3), Inches(1.28), fill=RGBColor(0xFD, 0xF6, 0xE6))
    box(slide, x + Inches(0.18), Inches(5.4), Inches(3.0), Inches(0.28), "模型说错话怎么办", size=10.5, bold=True, color=RGBColor(0x6B, 0x48, 0x0C))
    box(slide, x + Inches(0.18), Inches(5.7), Inches(3.0), Inches(0.8),
        "引文必须逐字出自原文，否则不采用；推理引用不到线索，直接丢弃并计数，界面上写明丢了几条。", size=9.5, color=GRAY, line_spacing=1.3)
    footer(slide, page, total)
    return slide


# ---------------------------------------------------------------- 05 全链路


def trace(deck, page, total):
    slide = blank(deck)
    header(slide, "全链路：这个结论是怎么来的，逐环可查", "03  看什么 · 全链路", subtitle="六环各有状态与一句话结论；每一步、每次模型调用、每次知识检索都留痕")
    image = SHOTS / "trace-1920x1080.png"
    screenshot(slide, image, Inches(0.62), Inches(1.86), Inches(8.55), Inches(4.28))
    x = Inches(9.42)
    rings = [
        ("材料与解析", "分包数、解析成功几份、共几页"),
        ("规则比对", "命中几条文档线索、几条外部事实"),
        ("企业关联", "有多少登记信息、连出哪些关系"),
        ("智能研判", "模型调用几次、项目级研判完成没有"),
        ("知识检索", "查了哪条法规、查到几条"),
        ("人工复核", "已复核几条、复核记录几条"),
    ]
    box(slide, x, Inches(1.98), Inches(3.3), Inches(0.3), "六环分别记什么", size=12, bold=True, color=INK)
    y = Inches(2.42)
    for name, detail in rings:
        rect(slide, x, y + Inches(0.08), Inches(0.08), Inches(0.08), fill=NAVY)
        box(slide, x + Inches(0.2), y, Inches(3.1), Inches(0.26), name, size=10.5, bold=True, color=INK)
        box(slide, x + Inches(0.2), y + Inches(0.24), Inches(3.1), Inches(0.26), detail, size=9, color=GRAY)
        y += Inches(0.66)
    caption(slide, x, Inches(6.3), Inches(3.3), "截图：照明养护项目的全链路，材料解析、规则比对、智能研判与复核一屏可查。")
    footer(slide, page, total)
    return slide


# ---------------------------------------------------------------- 06 规则库


def rules(deck, page, total):
    slide = blank(deck)
    header(slide, "规则库：55 条规则，启停与强度真的管用", "03  看什么 · 规则库", subtitle="规则换了依据而法规库没跟上，测试就不过；停用一条规则，下一次分析真的不用它")
    image = SHOTS / "rules-1920x1080.png"
    screenshot(slide, image, Inches(0.62), Inches(1.86), Inches(8.55), Inches(4.28))
    x = Inches(9.42)
    for index, (headline, detail, color) in enumerate([
        ("55 条", "标前 35 条（7 类）、标中 20 条（9 类），逐条带依据、判定信号、强度", NAVY),
        ("逐条校验", "每条规则引用的法规与条文，都到法规种子里找原文；对不上测试失败", CYAN),
        ("真实生效", "停用“报价呈规律性差异”后重跑，线索里没有它，追踪记下“本次停用”", GOLD),
    ]):
        top = Inches(1.98) + Inches(1.5) * index
        box(slide, x, top, Inches(3.3), Inches(0.44), headline, size=17, bold=True, color=color)
        box(slide, x, top + Inches(0.46), Inches(3.3), Inches(0.9), detail, size=9.5, color=GRAY, line_spacing=1.35)
    footer(slide, page, total)
    return slide


# ---------------------------------------------------------------- 07 知识库


def knowledge(deck, page, total):
    slide = blank(deck)
    header(slide, "知识库：19 部法规、115 条条文，逐条可检索", "03  看什么 · 知识库", subtitle="条文取自官方页面，带来源链接；一条太长就切段，每段带着条号")
    image = SHOTS / "knowledge-1920x1080.png"
    screenshot(slide, image, Inches(0.62), Inches(1.86), Inches(8.55), Inches(4.28))
    x = Inches(9.42)
    box(slide, x, Inches(1.98), Inches(3.3), Inches(0.3), "检索出来的每条都带出处", size=12, bold=True, color=INK)
    sample = rect(slide, x, Inches(2.38), Inches(3.3), Inches(1.72), fill=LIGHT)
    box(slide, x + Inches(0.18), Inches(2.52), Inches(2.96), Inches(0.28), "《招标投标法实施条例》", size=10, bold=True, color=INK)
    box(slide, x + Inches(0.18), Inches(2.82), Inches(2.96), Inches(0.28), "第四十条（视为串通）", size=10, color=NAVY)
    box(slide, x + Inches(0.18), Inches(3.12), Inches(2.96), Inches(0.86),
        "不同投标人的投标保证金从同一单位或者个人的账户转出……", size=9, color=GRAY, line_spacing=1.3)
    for index, (headline, detail) in enumerate([
        ("按行为发生时有效", "生效期过滤；已届满的旧规定标为已废止，查得到但不作现行依据"),
        ("检索到就知道哪一条", "长条文切段后，后续段落以“条号（续）”开头"),
        ("已被哪些规则引用", "法规详情里列出引用它的规则，改条文就知道影响谁"),
    ]):
        top = Inches(4.3) + Inches(0.78) * index
        box(slide, x, top, Inches(3.3), Inches(0.28), headline, size=10.5, bold=True, color=INK)
        box(slide, x, top + Inches(0.26), Inches(3.3), Inches(0.46), detail, size=9, color=GRAY, line_spacing=1.25)
    footer(slide, page, total)
    return slide


# ---------------------------------------------------------------- 08 智能体


def agent(deck, page, total):
    slide = blank(deck)
    header(slide, "智能体：每一步在查什么", "03  看什么 · 智能体", subtitle="流式回答 + 工具轨迹：查了项目线索、规则、法规还是实体关系，逐条显示")
    image = SHOTS / "agent-1920x1080.png"
    # 完整界面按比例放进框内；右侧再配一块放大后的回答，讲清它回答了什么
    screenshot(slide, image, Inches(0.62), Inches(1.86), Inches(8.55), Inches(4.28))
    x = Inches(9.42)
    for index, (headline, detail) in enumerate([
        ("逐字输出", "回答一边生成一边显示，可随时停止"),
        ("工具轨迹", "每次调用写明查了什么、拿到几条"),
        ("依据可点", "回答里的线索编号、法条能跳到对应位置"),
        ("会话可续", "历史会话保存，刷新后接着问"),
    ]):
        top = Inches(1.98) + Inches(1.05) * index
        rect(slide, x, top + Inches(0.08), Inches(0.08), Inches(0.08), fill=GOLD)
        box(slide, x + Inches(0.22), top, Inches(3.1), Inches(0.28), headline, size=11, bold=True, color=INK)
        box(slide, x + Inches(0.22), top + Inches(0.3), Inches(3.1), Inches(0.5), detail, size=9.5, color=GRAY, line_spacing=1.3)
    footer(slide, page, total)
    return slide


# ---------------------------------------------------------------- 09 全网检索


def retrieval(deck, page, total):
    slide = blank(deck)
    header(slide, "全网检索：能查就查，不能查就说清原因", "03  看什么 · 全网检索", subtitle="检索源的真实状态、接入办法、按投标人检索的命中网页；结果只作未核实线索")
    image = SHOTS / "retrieval-1920x1080.png"
    screenshot(slide, image, Inches(0.62), Inches(1.86), Inches(8.55), Inches(4.28))
    x = Inches(9.42)
    for index, (headline, detail) in enumerate([
        ("先说能不能用", "网关模式、每个检索源可用与否，不可用写原因"),
        ("再说怎么接入", "自建检索服务填地址；博查填凭据"),
        ("结果是线索", "网页摘要标为未核实，不直接进结论"),
        ("过程留痕", "按投标人检索的每次命中都可回看"),
    ]):
        top = Inches(1.98) + Inches(1.05) * index
        rect(slide, x, top + Inches(0.08), Inches(0.08), Inches(0.08), fill=NAVY)
        box(slide, x + Inches(0.22), top, Inches(3.1), Inches(0.28), headline, size=11, bold=True, color=INK)
        box(slide, x + Inches(0.22), top + Inches(0.3), Inches(3.1), Inches(0.5), detail, size=9.5, color=GRAY, line_spacing=1.3)
    footer(slide, page, total)
    return slide


# ---------------------------------------------------------------- 10 对比


def compare(deck, page, total):
    """对比：左侧是我们的四项能力，右侧是同类做法。差距用“能做/不能做”的标记，不靠形容词。"""
    slide = blank(deck)
    header(slide, "与同类做法逐维对比", "04  比什么", subtitle="国内外真正做围标串标识别的是少数；公开资料里，能逐条回原文、逐条给模型意见的并不多")

    columns = ["", "慧眼识标", "KFTC BRIAS", "CMA 工具", "广州平台", "合肥“青天”", "清标类工具"]
    # 1 = 有；0 = 无；None = 公开资料没说明
    marks = [
        ("证据能回到原文", 1, 0, None, None, None, 0),
        ("逐条模型意见", 1, 0, None, 0, 1, 0),
        ("全链路可追溯", 1, 1, None, 1, None, 0),
        ("规则可调", 1, 0, None, 1, None, 1),
        ("只需上传单项目材料即可分析", 1, 0, 1, 0, 1, 1),
    ]
    notes = [
        ("主要输入", "招标/投标文件、平台表、评分表、企业信息"),
        ("线索维度", "55 条规则 + 文本 / 元数据 / 报价 / 股东"),
        ("部署方式", "可私有化部署，数据不出域"),
    ]

    # 左：我们的三项事实
    box(slide, Inches(0.62), Inches(1.9), Inches(4.2), Inches(0.3), "慧眼识标的输入与部署", size=12, bold=True, color=INK)
    y = Inches(2.3)
    for label, value in notes:
        rect(slide, Inches(0.62), y, Inches(4.2), Inches(0.82), fill=LIGHT)
        box(slide, Inches(0.8), y + Inches(0.1), Inches(3.9), Inches(0.26), label, size=10, color=GRAY)
        box(slide, Inches(0.8), y + Inches(0.38), Inches(3.9), Inches(0.36), value, size=11, bold=True, color=INK, line_spacing=1.2)
        y += Inches(0.94)

    # 右：能力矩阵，标记不靠文字长短
    x0, y0 = Inches(5.0), Inches(2.05)
    widths = [Inches(2.0), Inches(1.0), Inches(1.0), Inches(0.86), Inches(0.86), Inches(0.86), Inches(0.94)]
    x = x0
    for index, (name, width) in enumerate(zip(columns, widths)):
        rect(slide, x, y0, width, Inches(0.5), fill=NAVY)
        box(slide, x + Inches(0.04), y0 + Inches(0.12), width - Inches(0.08), Inches(0.32), name,
            size=8.5 if index == 0 else 8, bold=True, color=WHITE, align=PP_ALIGN.CENTER if index else PP_ALIGN.LEFT)
        x += width
    y = y0 + Inches(0.5)
    for row_index, row in enumerate(marks):
        x = x0
        height = Inches(0.72)
        label, *values = row
        for column_index, width in enumerate(widths):
            if column_index == 0:
                fill, text = LIGHT2, label
            elif column_index == 1:
                fill, text = RGBColor(0xFD, 0xF6, 0xE6), None
            else:
                fill, text = (WHITE if row_index % 2 == 0 else LIGHT), None
            rect(slide, x, y, width, height, fill=fill, line=LINE)
            if column_index == 0:
                box(slide, x + Inches(0.08), y + Inches(0.2), width - Inches(0.12), Inches(0.4), text, size=8.5, bold=True, color=INK, line_spacing=1.15)
            else:
                mark = values[column_index - 1]
                symbol = "●" if mark == 1 else ("—" if mark == 0 else "?")
                color = GOLD if (mark == 1 and column_index == 1) else (TEAL if mark == 1 else (GRAY if mark == 0 else RGBColor(0xB8, 0xC2, 0xD4)))
                box(slide, x, y + Inches(0.16), width, Inches(0.4), symbol, size=15 if mark != 0 else 12, bold=True, color=color, align=PP_ALIGN.CENTER)
            x += width
        y += height

    caption(slide, Inches(0.62), Inches(6.45), Inches(12.1),
            "● 有　— 无　? 公开资料没有说明，不做推测。* 合肥“青天”的 320 个线索维度与人机一致率 96% 为对方公布口径。"
            "Coupa、SAP Ariba、MindBridge、Oversight 等采购与审计产品不做围标串标识别，未列入对比。")
    footer(slide, page, total)
    return slide


# ---------------------------------------------------------------- 11 实测


def measured(deck, page, total):
    """实测：四组项目跑出四种结论。每张卡给结论、线索数与“为什么”，并配一条线索构成条。"""
    slide = blank(deck)
    header(slide, "四组真实文档项目，跑出四种结论", "05  实测", subtitle="不是“能跑通”，而是该报的报出来、不该报的不报、边界写清楚")

    cards = [
        ("照明设施养护", "重点核查", RED, 21, "主体关联 2 项、行为线索 13 项，含法定“视为串通”强证据；报价与保证金同源。"),
        ("办公终端设备", "疑似异常", AMBER, 4, "文档层面没有异常；股东、电话、地址交叉，主体关联 3 项。"),
        ("产业园区物业", "疑似异常", AMBER, 4, "同 IP 上传、报价等差、跨项目反复共同参投；统计筛查另给提示。"),
        ("教学楼维修", "未发现异常", GREEN, 0, "四家作者、设备、地址、报价均不同；照录招标文件的公共条款被正确排除。"),
    ]
    x = Inches(0.62)
    for name, grade, color, clues, detail in cards:
        rect(slide, x, Inches(1.92), Inches(2.92), Inches(2.9), fill=WHITE, line=LINE)
        rect(slide, x, Inches(1.92), Inches(2.92), Inches(0.06), fill=color)
        box(slide, x + Inches(0.2), Inches(2.1), Inches(2.5), Inches(0.3), name, size=11.5, bold=True, color=INK)
        box(slide, x + Inches(0.2), Inches(2.46), Inches(2.5), Inches(0.42), grade, size=19, bold=True, color=color)
        # 线索数：大数字 + 一条按占比的长度条
        box(slide, x + Inches(0.2), Inches(2.96), Inches(1.2), Inches(0.4), str(clues), size=26, bold=True, color=INK)
        box(slide, x + Inches(1.3), Inches(3.12), Inches(1.3), Inches(0.26), "条线索", size=10, color=GRAY)
        rect(slide, x + Inches(0.2), Inches(3.52), Inches(2.52), Inches(0.06), fill=RGBColor(0xE9, 0xED, 0xF4))
        if clues:
            rect(slide, x + Inches(0.2), Inches(3.52), Inches(max(0.25, 2.52 * min(1, clues / 21))), Inches(0.06), fill=color)
        box(slide, x + Inches(0.2), Inches(3.72), Inches(2.54), Inches(1.0), detail, size=9, color=GRAY, line_spacing=1.35)
        x += Inches(3.07)

    # 招标侧：同一项目另跑一次，说明两侧都覆盖
    rect(slide, Inches(0.62), Inches(5.02), Inches(12.1), Inches(0.92), fill=LIGHT)
    box(slide, Inches(0.86), Inches(5.16), Inches(2.6), Inches(0.3), "同一项目的招标文件分析", size=10.5, bold=True, color=NAVY)
    box(slide, Inches(3.3), Inches(5.14), Inches(9.2), Inches(0.68),
        "重点关注：7 条线索（本地备案、注册资本、保证金形式、指定品牌、唯一授权、主观分区间等）；政策扶持条款没有被误报。",
        size=10.5, color=INK, line_spacing=1.25)

    # 一句结论 + 边界
    box(slide, Inches(0.62), Inches(6.14), Inches(12.1), Inches(0.34),
        "四种结论都来自同一套判定表：不是“分数越低越可疑”，而是按关联组数独立事实、再看法定强证据。",
        size=11, bold=True, color=INK)
    caption(slide, Inches(0.62), Inches(6.56), Inches(12.1),
            "素材按真实招投标文档的写法组织，企业为虚构名称；模型每次调用都记在全链路里，可逐次回查。")
    footer(slide, page, total)
    return slide


# ---------------------------------------------------------------- 12 边界与路线


def boundary(deck, page, total):
    slide = blank(deck)
    header(slide, "不做什么，下一步补什么", "06  边界与路线", subtitle="把边界写在前面，比事后解释更省事")
    box(slide, Inches(0.62), Inches(1.95), Inches(5.9), Inches(0.32), "系统不做的事", size=14, bold=True, color=INK)
    for index, text in enumerate([
        ("不下认定结论", "线索交给人复核，是否串通由法定主体认定"),
        ("不替模型背书", "引文不逐字就不采用，推理无依据就丢弃"),
        ("不假装查过", "缺平台表、缺企业信息时，明确写“未核”"),
        ("不公布未评测的数字", "没有第三方评测前，不写准确率"),
    ]):
        top = Inches(2.42) + Inches(0.92) * index
        box(slide, Inches(0.62), top, Inches(0.3), Inches(0.3), f"{index + 1}", size=12, bold=True, color=GRAY)
        box(slide, Inches(0.98), top - Inches(0.02), Inches(5.4), Inches(0.3), text[0], size=12, bold=True, color=INK)
        box(slide, Inches(0.98), top + Inches(0.3), Inches(5.4), Inches(0.44), text[1], size=10, color=GRAY, line_spacing=1.3)
    line(slide, Inches(6.78), Inches(1.95), Inches(0.01), LINE, 1)
    slide.shapes.add_connector(1, Inches(6.78), Inches(1.95), Inches(6.78), Inches(6.4)).line.color.rgb = LINE
    box(slide, Inches(7.05), Inches(1.95), Inches(5.7), Inches(0.32), "下一步补什么", size=14, bold=True, color=INK)
    for index, (headline, detail) in enumerate([
        ("分项单价一致性", "核对各投标人的分项单价与工程量，识别总价不同、分项雷同的情形"),
        ("平台级交易数据对接", "把开标记录按投标人归集到跨项目视图，做中标率与陪标画像"),
        ("企业信息数据源", "接入企业股权与人员数据，检索结果分级标注可信度"),
        ("行业与地方规则", "按行业扩充规则包；按客户所在地补充地方规定"),
    ]):
        top = Inches(2.42) + Inches(0.98) * index
        rect(slide, Inches(7.05), top + Inches(0.08), Inches(0.08), Inches(0.08), fill=GOLD)
        box(slide, Inches(7.28), top - Inches(0.02), Inches(5.4), Inches(0.3), headline, size=12, bold=True, color=INK)
        box(slide, Inches(7.28), top + Inches(0.3), Inches(5.4), Inches(0.44), detail, size=10, color=GRAY, line_spacing=1.3)
    footer(slide, page, total)
    return slide


# ---------------------------------------------------------------- 封底


def closing(deck):
    slide = blank(deck, NAVY)
    wedge = slide.shapes.add_shape(MSO_SHAPE.RIGHT_TRIANGLE, Inches(-1.2), Inches(4.6), Inches(6.4), Inches(4.8))
    wedge.rotation = 0
    wedge.fill.solid()
    wedge.fill.fore_color.rgb = NAVY_SOFT
    wedge.line.fill.background()
    wedge.shadow.inherit = False
    box(slide, Inches(0.85), Inches(2.35), Inches(10), Inches(0.5), "慧眼识标", size=20, bold=True, color=RGBColor(0xC9, 0xD4, 0xE8))
    box(slide, Inches(0.85), Inches(2.92), Inches(11.6), Inches(1.5),
        "通过规则库、知识库、实体图谱与智能体协同分析，" + NL + "全链路追踪异常和风险", size=24, bold=True, color=WHITE, line_spacing=1.35)
    line(slide, Inches(0.87), Inches(4.05), Inches(4.2), GOLD_BRIGHT, 1.75)
    box(slide, Inches(0.87), Inches(4.28), Inches(10.8), Inches(0.9),
        "慧眼识标 · 招投标围标串标智能风险分析系统\n规则库 · 知识库 · 实体图谱 · 智能体", size=13, color=RGBColor(0xC9, 0xD4, 0xE8), line_spacing=1.5)
    return slide


def main() -> None:
    deck = new_deck()
    total = 17
    cover(deck)
    hero(deck, 2, total)
    contents(deck, 3, total)
    why(deck, 4, total)
    chain(deck, 5, total)
    what(deck, 6, total)
    overview(deck, 7, total)
    judgement(deck, 8, total)
    evidence(deck, 9, total)
    trace(deck, 10, total)
    rules(deck, 11, total)
    knowledge(deck, 12, total)
    agent(deck, 13, total)
    retrieval(deck, 14, total)
    compare(deck, 15, total)
    measured(deck, 16, total)
    boundary(deck, 17, total)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    deck.save(OUT)
    print("saved", OUT, "slides", len(deck.slides))


if __name__ == "__main__":
    main()
