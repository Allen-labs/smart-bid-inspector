"""解析器注册表与内置实现。

新增一种格式只需加一个 parse_xxx 函数并用 @register 登记，调用方不改。
"""

from __future__ import annotations

import csv
import io
import logging
import re
import zipfile
from collections import OrderedDict
from collections.abc import Callable
from datetime import date, datetime, time
from pathlib import Path

from app.core.config import get_settings
from app.pipeline.ocr import OCR_DPI, ocr_page
from app.schemas.document import Block, DocMetadata, Page, ParsedDocument

log = logging.getLogger("inspector")

REGISTRY: dict[str, Callable[[Path], ParsedDocument]] = {}

# 复合文档（OLE）文件头：加密的 xlsx 和旧版 .xls 都是这个头，openpyxl 一律打不开
_OLE_SIGNATURE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
# CSV 依次尝试的编码：带 BOM 的 UTF-8、纯 UTF-8、GBK（国内招投标平台导出常见）
CSV_ENCODINGS = ("utf-8-sig", "utf-8", "gbk")


def register(*extensions: str):
    def deco(fn: Callable[[Path], ParsedDocument]):
        for ext in extensions:
            REGISTRY[ext.lower()] = fn
        return fn

    return deco


# 解析结果缓存：同一份文件在一次服务生命周期里会被反复解析（分析、对照、矩阵、沉淀知识各一次），
# 每次都要跑 PyMuPDF / OCR，几十页的文件就是几秒。按 路径 + 修改时间 + 大小 做键，
# 文件被替换后自然失效；缓存对象只读使用，返回深拷贝防御调用方意外修改。
_CACHE_MAX = 24
_CACHE: "OrderedDict[tuple[str, int, int], ParsedDocument]" = OrderedDict()


def parse(path: str | Path) -> ParsedDocument:
    p = Path(path)
    fn = REGISTRY.get(p.suffix.lower())
    if fn is None:
        raise ValueError(f"未注册的格式 {p.suffix}；已注册：{sorted(REGISTRY)}")
    try:
        stat = p.stat()
        key = (str(p), stat.st_mtime_ns, stat.st_size)
    except OSError:
        return fn(p)
    hit = _CACHE.get(key)
    if hit is not None:
        _CACHE.move_to_end(key)
        return hit.model_copy(deep=True)
    doc = fn(p)
    _CACHE[key] = doc
    while len(_CACHE) > _CACHE_MAX:
        _CACHE.popitem(last=False)
    return doc.model_copy(deep=True)


def _to_bottom_left(bbox: tuple, page_height: float) -> tuple:
    """PyMuPDF 的坐标是左上原点；统一文档模型约定的是 PDF 原始坐标（左下原点）。

    不转换会让同一份文档里文本层与 OCR 的坐标一正一反，前端高亮上下颠倒。
    """
    x0, y0, x1, y1 = bbox
    return (float(x0), float(page_height - y1), float(x1), float(page_height - y0))


def _center_in(bbox, boxes) -> bool:
    x0, y0, x1, y1 = bbox
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    return any(bx0 <= cx <= bx1 and by0 <= cy <= by1 for bx0, by0, bx1, by1 in boxes)


