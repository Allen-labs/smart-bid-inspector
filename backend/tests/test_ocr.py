"""扫描页 OCR：无文本层的页能识别出文字与坐标，有文本层的页不触发 OCR。

RapidOCR 的模型随包分发，测试全程离线。
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pymupdf

from app.pipeline.ocr import ocr_page
from app.pipeline.parsing import parse

ZERO_BBOX = (0.0, 0.0, 0.0, 0.0)
SCAN_LINES = (
    "Bid Security Amount: 500000 CNY",
    "Tenderer: Example Construction Co., Ltd.",
)
KEYWORD = "Bid Security"
PAGE_WIDTH, PAGE_HEIGHT = 595.0, 842.0


def _write_scanned_pdf(path: Path, lines: tuple[str, ...] = SCAN_LINES, pages: int = 1) -> None:
    """把文字先渲染成图片再贴进 PDF：这一页没有任何文本层，只能靠 OCR。"""
    source = pymupdf.open()
    source_page = source.new_page(width=PAGE_WIDTH, height=PAGE_HEIGHT)
    for row, line in enumerate(lines):
        # pymupdf 默认字体没有中文字形，测试一律用 ASCII
        source_page.insert_text((72, 100 + row * 40), line, fontsize=18)
    pixmap = source_page.get_pixmap(dpi=150)
    source.close()

    doc = pymupdf.open()
    for _ in range(pages):
        target = doc.new_page(width=PAGE_WIDTH, height=PAGE_HEIGHT)
        target.insert_image(pymupdf.Rect(0, 0, PAGE_WIDTH, PAGE_HEIGHT), pixmap=pixmap)
    doc.save(str(path))
    doc.close()


def _write_text_pdf(path: Path, text: str) -> None:
    doc = pymupdf.open()
    doc.new_page(width=PAGE_WIDTH, height=PAGE_HEIGHT).insert_text((72, 72), text, fontsize=18)
    doc.save(str(path))
    doc.close()


def test_scanned_page_is_ocred_into_blocks(tmp_path: Path):
    path = tmp_path / "scanned.pdf"
    _write_scanned_pdf(path)

    parsed = parse(path)

    page = parsed.pages[0]
    assert page.has_text_layer is False
    assert page.ocr_used is True
    assert page.block_count == len(parsed.blocks) >= 1
    assert all(block.page_no == 1 and block.kind == "paragraph" for block in parsed.blocks)
    assert any(KEYWORD in block.text for block in parsed.blocks)

    # 坐标是 PDF 点、左下原点：非零框，且原文在页面顶部，y 应该落在上半页
    for block in parsed.blocks:
        x0, y0, x1, y1 = block.bbox
        assert block.bbox != ZERO_BBOX
        assert 0 <= x0 < x1 <= PAGE_WIDTH
        assert 0 <= y0 < y1 <= PAGE_HEIGHT
        assert y0 > PAGE_HEIGHT / 2


def test_text_layer_page_does_not_trigger_ocr(tmp_path: Path, monkeypatch):
    def fail(*_args, **_kwargs):
        raise AssertionError("有文本层的页不应调用 OCR")

    monkeypatch.setattr("app.pipeline.parsing.ocr_page", fail)
    path = tmp_path / "text.pdf"
    _write_text_pdf(path, "Bidders shall submit the bid before the deadline.")

    parsed = parse(path)

    assert parsed.pages[0].has_text_layer is True
    assert parsed.pages[0].ocr_used is False
    assert any("submit the bid" in block.text for block in parsed.blocks)


def test_scanned_pages_over_budget_are_skipped(tmp_path: Path, monkeypatch):
    calls: list[object] = []

    def fake_ocr(pixmap):
        calls.append(pixmap)
        return [("fake text", (1.0, 2.0, 3.0, 4.0))]

    monkeypatch.setattr("app.pipeline.parsing.ocr_page", fake_ocr)
    monkeypatch.setattr("app.pipeline.parsing.get_settings", lambda: SimpleNamespace(ocr_max_pages=1))
    path = tmp_path / "two_scanned_pages.pdf"
    _write_scanned_pdf(path, pages=2)

    parsed = parse(path)

    assert len(calls) == 1
    assert [page.ocr_used for page in parsed.pages] == [True, False]
    assert [page.block_count for page in parsed.pages] == [1, 0]


def test_ocr_failure_returns_empty_list():
    # 引擎起不来、pixmap 不合法等都只降级成空列表，不把异常抛给解析流程
    assert ocr_page(None) == []
