"""以「竞赛前提示事项.pptx」为母版，重建路演版产品介绍。

做法：
- 直接用母版文件；封面保留母版原页（原地改字，保住背景图与 INESA 标志），内容页克隆母版第 2 页
  （标题 + 左侧竖线 + 右上角水印），再清掉示例正文、按页填充。
- 每页一个核心观点；正文 ≥14pt；页面不超过约 150 字；图表用原生形状绘制，保证可编辑。
- 配色沿用模板蓝：主色 #1E5BA3，深色 #143A66，中性 #5A6B80，浅底 #F2F5F9。
"""

from __future__ import annotations

import copy
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

REPO = Path(__file__).resolve().parents[2]
TEMPLATE = REPO.parent.parent / "竞赛前提示事项.pptx"
OUT = REPO / "docs" / "慧眼识标-产品介绍-路演版.pptx"

PRIMARY = RGBColor(0x1E, 0x5B, 0xA3)
DEEP = RGBColor(0x14, 0x3A, 0x66)
INK = RGBColor(0x1F, 0x2A, 0x37)
MUTED = RGBColor(0x5A, 0x6B, 0x80)
SOFT = RGBColor(0xF2, 0xF5, 0xF9)
LINE = RGBColor(0xDD, 0xE4, 0xEC)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
FONT = "微软雅黑"
M = 0.6


def set_title(slide, text: str) -> None:
    for shape in slide.shapes:
        if shape.has_text_frame and shape.name == "文本框 41":
            tf = shape.text_frame
            tf.text = text
            for para in tf.paragraphs:
                para.alignment = PP_ALIGN.LEFT
                for run in para.runs:
                    run.font.size = Pt(26)
                    run.font.bold = True
                    run.font.name = FONT
                    run.font.color.rgb = PRIMARY
            shape.width = Inches(10.2)
            return
    raise RuntimeError("title placeholder not found")


def textbox(slide, x, y, w, h, text, size=18, color=INK, bold=False, align=PP_ALIGN.LEFT, spacing=1.35):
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


def rect(slide, x, y, w, h, fill=None, line=None, radius=0.12, shape=MSO_SHAPE.ROUNDED_RECTANGLE):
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


def new_slide(prs, template_slide, title):
    s = prs.slides.add_slide(template_slide.slide_layout)
    for shape in template_slide.shapes:
        if shape.name in {"文本框 41", "矩形 11"}:
            s.shapes._spTree.append(copy.deepcopy(shape._element))
    set_title(s, title)
    return s


def drop_slides(prs, indices):
    ns = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
    for idx in sorted(indices, reverse=True):
        sld = list(prs.slides._sldIdLst)[idx]
        prs.part.drop_rel(sld.get(ns))
        prs.slides._sldIdLst.remove(sld)