@register(".pdf")
def parse_pdf(path: Path) -> ParsedDocument:
    import pymupdf

    doc = pymupdf.open(str(path))
    pages: list[Page] = []
    blocks: list[Block] = []
    # 扫描页要逐页渲染 + OCR，很慢；只识别前 ocr_max_pages 页，超出的保持 ocr_used=False
    ocr_budget = get_settings().ocr_max_pages
    ocr_pages = 0

    for i, page in enumerate(doc, start=1):
        raw = page.get_text("text") or ""
        has_text = len(raw.strip()) > 20

        table_boxes: list[tuple] = []
        table_blocks: list[Block] = []
        try:
            # use_layout=False：不用神经网络版面分析，只按线框找表格。
            # 神经网络每页约 1 秒且占满所有核（257 页的招标文件要 3 分多钟），
            # 线框识别整份只要 5 秒左右，10 份真实样本上识别出的表格反而更多。
            for tab in page.find_tables(use_layout=False).tables:
                rows = tab.extract()
                cells = [[(c or "").replace("\n", " ").strip() for c in row] for row in rows]
                raw_bbox = tuple(float(v) for v in getattr(tab, "bbox", (0, 0, 0, 0)))
                table_boxes.append(_to_bottom_left(raw_bbox, page.rect.height))
                flat = " | ".join(" ".join(r) for r in cells)
                table_blocks.append(Block(page_no=i, bbox=table_boxes[-1], kind="table", text=flat, table=cells))
        except Exception:  # noqa: BLE001 - 表格识别失败不影响正文抽取
            pass

        text_blocks: list[Block] = []
        for b in page.get_text("blocks"):
            x0, y0, x1, y1, content, _no, btype = b[:7]
            if btype != 0:
                continue
            content = (content or "").strip()
            if not content:
                continue
            bbox = _to_bottom_left((float(x0), float(y0), float(x1), float(y1)), page.rect.height)
            if table_boxes and _center_in(bbox, table_boxes):
                continue  # 表格区域内的文字已由表格块承载，避免重复
            text_blocks.append(Block(page_no=i, bbox=bbox, kind="paragraph", text=content))

        # 扫描页（没有文本层）：整页渲染成图片交给 OCR，识别结果就是这一页的全部文字
        ocr_blocks: list[Block] = []
        ocr_used = False
        if not has_text and ocr_pages < ocr_budget:
            ocr_pages += 1
            ocr_used = True
            try:
                pixmap = page.get_pixmap(dpi=OCR_DPI)
            except Exception as exc:  # noqa: BLE001 - 渲染失败不影响其余页
                log.warning("第 %d 页渲染失败，无法 OCR：%s", i, type(exc).__name__)
            else:
                ocr_blocks = [
                    Block(page_no=i, bbox=bbox, kind="paragraph", text=text) for text, bbox in ocr_page(pixmap)
                ]

        page_blocks = text_blocks + table_blocks + ocr_blocks
        blocks.extend(page_blocks)
        pages.append(
            Page(
                page_no=i,
                width=float(page.rect.width),
                height=float(page.rect.height),
                has_text_layer=has_text,
                ocr_used=ocr_used,
                block_count=len(page_blocks),
            )
        )

    meta = doc.metadata or {}
    metadata = DocMetadata(
        author=meta.get("author") or None,
        title=meta.get("title") or None,
        producer=meta.get("producer") or None,
        application=meta.get("creator") or None,
        created=meta.get("creationDate") or None,
        modified=meta.get("modDate") or None,
    )
    page_count = doc.page_count
    doc.close()
    return ParsedDocument(
        path=str(path),
        mime="application/pdf",
        page_count=page_count,
        has_coordinates=True,
        pages=pages,
        blocks=blocks,
        metadata=metadata,
    )


@register(".docx")
def parse_docx(path: Path) -> ParsedDocument:
    from docx import Document
    from docx.oxml.ns import qn
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = Document(str(path))
    blocks: list[Block] = []
    for child in doc.element.body.iterchildren():
        if child.tag == qn("w:p"):
            para = Paragraph(child, doc)
            text = para.text.strip()
            if not text:
                continue
            try:
                style = (para.style.name or "").lower()
            except Exception:  # noqa: BLE001
                style = ""
            kind = "title" if style.startswith(("heading", "标题")) else "paragraph"
            blocks.append(Block(page_no=1, kind=kind, text=text))
        elif child.tag == qn("w:tbl"):
            table = Table(child, doc)
            cells = [[c.text.replace("\n", " ").strip() for c in row.cells] for row in table.rows]
            flat = " | ".join(" ".join(r) for r in cells)
            blocks.append(Block(page_no=1, kind="table", text=flat, table=cells))

    return ParsedDocument(
        path=str(path),
        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        page_count=1,
        has_coordinates=False,  # Word 无页坐标；统一转 PDF 后由 PDF 解析器提供
        pages=[Page(page_no=1, block_count=len(blocks))],
        blocks=blocks,
        metadata=_docx_metadata(path),
    )


