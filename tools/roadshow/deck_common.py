"""INESA template inheritance and typed drawing helpers shared by both builders."""
from __future__ import annotations

import copy
import os
import tempfile
from collections.abc import Iterable, Sequence
from pathlib import Path

from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt
from roadshow_evidence import (
    REPO,
    STATE_LABELS,
    EvidenceError,
    safe_relative,
    verify_master,
)

PRIMARY = RGBColor(0x1E, 0x5B, 0xA3)
DEEP = RGBColor(0x14, 0x3A, 0x66)
INK = RGBColor(0x1F, 0x2A, 0x37)
MUTED = RGBColor(0x5A, 0x6B, 0x80)
SOFT = RGBColor(0xF2, 0xF5, 0xF9)
LINE = RGBColor(0xDD, 0xE4, 0xEC)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
ACCENT = RGBColor(0xA8, 0x63, 0x0B)
PLANNED = RGBColor(0x7A, 0x52, 0x12)
FONT = "微软雅黑"
M = 0.6
CONTENT_W = 12.13


def textbox(
    slide, x: float, y: float, w: float, h: float, text: object,
    *, size: float = 16, color: RGBColor = INK, bold: bool = False,
    align=PP_ALIGN.LEFT, spacing: float = 1.12, role: str = "body",
):
    if role == "body" and not 16 <= size <= 20:
        raise EvidenceError(f"正文字号越界：{size}")
    if role == "table" and not 14 <= size <= 16:
        raise EvidenceError(f"表格字号越界：{size}")
    if role in {"source", "caption", "label"} and size < 12:
        raise EvidenceError(f"来源/标注字号越界：{size}")
    shape = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    shape.name = f"roadshow:{role}"
    tf = shape.text_frame
    tf.clear()
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = MSO_ANCHOR.TOP
    for index, line_text in enumerate(str(text).split("\n")):
        para = tf.paragraphs[0] if index == 0 else tf.add_paragraph()
        para.alignment = align
        para.line_spacing = spacing
        run = para.add_run()
        run.text = line_text
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.name = FONT
        run.font.color.rgb = color
    return shape


def rect(slide, x: float, y: float, w: float, h: float, *, fill=SOFT, line=None, radius=0.08, shape=MSO_SHAPE.ROUNDED_RECTANGLE):
    item = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        item.adjustments[0] = radius
    if fill is None:
        item.fill.background()
    else:
        item.fill.solid()
        item.fill.fore_color.rgb = fill
    if line is None:
        item.line.fill.background()
    else:
        item.line.color.rgb = line
        item.line.width = Pt(1)
    item.shadow.inherit = False
    return item


def rule(slide, x: float, y: float, w: float, *, color=LINE, weight: float = 0.8):
    item = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Pt(weight))
    item.fill.solid()
    item.fill.fore_color.rgb = color
    item.line.fill.background()
    item.shadow.inherit = False
    return item


def picture(slide, path: Path, x: float, y: float, w: float, h: float, caption: str | None = None):
    with Image.open(path) as image:
        iw, ih = image.size
    pic = slide.shapes.add_picture(str(path), Inches(x), Inches(y), Inches(w), Inches(h))
    source_ar, target_ar = iw / ih, w / h
    if source_ar > target_ar:
        pic.crop_left = pic.crop_right = (1 - target_ar / source_ar) / 2
    elif source_ar < target_ar:
        pic.crop_top = pic.crop_bottom = (1 - source_ar / target_ar) / 2
    pic.line.color.rgb = LINE
    pic.line.width = Pt(0.75)
    if caption:
        textbox(slide, x, y + h + 0.06, w, 0.3, caption, size=12, color=MUTED, role="caption")
    return pic


def screenshot_path(snapshot: dict, snapshot_path: Path, key: str) -> Path:
    return safe_relative(snapshot_path.parent, snapshot["screenshots"][key]["path"])


