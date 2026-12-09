"""解析器：四类格式的块、页、元数据，以及解析失败时的 ValueError。

上传白名单必须与已注册解析器一致，否则文件能入库、到审查阶段才报“未注册的格式”。
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pymupdf
import pytest
from docx import Document as DocxDocument
from openpyxl import Workbook

from app.api.documents import ALLOWED
from app.pipeline.parsing import REGISTRY, parse

ZERO_BBOX = (0.0, 0.0, 0.0, 0.0)


def _write_pdf(path: Path, text: str) -> None:
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), text)
    doc.set_metadata({"title": "Tender", "author": "Owner", "creator": "Word", "producer": "pymupdf"})
    doc.save(str(path))
    doc.close()


def test_pdf_keeps_pages_blocks_and_metadata(tmp_path: Path):
    path = tmp_path / "tender.pdf"
    # 用 ASCII 文本：pymupdf 默认字体没有中文字形，中文会被抽成圆点
    _write_pdf(path, "Bidders shall submit the bid before the deadline.")

    parsed = parse(path)

    assert parsed.mime == "application/pdf"
    assert parsed.page_count == 1
    assert parsed.has_coordinates is True
    assert [page.page_no for page in parsed.pages] == [1]
    assert parsed.pages[0].has_text_layer is True
    assert parsed.pages[0].width > 0 and parsed.pages[0].height > 0
    assert parsed.pages[0].block_count == len(parsed.blocks)
    assert len(parsed.blocks) >= 1
    assert all(block.page_no == 1 for block in parsed.blocks)
    assert any("submit the bid" in block.text for block in parsed.blocks)
    # PDF 保留原始坐标，非表格块不能是零框
    assert any(block.bbox != ZERO_BBOX for block in parsed.blocks)
    assert parsed.metadata.title == "Tender"
    assert parsed.metadata.author == "Owner"
    assert parsed.metadata.application == "Word"
    assert parsed.metadata.producer == "pymupdf"


def test_docx_keeps_paragraphs_table_and_metadata(tmp_path: Path):
    path = tmp_path / "bid.docx"
    doc = DocxDocument()
    doc.add_heading("Bid Letter", level=1)
    doc.add_paragraph("We have read the tender document carefully.")
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Item"
    table.cell(0, 1).text = "Price"
    table.cell(1, 0).text = "Lamp"
    table.cell(1, 1).text = "100"
    doc.core_properties.author = "Zhang San"
    doc.core_properties.last_modified_by = "Li Si"
    doc.core_properties.title = "Bid Document"
    doc.save(str(path))

    parsed = parse(path)

    assert parsed.page_count == 1
    assert parsed.has_coordinates is False
    assert [block.kind for block in parsed.blocks] == ["title", "paragraph", "table"]
    assert parsed.blocks[0].text == "Bid Letter"
    table_block = parsed.blocks[2]
    assert table_block.table == [["Item", "Price"], ["Lamp", "100"]]
    assert table_block.text == "Item Price | Lamp 100"
    assert parsed.metadata.author == "Zhang San"
    assert parsed.metadata.last_modified_by == "Li Si"
    assert parsed.metadata.title == "Bid Document"
    assert parsed.metadata.created and parsed.metadata.modified


def test_xlsx_reads_every_sheet_row_by_row(tmp_path: Path):
    path = tmp_path / "quote.xlsx"
    workbook = Workbook()
    first = workbook.active
    first.title = "报价"
    first.append(["投标人", "报价"])
    first.append(["甲公司", 100])
    first.append([None, None])  # 全空行不产出块
    first.append(["乙公司", 200.5])
    second = workbook.create_sheet("联系人")
    second.append(["姓名", "电话"])
    second.append(["王五", "13800000000"])
    workbook.properties.creator = "Zhang San"
    workbook.properties.lastModifiedBy = "Li Si"
    workbook.properties.title = "Quote Sheet"
    workbook.save(str(path))

    parsed = parse(path)

    assert parsed.mime == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    assert parsed.page_count == 2
    assert parsed.has_coordinates is False
    assert [page.page_no for page in parsed.pages] == [1, 2]
    assert [page.block_count for page in parsed.pages] == [3, 2]
    assert len(parsed.blocks) == 5
    assert all(block.kind == "table" for block in parsed.blocks)
    assert all(block.bbox == ZERO_BBOX for block in parsed.blocks)
    # 工作表序号就是页码
    assert [block.page_no for block in parsed.blocks] == [1, 1, 1, 2, 2]
    assert parsed.blocks[0].table == [["投标人", "报价"]]
    assert parsed.blocks[0].text == "投标人 报价"
    assert parsed.blocks[1].table == [["甲公司", "100"]]  # 整数不带 .0
    assert parsed.blocks[2].table == [["乙公司", "200.5"]]
    assert parsed.blocks[4].text == "王五 13800000000"
    assert parsed.metadata.author == "Zhang San"
    assert parsed.metadata.last_modified_by == "Li Si"
    assert parsed.metadata.title == "Quote Sheet"
    # 时间必须是 ISO 字符串，标中比对要能直接解析
    assert datetime.fromisoformat(parsed.metadata.created)
    assert datetime.fromisoformat(parsed.metadata.modified)


def test_csv_utf8_sig_reads_one_block_per_row(tmp_path: Path):
    path = tmp_path / "opening.csv"
    path.write_bytes("投标人,报价\n甲公司,100\n\n乙公司,200\n".encode("utf-8-sig"))

    parsed = parse(path)

    assert parsed.mime == "text/csv"
    assert parsed.page_count == 1
    assert parsed.has_coordinates is False
    assert [page.page_no for page in parsed.pages] == [1]
    assert parsed.pages[0].block_count == 3
    assert len(parsed.blocks) == 3  # 空行不产出块
    assert all(block.kind == "table" and block.page_no == 1 and block.bbox == ZERO_BBOX for block in parsed.blocks)
    assert parsed.blocks[0].table == [["投标人", "报价"]]
    assert parsed.blocks[0].text == "投标人 报价"
    assert parsed.blocks[2].table == [["乙公司", "200"]]


def test_csv_falls_back_to_gbk(tmp_path: Path):
    path = tmp_path / "gbk.csv"
    path.write_bytes("投标人,报价\n甲公司,100\n".encode("gbk"))

    parsed = parse(path)

    assert len(parsed.blocks) == 2
    assert parsed.blocks[1].text == "甲公司 100"


def test_unregistered_extension_raises_value_error(tmp_path: Path):
    # 纯文本与网页已经注册；仍然不支持的是旧版 Office 格式与图片
    for name in ("old.doc", "old.xls", "photo.png"):
        path = tmp_path / name
        path.write_bytes(b"whatever")
        with pytest.raises(ValueError, match="未注册的格式"):
            parse(path)


def test_text_like_formats_are_parsed(tmp_path: Path):
    """txt / md / html / json 都能解析出段落块，不再当成不支持的格式。"""
    cases: dict[str, bytes] = {
        "note.txt": "第一段\n\n第二段".encode(),
        "readme.md": "# 标题\n\n正文一段".encode(),
        "page.html": b"<html><body><p>hello</p><script>bad()</script><p>world</p></body></html>",
        "data.json": b'{"a": 1}',
    }
    for name, data in cases.items():
        path = tmp_path / name
        path.write_bytes(data)
        parsed = parse(path)
        assert parsed.blocks, f"{name} 应该解析出至少一个块"
        assert parsed.page_count == 1
    # 网页去掉脚本内容
    html = parse(tmp_path / "page.html")
    assert "bad()" not in " ".join(block.text for block in html.blocks)


def test_corrupted_xlsx_raises_value_error(tmp_path: Path):
    garbage = tmp_path / "garbage.xlsx"
    garbage.write_bytes(b"this is definitely not a zip archive")
    with pytest.raises(ValueError, match="不是真正的 .xlsx"):
        parse(garbage)

    encrypted = tmp_path / "encrypted.xlsx"
    encrypted.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 512)
    with pytest.raises(ValueError, match="已加密"):
        parse(encrypted)

    renamed = tmp_path / "renamed.xlsx"
    DocxDocument().save(str(renamed))  # 别的格式改扩展名
    with pytest.raises(ValueError, match="不是有效的 Excel 工作簿"):
        parse(renamed)


def test_corrupted_csv_raises_value_error(tmp_path: Path):
    binary = tmp_path / "binary.csv"
    binary.write_bytes(b"\xff\xfe\x00\x01\x80\x81")
    with pytest.raises(ValueError, match="编码无法识别"):
        parse(binary)

    nul = tmp_path / "nul.csv"
    nul.write_bytes(b"a,b\x00c\n1,2\n")
    with pytest.raises(ValueError, match="NUL"):
        parse(nul)


def test_upload_whitelist_matches_registered_parsers():
    # 材料上传白名单必须与解析器注册表一致：能传的一定能解析
    assert set(ALLOWED) == set(REGISTRY)
    assert {".pdf", ".docx", ".xlsx", ".csv"} <= set(ALLOWED)


def test_pdf_block_coordinates_use_bottom_left_origin(tmp_path):
    """靠近页脚的文字，转换后的 y 应当很小（离页面底部近），而不是接近页高。"""
    import pymupdf

    from app.pipeline.parsing import parse

    path = tmp_path / "origin.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 780), "BOTTOM-LINE")
    doc.save(str(path))
    doc.close()

    parsed = parse(path)
    block = next(b for b in parsed.blocks if "BOTTOM-LINE" in b.text)
    assert block.bbox[1] < 120, f"页脚文字的 y 应当接近 0（左下原点），实际 {block.bbox}"
    assert block.bbox[3] < 120