def _docx_metadata(path: Path) -> DocMetadata:
    """文件指纹的来源：作者、最后保存者、公司、时间、编辑会话、自定义属性。"""
    md = DocMetadata()
    with zipfile.ZipFile(path) as zf:
        names = zf.namelist()
        if "docProps/core.xml" in names:
            xml = zf.read("docProps/core.xml").decode("utf-8", "replace")
            md.author = _tag(xml, "dc:creator")
            md.last_modified_by = _tag(xml, "cp:lastModifiedBy")
            md.created = _tag(xml, "dcterms:created")
            md.modified = _tag(xml, "dcterms:modified")
            md.title = _tag(xml, "dc:title")
        if "docProps/app.xml" in names:
            xml = zf.read("docProps/app.xml").decode("utf-8", "replace")
            md.company = _tag(xml, "Company")
            md.application = _tag(xml, "Application")
            md.app_version = _tag(xml, "AppVersion")
        if "word/settings.xml" in names:
            xml = zf.read("word/settings.xml").decode("utf-8", "replace")
            md.rsid_set = sorted(set(re.findall(r'<w:rsid w:val="([0-9A-Fa-f]+)"', xml)))
            md.rsid_count = len(md.rsid_set)
        if "docProps/custom.xml" in names:
            xml = zf.read("docProps/custom.xml").decode("utf-8", "replace")
            for name, value in re.findall(r'name="([^"]+)"[^>]*>\s*<vt:lpwstr>([^<]*)</vt:lpwstr>', xml):
                md.custom_props[name] = value
    return md


def _tag(xml: str, tag: str) -> str | None:
    m = re.search(rf"<{tag}[^>]*>([^<]*)</{tag}>", xml)
    return m.group(1) if m else None


def _cell_text(value) -> str:
    """单元格值转成一段文本：空值变空串，换行压成空格，整数浮点不带 .0。"""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, datetime):
        return value.isoformat(sep=" ")
    if isinstance(value, (date, time)):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer() and abs(value) < 1e15:
        return str(int(value))
    return str(value).replace("\r", " ").replace("\n", " ").strip()


def _trim(cells: list[str]) -> list[str]:
    """去掉行尾的空单元格；中间的空单元格保留，列位不能错。"""
    end = len(cells)
    while end and not cells[end - 1]:
        end -= 1
    return cells[:end]


def _row_block(cells: list[str], page_no: int) -> Block:
    """表格里的一行：table 仍是二维（只有这一行），text 是空格连接的整行。"""
    return Block(page_no=page_no, bbox=(0.0, 0.0, 0.0, 0.0), kind="table", text=" ".join(cells), table=[cells])


def _prop_text(value) -> str | None:
    if value is None:
        return None
    text = value.isoformat() if isinstance(value, (datetime, date, time)) else str(value)
    return text.strip() or None


@register(".xlsx")
def parse_xlsx(path: Path) -> ParsedDocument:
    """Excel：每个工作表一页，每行一个表格块；无坐标，bbox 置零。"""
    from openpyxl import load_workbook

    try:
        with path.open("rb") as handle:
            head = handle.read(8)
    except OSError as exc:
        raise ValueError(f"无法读取 Excel 文件：{exc}") from exc
    if head.startswith(_OLE_SIGNATURE):
        raise ValueError("Excel 文件已加密或是旧版 .xls 格式，无法解析；请用 Excel 打开后另存为不设密码的 .xlsx 再上传")

    try:
        workbook = load_workbook(path, read_only=True, data_only=True)
    except zipfile.BadZipFile as exc:
        raise ValueError("Excel 文件损坏或不是真正的 .xlsx（zip）结构，请重新导出后再上传") from exc
    except Exception as exc:  # noqa: BLE001 - openpyxl 的异常类型不统一，统一转成可读原因
        raise ValueError(
            f"不是有效的 Excel 工作簿（.xlsx）：{type(exc).__name__}；文件可能损坏或由其他格式改过扩展名"
        ) from exc

    blocks: list[Block] = []
    pages: list[Page] = []
    try:
        props = workbook.properties  # 关闭前先取，read_only 模式下关闭后就读不到了
        for index, name in enumerate(workbook.sheetnames, start=1):
            sheet = workbook[name]
            # 维度信息可能不准（有些导出工具写小了），重置后按实际内容流式读
            sheet.reset_dimensions()
            sheet_blocks: list[Block] = []
            for row in sheet.iter_rows(values_only=True):
                cells = _trim([_cell_text(value) for value in row])
                if not cells:  # 全空行不产出块
                    continue
                sheet_blocks.append(_row_block(cells, index))
            blocks.extend(sheet_blocks)
            pages.append(Page(page_no=index, block_count=len(sheet_blocks)))
    except Exception as exc:  # noqa: BLE001 - 读到一半坏掉同样是文件损坏
        raise ValueError(f"Excel 工作表内容无法读取，文件可能损坏：{type(exc).__name__}") from exc
    finally:
        workbook.close()

    metadata = DocMetadata(
        author=_prop_text(getattr(props, "creator", None)),
        last_modified_by=_prop_text(getattr(props, "lastModifiedBy", None)),
        created=_prop_text(getattr(props, "created", None)),
        modified=_prop_text(getattr(props, "modified", None)),
        title=_prop_text(getattr(props, "title", None)),
    )
    return ParsedDocument(
        path=str(path),
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        page_count=len(pages),
        has_coordinates=False,  # 表格没有版面坐标，高亮只能定位到工作表
        pages=pages,
        blocks=blocks,
        metadata=metadata,
    )