def main() -> None:
    prs = Presentation(TEMPLATE)
    cover = prs.slides[0]
    template_content = prs.slides[1]

    # ---------- S01 封面：原地改字，保留母版背景与 INESA 标志 ----------
    for shape in cover.shapes:
        if not shape.has_text_frame:
            continue
        text = shape.text_frame.text
        if "智启未来" in text:
            tf = shape.text_frame
            tf.clear()
            p1 = tf.paragraphs[0]
            p1.alignment = PP_ALIGN.CENTER
            r1 = p1.add_run()
            r1.text = "慧眼识标"
            r1.font.size = Pt(54)
            r1.font.bold = True
            r1.font.name = FONT
            r1.font.color.rgb = WHITE
            p2 = tf.add_paragraph()
            p2.alignment = PP_ALIGN.CENTER
            p2.level = 0
            # 母版这一段带项目符号，显式关掉
            pPr = p2._pPr if p2._pPr is not None else p2._p.get_or_add_pPr()
            for child in list(pPr):
                if child.tag.endswith(("buChar", "buAutoNum", "buBlip")):
                    pPr.remove(child)
            r2 = p2.add_run()
            r2.text = "招投标围标串标智能风险分析系统"
            r2.font.size = Pt(26)
            r2.font.name = FONT
            r2.font.color.rgb = WHITE
        elif "2026" in text:
            tf = shape.text_frame
            tf.clear()
            para = tf.paragraphs[0]
            para.alignment = PP_ALIGN.CENTER
            run = para.add_run()
            run.text = "2026 年 12 月"
            run.font.size = Pt(18)
            run.font.name = FONT
            run.font.color.rgb = WHITE

    # ---------- S02 三个痛点 ----------
    s = new_slide(prs, template_content, "招标人核查投标人，难在这三件事")
    pains = [
        ("翻不完", "几百页材料人工逐条比对，一个项目就要数天"),
        ("看不出", "文件表面干净，股权、地址、设备的关联藏在材料之外"),
        ("说不清", "即便发现疑点，也难说清依据在哪一页、哪一条规则"),
    ]
    x = M
    for i, (head, body) in enumerate(pains, 1):
        rect(s, x, 1.62, 3.85, 2.55, fill=SOFT)
        textbox(s, x + 0.35, 1.85, 0.6, 0.45, f"0{i}", size=20, color=PRIMARY, bold=True)
        textbox(s, x + 0.35, 2.35, 3.2, 0.5, head, size=26, color=DEEP, bold=True)
        textbox(s, x + 0.35, 3.0, 3.2, 1.0, body, size=15, color=MUTED)
        x += 4.1
    rect(s, M, 4.55, 12.1, 0.75, fill=SOFT)
    textbox(s, M + 0.35, 4.72, 11.4, 0.45, "结果：核查依赖个人经验，结论难以复核，风险容易漏过。", size=18, color=DEEP, bold=True)

    # ---------- S03 难点 ----------
    s = new_slide(prs, template_content, "难点是让每条结论都能被复核")
    items = [
        ("规则要能执行", "规则不是清单，而是可比对的判定信号"),
        ("模型要能约束", "模型只提意见，不替人定级"),
        ("证据要能回查", "每条线索回到原件页码与原文"),
        ("过程要能复现", "每一步调用与检索都留痕"),
    ]
    y = 1.72
    for head, body in items:
        rule(s, M, y - 0.14, 12.1)
        textbox(s, M, y, 3.2, 0.45, head, size=19, color=DEEP, bold=True)
        textbox(s, M + 3.4, y + 0.04, 8.6, 0.45, body, size=17, color=MUTED)
        y += 1.02

    # ---------- S04 四能力联动 ----------
    s = new_slide(prs, template_content, "四类能力联动，才跑得出可复核的结论")
    boxes = [
        ("材料解析", "8 类格式\nPDF / Word / Excel"),
        ("规则比对", "55 条规则\n命中即出线索"),
        ("智能研判", "逐条意见\n引文逐字校验"),
        ("知识检索", "115 条法规\n命中即引依据"),
    ]
    x = M
    for i, (head, body) in enumerate(boxes):
        rect(s, x, 1.72, 2.85, 1.62, fill=WHITE, line=LINE)
        textbox(s, x + 0.25, 1.95, 2.4, 0.42, head, size=19, color=DEEP, bold=True)
        textbox(s, x + 0.25, 2.45, 2.4, 0.8, body, size=14, color=MUTED)
        if i < 3:
            textbox(s, x + 2.9, 2.35, 0.3, 0.4, "→", size=20, color=PRIMARY, bold=True)
        x += 3.13
    rect(s, M, 3.72, 12.1, 0.95, fill=SOFT)
    textbox(s, M + 0.35, 3.92, 11.4, 0.6, "统一到一条链路：解析 → 规则 → 研判 → 检索 → 定级 → 复核，每一步留痕、每一项可回查。", size=17, color=DEEP, bold=True)

    # ---------- S05 与通用 Agent 的区别 ----------
    s = new_slide(prs, template_content, "和直接让通用 Agent 读文件，差在哪")
    rows = [
        ("判定依据", "模型自由发挥", "规则先行，模型只做补充"),
        ("定级", "模型一次给出", "判定表计算，模型不评级"),
        ("证据", "引用可能编造", "引文逐字校验，不过即丢弃"),
        ("过程", "黑盒", "六环留痕，可逐步复现"),
    ]
    textbox(s, M, 1.62, 3.0, 0.4, "对比维度", size=15, color=MUTED, bold=True)
    textbox(s, M + 3.3, 1.62, 3.4, 0.4, "通用 Agent", size=15, color=MUTED, bold=True)
    textbox(s, M + 7.2, 1.62, 4.9, 0.4, "慧眼识标", size=15, color=PRIMARY, bold=True)
    y = 2.12
    for dim, a, b in rows:
        rule(s, M, y - 0.12, 12.1)
        textbox(s, M, y, 3.0, 0.4, dim, size=17, color=INK, bold=True)
        textbox(s, M + 3.3, y + 0.02, 3.4, 0.4, a, size=16, color=MUTED)
        textbox(s, M + 7.2, y + 0.02, 4.9, 0.4, b, size=16, color=DEEP, bold=True)
        y += 0.98

    # ---------- S06 实测结论 ----------
    s = new_slide(prs, template_content, "实测：5 家投标人，15 条线索，3 个关联组")
    stats = [("5", "投标人"), ("15", "线索"), ("3", "关联组"), ("15", "待复核")]
    x = M
    for num, label in stats:
        rect(s, x, 1.7, 2.85, 1.4, fill=SOFT)
        textbox(s, x + 0.3, 1.78, 2.2, 0.72, num, size=40, color=PRIMARY, bold=True, spacing=1.0)
        textbox(s, x + 0.3, 2.52, 2.2, 0.4, label, size=15, color=MUTED, spacing=1.0)
        x += 3.13
    textbox(s, M, 3.35, 12.1, 0.9, "结论：重点核查。主体关联 2 项、行为线索 11 项并存，含法定“视为串通”的强证据。", size=18, color=DEEP, bold=True)
    rule(s, M, 4.3, 12.1)
    textbox(s, M, 4.45, 5.8, 1.6, "特征命中\n同人编制 7 · 文件异常一致 4\n联系人一致 2 · 文件相互混装 1\n保证金同源 1", size=15, color=INK, spacing=1.5)
    textbox(s, M + 6.3, 4.45, 5.8, 1.6, "三项因缺资料未分析\n股东关联 · 约定特定中标 · 陪标\n页面与报告都如实标注，\n不当作“没问题”", size=15, color=MUTED, spacing=1.5)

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
        rect(s, x, 1.75, 1.9, 1.5, fill=WHITE, line=LINE)
        textbox(s, x + 0.15, 1.9, 1.6, 0.35, head, size=15, color=DEEP, bold=True)
        textbox(s, x + 0.15, 2.35, 1.6, 0.8, body, size=13, color=MUTED)
        if i < len(steps) - 1:
            textbox(s, x + 1.93, 2.3, 0.22, 0.3, "›", size=17, color=PRIMARY)
        x += 2.16
    rect(s, M, 3.6, 12.1, 0.95, fill=SOFT)
    textbox(s, M + 0.35, 3.8, 11.4, 0.6, "每一步都能点回原件那一页、那一段。复核人看到的不是“系统说有风险”，而是“这份文件这一页这几行”。", size=16, color=DEEP, bold=True)

    # ---------- S08 六项能力 ----------
    s = new_slide(prs, template_content, "六项能力，共同支撑一条可复核的证据链")
    caps = [
        ("规则库", "55 条比对规则"),
        ("知识库", "115 条法规原文"),
        ("实体图谱", "股权、人员与地址"),
        ("智能体", "逐条意见与依据"),
        ("全网检索", "公开信息补证"),
        ("全链路留痕", "每一步可追溯"),
    ]
    positions = [(M, 1.7), (M + 4.1, 1.7), (M + 8.2, 1.7), (M, 3.25), (M + 4.1, 3.25), (M + 8.2, 3.25)]
    for (x, y), (head, body) in zip(positions, caps):
        rect(s, x, y, 3.85, 1.32, fill=SOFT)
        textbox(s, x + 0.32, y + 0.22, 3.2, 0.42, head, size=20, color=DEEP, bold=True)
        textbox(s, x + 0.32, y + 0.76, 3.2, 0.36, body, size=15, color=MUTED)

    # ---------- S09 边界与下一步 ----------
    s = new_slide(prs, template_content, "不做什么，下一步补什么")
    textbox(s, M, 1.62, 5.9, 0.45, "现在不做", size=19, color=MUTED, bold=True)
    textbox(s, M, 2.15, 5.9, 2.4, "不替代招标人与监管部门的认定\n不给模型放权定级\n不在缺资料时编造结论", size=17, color=INK, spacing=1.75)
    textbox(s, M + 6.4, 1.62, 5.9, 0.45, "下一步", size=19, color=PRIMARY, bold=True)
    textbox(s, M + 6.4, 2.15, 5.9, 2.4, "接入企业登记与历史投标数据\n扩展行业与地方规则包\n补齐平台级行为画像", size=17, color=INK, spacing=1.75)

    # ---------- 删除母版残留的 2、3、4 页 ----------
    drop_slides(prs, [1, 2, 3])

    OUT.parent.mkdir(parents=True, exist_ok=True)
    prs.save(OUT)
    print("saved", OUT, "slides:", len(prs.slides._sldIdLst))


if __name__ == "__main__":
    main()
