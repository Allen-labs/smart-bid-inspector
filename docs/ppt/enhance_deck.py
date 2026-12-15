"""补齐 PPT：S03 纵向铺满、新增「四组实测对照」页与封底页。"""

from __future__ import annotations

import copy
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt

REPO = Path(__file__).resolve().parents[2]
DECK = REPO / "docs" / "慧眼识标-产品介绍-路演版.pptx"
TEMPLATE = REPO.parent.parent / "竞赛前提示事项.pptx"

PRIMARY = RGBColor(0x1E, 0x5B, 0xA3)
DEEP = RGBColor(0x14, 0x3A, 0x66)
INK = RGBColor(0x1F, 0x2A, 0x37)
MUTED = RGBColor(0x5A, 0x6B, 0x80)
SOFT = RGBColor(0xF2, 0xF5, 0xF9)
LINE = RGBColor(0xDD, 0xE4, 0xEC)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
FONT = "微软雅黑"
M = 0.6


def textbox(slide, x, y, w, h, text, size=18, color=INK, bold=False, align=PP_ALIGN.LEFT, spacing=1.35):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    for i, line in enumerate(text.split("\n")):
        para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        para.alignment = align
        para.line_spacing = spacing
        run = para.add_run()
        run.text = line
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.name = FONT
        run.font.color.rgb = color
    return box


def rect(slide, x, y, w, h, fill=None, line=None, radius=0.1):
    s = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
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
    return s


def rule(slide, x, y, w, color=LINE):
    s = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Pt(1))
    s.fill.solid()
    s.fill.fore_color.rgb = color
    s.line.fill.background()
    s.shadow.inherit = False


def find_content_slide(prs, keyword):
    for slide in prs.slides:
        for shape in slide.shapes:
            if shape.has_text_frame and shape.name == "文本框 41" and keyword in shape.text_frame.text:
                return slide
    return None


def main() -> None:
    prs = Presentation(DECK)
    template_src = Presentation(TEMPLATE).slides[1]

    # ---------- S03：纵向重新铺开，四行等距到页底 ----------
    s3 = find_content_slide(prs, "难点是让每条结论")
    if s3 is None:
        raise RuntimeError("S03 not found")
    for shape in list(s3.shapes):
        if shape.name in {"文本框 41", "矩形 11"}:
            continue
        shape._element.getparent().remove(shape._element)
    items = [
        ("规则要能执行", "规则不是清单，而是可比对的判定信号", "55 条规则，条条可启停、可调强弱"),
        ("模型要能约束", "模型只提意见，不替人定级", "定级由判定表算，模型说支持或削弱"),
        ("证据要能回查", "每条线索回到原件页码与原文", "引文逐字校验，对不上就丢弃"),
        ("过程要能复现", "每一步调用与检索都留痕", "六环追踪，谁在什么时候做了什么"),
    ]
    y = 1.55
    for head, body, detail in items:
        rule(s3, M, y - 0.12, 12.1)
        textbox(s3, M, y, 3.0, 0.4, head, size=18, color=DEEP, bold=True)
        textbox(s3, M + 3.2, y + 0.02, 4.6, 0.4, body, size=15, color=MUTED)
        textbox(s3, M + 8.0, y + 0.02, 4.7, 0.4, detail, size=15, color=INK)
        y += 1.28

    # ---------- 新增：四组实测对照 ----------
    s = prs.slides.add_slide(template_src.slide_layout)
    for shape in template_src.shapes:
        if shape.name in {"文本框 41", "矩形 11"}:
            s.shapes._spTree.append(copy.deepcopy(shape._element))
    for shape in s.shapes:
        if shape.has_text_frame and shape.name == "文本框 41":
            shape.text_frame.text = "四组实测：同一套系统，四种结论"
            for p in shape.text_frame.paragraphs:
                for r in p.runs:
                    r.font.size = Pt(26)
                    r.font.bold = True
                    r.font.name = FONT
                    r.font.color.rgb = PRIMARY
            shape.width = Inches(10.2)

    rows = [
        ("照明养护", "5 家", "15 条", "3 个", "重点核查", "同人编制、保证金同源、报价等差"),
        ("园区物业", "4 家", "5 条", "—", "疑似异常", "报价严格等差、同 IP 上传"),
        ("办公终端", "3 家", "4 条", "3 个", "疑似异常", "文档无异常，靠股权与地址关联"),
        ("教学楼维修", "4 家", "0 条", "—", "未发现异常", "正确排除照录招标文件的公共条款"),
    ]
    heads = ["项目类型", "投标人", "线索", "关联组", "结论", "关键依据"]
    widths = [2.0, 1.3, 1.1, 1.1, 1.7, 4.9]
    x = M
    for head, w in zip(heads, widths):
        textbox(s, x, 1.55, w, 0.4, head, size=14, color=MUTED, bold=True)
        x += w
    y = 1.98
    for row in rows:
        rule(s, M, y - 0.1, 12.1)
        x = M
        for idx, (val, w) in enumerate(zip(row, widths)):
            color = DEEP if idx in (0, 4) else MUTED
            bold = idx in (0, 4)
            textbox(s, x, y, w - 0.1, 0.45, val, size=15, color=color, bold=bold)
            x += w
        y += 0.86

    note = rect(s, M, 5.62, 12.1, 0.75, fill=SOFT)
    textbox(s, M + 0.35, 5.8, 11.4, 0.45, "干净项目同样跑完链路，结论是“未发现异常”，不是“没查到就不报”。", size=16, color=DEEP, bold=True)

    # ---------- 新增：封底 ----------
    cover_src = Presentation(TEMPLATE).slides[0]
    closing = prs.slides.add_slide(cover_src.slide_layout)
    for shape in cover_src.shapes:
        if not shape.has_text_frame and shape.shape_type != 13:
            continue
        closing.shapes._spTree.append(copy.deepcopy(shape._element))
    for shape in closing.shapes:
        if not shape.has_text_frame:
            continue
        txt = shape.text_frame.text
        if "智启未来" in txt:
            tf = shape.text_frame
            tf.clear()
            p1 = tf.paragraphs[0]
            p1.alignment = PP_ALIGN.CENTER
            r1 = p1.add_run()
            r1.text = "让每条线索都回得到原件"
            r1.font.size = Pt(40)
            r1.font.bold = True
            r1.font.name = FONT
            r1.font.color.rgb = WHITE
        elif "2026" in txt:
            tf = shape.text_frame
            tf.clear()
            p2 = tf.paragraphs[0]
            p2.alignment = PP_ALIGN.CENTER
            r2 = p2.add_run()
            r2.text = "慧眼识标 · 上海仪电"
            r2.font.size = Pt(20)
            r2.font.name = FONT
            r2.font.color.rgb = WHITE

    # 把封底移到最后：新页已在末尾
    prs.save(DECK)
    print("enhanced deck, slides:", len(prs.slides._sldIdLst))


if __name__ == "__main__":
    main()
