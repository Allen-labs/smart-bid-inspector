"""修正封面项目符号、S07 卡片溢出与折行。"""

from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt

REPO = Path(__file__).resolve().parents[2]
DECK = REPO / "docs" / "慧眼识标-产品介绍-路演版.pptx"

PRIMARY = RGBColor(0x1E, 0x5B, 0xA3)
DEEP = RGBColor(0x14, 0x3A, 0x66)
INK = RGBColor(0x1F, 0x2A, 0x37)
MUTED = RGBColor(0x5A, 0x6B, 0x80)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
SOFT = RGBColor(0xF2, 0xF5, 0xF9)
FONT = "微软雅黑"


def main() -> None:
    prs = Presentation(DECK)

    # ---------- 封面：彻底去掉项目符号 ----------
    cover = prs.slides[0]
    for shape in cover.shapes:
        if not shape.has_text_frame:
            continue
        if "招投标围标串标智能风险分析系统" in shape.text_frame.text:
            for para in shape.text_frame.paragraphs:
                pPr = para._p.get_or_add_pPr()
                pPr.set("marL", "0")
                pPr.set("indent", "0")
                for tag in ("a:buChar", "a:buAutoNum", "a:buBlip"):
                    for el in pPr.findall(f"{{http://schemas.openxmlformats.org/drawingml/2006/main}}{tag.split(':')[1]}"):
                        pPr.remove(el)
                bu = pPr.makeelement(
                    "{http://schemas.openxmlformats.org/drawingml/2006/main}buNone", {}
                )
                pPr.append(bu)
                para.alignment = PP_ALIGN.CENTER

    # ---------- S07：重排六张卡片，收窄并缩短文案 ----------
    target = None
    for slide in prs.slides:
        for shape in slide.shapes:
            if shape.has_text_frame and shape.name == "文本框 41" and "一条线索" in shape.text_frame.text:
                target = slide
                break
        if target:
            break
    if target is None:
        raise RuntimeError("S07 not found")

    # 清掉旧卡片与说明（保留标题、左侧竖线）
    for shape in list(target.shapes):
        if shape.name in {"文本框 41", "矩形 11"}:
            continue
        shape._element.getparent().remove(shape._element)

    steps = [
        ("规则命中", "B1-01\n文档作者相同"),
        ("模型意见", "支持\n置信度 0.72"),
        ("引文校验", "两处原文\n逐字一致"),
        ("并入关联组", "与 11 条\n线索互证"),
        ("判定表定级", "重点核查"),
        ("人工复核", "待复核\n留记录"),
    ]
    x0, step, width = 0.6, 2.03, 1.84
    for i, (head, body) in enumerate(steps):
        x = x0 + i * step
        box = target.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(1.72), Inches(width), Inches(1.5))
        box.adjustments[0] = 0.1
        box.fill.solid()
        box.fill.fore_color.rgb = WHITE
        box.line.color.rgb = RGBColor(0xDD, 0xE4, 0xEC)
        box.line.width = Pt(1)
        box.shadow.inherit = False

        head_box = target.shapes.add_textbox(Inches(x + 0.14), Inches(1.86), Inches(width - 0.28), Inches(0.36))
        ht = head_box.text_frame
        ht.word_wrap = True
        ht.margin_left = ht.margin_right = ht.margin_top = ht.margin_bottom = 0
        hp = ht.paragraphs[0]
        hr = hp.add_run()
        hr.text = head
        hr.font.size = Pt(14)
        hr.font.bold = True
        hr.font.name = FONT
        hr.font.color.rgb = DEEP

        body_box = target.shapes.add_textbox(Inches(x + 0.14), Inches(2.3), Inches(width - 0.28), Inches(0.8))
        bt = body_box.text_frame
        bt.word_wrap = True
        bt.margin_left = bt.margin_right = bt.margin_top = bt.margin_bottom = 0
        for j, line in enumerate(body.split("\n")):
            para = bt.paragraphs[0] if j == 0 else bt.add_paragraph()
            para.line_spacing = 1.25
            run = para.add_run()
            run.text = line
            run.font.size = Pt(12)
            run.font.name = FONT
            run.font.color.rgb = MUTED

        if i < len(steps) - 1:
            arrow = target.shapes.add_textbox(Inches(x + width + 0.02), Inches(2.32), Inches(0.16), Inches(0.3))
            at = arrow.text_frame
            at.margin_left = at.margin_right = at.margin_top = at.margin_bottom = 0
            ap = at.paragraphs[0]
            ar = ap.add_run()
            ar.text = "›"
            ar.font.size = Pt(16)
            ar.font.name = FONT
            ar.font.color.rgb = PRIMARY

    band = target.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.6), Inches(3.58), Inches(12.1), Inches(0.9))
    band.adjustments[0] = 0.12
    band.fill.solid()
    band.fill.fore_color.rgb = SOFT
    band.line.fill.background()
    band.shadow.inherit = False

    note = target.shapes.add_textbox(Inches(0.95), Inches(3.76), Inches(11.4), Inches(0.6))
    nt = note.text_frame
    nt.word_wrap = True
    nt.margin_left = nt.margin_right = nt.margin_top = nt.margin_bottom = 0
    np_ = nt.paragraphs[0]
    nr = np_.add_run()
    nr.text = "每一步都能点回原件那一页、那一段：复核人看到的是“这份文件这一页这几行”，不是一句风险提示。"
    nr.font.size = Pt(16)
    nr.font.bold = True
    nr.font.name = FONT
    nr.font.color.rgb = DEEP

    prs.save(DECK)
    print("fixed cover bullet and S07 layout")


if __name__ == "__main__":
    main()