def state_badge(slide, state: str, x: float = 10.82, y: float = 0.73, w: float = 1.9):
    color = PRIMARY if state == "current" else ACCENT if state == "dependency" else PLANNED
    textbox(slide, x, y, w, 0.28, STATE_LABELS[state], size=12, color=color, bold=True, align=PP_ALIGN.RIGHT, role="label")


def footer(slide, snapshot: dict, slide_id: str, *, state: str = "current"):
    claims = sorted({claim["claim_id"] for claim in snapshot["claims"] if slide_id in claim["slide_ids"]})
    claim_text = claims[0] if claims else "结构性说明"
    if len(claims) > 1:
        claim_text += f" 等 {len(claims)} 项"
    text = f"来源：evidence_snapshot.json / {snapshot['evidence_id'][:16]}；Claims：{claim_text}；{STATE_LABELS[state]}"
    if len(text) > 108:
        text = text[:107] + "…"
    textbox(slide, M, 7.14, CONTENT_W, 0.24, text, size=12, color=MUTED, role="source")


def set_title(slide, text: str) -> None:
    for shape in slide.shapes:
        if shape.has_text_frame and shape.name == "文本框 41":
            tf = shape.text_frame
            tf.clear()
            para = tf.paragraphs[0]
            para.alignment = PP_ALIGN.LEFT
            run = para.add_run()
            run.text = text
            run.font.size = Pt(25)
            run.font.bold = True
            run.font.name = FONT
            run.font.color.rgb = PRIMARY
            shape.width = Inches(10.3)
            return
    raise EvidenceError("母版内容页缺标题文本框 文本框 41")


def new_slide(prs, template_slide, title: str):
    slide = prs.slides.add_slide(template_slide.slide_layout)
    for shape in template_slide.shapes:
        if shape.name in {"文本框 41", "矩形 11"}:
            slide.shapes._spTree.append(copy.deepcopy(shape._element))
    set_title(slide, title)
    return slide


def _carry_images(source_part, target_part, element) -> None:
    for node in element.iter():
        embed = node.get(qn("r:embed"))
        if not embed:
            continue
        try:
            image_part = source_part.related_part(embed)
        except KeyError as exc:
            raise EvidenceError(f"母版封面图片关系损坏：{embed}") from exc
        node.set(qn("r:embed"), target_part.relate_to(image_part, RT.IMAGE))


def clone_cover(prs, cover, original_shapes: Sequence):
    closing = prs.slides.add_slide(cover.slide_layout)
    source_bg = cover._element.cSld.bg
    target_bg = closing._element.cSld.bg
    if source_bg is not None:
        if target_bg is not None:
            closing._element.cSld.remove(target_bg)
        copied = copy.deepcopy(source_bg)
        _carry_images(cover.part, closing.part, copied)
        closing._element.cSld.insert(0, copied)
    for element in original_shapes:
        copied = copy.deepcopy(element)
        _carry_images(cover.part, closing.part, copied)
        closing.shapes._spTree.append(copied)
    return closing


def drop_template_slides(prs) -> None:
    for index in (3, 2, 1):
        slide_id = list(prs.slides._sldIdLst)[index]
        prs.part.drop_rel(slide_id.get(qn("r:id")))
        prs.slides._sldIdLst.remove(slide_id)


def set_cover_text(slide, title: str, subtitle: str, date: str) -> None:
    replaced_title = False
    for shape in slide.shapes:
        if not shape.has_text_frame:
            continue
        original = shape.text_frame.text
        if "智启未来" not in original and "2026" not in original:
            continue
        tf = shape.text_frame
        tf.clear()
        para = tf.paragraphs[0]
        para.alignment = PP_ALIGN.CENTER
        run = para.add_run()
        if "智启未来" in original:
            replaced_title = True
            run.text = title
            run.font.size = Pt(42 if len(title) > 16 else 50)
            run.font.bold = True
            run.font.color.rgb = WHITE
            run.font.name = FONT
            second = tf.add_paragraph()
            second.alignment = PP_ALIGN.CENTER
            p_pr = second._p.get_or_add_pPr()
            for child in list(p_pr):
                if child.tag.endswith(("buChar", "buAutoNum", "buBlip", "buNone", "buFont", "buSzPct", "buClr")):
                    p_pr.remove(child)
            from lxml import etree
            p_pr.append(etree.SubElement(p_pr, "{http://schemas.openxmlformats.org/drawingml/2006/main}buNone"))
            sub = second.add_run()
            sub.text = subtitle
            sub.font.size = Pt(22)
            sub.font.name = FONT
            sub.font.color.rgb = WHITE
        else:
            run.text = date
            run.font.size = Pt(18)
            run.font.name = FONT
            run.font.color.rgb = WHITE
    if not replaced_title:
        raise EvidenceError("母版封面标题结构变化，拒绝猜测替换")