@register(".csv")
def parse_csv(path: Path) -> ParsedDocument:
    """CSV：整份算一页，每行一个表格块；无坐标，bbox 置零。"""
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise ValueError(f"无法读取 CSV 文件：{exc}") from exc

    text = None
    for encoding in CSV_ENCODINGS:
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise ValueError("CSV 编码无法识别：已依次尝试 utf-8-sig、utf-8、gbk，请另存为 UTF-8 编码后重试")
    if "\x00" in text:
        raise ValueError("CSV 内容含 NUL 字节，疑似二进制文件而不是 CSV 表格，请确认文件后重试")

    try:
        rows = list(csv.reader(io.StringIO(text, newline="")))
    except csv.Error as exc:
        raise ValueError(f"CSV 结构损坏，无法按表格解析：{exc}") from exc

    blocks: list[Block] = []
    for row in rows:
        cells = _trim([_cell_text(value) for value in row])
        if not cells:  # 空行不产出块
            continue
        blocks.append(_row_block(cells, 1))

    return ParsedDocument(
        path=str(path),
        mime="text/csv",
        page_count=1,
        has_coordinates=False,
        pages=[Page(page_no=1, block_count=len(blocks))],
        blocks=blocks,
        metadata=DocMetadata(),
    )


# ---------- 纯文本类格式：md / txt / html / json ----------

_HTML_TAG = re.compile(r"<[^>]+>")
_HTML_BLOCK = re.compile(r"</(?:p|div|li|tr|h[1-6]|section)>", re.IGNORECASE)


def _plain_text(path: Path) -> str:
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "gbk"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _paragraph_blocks(text: str) -> list[Block]:
    """按空行分段：每段一个 text 块。没有坐标，页码统一记第 1 页。"""
    blocks: list[Block] = []
    for chunk in re.split(r"\n\s*\n", text.replace("\r\n", "\n").replace("\r", "\n")):
        body = chunk.strip()
        if not body:
            continue
        blocks.append(Block(page_no=1, bbox=(0.0, 0.0, 0.0, 0.0), kind="paragraph", text=body))
    return blocks


@register(".txt", ".md")
def parse_text(path: Path) -> ParsedDocument:
    """纯文本与 Markdown：整份算一页，按空行分段。"""
    text = _plain_text(path)
    blocks = _paragraph_blocks(text)
    return ParsedDocument(
        path=str(path),
        mime="text/markdown" if path.suffix.lower() == ".md" else "text/plain",
        page_count=1,
        has_coordinates=False,
        pages=[Page(page_no=1, block_count=len(blocks))],
        blocks=blocks,
        metadata=DocMetadata(),
    )


@register(".html", ".htm")
def parse_html(path: Path) -> ParsedDocument:
    """网页：去掉脚本、样式与标签后按段落切块。"""
    text = _plain_text(path)
    text = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", "", text)
    text = _HTML_BLOCK.sub("\n\n", text)
    text = _HTML_TAG.sub("", text)
    text = text.replace("&nbsp;", " ").replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")
    blocks = _paragraph_blocks(text)
    return ParsedDocument(
        path=str(path),
        mime="text/html",
        page_count=1,
        has_coordinates=False,
        pages=[Page(page_no=1, block_count=len(blocks))],
        blocks=blocks,
        metadata=DocMetadata(),
    )


@register(".json")
def parse_json(path: Path) -> ParsedDocument:
    """JSON：压成可读文本；结构不对时报清楚，不当成损坏文件。"""
    import json as _json

    text = _plain_text(path)
    try:
        data = _json.loads(text)
    except _json.JSONDecodeError as exc:
        raise ValueError(f"JSON 结构不对：第 {exc.lineno} 行第 {exc.colno} 列，{exc.msg}") from exc
    pretty = _json.dumps(data, ensure_ascii=False, indent=2)
    blocks = _paragraph_blocks(pretty)
    return ParsedDocument(
        path=str(path),
        mime="application/json",
        page_count=1,
        has_coordinates=False,
        pages=[Page(page_no=1, block_count=len(blocks))],
        blocks=blocks,
        metadata=DocMetadata(),
    )