def open_template(snapshot: dict, master: Path):
    verify_master(snapshot, master)
    prs = Presentation(str(master))
    if len(prs.slides) != 4:
        raise EvidenceError("母版页数与批准基线不符")
    if round(prs.slide_width / Inches(1), 2) != 13.33 or round(prs.slide_height / Inches(1), 2) != 7.5:
        raise EvidenceError("母版画布尺寸变化，拒绝按旧坐标构建")
    original_cover_shapes = [copy.deepcopy(shape._element) for shape in prs.slides[0].shapes]
    return prs, original_cover_shapes


def table(slide, x: float, y: float, w: float, h: float, headers: Sequence[str], rows: Iterable[Sequence[object]], widths: Sequence[float] | None = None, *, font_size: float = 14):
    rows = list(rows)
    frame = slide.shapes.add_table(len(rows) + 1, len(headers), Inches(x), Inches(y), Inches(w), Inches(h))
    frame.name = "roadshow:table"
    grid = frame.table
    if widths:
        total = sum(widths)
        for column, width in zip(grid.columns, widths, strict=False):
            column.width = Inches(w * width / total)
    for r, values in enumerate([list(headers), *[list(row) for row in rows]]):
        for c, value in enumerate(values):
            cell = grid.cell(r, c)
            cell.margin_left = cell.margin_right = Inches(0.07)
            cell.margin_top = cell.margin_bottom = Inches(0.04)
            cell.fill.solid()
            cell.fill.fore_color.rgb = SOFT if r == 0 else WHITE
            cell.text = str(value)
            for para in cell.text_frame.paragraphs:
                para.alignment = PP_ALIGN.LEFT
                para.line_spacing = 1.05
                for run in para.runs:
                    run.font.name = FONT
                    run.font.size = Pt(font_size)
                    run.font.bold = r == 0
                    run.font.color.rgb = DEEP if r == 0 else INK
    return frame


def add_fixture_mark(slide) -> None:
    textbox(slide, 9.45, 0.12, 3.25, 0.25, "TEST FIXTURE — NOT FOR DELIVERY", size=12, color=ACCENT, bold=True, align=PP_ALIGN.RIGHT, role="label")


def save_deck(prs, output: Path, *, expected_slides: int, fixture: bool) -> Path:
    output = output.resolve()
    if not fixture:
        allowed = (REPO / "tools" / "roadshow").resolve(), (REPO / "release" / "2026-12-16").resolve()
        if not any(output.is_relative_to(path) for path in allowed):
            raise EvidenceError("交付构建只允许写入 tools/roadshow 或 release/2026-12-16")
    elif "test-fixture" not in output.name.lower():
        raise EvidenceError("测试夹具输出文件名必须包含 test-fixture，防止误入交付包")
    output.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=output.stem + ".", suffix=".pptx", dir=output.parent)
    os.close(fd)
    try:
        prs.save(temp_name)
        check = Presentation(temp_name)
        if len(check.slides) != expected_slides:
            raise EvidenceError(f"生成页数 {len(check.slides)} != 批准页数 {expected_slides}")
        for slide in check.slides:
            for shape in slide.shapes:
                _ = shape.name
        os.replace(temp_name, output)
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise
    return output
